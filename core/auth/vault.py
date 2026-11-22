#!/usr/bin/env python3
"""中枢 · 超管凭证库

超管账户与口令不进入 users.db，也不出现在任何前端页面或环境变量中。

新版凭证库（version=2）是可移植的纯 JSON，只保存：
- 超管用户名；
- 随机盐、PBKDF2-SHA256 迭代次数与单向哈希。

口令不保存明文，也不保存可逆密文，无法从文件反推原密码；文件不再使用
Windows DPAPI 或本机密钥，复制到其他电脑后仍可正常登录。

旧版（version=1）使用 DPAPI 本机主密钥加密。在能解密旧文件的电脑上，
首次读取会自动迁移为 version=2；无法解密时保留旧文件并提示重新设置。
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
VAULT_PATH = Path(os.environ.get("MEIHUA_VAULT", BASE_DIR / "superadmin.vault"))
KEY_PATH = Path(os.environ.get("MEIHUA_VAULT_KEY", BASE_DIR / "superadmin.key"))

PBKDF2_ITERATIONS = 600_000
ENTROPY = b"Tianshu-Superadmin-Vault-v1"
MAGIC_DPAPI = b"TSVK-DPAPI1\n"
MAGIC_RAW = b"TSVK-RAW1\n"
MAX_VAULT_SIZE = 64 * 1024
VAULT_VERSION = 2
LEGACY_VERSION = 1
PROTECTION = "PBKDF2-SHA256 · 单向哈希 · 不绑定本机"


class VaultError(Exception):
    """凭证库缺失、损坏或无法读取。"""


def _dpapi(data: bytes, protect: bool, entropy: bytes = ENTROPY) -> bytes:
    """调用 Windows DPAPI。仅保留给旧版凭证迁移与其他本机机密使用。"""
    if os.name != "nt":
        raise VaultError("DPAPI 仅支持 Windows")

    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
        ]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.restype = ctypes.c_void_p
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]

    def make_blob(raw: bytes):
        buffer = ctypes.create_string_buffer(raw, len(raw))
        blob = DATA_BLOB(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
        return blob, buffer

    blob_in, keep_in = make_blob(data)
    blob_entropy, keep_entropy = make_blob(entropy)
    blob_out = DATA_BLOB()

    if protect:
        flags = 0x1 | 0x4  # CRYPTPROTECT_UI_FORBIDDEN | CRYPTPROTECT_LOCAL_MACHINE
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            None,
            ctypes.byref(blob_entropy),
            None,
            None,
            flags,
            ctypes.byref(blob_out),
        )
    else:
        flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            ctypes.byref(blob_entropy),
            None,
            None,
            flags,
            ctypes.byref(blob_out),
        )

    if not ok:
        raise VaultError("DPAPI 操作失败（错误码 " + str(ctypes.get_last_error()) + "）")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_protect(data: bytes, entropy: bytes = ENTROPY) -> bytes:
    """使用 Windows DPAPI 加密任意数据（机器范围）。"""
    return _dpapi(data, True, entropy)


def dpapi_unprotect(data: bytes, entropy: bytes = ENTROPY) -> bytes:
    """解密由 dpapi_protect 生成的数据。"""
    return _dpapi(data, False, entropy)


def _write_private(path: Path, data: bytes) -> None:
    """先写临时文件再替换，尽量缩小暴露窗口。"""
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    os.replace(temp, path)


def _read_limited(path: Path) -> bytes:
    if path.stat().st_size > MAX_VAULT_SIZE:
        raise VaultError("凭证文件异常过大，已拒绝读取")
    return path.read_bytes()


def _load_master_key() -> bytes:
    """仅旧版 version=1 凭证需要本机主密钥。"""
    if not KEY_PATH.exists():
        raise VaultError("缺少旧版本机密钥文件 superadmin.key")
    raw = _read_limited(KEY_PATH)
    if raw.startswith(MAGIC_DPAPI):
        key = dpapi_unprotect(raw[len(MAGIC_DPAPI):])
    elif raw.startswith(MAGIC_RAW):
        key = raw[len(MAGIC_RAW):]
    else:
        raise VaultError("旧版本机密钥文件格式不正确")
    if len(key) != 32:
        raise VaultError("旧版本机密钥长度不正确")
    return key


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    stream = bytearray()
    counter = 0
    while len(stream) < length:
        stream.extend(
            hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        )
        counter += 1
    return bytes(stream[:length])


def _decrypt(enc_key: bytes, mac_key: bytes, token: str) -> bytes:
    try:
        raw = base64.b64decode(token.encode("ascii"), validate=True)
    except Exception:
        raise VaultError("凭证库内容损坏")
    if len(raw) < 48:
        raise VaultError("凭证库内容损坏")
    nonce, cipher, tag = raw[:16], raw[16:-32], raw[-32:]
    expected = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise VaultError("凭证库完整性校验失败")
    return bytes(a ^ b for a, b in zip(cipher, _keystream(enc_key, nonce, len(cipher))))


def _vault_keys(master: bytes, salt: bytes):
    """旧版加密与完整性校验使用两把独立子密钥。"""
    enc_key = hmac.new(master, b"vault-enc-v1" + salt, hashlib.sha256).digest()
    mac_key = hmac.new(master, b"vault-mac-v1" + salt, hashlib.sha256).digest()
    return enc_key, mac_key


def _hash_password(password: str, salt_hex: str, iterations: int) -> str:
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iterations
    )
    return digest.hex()


def _normalize_payload(payload, version: int = VAULT_VERSION) -> dict:
    """校验并规范化凭证字段；只接受单向哈希，不接受任何明文或可逆密文。"""
    if not isinstance(payload, dict):
        raise VaultError("凭证库内容损坏")
    username = str(payload.get("username") or "").strip()
    username_lower = str(payload.get("username_lower") or username.lower()).strip().lower()
    if not username or not username_lower or username_lower != username.lower():
        raise VaultError("凭证库缺少有效的超管用户名")
    salt = str(payload.get("salt") or "").strip().lower()
    digest = str(payload.get("hash") or "").strip().lower()
    try:
        salt_bytes = bytes.fromhex(salt)
        digest_bytes = bytes.fromhex(digest)
        iterations = int(payload.get("iterations") or PBKDF2_ITERATIONS)
    except (TypeError, ValueError):
        raise VaultError("凭证库内容损坏")
    # 迭代次数必须有上限：损坏或被篡改的凭证库不能拖死登录校验。
    if (
        len(salt_bytes) < 16
        or len(digest_bytes) != 32
        or not (10_000 <= iterations <= 5_000_000)
    ):
        raise VaultError("凭证库内容损坏")
    try:
        created_at = int(payload.get("created_at") or 0)
        updated_at = int(payload.get("updated_at") or 0)
    except (TypeError, ValueError):
        created_at = 0
        updated_at = 0
    return {
        "version": int(version),
        "protection": "pbkdf2-sha256",
        "username": username,
        "username_lower": username_lower,
        "salt": salt,
        "iterations": iterations,
        "hash": digest,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def _read_envelope() -> dict:
    if not VAULT_PATH.exists():
        raise VaultError("超管凭证库尚未初始化")
    try:
        envelope = json.loads(_read_limited(VAULT_PATH).decode("utf-8"))
    except VaultError:
        raise
    except Exception:
        raise VaultError("超管凭证库内容损坏")
    if not isinstance(envelope, dict):
        raise VaultError("超管凭证库内容损坏")
    return envelope


def _load_legacy(envelope: dict) -> dict:
    """读取旧版本机绑定凭证；成功后调用方会尝试迁移为可移植格式。"""
    try:
        salt = bytes.fromhex(str(envelope.get("salt") or ""))
        master = _load_master_key()
        enc_key, mac_key = _vault_keys(master, salt)
        payload = json.loads(
            _decrypt(enc_key, mac_key, str(envelope.get("data") or "")).decode("utf-8")
        )
        return _normalize_payload(payload, LEGACY_VERSION)
    except VaultError as exc:
        raise VaultError(
            "检测到旧版本机绑定凭证，当前电脑无法解密；请重新设置超管账户"
        ) from exc
    except Exception as exc:
        raise VaultError(
            "检测到旧版本机绑定凭证，当前电脑无法解密；请重新设置超管账户"
        ) from exc


def _write_v2(payload: dict) -> None:
    data = {
        **payload,
        "version": VAULT_VERSION,
        "protection": "pbkdf2-sha256",
    }
    _write_private(
        VAULT_PATH,
        json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"),
    )


def _remove_legacy_key() -> None:
    """迁移到 version=2 后，本机主密钥不再需要。"""
    for path in (KEY_PATH, KEY_PATH.with_name(KEY_PATH.name + ".tmp")):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def _backup_legacy_files() -> None:
    """无法解密的旧文件先备份，避免用户彻底失去原凭证。"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for path in (VAULT_PATH, KEY_PATH):
        if not path.exists():
            continue
        target = path.with_name(path.name + ".legacy-" + stamp)
        try:
            target.write_bytes(path.read_bytes())
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
        except OSError:
            pass


def _migrate_legacy(payload: dict) -> None:
    """旧版可解密时自动迁移；失败不影响本次登录。"""
    try:
        _write_v2(payload)
        _remove_legacy_key()
    except Exception:
        pass


def is_configured() -> bool:
    return VAULT_PATH.exists()


def load_credentials() -> dict:
    """读取并校验凭证；旧版可解密时自动迁移为可移植格式。"""
    envelope = _read_envelope()
    try:
        version = int(envelope.get("version") or 0)
    except (TypeError, ValueError):
        raise VaultError("超管凭证库版本不受支持")
    if version == VAULT_VERSION:
        return _normalize_payload(envelope)
    if version == LEGACY_VERSION:
        payload = _load_legacy(envelope)
        _migrate_legacy(payload)
        return payload
    raise VaultError("超管凭证库版本不受支持")


def save_credentials(username: str, password: str) -> dict:
    """写入新凭证：仅保存单向哈希，不创建或依赖本机密钥。"""
    username = username.strip()
    if not username:
        raise VaultError("超管用户名不能为空")

    created_at = int(time.time())
    unreadable_legacy = False
    try:
        previous = load_credentials()
        created_at = int(previous.get("created_at") or created_at)
    except VaultError:
        if VAULT_PATH.exists():
            unreadable_legacy = True
    if unreadable_legacy:
        _backup_legacy_files()

    salt = secrets.token_hex(16)
    now = int(time.time())
    payload = {
        "version": VAULT_VERSION,
        "protection": "pbkdf2-sha256",
        "username": username,
        "username_lower": username.lower(),
        "salt": salt,
        "iterations": PBKDF2_ITERATIONS,
        "hash": _hash_password(password, salt, PBKDF2_ITERATIONS),
        "created_at": created_at,
        "updated_at": now,
    }
    _write_v2(payload)
    _remove_legacy_key()
    return payload


def username() -> str:
    try:
        return str(load_credentials().get("username") or "")
    except VaultError:
        return ""


def verify(username_input: str, password_input: str) -> bool:
    """校验超管用户名与口令；用户名不匹配时也执行一次等价哈希，减少时序差异。"""
    if not isinstance(password_input, str):
        return False
    payload = load_credentials()

    candidate_name = (username_input or "").strip().lower()
    if candidate_name != payload.get("username_lower"):
        _hash_password(
            password_input,
            "0" * 32,
            int(payload.get("iterations") or PBKDF2_ITERATIONS),
        )
        return False

    try:
        salt = str(payload.get("salt") or "")
        iterations = int(payload.get("iterations") or PBKDF2_ITERATIONS)
    except (TypeError, ValueError):
        raise VaultError("凭证库内容损坏")
    candidate = _hash_password(password_input, salt, iterations)
    return hmac.compare_digest(candidate, str(payload.get("hash") or ""))


def status() -> dict:
    """供服务端与后台展示，绝不返回口令、哈希或盐。"""
    if not VAULT_PATH.exists():
        return {
            "configured": False,
            "username": "",
            "updated_at": 0,
            "protection": "",
            "error": "",
        }
    try:
        payload = load_credentials()
        return {
            "configured": True,
            "username": str(payload.get("username") or ""),
            "updated_at": int(payload.get("updated_at") or 0),
            "protection": PROTECTION,
            "error": "",
        }
    except VaultError as exc:
        return {
            "configured": False,
            "username": "",
            "updated_at": 0,
            "protection": "",
            "error": str(exc),
        }
