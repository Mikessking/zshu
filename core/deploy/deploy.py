#!/usr/bin/env python3
"""天枢 · 服务器一键部署

在服务器本机以管理员身份运行：
    python deploy.py

它会完成：环境检查、超管账户初始化、公网配置写入、防火墙放行、
注册开机启动的 Windows 计划任务并启动服务。重复运行即为一键更新/重启。
"""

import argparse
import getpass
import json
import locale
import os
import platform
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from core import config as core_config
from core.network.providers import tls as tls_cert

BASE_DIR = core_config.BASE_DIR
RUNTIME_DIR = core_config.RUNTIME_DIR
DEFAULT_TASK_NAME = "TianshuWeb"
core_config.apply_saved_port()
PORT = core_config.PORT
REQUIRED_FILES = [
    "run.py",
    "server.py",
    "core/config.py",
    "core/http_server.py",
    "core/auth/vault.py",
    "core/auth/admin_sessions.py",
    "core/users/store.py",
    "core/sessions/store.py",
    "core/network/store.py",
    "core/network/providers/tls.py",
    "core/network/providers/cert_renew.py",
    "core/network/providers/esa.py",
    "core/runtime/process_control.py",
    "core/runtime/tray.py",
    "core/runtime/monitor.py",
    "core/runtime/service_entry.py",
    "manager/app.py",
    "manager/services.py",
    "manager/tabs/overview.py",
    "manager/tabs/mode.py",
    "manager/tabs/deploy.py",
    "manager/tabs/network.py",
    "manager/tabs/cert.py",
    "manager/tabs/env.py",
    "manager/tabs/logs.py",
    "manager/tabs/modules.py",
    "manager/modules/__init__.py",
    "manager/modules/server_control.py",
    "manager/modules/local_deploy.py",
    "manager/modules/public_deploy.py",
    "manager/modules/deploy_choice.py",
    "manager/modules/admin_account.py",
    "manager/modules/admin_console.py",
    "manager/modules/module_registry.py",
    "manager_gui.py",
    "superadmin.py",
    "core/appconfig.py",
    "core/openapi.py",
    "core/notify/push.py",
    "core/portal/login.html",
    "core/portal/legal/legal.css",
    "core/portal/legal/privacy.html",
    "core/portal/legal/terms.html",
    "core/portal/legal/support.html",
    "core/personal/index.html",
    "core/admin/index.html",
    "modules/tianshu/module.json",
    "modules/tianshu/cast.py",
    "modules/tianshu/frontend/index.html",
]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="天枢 · 服务器一键部署（Windows Server）"
    )
    parser.add_argument("--check-only", action="store_true", help="只检查环境与运行状态，不做修改")
    parser.add_argument("--prepare-only", action="store_true", help="只初始化账户与配置，不注册服务")
    parser.add_argument("--no-public", action="store_true", help="保留现有公网配置，不询问")
    parser.add_argument("--skip-firewall", action="store_true", help="跳过 Windows 防火墙放行")
    parser.add_argument("--reset-admin", action="store_true", help="强制重新设置超管账户")
    parser.add_argument("--reset-network", action="store_true", help="清空现有公网配置后重新设置")
    parser.add_argument(
        "--allow-self-signed",
        action="store_true",
        help="没有正式证书时，明确允许使用备用自签名证书",
    )
    parser.add_argument("--force-restart", action="store_true", help="强制结束占用端口的进程后重启服务")
    parser.add_argument("--admin-user", default="", help="非交互式超管用户名")
    parser.add_argument("--admin-password-stdin", action="store_true", help="从标准输入读取超管密码（自动化用）")
    parser.add_argument("--public-host", default="", help="非交互式公网 IP 或域名")
    parser.add_argument("--public-port", type=int, default=0, help="非交互式公网端口")
    parser.add_argument("--public-protocol", choices=("http", "https"), default="", help="非交互式协议")
    parser.add_argument("--task-name", default=DEFAULT_TASK_NAME, help="计划任务名称")
    return parser.parse_args(argv)


def heading(title: str) -> None:
    print()
    print("=" * 62)
    print(title)
    print("=" * 62)


def ask(message: str, default: bool = False) -> bool:
    if not sys.stdin.isatty():
        return default
    hint = "Y/n" if default else "y/N"
    answer = input(message + " (" + hint + ")：").strip().lower()
    if not answer:
        return default
    return answer in ("y", "yes", "1", "是")


def is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def find_service_pythonw() -> str:
    """计划任务以 SYSTEM 运行，必须使用系统目录下的 Python。"""
    candidates = []
    current = Path(sys.executable).with_name("pythonw.exe")
    if current.exists() and "\\appdata\\local\\programs\\python" not in str(current).lower():
        candidates.append(current)
    for base in (Path(r"C:\Program Files"), Path(r"C:\Program Files (x86)"), Path("C:\\")):
        try:
            for folder in base.glob("Python3*"):
                exe = folder / "pythonw.exe"
                if exe.exists() and str(exe) not in [str(item) for item in candidates]:
                    candidates.append(exe)
        except Exception:
            continue

    def version_key(path: Path):
        match = re.search(r"python(\d)(\d+)", path.parent.name.lower())
        if match:
            return (int(match.group(1)), int(match.group(2)))
        return (0, 0)

    candidates.sort(key=version_key, reverse=True)
    return str(candidates[0]) if candidates else ""


def check_environment() -> bool:
    ok = True
    print("Python：" + sys.version.split()[0] + " · " + platform.platform())
    if os.name != "nt":
        print("× 本脚本只支持 Windows Server。")
        return False
    if sys.version_info < (3, 9):
        print("× Python 版本过低，请安装 Python 3.9 或更高版本（推荐 3.12 x64）。")
        ok = False
    missing = [name for name in REQUIRED_FILES if not (BASE_DIR / name).exists()]
    if missing:
        print("× 缺少文件：" + "、".join(missing))
        print("  请确认已把完整项目上传到：" + str(BASE_DIR))
        ok = False
    if not os.access(BASE_DIR, os.W_OK):
        print("× 当前目录不可写，请把项目放到有写权限的目录（推荐 C:\\zshu）。")
        ok = False
    if ok:
        if str(BASE_DIR).lower().startswith("c:\\users\\"):
            print("！项目位于用户目录，建议整体移动到 C:\\zshu 后再部署，")
            print("  避免 SYSTEM 计划任务读取用户目录时遇到权限问题。")
        if "\\appdata\\local\\programs\\python" in str(Path(sys.executable)).lower():
            print("！当前 Python 为用户级安装；计划任务以 SYSTEM 运行，")
            print("  建议在服务器上改用「为所有用户安装」的 Python 3.12 x64。")
        print("√ 运行环境检查通过")
    return ok


def load_modules():
    sys.path.insert(0, str(BASE_DIR))
    import admin_vault
    import auth
    from core import bootstrap
    from core.network import public_access

    bootstrap.init_platform()
    return admin_vault, auth, public_access


def prompt_username(auth) -> str:
    while True:
        value = input("超管用户名（4–20 位，字母开头）：").strip()
        try:
            auth.validate_username(value)
        except auth.AuthError as exc:
            print("  × " + exc.message)
            continue
        if auth.username_taken_by_user(value):
            print("  × 该用户名已被普通用户占用，请换一个。")
            continue
        return value


def prompt_password(auth) -> str:
    while True:
        first = getpass.getpass("超管密码（8–32 位，含大小写与数字，不能有空格）：")
        try:
            auth.validate_password(first)
        except auth.AuthError as exc:
            print("  × " + exc.message)
            continue
        second = getpass.getpass("再次输入超管密码：")
        if first != second:
            print("  × 两次输入不一致。")
            continue
        return first


def setup_admin(admin_vault, auth, args) -> bool:
    heading("超管账户")
    info = admin_vault.status()
    reset = bool(args.reset_admin)

    if info.get("configured") and not reset:
        print("√ 超管账户已存在：" + info.get("username", "") + "（跳过设置）")
        return True
    if info.get("error"):
        print("！现有凭证库无法读取：" + info["error"])
        if not args.admin_user and sys.stdin.isatty():
            if not ask("是否重新设置超管账户", default=True):
                return False
        reset = True

    if not args.admin_user and not sys.stdin.isatty():
        print("× 当前不是交互终端，无法输入密码。")
        print("  请在 Trae 终端中直接运行，或使用 --admin-user/--admin-password-stdin。")
        return False

    if reset and info.get("configured") and sys.stdin.isatty() and not args.admin_user:
        if not ask("将覆盖现有超管凭证，确认继续", default=False):
            print("已取消。")
            return False

    # 清掉旧版超管占位行，避免历史用户名阻塞新的超管名称。
    auth.purge_admin_rows()

    if args.admin_user:
        username = args.admin_user.strip()
        try:
            auth.validate_username(username)
        except auth.AuthError as exc:
            print("× " + exc.message)
            return False
        if auth.username_taken_by_user(username):
            print("× 该用户名已被普通用户占用。")
            return False
        if args.admin_password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
        elif sys.stdin.isatty():
            password = getpass.getpass("超管密码：")
        else:
            print("× 使用 --admin-user 时必须配合 --admin-password-stdin 或交互终端。")
            return False
        try:
            auth.validate_password(password)
        except auth.AuthError as exc:
            print("× " + exc.message)
            return False
    else:
        username = prompt_username(auth)
        password = prompt_password(auth)

    try:
        admin_vault.save_credentials(username, password)
        if not admin_vault.verify(username, password):
            print("× 凭证写入后校验失败，请重试。")
            return False
        auth.purge_admin_rows()
        from core.auth import admin_sessions

        admin_sessions.clear_all()
    except Exception as exc:
        print("× 设置超管账户失败：" + str(exc))
        return False

    print("√ 超管账户已设置：" + username)
    print("  密码只保存 PBKDF2 单向哈希，不绑定本机；旧账户与旧会话已失效。")
    return True


def configure_network(server, args):
    global PORT
    heading("公网访问")
    if args.reset_network:
        server.save_network_config(
            {"host": "", "port": PORT, "protocol": "http", "enabled": False, "mode": "public"}
        )
        print("√ 已清空原有公网配置，开始重新设置")
    current = server.load_network_config()

    if args.public_host:
        data = {
            "host": args.public_host,
            "port": args.public_port or PORT,
            "protocol": args.public_protocol or "http",
            "enabled": True,
            "note": "由一键部署脚本写入",
        }
    elif args.no_public:
        print_network(current)
        return current
    else:
        print_network(current)
        print("公网配置只在「天枢 · 综合管理器 → 网络与公网」中修改。")
        print("如需脚本写入，请使用 --public-host / --public-port / --public-protocol。")
        return current

    try:
        config = server.normalize_network_config(data)
    except ValueError as exc:
        print("× 公网配置不正确：" + str(exc))
        return current

    certificate = None
    if config.get("enabled") and config.get("protocol") == "https":
        try:
            certificate = server.ensure_tls_certificate(config.get("host", ""))
        except Exception as exc:
            print("× 没有可用的正式证书：" + str(exc))
            allow_self = bool(getattr(args, "allow_self_signed", False))
            if not allow_self and sys.stdin.isatty():
                if ask("是否使用备用自签名证书（不推荐）", default=False):
                    if ask("二次确认：确定在正式网站上使用自签名证书", default=False):
                        allow_self = True
            if not allow_self:
                print(
                    "  公网配置未保存。请先在综合管理器中申请/导入正式证书，"
                    "或加 --allow-self-signed 明确使用备用自签名。"
                )
                return current
            tls_cert.set_allow_self_signed(core_config.TLS_DIR, True)
            try:
                certificate = server.ensure_tls_certificate(config.get("host", ""))
            except Exception as retry_exc:
                print("× 准备备用自签名证书失败：" + str(retry_exc))
                return current

    server.save_network_config(config)
    PORT = core_config.set_port(config.get("port") or PORT)
    print_network(config)
    if certificate:
        print("√ HTTPS 证书已就绪：" + (certificate.get("detail") or "证书"))
        print("  覆盖地址：" + "、".join(certificate.get("hosts") or []))
        print("  证书文件：" + str(certificate.get("cert_path")))
        if certificate.get("self_signed"):
            print("！当前使用备用自签名证书，浏览器会提示不受信任。")
            print("  请在综合管理器中「一键申请证书」或「导入下载的证书」，正式证书会自动优先启用。")
        else:
            print("  正式证书来源：" + str(certificate.get("source_file") or certificate.get("cert_path")))
    if config.get("enabled") and config.get("protocol") == "http":
        print(
            "！HTTP 直连仅用于临时查看：服务端已拒绝非本机的明文登录、注册、"
            "AI 解卦与后台管理请求，请尽快改用 HTTPS。"
        )
    if config.get("enabled"):
        print("  云服务器还需在安全组放行入站 TCP " + str(PORT) + "。")
    return config


def print_network(config) -> None:
    if not config or not config.get("host"):
        print("当前公网配置：未配置")
        return
    protocol = config.get("protocol", "http")
    port = config.get("port", PORT)
    default_port = 443 if protocol == "https" else 80
    suffix = "" if int(port) == default_port else ":" + str(port)
    print(
        "当前公网配置："
        + ("已启用" if config.get("enabled") else "未启用")
        + " · " + protocol + "://" + str(config["host"]) + suffix
    )


def configure_firewall(network, args) -> None:
    heading("Windows 防火墙")
    if args.skip_firewall:
        print("已跳过（--skip-firewall）。")
        return
    if not network.get("enabled"):
        print("公网访问未启用，跳过防火墙放行。")
        return
    if not is_admin():
        print("！当前终端不是管理员，未修改防火墙。")
        print("  请以管理员身份运行 Trae/终端后重跑，或手动放行 TCP " + str(PORT) + "。")
        return

    from core.network import firewall

    try:
        result = firewall.apply([PORT], confirm=True, actor="deploy")
    except Exception as exc:
        print("× 防火墙规则添加失败：" + str(exc))
        return
    message = str(result.get("message") or "").strip()
    if result.get("dry_run"):
        print("× 防火墙操作未执行：" + message)
        return
    if "失败" in message:
        print("× " + message)
        print("  请手动执行：netsh advfirewall firewall add rule name=\""
              + firewall.rule_name(PORT) + "\" dir=in action=allow protocol=TCP localport="
              + str(PORT))
        return
    for line in message.splitlines():
        print("√ " + line)


def port_listening(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.5)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    finally:
        sock.close()


def listener_pid(port: int):
    try:
        output = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            text=True,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            timeout=15,
        ).stdout
    except Exception:
        return None
    suffix = ":" + str(port)
    for raw in output.splitlines():
        parts = raw.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        if not parts[1].endswith(suffix):
            continue
        if parts[3].upper() != "LISTENING":
            continue
        if parts[4].isdigit() and int(parts[4]) > 0:
            return int(parts[4])
    return None


def process_command_line(pid: int) -> str:
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-CimInstance Win32_Process -Filter \"ProcessId = "
                + str(pid)
                + "\").CommandLine",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        return (result.stdout or "").strip()
    except Exception:
        return ""


def health_status(port: int, scheme: str = "http", timeout: float = 1.5):
    url = scheme + "://127.0.0.1:" + str(port) + "/api/health"
    context = tls_cert.insecure_context() if scheme == "https" else None
    with urllib.request.urlopen(url, timeout=timeout, context=context) as resp:
        status = resp.status
        payload = resp.read(4096).decode("utf-8", "replace")
    return status, json.loads(payload)


def health_service_name(port: int) -> str:
    for scheme in ("http", "https"):
        try:
            _status, data = health_status(port, scheme)
            return str(data.get("service") or "")
        except Exception:
            continue
    return ""


def force_stop_listener(port: int) -> bool:
    """显式 --force-restart 时使用：结束任何占用该端口的进程。"""
    pid = listener_pid(port)
    if not pid:
        return True
    print("强制结束占用端口 " + str(port) + " 的进程：PID " + str(pid))
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            timeout=20,
        )
    except Exception as exc:
        print("× 结束进程失败：" + str(exc))
        return False
    for _ in range(12):
        if not port_listening(port):
            return True
        time.sleep(0.5)
    print("× 进程未能及时结束，请手动处理后重试。")
    return False


def stop_existing_listener(port: int) -> bool:
    pid = listener_pid(port)
    if not pid:
        return True
    command = process_command_line(pid)
    print("检测到端口 " + str(port) + " 已有进程：PID " + str(pid))
    if command:
        print("  " + command)
    normalized = command.replace("/", "\\").lower()
    base_text = str(BASE_DIR).replace("/", "\\").lower()
    is_our_code = "server.py" in normalized or "service_entry.py" in normalized
    in_our_dir = base_text in normalized
    if not in_our_dir:
        # 旧启动脚本以相对路径启动时，命令行里没有完整目录；用健康检查确认身份。
        is_our_code = is_our_code and health_service_name(port) == "tianshu-service"
    if not is_our_code:
        print("× 该进程不是本项目目录下的天枢服务，脚本不会强行结束它。")
        print("  请先手动停止占用端口的程序，再重新运行本脚本。")
        return False

    print("正在停止旧的天枢服务进程…")
    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=15)
    for _ in range(12):
        if not port_listening(port):
            return True
        time.sleep(0.5)
    print("× 旧服务进程未能及时停止，请手动结束 PID " + str(pid) + "。")
    print("  如果它被旧 Windows 服务自动拉起，请先在「服务」管理器中停止该服务。")
    return False


def run_schtasks(args, timeout=30):
    return subprocess.run(
        ["schtasks"] + args,
        capture_output=True,
        text=True,
        encoding=locale.getpreferredencoding(False),
        errors="replace",
        timeout=timeout,
    )


def ps_quote(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def register_task(task_name: str, scheme: str = "http", force: bool = False) -> bool:
    heading("开机自启服务")
    global PORT
    # 管理器可能在同一进程内修改了端口，register_task 必须以最新配置为准。
    PORT = core_config.PORT
    pythonw = find_service_pythonw()
    if not pythonw:
        print("× 未找到可用于 SYSTEM 计划任务的 Python。")
        print("  当前 Python 安装在用户目录下，SYSTEM 账户通常无法访问。")
        print("  请安装 Python 3.12 x64 时选择「Install for all users」，")
        print("  或把 Python 安装到 C:\\Python312，然后用该 Python 重新运行本脚本。")
        print("  账户与公网配置已保存，安装完成后重跑即可继续。")
        return False
    print("服务解释器：" + pythonw)
    entry = BASE_DIR / "service_entry.py"

    RUNTIME_DIR.mkdir(exist_ok=True)
    try:
        (RUNTIME_DIR / "service_config.json").write_text(
            json.dumps({"port": PORT, "task": task_name}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        print("× 无法写入服务配置：" + str(exc))
        return False

    run_schtasks(["/End", "/TN", task_name])
    for _ in range(12):
        if not port_listening(PORT):
            break
        time.sleep(0.5)
    if port_listening(PORT):
        if force:
            if not force_stop_listener(PORT):
                return False
        elif not stop_existing_listener(PORT):
            print("  可改用：python deploy.py --force-restart 强制结束旧进程。")
            return False

    script = "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            "$action = New-ScheduledTaskAction -Execute "
            + ps_quote(pythonw)
            + " -Argument "
            + ps_quote('"' + str(entry) + '"')
            + " -WorkingDirectory "
            + ps_quote(BASE_DIR),
            "$trigger = New-ScheduledTaskTrigger -AtStartup",
            "$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' "
            "-LogonType ServiceAccount -RunLevel Highest",
            "$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable "
            "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) "
            "-ExecutionTimeLimit ([TimeSpan]::Zero)",
            "Stop-ScheduledTask -TaskName " + ps_quote(task_name)
            + " -ErrorAction SilentlyContinue",
            "Register-ScheduledTask -TaskName " + ps_quote(task_name)
            + " -Action $action -Trigger $trigger -Principal $principal "
            "-Settings $settings -Force | Out-Null",
        ]
    )
    ps1 = RUNTIME_DIR / "install_task.ps1"
    try:
        # Windows PowerShell 5 需要 BOM 才能正确识别 UTF-8 路径。
        ps1.write_text(script, encoding="utf-8-sig")
    except Exception as exc:
        print("× 无法写入任务安装脚本：" + str(exc))
        return False

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps1),
        ],
        capture_output=True,
        text=True,
        encoding=locale.getpreferredencoding(False),
        errors="replace",
        timeout=60,
    )
    if result.returncode != 0:
        print("× 计划任务注册失败：")
        print((result.stdout or "").strip())
        print((result.stderr or "").strip())
        return False
    print("√ 已注册开机启动任务：" + task_name)

    result = run_schtasks(["/Run", "/TN", task_name])
    if result.returncode != 0:
        print("× 计划任务启动失败：")
        print((result.stdout or "").strip())
        print((result.stderr or "").strip())
        return False

    print("正在等待服务就绪…")
    if wait_health(PORT, 30, scheme):
        print("√ 服务已启动")
        return True

    print("× 服务启动超时，正在检查是否有旧进程仍占用端口…")
    if port_listening(PORT):
        stopped = force_stop_listener(PORT) if force else stop_existing_listener(PORT)
        if stopped:
            print("已结束旧进程，重新启动服务…")
            run_schtasks(["/Run", "/TN", task_name])
            if wait_health(PORT, 30, scheme):
                print("√ 服务已启动（旧进程已被替换）")
                return True
        else:
            print("  旧进程未能结束，可改用：python deploy.py --force-restart")
    print("最近日志：")
    print(tail_log(RUNTIME_DIR / "service.log"))
    return False


def wait_health(port: int, timeout: int, scheme: str = "http") -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, _data = health_status(port, scheme)
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.6)
    return False


def tail_log(path: Path, lines: int = 30) -> str:
    try:
        data = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(data[-lines:])
    except Exception as exc:
        return "无法读取日志：" + str(exc)


def lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def print_summary(task_name: str, network, started: bool) -> None:
    heading("部署完成")
    scheme = network_scheme(network)
    print("本机前台：" + scheme + "://127.0.0.1:" + str(PORT) + "/")
    print("本机后台：" + scheme + "://127.0.0.1:" + str(PORT) + "/admin")
    ip = lan_ip()
    if ip != "127.0.0.1":
        print("局域网：  " + scheme + "://" + ip + ":" + str(PORT) + "/")
    if network and network.get("host"):
        protocol = network.get("protocol", "http")
        port = int(network.get("port", PORT))
        default_port = 443 if protocol == "https" else 80
        suffix = "" if port == default_port else ":" + str(port)
        url = protocol + "://" + str(network["host"]) + suffix
        print("公网地址：" + url + ("（已启用）" if network.get("enabled") else "（未启用）"))
    else:
        print("公网地址：未配置（请在服务器本机综合管理器「网络与公网」中设置）")

    print()
    print("服务管理：")
    print("  查看状态：schtasks /Query /TN " + task_name)
    print("  停止服务：schtasks /End /TN " + task_name)
    print("  启动服务：schtasks /Run /TN " + task_name)
    print("  日志文件：" + str(RUNTIME_DIR / "service.log"))
    print("  重新部署：再次运行 python deploy.py 即可更新并重启。")
    if network and network.get("enabled"):
        print()
        print("还需完成：云服务器安全组放行入站 TCP " + str(PORT) + "。")
        if scheme == "https":
            print("HTTPS 由服务内置 TLS 直接监听（优先自动导入「140证书」中的正式证书），无需额外反向代理。")
            print("浏览器首次访问会提示证书不受信任，确认继续即可；")
            print("如需消除提示，请使用域名并把正式证书（zip/pem/crt/key）放入项目「140证书」目录。")
        else:
            print("！HTTP 直连仅用于临时查看：登录、注册、AI 解卦与后台管理已被服务端拒绝，")
            print("  请在服务器本机综合管理器「网络与公网」中改为 HTTPS 后重启服务。")
    if started:
        print()
        print("提示：每次重启服务会清空网页登录会话；App 会话会保留。")


def read_network_config() -> dict:
    from core.network import public_access

    return public_access.load_network_config()


def network_scheme(network) -> str:
    if (
        network
        and str(network.get("mode") or "").lower() != "local"
        and network.get("enabled")
        and str(network.get("protocol", "")).lower() == "https"
    ):
        return "https"
    return "http"


def read_network_summary() -> str:
    config = read_network_config()
    if not config:
        return "未配置"
    if not config.get("host"):
        return "未配置"
    protocol = config.get("protocol", "http")
    port = int(config.get("port", PORT))
    default_port = 443 if protocol == "https" else 80
    suffix = "" if port == default_port else ":" + str(port)
    return (
        ("已启用" if config.get("enabled") else "未启用")
        + " · " + protocol + "://" + str(config["host"]) + suffix
    )


def print_check(task_name: str) -> None:
    import admin_vault

    heading("环境与运行状态")
    print("Python：" + sys.version.split()[0] + " · " + platform.platform())
    print("目录：" + str(BASE_DIR))
    print("管理员权限：" + ("是" if is_admin() else "否"))
    missing = [name for name in REQUIRED_FILES if not (BASE_DIR / name).exists()]
    print("必要文件：" + ("齐全" if not missing else "缺少 " + "、".join(missing)))

    info = admin_vault.status()
    if info.get("configured"):
        print("超管账户：" + info.get("username", "") + "（" + info.get("protection", "") + "）")
    else:
        print("超管账户：未初始化" + (" · " + info["error"] if info.get("error") else ""))

    db_paths = {
        "users.db": core_config.USER_DB_PATH,
        "logs.db": core_config.DB_PATH,
        "journal.db": core_config.JOURNAL_DB_PATH,
        "tianshu.db": core_config.TIANSHU_DB_PATH,
        "ai.db": core_config.AI_DB_PATH,
    }
    for name, path in db_paths.items():
        print(name + "：" + (str(path.stat().st_size) + " 字节" if path.exists() else "不存在"))
    print("公网配置：" + read_network_summary())
    network = read_network_config()
    scheme = network_scheme(network)
    if scheme == "https":
        cert_dir = Path(os.environ.get("MEIHUA_TLS_DIR", RUNTIME_DIR / "tls"))
        cert = tls_cert.certificate_info(cert_dir)
        if cert["available"]:
            expires = (
                time.strftime("%Y-%m-%d", time.localtime(cert["not_after"]))
                if cert["not_after"]
                else "未知"
            )
            print(
                "HTTPS 证书：" + (cert["detail"] or "证书")
                + " · 有效期至 " + expires
                + " · 覆盖 " + "、".join(cert["hosts"][:6])
            )
        else:
            print("HTTPS 证书：未生成（重启服务时自动签发）")

    task = run_schtasks(["/Query", "/TN", task_name, "/FO", "LIST"])
    if task.returncode == 0:
        print("计划任务：" + task_name + " 已注册")
    else:
        print("计划任务：" + task_name + " 未注册")

    try:
        status, _data = health_status(PORT, scheme, 2)
        print("健康检查：HTTP " + str(status) + " · "
              + scheme + "://127.0.0.1:" + str(PORT) + "/api/health")
    except Exception as exc:
        print("健康检查：失败（" + str(exc) + "）")


def main(argv=None) -> int:
    args = parse_args(argv)
    heading("天枢 · 服务器一键部署")
    if not check_environment():
        return 1
    if args.check_only:
        print_check(args.task_name)
        return 0

    if not args.prepare_only and not is_admin():
        print("× 当前终端不是管理员权限。")
        print("  请关闭 Trae，右键「以管理员身份运行」，或在管理员 PowerShell 中执行：")
        print("  python " + str(BASE_DIR / "deploy.py"))
        return 1

    admin_vault, auth, server = load_modules()
    if not setup_admin(admin_vault, auth, args):
        return 1
    network = configure_network(server, args)

    if args.prepare_only:
        print_summary(args.task_name, network, started=False)
        print()
        print("当前为 --prepare-only，未注册或启动服务。")
        return 0

    configure_firewall(network, args)
    if not register_task(
        args.task_name,
        network_scheme(network),
        force=args.force_restart,
    ):
        return 1
    print_summary(args.task_name, network, started=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
