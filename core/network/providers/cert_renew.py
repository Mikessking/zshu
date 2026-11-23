#!/usr/bin/env python3
"""天枢 · 证书自动续期（Let's Encrypt + lego）

支持两种验证方式：
  dns  ：阿里云 DNS-01，需要 AccessKey（推荐；不需要开放 80/443）
  http ：HTTP-01，需要把域名 80 端口放行，并让 IIS 站点根目录可写

续期成功后会把证书链写入项目「140证书」、私钥仅安装到 runtime/tls，
服务会在 30 秒内自动热加载。

所有对外函数都返回 (ok, message)，并且 lego 子进程带硬超时与取消能力，
不会出现“点了按钮却一直没有结果”的卡死情况。

常用命令：
  python cert_renew.py --check          查看状态
  python cert_renew.py --force          立即申请/续期
  python cert_renew.py --install-task   注册每天 03:30 自动续期
  python cert_renew.py --remove-task    取消自动续期任务
  python cert_renew.py --quiet          静默运行（计划任务使用）
"""

import argparse
import base64
import ipaddress
import json
import locale
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

# 兼容计划任务直接从任意工作目录执行本文件（SYSTEM 默认目录是 system32）。
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from core import config as core_config
from core.auth import vault as admin_vault
from core.network.providers import tls as tls_cert

BASE_DIR = core_config.BASE_DIR
RUNTIME_DIR = core_config.RUNTIME_DIR
TLS_DIR = core_config.TLS_DIR
SOURCE_DIR = core_config.CERT_SOURCE_DIR
TOOLS_DIR = RUNTIME_DIR / "tools"
LEGO_PATH = TOOLS_DIR / "lego.exe"
LEGO_HOME = RUNTIME_DIR / "lego"
CONFIG_PATH = RUNTIME_DIR / "cert_renew.json"
LOG_PATH = RUNTIME_DIR / "cert_renew.log"
TASK_NAME = "TianshuCertRenew"
LEGO_RUN_TIMEOUT = 240
SECRET_ENTROPY = b"Tianshu-CertAutoRenew-Aliyun-v1"
SECRET_PREFIX = "dpapi:"
DEFAULT_CONFIG = {
    "enabled": False,
    "mode": "dns",
    "domains": [],
    "email": "",
    "webroot": "",
    "aliyun_key_id": "",
    "aliyun_secret_enc": "",
    "renew_days": 30,
    "region": "cn-hangzhou",
    "last_run": 0,
    "last_result": "",
    "last_success": 0,
}


def load_config():
    config = dict(DEFAULT_CONFIG)
    try:
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                config.update(data)
    except Exception:
        pass
    return config


def save_config(config):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    temp.write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, CONFIG_PATH)


def encrypt_secret(secret):
    """只允许 DPAPI 密文；失败时拒绝保存，绝不回退到 Base64 明文。"""
    if not secret:
        return ""
    encrypted = admin_vault.dpapi_protect(secret.encode("utf-8"), SECRET_ENTROPY)
    return SECRET_PREFIX + base64.b64encode(encrypted).decode("ascii")


def decrypt_secret(value):
    if not value:
        return ""
    if value.startswith(SECRET_PREFIX):
        raw = base64.b64decode(value[len(SECRET_PREFIX):])
        return admin_vault.dpapi_unprotect(raw, SECRET_ENTROPY).decode("utf-8")
    # 旧版 raw: 只是 Base64 编码，不再允许使用；请重新填写 AccessKey。
    return ""


def log(message, quiet=False):
    line = time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(message)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:
        pass
    if not quiet:
        print(line)


def network_host():
    try:
        from core.network import public_access

        return str(public_access.load_network_config().get("host") or "")
    except Exception:
        return ""


def domains_from_host(host):
    host = str(host or "").strip().strip("[]").lower()
    if not host:
        return []
    try:
        ipaddress.ip_address(host)
        return []
    except ValueError:
        pass
    if host.startswith("www."):
        apex = host[4:]
        return [apex, host]
    return [host, "www." + host]


def cert_days_left():
    try:
        info = tls_cert.certificate_info(TLS_DIR)
        return int(info.get("days_left") or 0), info
    except Exception:
        return 0, {}


def _report(progress, message, quiet=False):
    """把进度同时写到日志与 GUI（progress 回调必须永远不阻塞）。"""
    try:
        log(message, quiet)
    except Exception:
        pass
    if progress:
        try:
            progress(str(message))
        except Exception:
            pass


def _kill_process(proc):
    """结束 lego 及其子进程，避免超时后残留进程。"""
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def ensure_lego(quiet=False, progress=None):
    """只使用本机已放置的 lego.exe；禁止自动下载未校验的外部二进制。"""
    if LEGO_PATH.exists():
        return True
    _report(
        progress,
        "未找到 runtime/tools/lego.exe。为避免供应链风险，程序不再自动下载；"
        "请从官方渠道下载后手动放入该目录。",
        quiet,
    )
    return False


def find_cert_files(cert_dir, domains):
    cert_dir = Path(cert_dir)
    if not cert_dir.exists():
        return None, None, None
    base = domains[0] if domains else ""
    candidates = sorted(
        cert_dir.glob(base + ".crt"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    if not candidates:
        candidates = sorted(
            cert_dir.glob("*.crt"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    for cert_file in candidates:
        if cert_file.name.endswith(".issuer.crt"):
            continue
        key_file = cert_file.with_suffix(".key")
        if key_file.exists():
            issuer = cert_file.with_name(cert_file.stem + ".issuer.crt")
            return cert_file, key_file, issuer if issuer.exists() else None
    return None, None, None


def install_cert(cert_file, key_file, issuer_file, domains, quiet=False):
    cert_text = Path(cert_file).read_text(encoding="ascii", errors="replace")
    key_text = Path(key_file).read_text(encoding="ascii", errors="replace")
    if issuer_file and Path(issuer_file).exists():
        issuer_text = Path(issuer_file).read_text(encoding="ascii", errors="replace")
        blocks = tls_cert._pem_certificates(cert_text)
        for block in tls_cert._pem_certificates(issuer_text):
            if block.strip() not in [item.strip() for item in blocks]:
                cert_text += "\n" + block.strip()
    described = tls_cert._describe_pem(cert_text)
    if not described:
        raise RuntimeError("无法解析新证书")
    if not tls_cert._key_matches(cert_text, key_text):
        raise RuntimeError("新证书与私钥不匹配")

    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    cert_out = SOURCE_DIR / "letsencrypt.pem"
    cert_out.write_text(cert_text.strip() + "\n", encoding="ascii")

    candidate = {
        "origin": str(cert_file),
        "source_file": str(cert_file),
        "key_file": str(key_file),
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
        "key_ok": True,
    }
    tls_cert.install_candidate(candidate, TLS_DIR)
    # 旧版本会把私钥副本写到 140证书；安装成功后清理，避免私钥存在两份。
    legacy_key = SOURCE_DIR / "letsencrypt.key"
    try:
        if legacy_key.exists():
            legacy_key.unlink()
            log("已清理 140证书 中的旧私钥副本，私钥仅保留在 runtime/tls。", quiet)
    except OSError as exc:
        log("旧私钥副本清理失败（不影响本次证书安装）：" + str(exc), quiet)
    log(
        "证书已安装：覆盖 " + "、".join(described.get("hosts") or domains)
        + "，到期 " + time.strftime(
            "%Y-%m-%d", time.localtime(described["not_after"])
        ),
        quiet,
    )
    return candidate


def detect_nameservers(domain):
    """读取域名 NS（用于提前发现 ESA/第三方托管，避免 DNS-01 无意义重试）。"""
    domain = str(domain or "").strip()
    if not domain:
        return []
    try:
        result = subprocess.run(
            ["nslookup", "-type=NS", domain],
            capture_output=True,
            text=True,
            timeout=8,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        text = (result.stdout or "") + "\n" + (result.stderr or "")
    except Exception:
        return []
    servers = []
    for line in text.splitlines():
        line = line.strip()
        lowered = line.lower()
        if "nameserver" not in lowered and "名称服务器" not in line:
            continue
        if "=" not in line:
            continue
        value = line.split("=", 1)[1].strip().rstrip(".").lower()
        if value and value not in servers:
            servers.append(value)
    return servers


def run_lego(
    config,
    force=False,
    quiet=False,
    progress=None,
    stop_event=None,
    timeout=None,
):
    timeout = max(30, int(timeout or LEGO_RUN_TIMEOUT))
    if not ensure_lego(quiet, progress):
        raise RuntimeError(
            "lego 未安装。请从官方渠道下载后放入 runtime/tools，"
            "或改用「导入下载的证书」，"
            "把证书压缩包放入「140证书」文件夹后点击导入。"
        )
    domains = [item for item in config.get("domains") or [] if item]
    if not domains:
        domains = domains_from_host(network_host())
    if not domains:
        raise RuntimeError("没有可用域名；请先在公网配置里使用域名，而不是 IP")
    email = str(config.get("email") or "").strip()
    if not email:
        email = "admin@" + re.sub(r"^www\.", "", domains[0])
    mode = str(config.get("mode") or "dns").lower()
    lego_home = LEGO_HOME
    lego_home.mkdir(parents=True, exist_ok=True)

    command = [
        str(LEGO_PATH),
        "--log.level", "info",
        "--log.format", "text",
        "run",
        "--accept-tos",
        "--email", email,
        "--server", "letsencrypt",
        "--domains", ",".join(domains),
        "--key-type", "RSA2048",
        "--path", str(lego_home),
        "--renew-days", str(int(config.get("renew_days") or 30)),
    ]
    environment = os.environ.copy()
    if mode == "dns":
        key_id = str(config.get("aliyun_key_id") or "").strip()
        secret = decrypt_secret(str(config.get("aliyun_secret_enc") or ""))
        if not key_id or not secret:
            raise RuntimeError("DNS 模式需要阿里云 AccessKey ID 和 Secret")
        servers = detect_nameservers(domains[0])
        if servers:
            _report(progress, "域名 NS：" + "、".join(servers[:3]), quiet)
            if any("atrustdns" in item or "esa" in item for item in servers):
                raise RuntimeError(
                    "当前域名 DNS 由 ESA（atrustdns）托管，阿里云 DNS-01 无法写入验证记录。"
                    "请改用「导入下载的证书」，或先把域名 NS 改回阿里云 DNS 再申请。"
                )
        environment["ALICLOUD_ACCESS_KEY"] = key_id
        environment["ALICLOUD_SECRET_KEY"] = secret
        environment["ALICLOUD_REGION_ID"] = str(
            config.get("region") or "cn-hangzhou"
        )
        command += ["--dns", "alidns"]
    else:
        webroot = str(config.get("webroot") or "").strip()
        if not webroot:
            default_root = Path("D:/sites/wwwroot")
            webroot = str(default_root if default_root.exists() else BASE_DIR)
        if not Path(webroot).exists():
            raise RuntimeError("HTTP 模式的网站根目录不存在：" + webroot)
        _report(
            progress,
            "HTTP-01 验证：请确认 80 端口能从公网访问该目录",
            quiet,
        )
        command += ["--http", "--http.webroot", webroot]
    if force:
        command.append("--renew-force")

    _report(progress, "开始申请：" + "、".join(domains), quiet)
    output_lines = []
    try:
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        raise RuntimeError("无法启动 lego：" + str(exc))

    lines = queue.Queue()

    def reader():
        try:
            if proc.stdout is not None:
                for line in proc.stdout:
                    lines.put(line.rstrip())
        except Exception:
            pass
        finally:
            lines.put(None)

    threading.Thread(target=reader, daemon=True).start()
    deadline = time.monotonic() + timeout
    while True:
        try:
            line = lines.get(timeout=0.3)
        except queue.Empty:
            line = ""
        if line is None:
            break
        if line:
            output_lines.append(line)
            if len(output_lines) > 400:
                output_lines.pop(0)
            text = line.strip()
            if text:
                _report(progress, text[:300], quiet)
        if stop_event is not None and stop_event.is_set():
            _kill_process(proc)
            raise RuntimeError("已取消证书申请")
        if time.monotonic() > deadline:
            _kill_process(proc)
            raise RuntimeError(
                "lego 执行超时（" + str(timeout) + " 秒），已终止。"
                "请改用「导入下载的证书」。"
            )

    try:
        code = proc.wait(timeout=10)
    except Exception:
        _kill_process(proc)
        code = -1
    if code != 0:
        tail = " / ".join(item for item in output_lines[-6:] if item.strip())
        raise RuntimeError(
            "lego 执行失败（退出码 " + str(code) + "）" + ("：" + tail[:400] if tail else "")
        )

    cert_file, key_file, issuer_file = find_cert_files(
        lego_home / "certificates", domains
    )
    if not cert_file or not key_file:
        raise RuntimeError("lego 未生成证书文件，请查看上方日志")
    _report(progress, "证书已签发，正在安装…", quiet)
    return install_cert(cert_file, key_file, issuer_file, domains, quiet)


def task_python(quiet=False) -> str:
    """选择 SYSTEM 计划任务可执行的 Python，避免用户目录解释器不可读。"""
    python = sys.executable
    if python.lower().endswith("pythonw.exe"):
        console = Path(python).with_name("python.exe")
        if console.exists():
            python = str(console)
    if "\\appdata\\local\\programs\\python" not in python.lower():
        return python

    candidates = []
    for base in (Path(r"C:\Program Files"), Path(r"C:\Program Files (x86)"), Path("C:\\")):
        try:
            for folder in base.glob("Python3*"):
                exe = folder / "python.exe"
                if exe.exists():
                    candidates.append(exe)
        except Exception:
            continue
    if not candidates:
        log(
            "未找到系统级 Python，自动续期任务将使用当前解释器："
            + python
            + "（如 SYSTEM 无法访问该目录，请改装「为所有用户」的 Python）",
            quiet,
        )
        return python

    def version_key(path):
        match = re.search(r"python(\d)(\d+)", str(path).lower())
        return (int(match.group(1)), int(match.group(2))) if match else (0, 0)

    candidates.sort(key=version_key, reverse=True)
    return str(candidates[0])


def _task_wrapper(python, script, quiet=False):
    """生成计划任务包装脚本，避免 schtasks /TR 的嵌套引号解析问题。"""
    wrapper = RUNTIME_DIR / "cert_renew_task.cmd"
    try:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        content = (
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            '"' + str(python) + '" "' + str(script) + '" --quiet\r\n'
        )
        wrapper.write_text(content, encoding="utf-8", newline="\r\n")
        return wrapper
    except Exception as exc:
        log("生成自动续期任务包装脚本失败：" + str(exc), quiet)
        return None


def install_task(quiet=False):
    python = task_python(quiet=quiet)
    if not python:
        log(
            "当前 Python 安装在用户目录，SYSTEM 计划任务无法使用。"
            "请安装「为所有用户」的 Python 后重试。",
            quiet,
        )
        return False
    script = str(Path(__file__).resolve())
    wrapper = _task_wrapper(python, script, quiet=quiet)
    if not wrapper:
        return False
    task_command = '"' + str(wrapper) + '"'
    try:
        result = subprocess.run(
            [
                "schtasks", "/Create", "/TN", TASK_NAME,
                "/TR", task_command,
                "/SC", "DAILY", "/ST", "03:30",
                "/RU", "SYSTEM", "/RL", "HIGHEST", "/F",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            encoding="gbk",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        log("注册自动续期任务失败：" + str(exc), quiet)
        return False
    if result.returncode == 0:
        log("已注册每天 03:30 自动续期任务：" + TASK_NAME, quiet)
        return True
    log(
        "注册自动续期任务失败：" + (result.stdout or result.stderr or "").strip(),
        quiet,
    )
    return False


def remove_task(quiet=False):
    try:
        result = subprocess.run(
            ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        log("删除自动续期任务失败：" + str(exc), quiet)
        return False
    if result.returncode == 0:
        try:
            (RUNTIME_DIR / "cert_renew_task.cmd").unlink(missing_ok=True)
        except OSError:
            pass
        log("已删除自动续期任务：" + TASK_NAME, quiet)
        return True
    log(
        "删除自动续期任务失败：" + (result.stdout or result.stderr or "").strip(),
        quiet,
    )
    return False


def task_exists():
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"],
            capture_output=True,
            text=True,
            timeout=10,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.returncode == 0
    except Exception:
        return False


def status_text():
    config = load_config()
    days, info = cert_days_left()
    domains = config.get("domains") or domains_from_host(network_host())
    lines = [
        "自动续期：" + ("已启用" if config.get("enabled") else "未启用"),
        "验证方式：" + ("阿里云 DNS-01" if config.get("mode") == "dns" else "HTTP-01"),
        "域名：" + ("、".join(domains) if domains else "未配置"),
        "当前证书剩余：" + str(days) + " 天",
        "提前续期：" + str(config.get("renew_days") or 30) + " 天",
        "lego：" + ("已安装" if LEGO_PATH.exists() else "未安装"),
        "计划任务：" + ("已注册" if task_exists() else "未注册"),
        "上次结果：" + str(config.get("last_result") or "—"),
    ]
    return "\n".join(lines)


def resolve_domains(config=None):
    config = config if config is not None else load_config()
    domains = [str(item).strip() for item in (config.get("domains") or []) if str(item).strip()]
    if not domains:
        domains = domains_from_host(network_host())
    return domains


def apply_now(
    force=True,
    quiet=False,
    progress=None,
    stop_event=None,
    timeout=None,
    verb="申请",
    domains=None,
):
    """申请或续期证书，始终返回 (ok, message)，不会无限等待。"""
    config = load_config()
    domains = [item for item in (domains or []) if item] or resolve_domains(config)
    if not domains:
        message = (
            "没有可用域名：当前公网配置是 IP 或未填写。"
            "Let's Encrypt 不能给 IP 签发证书，请改用「导入下载的证书」。"
        )
        return False, message
    for item in domains:
        try:
            ipaddress.ip_address(item)
            return False, (
                "Let's Encrypt 不能给 IP 签发证书（" + item + "）。"
                "请把公网配置改成域名，或使用「导入下载的证书」。"
            )
        except ValueError:
            continue

    config["domains"] = domains
    config["last_run"] = int(time.time())
    try:
        candidate = run_lego(
            config,
            force=force,
            quiet=quiet,
            progress=progress,
            stop_event=stop_event,
            timeout=timeout,
        )
        expires = time.strftime(
            "%Y-%m-%d", time.localtime(int(candidate.get("not_after") or 0))
        )
        message = (
            "证书已" + verb + "成功。\n"
            "覆盖：" + "、".join(candidate.get("hosts") or domains) + "\n"
            "到期：" + expires + "\n"
            "服务正在使用 HTTPS 时会在 30 秒内自动热加载，无需重启。"
        )
        config["last_result"] = "成功：" + "、".join(domains) + "，到期 " + expires
        config["last_success"] = int(time.time())
        save_config(config)
        return True, message
    except Exception as exc:
        message = (
            "证书申请/续期失败：\n" + str(exc)
            + "\n\n可改用「导入下载的证书」：把证书压缩包放入「140证书」文件夹，"
              "再点击导入。"
        )
        config["last_result"] = "失败：" + str(exc)[:300]
        save_config(config)
        _report(progress, config["last_result"], quiet)
        return False, message


def main(argv=None):
    parser = argparse.ArgumentParser(description="天枢证书自动续期")
    parser.add_argument("--check", action="store_true", help="查看续期状态")
    parser.add_argument("--force", action="store_true", help="立即申请/续期")
    parser.add_argument("--quiet", action="store_true", help="静默运行")
    parser.add_argument("--install-task", action="store_true", help="注册每天自动续期任务")
    parser.add_argument("--remove-task", action="store_true", help="删除自动续期任务")
    args = parser.parse_args(argv)

    if args.check:
        print(status_text())
        return 0
    if args.install_task:
        return 0 if install_task(args.quiet) else 1
    if args.remove_task:
        return 0 if remove_task(args.quiet) else 1

    config = load_config()
    if not args.force and not config.get("enabled"):
        if not args.quiet:
            print(status_text())
        return 0
    days, _info = cert_days_left()
    renew_days = int(config.get("renew_days") or 30)
    if not args.force and days > renew_days:
        log("当前证书还剩 " + str(days) + " 天，未到续期时间。", args.quiet)
        return 0

    ok, message = apply_now(force=args.force, quiet=args.quiet, verb="申请/续期")
    if not args.quiet:
        print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
