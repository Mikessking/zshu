#!/usr/bin/env python3
"""天枢 · 内置 HTTPS 证书（仅使用 Python 标准库）

HTTPS 直连模式由服务进程自己终止 TLS，证书默认位于 runtime/tls：
    cert.pem  服务器证书（X.509 v3）
    key.pem   私钥（PKCS#1 PEM）
    cert.json 自签名证书的签发信息（SAN、有效期、指纹）

如果 cert.pem / key.pem 已存在但没有 cert.json，则视为用户自行提供的
正式证书，直接使用、不覆盖；只有自动签发的证书在地址变化或临近过期时
才会重新生成。
"""

import base64
import hashlib
import ipaddress
import json
import os
import random
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

CERT_FILE = "cert.pem"
KEY_FILE = "key.pem"
META_FILE = "cert.json"
DEFAULT_DAYS = 3650
RENEW_BEFORE = 30 * 24 * 3600
RSA_BITS = 2048
SOURCE_DIR_NAME = "140证书"
SOURCE_CACHE_NAME = "cert_sources"
ZIP_SUFFIXES = (".zip",)
UNSUPPORTED_SUFFIXES = (".pfx", ".p12", ".jks", ".keystore")
UNSUPPORTED_ARCHIVE_SUFFIXES = (".rar", ".7z", ".tar", ".gz", ".tgz")

OID_CN = "2.5.4.3"
OID_RSA = "1.2.840.113549.1.1.1"
OID_SHA256_RSA = "1.2.840.113549.1.1.11"
OID_BASIC_CONSTRAINTS = "2.5.29.19"
OID_KEY_USAGE = "2.5.29.15"
OID_EXT_KEY_USAGE = "2.5.29.37"
OID_SAN = "2.5.29.17"
OID_SERVER_AUTH = "1.3.6.1.5.5.7.3.1"
SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")

_RNG = random.SystemRandom()


class CertError(Exception):
    pass


def _small_primes(limit=2000):
    sieve = bytearray(b"\x01") * limit
    sieve[0:2] = b"\x00\x00"
    for value in range(2, int(limit ** 0.5) + 1):
        if sieve[value]:
            start = value * value
            sieve[start::value] = b"\x00" * (((limit - start - 1) // value) + 1)
    return [value for value in range(limit) if sieve[value]]


_SMALL_PRIMES = _small_primes()


def _is_probable_prime(number, rounds=24):
    if number < 2:
        return False
    for prime in _SMALL_PRIMES[:320]:
        if number % prime == 0:
            return number == prime
    remainder = number - 1
    power = 0
    while remainder % 2 == 0:
        remainder //= 2
        power += 1
    for _ in range(rounds):
        base = _RNG.randrange(2, number - 1)
        value = pow(base, remainder, number)
        if value in (1, number - 1):
            continue
        for _ in range(power - 1):
            value = (value * value) % number
            if value == number - 1:
                break
        else:
            return False
    return True


def _generate_prime(bits):
    while True:
        candidate = _RNG.getrandbits(bits)
        candidate |= (1 << (bits - 1)) | (1 << (bits - 2)) | 1
        if _is_probable_prime(candidate):
            return candidate


def _generate_rsa_key(bits=RSA_BITS):
    exponent = 65537
    while True:
        p = _generate_prime(bits // 2)
        q = _generate_prime(bits // 2)
        if p == q:
            continue
        if p < q:
            p, q = q, p
        modulus = p * q
        if modulus.bit_length() != bits:
            continue
        phi = (p - 1) * (q - 1)
        if phi % exponent == 0:
            continue
        private = pow(exponent, -1, phi)
        return {
            "n": modulus,
            "e": exponent,
            "d": private,
            "p": p,
            "q": q,
            "dp": private % (p - 1),
            "dq": private % (q - 1),
            "qinv": pow(q, -1, p),
        }


def _der_length(length):
    if length < 0x80:
        return bytes([length])
    raw = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _tlv(tag, value):
    return bytes([tag]) + _der_length(len(value)) + value


def _der_int(value):
    if value == 0:
        raw = b"\x00"
    elif value > 0:
        raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
        if raw[0] & 0x80:
            raw = b"\x00" + raw
    else:
        raise ValueError("证书编码只接受非负整数")
    return _tlv(0x02, raw)


def _der_seq(*items):
    return _tlv(0x30, b"".join(items))


def _der_set(*items):
    return _tlv(0x31, b"".join(items))


def _der_null():
    return b"\x05\x00"


def _der_bool(value):
    return b"\x01\x01" + (b"\xff" if value else b"\x00")


def _der_octet(value):
    return _tlv(0x04, value)


def _der_bit_string(value, unused=0):
    return _tlv(0x03, bytes([unused]) + value)


def _der_utf8(text):
    return _tlv(0x0C, text.encode("utf-8"))


def _der_utc_time(moment):
    return _tlv(0x17, moment.strftime("%y%m%d%H%M%SZ").encode("ascii"))


def _der_oid(dotted):
    parts = [int(item) for item in dotted.split(".")]
    body = bytes([40 * parts[0] + parts[1]])
    for part in parts[2:]:
        chunk = [part & 0x7F]
        part >>= 7
        while part:
            chunk.append(0x80 | (part & 0x7F))
            part >>= 7
        body += bytes(reversed(chunk))
    return _tlv(0x06, body)


def _extension(oid, value, critical=False):
    fields = [_der_oid(oid)]
    if critical:
        fields.append(_der_bool(True))
    fields.append(_der_octet(value))
    return _der_seq(*fields)


def _pem(label, payload):
    encoded = base64.encodebytes(payload).decode("ascii").strip()
    return "-----BEGIN " + label + "-----\n" + encoded + "\n-----END " + label + "-----\n"


def _clean_host(value):
    text = str(value or "").strip().strip("[]").lower()
    if not text:
        return ""
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        pass
    if len(text) > 253:
        return ""
    pattern = (
        r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*"
        r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
    )
    return text if re.match(pattern, text) else ""


def normalize_hosts(hosts):
    result = []
    for host in hosts or ():
        cleaned = _clean_host(host)
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def collect_hosts(public_host=""):
    """证书需要覆盖的地址：公网地址、回环、主机名与所有本机网卡 IP。"""
    hosts = ["localhost", "127.0.0.1", "::1"]
    if public_host:
        raw_host = str(public_host).strip().strip("[]")
        hosts.append(raw_host)
        try:
            ipaddress.ip_address(raw_host)
        except ValueError:
            # 域名：把当前解析到的 IP 也写进证书，IP 直连同样可用。
            try:
                for info in socket.getaddrinfo(raw_host, None):
                    hosts.append(info[4][0])
            except Exception:
                pass
    try:
        name = socket.gethostname()
        if name:
            hosts.append(name)
            for info in socket.getaddrinfo(name, None):
                hosts.append(info[4][0])
    except Exception:
        pass
    return normalize_hosts(hosts)


def _read_meta(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _cert_fingerprint(path):
    try:
        pem = Path(path).read_text(encoding="ascii")
        blocks = re.findall(
            r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pem, re.S
        )
        if blocks:
            pem = blocks[0]
        der = ssl.PEM_cert_to_DER_cert(pem)
        return ":".join(f"{byte:02X}" for byte in hashlib.sha256(der).digest())
    except Exception:
        return ""


def _meta_matches(meta, cert_path):
    """证书文件被用户替换后，旧的自签名元数据不应再生效。"""
    if not meta or not cert_path.exists():
        return False
    recorded = str(meta.get("fingerprint") or "")
    actual = _cert_fingerprint(cert_path)
    if not recorded or not actual:
        return True
    return recorded == actual


def _fallback_allowed(meta, current=None):
    """自签名是否允许作为备用。

    新证书会显式写入 allow_self_signed；旧版本生成的自签名证书
    （元数据里没有该字段）按“已允许”处理，避免升级后服务直接起不来。
    """
    if isinstance(meta, dict) and "allow_self_signed" in meta:
        return bool(meta.get("allow_self_signed"))
    return bool(current and current.get("self_signed"))


def set_allow_self_signed(tls_dir, enabled=True):
    """显式允许/禁止自签名作为备用证书。"""
    tls_dir = Path(tls_dir)
    tls_dir.mkdir(parents=True, exist_ok=True)
    meta_path = tls_dir / META_FILE
    meta = _read_meta(meta_path)
    meta["allow_self_signed"] = bool(enabled)
    if not meta.get("mode"):
        meta["mode"] = "auto"
    _write_text(
        meta_path,
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return bool(enabled)


def _harden_key_acl(path) -> None:
    """私钥文件只允许当前用户、SYSTEM 与管理员组读取。"""
    path = Path(path)
    if not path.exists():
        return
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return
    user = os.environ.get("USERNAME") or ""
    args = ["icacls", str(path), "/inheritance:r", "/grant:r"]
    if user:
        args.append(user + ":R")
    # 使用内置 SID，避免中文系统上本地化组名无法解析。
    args.extend(["*S-1-5-18:F", "*S-1-5-32-544:F"])
    try:
        subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="mbcs",
            errors="replace",
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def _write_text(path, text, mode=None, encoding="ascii"):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    if mode is not None:
        try:
            os.chmod(temp, mode)
        except Exception:
            pass
    os.replace(temp, path)
    if mode is not None:
        _harden_key_acl(path)


# ---------------------------------------------------------------------------
# 证书来源扫描：自动识别「140证书」目录中的压缩包与 PEM 文件
# ---------------------------------------------------------------------------

def _read_text(path, limit=4 * 1024 * 1024):
    try:
        path = Path(path)
        if path.stat().st_size > limit:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _pem_certificates(text):
    return re.findall(
        r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
        text or "",
        re.S,
    )


def _pem_private_keys(text):
    return re.findall(
        r"-----BEGIN (?:RSA |EC |ENCRYPTED )?PRIVATE KEY-----"
        r".*?-----END (?:RSA |EC |ENCRYPTED )?PRIVATE KEY-----",
        text or "",
        re.S,
    )


def _decode_pem(pem_text):
    if not pem_text:
        return None
    handle = None
    path = ""
    try:
        handle, path = tempfile.mkstemp(suffix=".pem")
        with os.fdopen(handle, "w", encoding="ascii", errors="replace") as stream:
            handle = None
            stream.write(pem_text if pem_text.endswith("\n") else pem_text + "\n")
        return ssl._ssl._test_decode_cert(path)  # type: ignore[attr-defined]
    except Exception:
        return None
    finally:
        try:
            if handle is not None:
                os.close(handle)
        except Exception:
            pass
        try:
            if path:
                os.unlink(path)
        except Exception:
            pass


def _name_text(name):
    try:
        return "/".join(str(value) for part in name for _key, value in part)
    except Exception:
        return str(name or "")


def _common_name(name):
    try:
        for part in name:
            for key, value in part:
                if key == "commonName":
                    return str(value)
    except Exception:
        pass
    return ""


def _cert_hosts(decoded):
    hosts = []
    for kind, value in (decoded or {}).get("subjectAltName", ()) or ():
        if kind in ("DNS", "IP Address") and str(value) not in hosts:
            hosts.append(str(value))
    if not hosts:
        cn = _common_name((decoded or {}).get("subject"))
        if cn:
            hosts.append(cn)
    return hosts


def _cert_time(value):
    try:
        return int(ssl.cert_time_to_seconds(value))
    except Exception:
        return 0


def _fingerprint(pem_text):
    try:
        der = ssl.PEM_cert_to_DER_cert(pem_text)
        return ":".join(f"{byte:02X}" for byte in hashlib.sha256(der).digest())
    except Exception:
        return ""


def _describe_pem(leaf_text, chain_text=""):
    blocks = _pem_certificates(leaf_text)
    if not blocks:
        return None
    decoded = _decode_pem(blocks[0])
    if not decoded:
        return None
    extra = [
        block
        for block in _pem_certificates(chain_text)
        if block.strip() not in [item.strip() for item in blocks]
    ]
    full_chain = "\n".join([block.strip() for block in blocks] + [block.strip() for block in extra])
    subject_raw = decoded.get("subject")
    issuer_raw = decoded.get("issuer")
    subject = _common_name(subject_raw) or _name_text(subject_raw)
    issuer = _common_name(issuer_raw) or _name_text(issuer_raw)
    return {
        "leaf_pem": blocks[0].strip(),
        "chain_pem": full_chain,
        "chain_count": len(blocks) + len(extra),
        "hosts": _cert_hosts(decoded),
        "has_san": bool(decoded.get("subjectAltName")),
        "subject": subject,
        "issuer": issuer,
        "self_signed": subject_raw == issuer_raw,
        "not_before": _cert_time(decoded.get("notBefore")),
        "not_after": _cert_time(decoded.get("notAfter")),
        "fingerprint": _fingerprint(blocks[0]),
        "decoded": decoded,
    }


def host_matches(hosts, host):
    """证书 SAN 是否覆盖指定域名/IP（支持通配符）。"""
    target = _clean_host(host)
    if not target:
        return True
    try:
        ipaddress.ip_address(target)
        return any(_clean_host(item) == target for item in hosts or ())
    except ValueError:
        pass
    for item in hosts or ():
        raw = str(item or "").strip().strip("[]").lower().rstrip(".")
        if not raw:
            continue
        # 通配符 SAN（如 *.example.com）不能经过 _clean_host，否则会被当成非法域名丢弃。
        if raw.startswith("*."):
            suffix = raw[1:]
            if target.endswith(suffix) and target.count(".") == raw.count("."):
                return True
            continue
        pattern = _clean_host(raw)
        if pattern and pattern == target:
            return True
    return False


def _key_matches(cert_pem, key_pem):
    if not cert_pem or not key_pem:
        return False
    cert_path = key_path = ""
    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".pem", delete=False, encoding="ascii", errors="replace"
        ) as handle:
            handle.write(cert_pem)
            cert_path = handle.name
        with tempfile.NamedTemporaryFile(
            "w", suffix=".pem", delete=False, encoding="ascii", errors="replace"
        ) as handle:
            handle.write(key_pem)
            key_path = handle.name
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert_path, key_path)
        return True
    except Exception:
        return False
    finally:
        for item in (cert_path, key_path):
            try:
                if item:
                    os.unlink(item)
            except Exception:
                pass


def _safe_extract(zip_path, dest):
    with zipfile.ZipFile(str(zip_path)) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = member.filename.replace("\\", "/")
            parts = [part for part in name.split("/") if part not in ("", ".", "..")]
            if not parts:
                continue
            target = dest.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, open(target, "wb") as output:
                shutil.copyfileobj(source, output)


def _slug(value):
    text = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", str(value))
    digest = hashlib.sha1(str(value).encode("utf-8", "replace")).hexdigest()[:8]
    return (text[:40] or "cert") + "-" + digest


def _extracted_dir(tls_dir, zip_path):
    root = Path(tls_dir).parent / SOURCE_CACHE_NAME
    dest = root / _slug(zip_path.stem)
    try:
        stat = zip_path.stat()
        stamp = str(int(stat.st_mtime)) + ":" + str(stat.st_size)
    except Exception:
        return dest
    stamp_path = dest / ".stamp"
    try:
        if dest.exists() and stamp_path.read_text(encoding="utf-8").strip() == stamp:
            return dest
    except Exception:
        pass
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        _safe_extract(zip_path, dest)
        stamp_path.write_text(stamp, encoding="utf-8")
    except Exception:
        pass
    return dest


def _base_stem(name):
    stem = Path(name).stem.lower()
    for suffix in (
        "_fullchain", "-fullchain", "_public", "-public",
        "_chain", "-chain", "_cert", "-cert", "_bundle", "-bundle",
    ):
        if stem.endswith(suffix):
            return stem[: -len(suffix)]
    return stem


def _scan_folder(folder, origin):
    files = []
    try:
        for path in Path(folder).rglob("*"):
            try:
                if path.is_file() and path.stat().st_size <= 4 * 1024 * 1024:
                    files.append(path)
            except Exception:
                continue
    except Exception:
        files = []
    certs, keys = [], []
    for path in sorted(files):
        if path.suffix.lower() in (
            ZIP_SUFFIXES + UNSUPPORTED_SUFFIXES + UNSUPPORTED_ARCHIVE_SUFFIXES
        ):
            continue
        text = _read_text(path)
        if "-----BEGIN CERTIFICATE-----" in text:
            certs.append((path, text))
        if "PRIVATE KEY-----" in text:
            keys.append((path, text))

    groups = {}
    for path, text in certs:
        groups.setdefault(_base_stem(path.name), []).append((path, text))
    key_groups = {}
    for path, text in keys:
        key_groups.setdefault(_base_stem(path.name), []).append((path, text))

    results = []
    for base, items in groups.items():
        leaves, others = [], []
        for path, text in items:
            described = _describe_pem(text)
            if not described:
                continue
            if described.get("has_san"):
                leaves.append((path, text, described))
            else:
                others.append((path, text, described))
        if not leaves:
            fallback = sorted(
                [(path, text, _describe_pem(text)) for path, text in items
                 if _describe_pem(text)],
                key=lambda item: item[2]["not_before"],
                reverse=True,
            )
            if not fallback:
                continue
            leaves = fallback[:1]
            others = fallback[1:]
        leaves.sort(key=lambda item: item[2]["not_before"], reverse=True)
        leaf_path, leaf_text, _leaf_info = leaves[0]
        chain_text = leaf_text
        seen = {block.strip() for block in _pem_certificates(leaf_text)}
        for _path, other_text, _described in others:
            for block in _pem_certificates(other_text):
                if block.strip() not in seen:
                    chain_text += "\n" + block.strip()
                    seen.add(block.strip())
        key_candidates = key_groups.get(base) or []
        if not key_candidates and len(keys) == 1:
            key_candidates = [keys[0]]
        key_path, key_text = key_candidates[0] if key_candidates else ("", "")
        described = _describe_pem(leaf_text, chain_text)
        if not described:
            continue
        results.append(
            {
                "origin": origin,
                "source_file": str(leaf_path),
                "key_file": str(key_path) if key_path else "",
                "cert_text": described["chain_pem"],
                "key_text": key_text,
                "chain_count": described["chain_count"],
                "hosts": described["hosts"],
                "subject": described["subject"],
                "issuer": described["issuer"],
                "self_signed": described["self_signed"],
                "not_before": described["not_before"],
                "not_after": described["not_after"],
                "fingerprint": described["fingerprint"],
            }
        )
    return results


def collect_candidates(tls_dir, source_dir=None):
    """扫描证书来源目录（含 zip 解压），返回可导入的证书候选列表。"""
    source = Path(source_dir) if source_dir else Path(tls_dir).parent / SOURCE_DIR_NAME
    results, seen = [], set()
    folders = []
    if source.exists():
        try:
            entries = sorted(source.rglob("*"))
        except Exception:
            entries = []
        for entry in entries:
            if entry.is_file() and entry.suffix.lower() in ZIP_SUFFIXES:
                folders.append((_extracted_dir(tls_dir, entry), str(entry)))
        folders.append((source, str(source)))
    for folder, origin in folders:
        for item in _scan_folder(folder, origin):
            key = item["fingerprint"] + "|" + hashlib.sha1(
                item["key_text"].encode("utf-8", "replace")
            ).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            item["key_ok"] = _key_matches(item["cert_text"], item["key_text"])
            results.append(item)

    if source.exists():
        seen_unsupported = set()
        for folder, origin in folders:
            try:
                entries = sorted(Path(folder).rglob("*"))
            except Exception:
                continue
            for entry in entries:
                suffix = entry.suffix.lower()
                if (
                    not entry.is_file()
                    or suffix not in UNSUPPORTED_SUFFIXES + UNSUPPORTED_ARCHIVE_SUFFIXES
                    or str(entry) in seen_unsupported
                ):
                    continue
                seen_unsupported.add(str(entry))
                if suffix in UNSUPPORTED_ARCHIVE_SUFFIXES:
                    reason = "该压缩格式无法解压；请改用 .zip 或直接放入 .crt/.key 文件"
                elif suffix in (".pfx", ".p12"):
                    reason = "IIS/PFX 格式无法直接读取；请重新下载 PEM 格式（.crt/.key）"
                else:
                    reason = "JKS 格式无法直接读取；请重新下载 PEM 格式（.crt/.key）"
                results.append(
                    {
                        "origin": origin,
                        "source_file": str(entry),
                        "key_file": "",
                        "cert_text": "",
                        "key_text": "",
                        "chain_count": 0,
                        "hosts": [],
                        "subject": "",
                        "issuer": "",
                        "self_signed": False,
                        "not_before": 0,
                        "not_after": 0,
                        "fingerprint": "",
                        "key_ok": False,
                        "unsupported": True,
                        "reason": reason,
                    }
                )
    return results


def candidate_state(candidate, host, now=None):
    now = int(now or time.time())
    if candidate.get("unsupported"):
        return False, [candidate.get("reason") or "格式不受支持"]
    reasons, blocking = [], []
    if not candidate.get("cert_text"):
        blocking.append("缺少证书文件")
    if not candidate.get("key_text"):
        blocking.append("缺少私钥文件")
    elif not candidate.get("key_ok"):
        blocking.append("私钥与证书不匹配")
    not_after = int(candidate.get("not_after") or 0)
    not_before = int(candidate.get("not_before") or 0)
    if not_after and not_after <= now:
        blocking.append("证书已过期")
    elif not_after and not_after <= now + RENEW_BEFORE:
        reasons.append("将在 30 天内到期")
    if not_before and not_before > now + 86400:
        blocking.append("证书尚未生效")
    if host and candidate.get("hosts") and not host_matches(candidate.get("hosts"), host):
        blocking.append("证书不包含 " + host)
    if candidate.get("self_signed"):
        reasons.append("自签名证书")
    if int(candidate.get("chain_count") or 0) < 2 and not candidate.get("self_signed"):
        reasons.append("证书链不完整")
    reasons = blocking + reasons
    return (not blocking), reasons


def pick_best_candidate(candidates, host):
    now = time.time()
    best, best_score = None, None
    for candidate in candidates:
        usable, _reasons = candidate_state(candidate, host, now)
        if not usable:
            continue
        score = (
            1 if host_matches(candidate.get("hosts"), host) else 0,
            0 if candidate.get("self_signed") else 1,
            min(int(candidate.get("chain_count") or 0), 4),
            int(candidate.get("not_after") or 0),
        )
        if best is None or score > best_score:
            best, best_score = candidate, score
    return best


def source_signature(source_dir=None):
    source = Path(source_dir) if source_dir else None
    if not source or not source.exists():
        return ()
    items = []
    try:
        entries = sorted(source.rglob("*"))
    except Exception:
        entries = []
    for path in entries:
        try:
            if path.is_file():
                stat = path.stat()
                items.append(
                    (str(path.relative_to(source)), stat.st_size, stat.st_mtime_ns)
                )
        except Exception:
            continue
    return tuple(items)


def _backup_current(tls_dir):
    tls_dir = Path(tls_dir)
    cert_path = tls_dir / CERT_FILE
    key_path = tls_dir / KEY_FILE
    if not cert_path.exists():
        return
    archive = tls_dir / "archive"
    try:
        archive.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(cert_path, archive / ("cert-" + stamp + ".pem"))
        if key_path.exists():
            key_backup = archive / ("key-" + stamp + ".pem")
            shutil.copy2(key_path, key_backup)
            _harden_key_acl(key_backup)
    except Exception as exc:
        raise CertError("旧证书备份失败，已中止安装：" + str(exc)) from exc
    try:
        backups = sorted(archive.glob("cert-*.pem"))
        for extra in backups[:-20]:
            try:
                # 证书与对应私钥成对清理，归档里不能长期堆积私钥。
                extra.unlink()
                key_extra = extra.with_name(extra.name.replace("cert-", "key-", 1))
                if key_extra.exists():
                    key_extra.unlink()
            except Exception:
                pass
    except Exception:
        pass


def install_candidate(candidate, tls_dir):
    """把候选项安装到 runtime/tls（cert.pem 为完整链，key.pem 为私钥）。"""
    if not candidate.get("cert_text") or not candidate.get("key_text"):
        raise CertError("证书或私钥不完整，无法安装")
    if not _key_matches(candidate["cert_text"], candidate["key_text"]):
        raise CertError("证书与私钥不匹配，无法安装")
    tls_dir = Path(tls_dir)
    tls_dir.mkdir(parents=True, exist_ok=True)
    _backup_current(tls_dir)
    _write_text(tls_dir / CERT_FILE, candidate["cert_text"].strip() + "\n")
    _write_text(tls_dir / KEY_FILE, candidate["key_text"].strip() + "\n", 0o600)
    now = int(time.time())
    meta = {
        "managed": False,
        "mode": "auto",
        "source": "imported",
        "source_file": candidate.get("source_file", ""),
        "imported_at": now,
        "created": now,
        "not_before": int(candidate.get("not_before") or 0),
        "not_after": int(candidate.get("not_after") or 0),
        "hosts": list(candidate.get("hosts") or []),
        "chain_count": int(candidate.get("chain_count") or 0),
        "serial": 0,
        "fingerprint": candidate.get("fingerprint", ""),
        "allow_self_signed": False,
    }
    _write_text(
        tls_dir / META_FILE,
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(tls_dir / CERT_FILE), str(tls_dir / KEY_FILE))
    info = certificate_info(tls_dir)
    info["created"] = True
    info["detail"] = "正式证书（已导入）"
    return info


def _is_within(path, root):
    try:
        return Path(path).resolve().is_relative_to(Path(root).resolve())
    except Exception:
        return False


def remove_applied_certificate(tls_dir, source_dir=None, host=""):
    """删除当前生效证书并备份，供用户重新配置证书。

    - 生效证书、私钥、元数据移动到 runtime/tls/archive/deleted-*
    - 来源目录中与当前证书指纹一致的文件也移到备份，避免监视器马上装回来
    """
    tls_dir = Path(tls_dir)
    cert_path = tls_dir / CERT_FILE
    key_path = tls_dir / KEY_FILE
    meta_path = tls_dir / META_FILE
    if not (cert_path.exists() or key_path.exists() or meta_path.exists()):
        raise CertError("当前没有可删除的证书")
    info = certificate_info(tls_dir)
    fingerprint = str(info.get("fingerprint") or "")
    source = Path(source_dir) if source_dir else tls_dir.parent / SOURCE_DIR_NAME

    matched_sources = []
    if fingerprint and source.exists():
        try:
            candidates = collect_candidates(tls_dir, source)
        except Exception:
            candidates = []
        for candidate in candidates:
            if str(candidate.get("fingerprint") or "") != fingerprint:
                continue
            for key in ("source_file", "key_file", "origin"):
                value = str(candidate.get(key) or "")
                if not value:
                    continue
                path = Path(value)
                if path.is_file() and _is_within(path, source):
                    matched_sources.append(path)
    unique_sources = []
    seen = set()
    for path in matched_sources:
        try:
            resolved = str(path.resolve())
        except Exception:
            resolved = str(path)
        if resolved not in seen:
            seen.add(resolved)
            unique_sources.append(path)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    archive = tls_dir / "archive" / ("deleted-" + stamp)
    counter = 1
    while archive.exists():
        counter += 1
        archive = tls_dir / "archive" / ("deleted-" + stamp + "-" + str(counter))
    archive.mkdir(parents=True, exist_ok=True)

    copied = []
    for path in (cert_path, key_path, meta_path):
        if path.exists():
            shutil.copy2(path, archive / path.name)
            copied.append(path.name)
    try:
        for path in (cert_path, key_path):
            if path.exists():
                path.unlink()
    except Exception as exc:
        # 删除失败时从备份恢复，避免留下“证书在、元数据没了”的半残状态。
        for path in (cert_path, key_path):
            backup = archive / path.name
            if backup.exists():
                try:
                    shutil.copy2(backup, path)
                except Exception:
                    pass
        raise CertError(
            "删除证书失败，文件可能正被占用。请先在管理器中停止服务后重试。"
            "（" + str(exc) + "）"
        )
    try:
        if meta_path.exists():
            meta_path.unlink()
    except Exception:
        pass

    moved_sources = []
    source_errors = []
    for path in unique_sources:
        dest_dir = archive / "sources"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / path.name
        index = 1
        while dest.exists():
            index += 1
            dest = dest_dir / (path.stem + "-" + str(index) + path.suffix)
        try:
            shutil.move(str(path), str(dest))
            moved_sources.append(path.name)
        except Exception as exc:
            source_errors.append(path.name + "：" + str(exc)[:80])

    cache = tls_dir.parent / SOURCE_CACHE_NAME
    if cache.exists():
        shutil.rmtree(cache, ignore_errors=True)

    return {
        "available_before": bool(info.get("available")),
        "subject": info.get("subject", ""),
        "fingerprint": fingerprint,
        "archive_dir": str(archive),
        "copied": copied,
        "sources": moved_sources,
        "source_errors": source_errors,
        "host": host,
    }


def _generate_self_signed(tls_dir, hosts, days, mode="auto"):
    tls_dir = Path(tls_dir)
    tls_dir.mkdir(parents=True, exist_ok=True)
    _backup_current(tls_dir)
    certificate, private_key, meta = _build_certificate(
        _generate_rsa_key(), hosts, int(days)
    )
    _write_text(tls_dir / KEY_FILE, _pem("RSA PRIVATE KEY", private_key), 0o600)
    _write_text(tls_dir / CERT_FILE, _pem("CERTIFICATE", certificate))
    meta["managed"] = True
    meta["mode"] = mode
    meta["source"] = "self-signed"
    meta["allow_self_signed"] = True
    _write_text(
        tls_dir / META_FILE,
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(tls_dir / CERT_FILE), str(tls_dir / KEY_FILE))
    info = certificate_info(tls_dir)
    info["created"] = True
    return info


def force_self_signed(tls_dir, hosts, days=DEFAULT_DAYS):
    """忽略来源目录，强制使用自签名证书（直到重新应用正式证书）。"""
    return _generate_self_signed(
        tls_dir,
        normalize_hosts(hosts) or ["localhost", "127.0.0.1"],
        days,
        mode="self-signed",
    )


def set_mode(tls_dir, mode):
    mode = mode if mode in ("auto", "self-signed") else "auto"
    tls_dir = Path(tls_dir)
    # 首次启用 HTTPS 时 runtime/tls 还不存在，先建目录再写元数据。
    tls_dir.mkdir(parents=True, exist_ok=True)
    meta_path = tls_dir / META_FILE
    meta = _read_meta(meta_path)
    meta["mode"] = mode
    _write_text(
        meta_path,
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return mode



def _host_in_hosts(host, hosts):
    target = _clean_host(host)
    if not target:
        return True
    return any(_clean_host(item) == target for item in hosts or ())


def _build_certificate(rsa, hosts, days):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    not_before = now - timedelta(days=1)
    not_after = now + timedelta(days=days)
    serial = secrets.randbits(63) | (1 << 62)
    ips = []
    names = []
    for host in hosts:
        try:
            ipaddress.ip_address(host)
            ips.append(host)
        except ValueError:
            names.append(host)
    common_name = names[0] if names else (ips[0] if ips else "Tianshu")
    name = _der_seq(_der_set(_der_seq(_der_oid(OID_CN), _der_utf8(common_name))))
    signature_algorithm = _der_seq(_der_oid(OID_SHA256_RSA), _der_null())
    validity = _der_seq(_der_utc_time(not_before), _der_utc_time(not_after))
    subject_public_key = _der_seq(_der_int(rsa["n"]), _der_int(rsa["e"]))
    spki = _der_seq(
        _der_seq(_der_oid(OID_RSA), _der_null()),
        _der_bit_string(subject_public_key),
    )

    san_items = [_tlv(0x82, item.encode("idna")) for item in names]
    san_items += [_tlv(0x87, ipaddress.ip_address(item).packed) for item in ips]
    extensions = _der_seq(
        _extension(
            OID_BASIC_CONSTRAINTS,
            _der_seq(_der_bool(True), _der_int(0)),
            critical=True,
        ),
        # digitalSignature + keyEncipherment + keyCertSign
        _extension(OID_KEY_USAGE, _der_bit_string(b"\xa4", 2), critical=True),
        _extension(OID_EXT_KEY_USAGE, _der_seq(_der_oid(OID_SERVER_AUTH))),
        _extension(OID_SAN, _der_seq(*san_items)),
    )

    tbs = _der_seq(
        _tlv(0xA0, _der_int(2)),
        _der_int(serial),
        signature_algorithm,
        name,
        validity,
        name,
        spki,
        _tlv(0xA3, extensions),
    )
    digest = hashlib.sha256(tbs).digest()
    digest_info = SHA256_DIGEST_INFO + digest
    key_size = (rsa["n"].bit_length() + 7) // 8
    padding = b"\xff" * (key_size - len(digest_info) - 3)
    encoded = b"\x00\x01" + padding + b"\x00" + digest_info
    signature = pow(int.from_bytes(encoded, "big"), rsa["d"], rsa["n"])
    signature_bytes = signature.to_bytes(key_size, "big")
    certificate = _der_seq(tbs, signature_algorithm, _der_bit_string(signature_bytes))

    private_key = _der_seq(
        _der_int(0),
        _der_int(rsa["n"]),
        _der_int(rsa["e"]),
        _der_int(rsa["d"]),
        _der_int(rsa["p"]),
        _der_int(rsa["q"]),
        _der_int(rsa["dp"]),
        _der_int(rsa["dq"]),
        _der_int(rsa["qinv"]),
    )
    fingerprint = ":".join(
        f"{byte:02X}" for byte in hashlib.sha256(certificate).digest()
    )
    return certificate, private_key, {
        "created": int(now.timestamp()),
        "not_before": int(not_before.timestamp()),
        "not_after": int(not_after.timestamp()),
        "hosts": list(hosts),
        "serial": serial,
        "fingerprint": fingerprint,
    }


def certificate_info(tls_dir):
    tls_dir = Path(tls_dir)
    cert_path = tls_dir / CERT_FILE
    key_path = tls_dir / KEY_FILE
    meta = _read_meta(tls_dir / META_FILE)
    available = cert_path.exists() and key_path.exists()
    meta_valid = _meta_matches(meta, cert_path)

    decoded = None
    chain_count = 0
    if cert_path.exists():
        try:
            text = cert_path.read_text(encoding="ascii", errors="replace")
            blocks = _pem_certificates(text)
            chain_count = len(blocks)
            if blocks:
                decoded = _decode_pem(blocks[0])
        except Exception:
            decoded = None

    self_signed = bool(decoded and decoded.get("subject") == decoded.get("issuer"))
    if decoded is None:
        self_signed = bool(meta.get("managed")) and meta_valid
    hosts = (
        _cert_hosts(decoded)
        if decoded
        else (list(meta.get("hosts") or []) if meta_valid else [])
    )
    not_after = (
        _cert_time(decoded.get("notAfter"))
        if decoded
        else (int(meta.get("not_after") or 0) if meta_valid else 0)
    )
    not_before = (
        _cert_time(decoded.get("notBefore"))
        if decoded
        else (int(meta.get("not_before") or 0) if meta_valid else 0)
    )

    key_ok = False
    if available:
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(str(cert_path), str(key_path))
            key_ok = True
        except Exception:
            key_ok = False

    subject = ""
    issuer = ""
    if decoded:
        subject = _common_name(decoded.get("subject")) or _name_text(decoded.get("subject"))
        issuer = _common_name(decoded.get("issuer")) or _name_text(decoded.get("issuer"))

    imported = bool(meta_valid and str(meta.get("source") or "") == "imported")
    info = {
        "available": available,
        "cert_path": str(cert_path),
        "key_path": str(key_path),
        "subject": subject,
        "issuer": issuer,
        "managed": bool(meta.get("managed")) and meta_valid,
        "imported": imported,
        "mode": str(meta.get("mode") or "auto"),
        "source": str(meta.get("source") or ("self-signed" if self_signed else "custom")),
        "source_file": str(meta.get("source_file") or ""),
        "self_signed": self_signed,
        "hosts": hosts,
        "not_before": int(not_before),
        "not_after": int(not_after),
        "days_left": max(0, int((not_after - time.time()) // 86400)) if not_after else 0,
        "chain_count": chain_count,
        "key_ok": key_ok,
        "fingerprint": _cert_fingerprint(cert_path)
        or str(meta.get("fingerprint") or ""),
        "detail": "",
        "allow_self_signed": _fallback_allowed(meta, {"self_signed": self_signed}),
        "role": (
            "formal"
            if available and not self_signed
            else ("self-signed-fallback" if self_signed else "none")
        ),
    }
    if available:
        if self_signed:
            info["detail"] = (
                "备用自签名证书"
                if info["allow_self_signed"]
                else "自签名证书（备用未确认）"
            )
        elif imported:
            info["detail"] = "正式证书（已导入）"
        else:
            info["detail"] = "自定义证书"
    else:
        info["detail"] = "证书缺失"
    return info


def ensure_certificate(
    tls_dir,
    hosts,
    days=DEFAULT_DAYS,
    force=False,
    source_dir=None,
    host="",
    allow_self_signed=None,
):
    """确保证书可用：正式证书优先，自签名只作为需显式确认的备用方案。"""
    tls_dir = Path(tls_dir)
    tls_dir.mkdir(parents=True, exist_ok=True)
    cert_path = tls_dir / CERT_FILE
    key_path = tls_dir / KEY_FILE
    meta_path = tls_dir / META_FILE
    wanted = normalize_hosts(hosts)
    if not wanted:
        wanted = ["localhost", "127.0.0.1"]
    target = _clean_host(host)
    if not target:
        target = next(
            (item for item in wanted if item not in ("localhost", "127.0.0.1", "::1")),
            wanted[0],
        )
    meta = _read_meta(meta_path)
    mode = str(meta.get("mode") or "auto").lower()

    if (
        cert_path.exists()
        and key_path.exists()
        and (not meta or not _meta_matches(meta, cert_path))
    ):
        # 用户自行放置或替换的正式证书：不覆盖。
        info = certificate_info(tls_dir)
        info["created"] = False
        info["detail"] = info["detail"] or "自定义证书"
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(str(cert_path), str(key_path))
        except Exception as exc:
            raise CertError("现有证书无法加载：" + str(exc))
        return info

    current = certificate_info(tls_dir) if cert_path.exists() and key_path.exists() else None
    allowed = _fallback_allowed(meta, current)
    if allow_self_signed is not None:
        allowed = bool(allow_self_signed)
    now = time.time()

    if mode == "self-signed":
        # 只有用户显式选择“恢复自签名”才会进入这个分支。
        reusable = (
            not force
            and current
            and current.get("available")
            and current.get("self_signed")
            and int(current.get("not_after") or 0) - RENEW_BEFORE > now
            and all(_host_in_hosts(item, current.get("hosts")) for item in wanted)
        )
        if reusable:
            info = dict(current)
            info["created"] = False
            return info
        return _generate_self_signed(tls_dir, wanted, days, mode="self-signed")

    source = Path(source_dir) if source_dir else tls_dir.parent / SOURCE_DIR_NAME
    best = None
    if source.exists():
        candidates = [
            item
            for item in collect_candidates(tls_dir, source)
            if not item.get("self_signed")
        ]
        best = pick_best_candidate(candidates, target)

    if best:
        same = bool(
            current
            and current.get("available")
            and current.get("fingerprint")
            and current["fingerprint"] == best.get("fingerprint")
        )
        if not force and same:
            info = dict(current)
            info["created"] = False
            info["allow_self_signed"] = False
            return info
        # 正式证书永远优先，安装后会关闭自签名备用。
        return install_candidate(best, tls_dir)

    # 没有可替换的正式证书时，已生效的正式证书绝不降级为自签名。
    if current and current.get("available") and not current.get("self_signed"):
        info = dict(current)
        info["created"] = False
        not_after = int(current.get("not_after") or 0)
        if not_after <= now:
            info["detail"] = "正式证书已过期，保持使用并等待更新"
            info["needs_attention"] = True
        elif not host_matches(current.get("hosts"), target):
            info["detail"] = "正式证书未覆盖当前地址，保持使用并等待更新"
            info["needs_attention"] = True
        return info

    if current and current.get("available") and current.get("self_signed"):
        reusable = (
            int(current.get("not_after") or 0) - RENEW_BEFORE > now
            and all(_host_in_hosts(item, current.get("hosts")) for item in wanted)
        )
        if reusable:
            if not allowed:
                raise CertError(
                    "当前只有自签名证书，且未允许作为备用。"
                    "请申请或导入正式证书，或在管理器中二次确认启用备用自签名。"
                )
            info = dict(current)
            info["created"] = False
            info["detail"] = "备用自签名证书（未使用正式证书）"
            info["role"] = "self-signed-fallback"
            return info
        if not allowed:
            raise CertError(
                "当前自签名证书已过期或未覆盖地址，且未允许重新生成备用证书。"
                "请申请或导入正式证书，或在管理器中二次确认启用备用自签名。"
            )
        return _generate_self_signed(tls_dir, wanted, days, mode="auto")

    if not allowed:
        raise CertError(
            "没有可用的正式证书，且未允许使用备用自签名证书。"
            "请先申请或导入正式证书；如果只是临时测试，请在管理器中二次确认启用备用自签名。"
        )
    return _generate_self_signed(tls_dir, wanted, days, mode="auto")


def build_report(tls_dir, source_dir=None, host="", listening=False):
    """生成用于证书管理台的完整报告（含检查清单与来源列表）。"""
    tls_dir = Path(tls_dir)
    source = Path(source_dir) if source_dir else tls_dir.parent / SOURCE_DIR_NAME
    info = certificate_info(tls_dir)
    candidates = collect_candidates(tls_dir, source)
    now = int(time.time())
    host = _clean_host(host)

    sources, usable_any = [], False
    for candidate in candidates:
        usable, reasons = candidate_state(candidate, host, now)
        if usable:
            usable_any = True
        not_after = int(candidate.get("not_after") or 0)
        sources.append(
            {
                "source_file": candidate.get("source_file", ""),
                "key_file": candidate.get("key_file", ""),
                "subject": candidate.get("subject", ""),
                "issuer": candidate.get("issuer", ""),
                "hosts": list(candidate.get("hosts") or []),
                "not_after": not_after,
                "days_left": max(0, (not_after - now) // 86400) if not_after else 0,
                "self_signed": bool(candidate.get("self_signed")),
                "chain_count": int(candidate.get("chain_count") or 0),
                "fingerprint": candidate.get("fingerprint", ""),
                "usable": usable,
                "reasons": reasons,
                "unsupported": bool(candidate.get("unsupported")),
            }
        )

    checks = []

    def add(name, ok, detail="", warn=False):
        checks.append(
            {"name": name, "ok": bool(ok), "detail": str(detail), "warn": bool(warn)}
        )

    add("证书文件", info["available"], info["cert_path"])
    add("私钥文件", Path(info["key_path"]).exists(), info["key_path"])
    add("私钥匹配", info.get("key_ok"), "证书与私钥是否成对")
    add(
        "证书链完整",
        bool(info.get("self_signed")) or int(info.get("chain_count") or 0) >= 2,
        "正式证书需包含中间证书（当前 %d 张）" % int(info.get("chain_count") or 0),
    )
    days_left = int(info.get("days_left") or 0)
    add(
        "有效期",
        days_left > 0,
        ("剩余 %d 天" % days_left) if days_left > 0 else "已过期或无法读取",
        warn=0 < days_left <= 30,
    )
    if host:
        cover_detail = (
            host + " · 证书覆盖 " + "、".join(info.get("hosts") or [])
        )
    else:
        cover_detail = "未配置公网地址（可在后台「公网配置」设置）"
    add(
        "覆盖当前域名/IP",
        (not host) or host_matches(info.get("hosts"), host),
        cover_detail,
        warn=not host,
    )
    add(
        "受信任正式证书",
        bool(info["available"]) and not info.get("self_signed"),
        info.get("detail") or "自签名证书会触发浏览器警告",
        warn=bool(info.get("self_signed")),
    )
    add(
        "证书优先级",
        bool(info["available"]) and not info.get("self_signed"),
        "正式证书优先，自签名仅作备用"
        + ("；当前正在使用备用自签名" if info.get("self_signed") else ""),
        warn=bool(info.get("self_signed")),
    )
    add("证书来源目录", source.exists(), str(source))
    add(
        "可用候选证书",
        usable_any,
        "共 %d 个候选" % len([item for item in sources if not item["unsupported"]]),
    )
    add("HTTPS 端口监听", bool(listening), "服务是否正在监听公网端口", warn=not listening)

    missing = [
        item["name"]
        for item in checks
        if not item["ok"]
        and item["name"]
        in ("证书文件", "私钥文件", "私钥匹配", "证书链完整", "覆盖当前域名/IP")
    ]
    report = {
        "generated_at": now,
        "host": host,
        "source_dir": str(source),
        "listening": bool(listening),
        "current": info,
        "sources": sources,
        "checks": checks,
        "missing": missing,
        "usable_candidates": usable_any,
    }
    try:
        _write_text(
            tls_dir / "status.json",
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except Exception:
        pass
    return report



def server_context(tls_dir):
    tls_dir = Path(tls_dir)
    cert_path = tls_dir / CERT_FILE
    key_path = tls_dir / KEY_FILE
    if not (cert_path.exists() and key_path.exists()):
        raise CertError("证书文件不存在，请先生成证书")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    try:
        context.minimum_version = ssl.TLSVersion.TLSv1_2
    except Exception:
        pass
    try:
        context.set_alpn_protocols(["http/1.1"])
    except Exception:
        pass
    context.load_cert_chain(str(cert_path), str(key_path))
    return context


def insecure_context():
    """本机自检访问自签名证书时跳过校验（不用于对外请求）。"""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context
