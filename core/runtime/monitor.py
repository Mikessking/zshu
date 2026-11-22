#!/usr/bin/env python3
"""天枢 · 服务监控管理台（独立于服务进程运行）"""

import json
import locale
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime

from core import config as core_config

BASE_DIR = core_config.BASE_DIR
def service_port() -> int:
    """当前服务端口；随 network.db 保存值变化。"""
    return int(core_config.PORT)

MONITOR_MUTEX = core_config.MONITOR_MUTEX
SERVICE_MUTEX = core_config.SINGLE_INSTANCE_MUTEX


def load_task_name():
    env_name = os.environ.get("MEIHUA_TASK", "").strip()
    if env_name:
        return env_name
    try:
        config = json.loads(
            (BASE_DIR / "runtime" / "service_config.json").read_text(
                encoding="utf-8-sig"
            )
        )
        return str(config.get("task") or "TianshuWeb")
    except Exception:
        return "TianshuWeb"


TASK_NAME = load_task_name()
REFRESH_SECONDS = 1.5
PUBLIC_TEST_SECONDS = 20
PUBLIC_TIMEOUT = 3.0

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
CYAN = "\033[36m"
GREY = "\033[90m"

public_lock = threading.Lock()
public_data = {
    "state": "pending",
    "detail": "等待首次测试",
    "tested_at": 0,
    "url": "",
    "dns": "",
    "latency": None,
    "enabled": False,
    "note": "",
}
monitor_mutex_handle = None


def hidden_process_kwargs():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def enable_ansi():
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        kernel32.SetConsoleTitleW("天枢 · 服务监控管理台")
    except Exception:
        pass


def win_kernel32():
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    kernel32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel32


def acquire_monitor_mutex():
    global monitor_mutex_handle
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = win_kernel32()
        handle = kernel32.CreateMutexW(None, False, MONITOR_MUTEX)
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        monitor_mutex_handle = handle
        return True
    except Exception:
        return True


def release_monitor_mutex():
    """释放监控台单实例锁，供提权重启等场景短暂让位。"""
    global monitor_mutex_handle
    if os.name != "nt" or not monitor_mutex_handle:
        monitor_mutex_handle = None
        return False
    try:
        kernel32 = win_kernel32()
        kernel32.CloseHandle(monitor_mutex_handle)
    except Exception:
        pass
    monitor_mutex_handle = None
    return True


def service_mutex_active():
    if os.name != "nt":
        return None
    try:
        kernel32 = win_kernel32()
        handle = kernel32.OpenMutexW(0x00100000, False, SERVICE_MUTEX)
        if handle:
            kernel32.CloseHandle(handle)
            return True
        return False
    except Exception:
        return None


def load_network_config():
    """公网配置统一来自 network.db，避免监控台显示旧域名/旧协议。"""
    try:
        from core.network import public_access

        return public_access.load_network_config()
    except Exception:
        return {
            "enabled": False,
            "host": "",
            "port": service_port(),
            "protocol": "http",
            "note": "",
        }


def build_public_url(config):
    host = str(config.get("host") or "").strip()
    if not host:
        return ""
    protocol = str(config.get("protocol") or "http").lower()
    if protocol not in ("http", "https"):
        protocol = "http"
    try:
        port = int(config.get("port") or service_port())
    except (TypeError, ValueError):
        port = service_port()
    host_part = f"[{host}]" if ":" in host and not host.startswith("[") else host
    default_port = 443 if protocol == "https" else 80
    suffix = "" if port == default_port else f":{port}"
    return f"{protocol}://{host_part}{suffix}"


def local_scheme():
    config = load_network_config()
    if str(config.get("mode") or "").lower() == "local":
        return "http"
    if config.get("enabled") and str(config.get("protocol") or "").lower() == "https":
        return "https"
    return "http"


def local_urls():
    scheme = local_scheme()
    return (
        f"{scheme}://127.0.0.1:{service_port()}/",
        f"{scheme}://127.0.0.1:{service_port()}/admin",
    )


def fetch_json(url, timeout):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Tianshu-Monitor/1.0",
            "Cache-Control": "no-store",
        },
    )
    context = None
    if url.lower().startswith("https://"):
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    started = time.time()
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
        body = response.read(4096)
        return (
            response.status,
            json.loads(body.decode("utf-8")),
            int((time.time() - started) * 1000),
        )


def local_health(scheme=None):
    try:
        scheme = scheme or local_scheme()
        status, data, latency = fetch_json(
            f"{scheme}://127.0.0.1:{service_port()}/api/health", 1.0
        )
        if status == 200 and data.get("ok") is True and data.get("service") == "tianshu-service":
            return {"ok": True, "data": data, "latency": latency}
        return {"ok": False, "error": f"HTTP {status}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def probe_health_scheme(port=None):
    """端口上实际说 HTTP 还是 HTTPS；用于识别未重启的旧版服务。"""
    port = port or service_port()
    for scheme in ("https", "http"):
        try:
            status, data, _latency = fetch_json(
                f"{scheme}://127.0.0.1:{port}/api/health", 1.0
            )
            if status == 200 and data.get("service") == "tianshu-service":
                return scheme
        except Exception:
            continue
    return ""


def listening_info(port):
    pids = set()
    addresses = set()
    if os.name != "nt":
        return pids, addresses
    try:
        output = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            text=True,
            timeout=4,
            encoding=locale.getpreferredencoding(False),
            errors="ignore",
            **hidden_process_kwargs(),
        ).stdout
    except Exception:
        return pids, addresses

    suffix = ":" + str(port)
    for raw in output.splitlines():
        parts = raw.split()
        if len(parts) < 5:
            continue
        local_address = parts[1]
        remote_address = parts[2]
        pid_text = parts[-1]
        if not pid_text.isdigit() or int(pid_text) <= 0:
            continue
        if not local_address.endswith(suffix):
            continue
        # 仅统计监听中的套接字，排除 TIME_WAIT（PID 0）与已建立的连接
        if remote_address.endswith(":0") or parts[3].upper() == "LISTENING":
            pids.add(int(pid_text))
            addresses.add(local_address)
    return pids, addresses


def find_server_pids():
    if os.name != "nt":
        return set()
    command = (
        "Get-CimInstance Win32_Process | "
        "Where-Object { $_.Name -like 'python*' "
        " -and ($_.CommandLine -like '*server.py*' "
        " -or $_.CommandLine -like '*service_entry.py*') "
        "-and $_.CommandLine -like ('*' + $env:TS_ROOT + '*') } | "
        "Select-Object -ExpandProperty ProcessId"
    )
    env = os.environ.copy()
    env["TS_ROOT"] = str(BASE_DIR)
    try:
        output = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=6,
            encoding="utf-8",
            errors="ignore",
            env=env,
            **hidden_process_kwargs(),
        ).stdout
        return {int(line.strip()) for line in output.splitlines() if line.strip().isdigit()}
    except Exception:
        return set()


def process_command_lines(pids):
    """读取指定 PID 的命令行，用于识别相对路径启动的本项目服务。"""
    if os.name != "nt" or not pids:
        return {}
    id_list = ",".join(str(int(pid)) for pid in sorted(pids))
    command = (
        "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -in @("
        + id_list
        + ") } | ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"
    )
    try:
        output = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=6,
            encoding="utf-8",
            errors="ignore",
            **hidden_process_kwargs(),
        ).stdout
    except Exception:
        return {}
    result = {}
    for line in output.splitlines():
        pid_text, _, command_line = line.partition("|")
        if pid_text.strip().isdigit():
            result[int(pid_text)] = command_line
    return result


def end_scheduled_task():
    """优先通过计划任务停止服务，避免被“失败自动重启”策略拉起。"""
    if os.name != "nt":
        return False
    try:
        result = subprocess.run(
            ["schtasks", "/End", "/TN", TASK_NAME],
            capture_output=True,
            text=True,
            timeout=20,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            **hidden_process_kwargs(),
        )
        return result.returncode == 0
    except Exception:
        return False


def wait_stopped(seconds=5.0, port=None):
    port = int(port or service_port())
    deadline = time.time() + seconds
    while time.time() < deadline:
        if not listening_info(port)[0] and not local_health()["ok"]:
            return True
        time.sleep(0.2)
    return False


def lan_ip():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()


def local_snapshot():
    expected_scheme = local_scheme()
    health = local_health(expected_scheme)
    pids, addresses = listening_info(service_port())
    if not pids and health["ok"]:
        pids = find_server_pids()

    served_scheme = expected_scheme if health["ok"] else ""
    if not health["ok"] and pids:
        served_scheme = probe_health_scheme(service_port())
    mismatch = bool(served_scheme) and served_scheme != expected_scheme

    running = health["ok"] or bool(pids)
    if health["ok"]:
        state = "running"
    elif pids and mismatch:
        state = "mismatch"
    elif pids:
        state = "unresponsive"
    else:
        state = "stopped"

    uptime = None
    log_count = None
    if health["ok"]:
        uptime = health["data"].get("uptime")
        log_count = health["data"].get("count")

    return {
        "health": health,
        "pids": pids,
        "addresses": addresses,
        "running": running,
        "state": state,
        "expected_scheme": expected_scheme,
        "served_scheme": served_scheme,
        "mismatch": mismatch,
        "uptime": uptime,
        "count": log_count,
        "lock": service_mutex_active(),
        "lan": lan_ip(),
    }


def test_public(config):
    result = {
        "state": "pending",
        "detail": "",
        "tested_at": time.time(),
        "url": "",
        "dns": "",
        "latency": None,
        "enabled": bool(config.get("enabled")),
        "note": str(config.get("note") or ""),
    }
    host = str(config.get("host") or "").strip()
    url = build_public_url(config)
    result["url"] = url

    if not host:
        result.update(state="unconfigured", detail="尚未配置对外域名或公网 IP", tested_at=0)
        return result

    try:
        infos = socket.getaddrinfo(host, None)
        ips = []
        for info in infos:
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
        result["dns"] = "、".join(ips[:3]) or "—"
    except Exception as exc:
        result.update(state="dns_error", detail=f"DNS 解析失败：{exc}")
        return result

    started = time.time()
    try:
        status, data, latency = fetch_json(url + "/api/health", PUBLIC_TIMEOUT)
        result["latency"] = latency
        if status == 200 and data.get("ok") is True:
            result.update(state="ok", detail=f"HTTP {status} · 服务正常")
        else:
            result.update(state="http_error", detail=f"HTTP {status} · 响应异常")
    except urllib.error.HTTPError as exc:
        result["latency"] = int((time.time() - started) * 1000)
        result.update(state="http_error", detail=f"HTTP {exc.code}")
    except Exception as exc:
        result["latency"] = int((time.time() - started) * 1000)
        message = str(exc)
        lowered = message.lower()
        if "10061" in message or "refused" in lowered or "积极拒绝" in message:
            if str(config.get("protocol") or "").lower() == "https":
                message = (
                    "HTTPS 端口未响应：请确认服务已重启并启用内置 TLS，"
                    "且安全组/防火墙已放行该端口"
                )
            else:
                message = "端口未响应：请确认服务已启动且安全组/防火墙已放行该端口"
        elif "handshake" in lowered or "_ssl.c" in lowered:
            message = (
                "TLS 握手超时：端口上可能仍是旧的 HTTP 服务，"
                "请重启服务后再测试"
            )
        elif "timed out" in lowered or "超时" in message:
            message = "连接超时：请检查防火墙/安全组是否放行该端口"
        elif "certificate" in lowered or "证书" in message:
            message = "TLS 证书校验失败：" + message
        result.update(state="fail", detail=message[:160])
    return result


def public_worker(stop_event, wake_event):
    while not stop_event.is_set():
        config = load_network_config()
        result = test_public(config)
        with public_lock:
            public_data.clear()
            public_data.update(result)
        wake_event.wait(PUBLIC_TEST_SECONDS)
        wake_event.clear()


def kill_processes(pids):
    killed = []
    for pid in sorted(pids):
        if pid == os.getpid():
            continue
        try:
            # 不使用 /T：避免把由服务进程拉起的监控台自身一并结束。
            result = subprocess.run(
                ["taskkill", "/PID", str(pid), "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                **hidden_process_kwargs(),
            )
            if result.returncode == 0:
                killed.append(pid)
        except Exception:
            pass
    return killed


def start_service():
    snapshot = local_snapshot()
    if snapshot["state"] == "running":
        return True, "服务已在运行。"
    if snapshot["pids"] or snapshot["state"] in ("mismatch", "unresponsive"):
        ok, message = stop_service(snapshot["pids"])
        if not ok:
            return False, "旧服务进程未能停止：" + message

    runtime = BASE_DIR / "runtime"
    try:
        runtime.mkdir(exist_ok=True)
    except Exception:
        pass
    log_path = runtime / "service.log"
    try:
        log_file = open(log_path, "a", encoding="utf-8")
        log_file.write(
            "\n===== " + time.strftime("%Y-%m-%d %H:%M:%S") + " 启动服务 =====\n"
        )
        log_file.flush()
    except Exception:
        log_file = None

    env = os.environ.copy()
    env["MEIHUA_NO_MONITOR"] = "1"
    kwargs = {
        "cwd": str(BASE_DIR),
        "env": env,
        "stdout": log_file if log_file else subprocess.DEVNULL,
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            subprocess.CREATE_NO_WINDOW
            | getattr(subprocess, "DETACHED_PROCESS", 0)
        )
    else:
        kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(
            [sys.executable, str(BASE_DIR / "server.py")],
            **kwargs,
        )
    except Exception as exc:
        if log_file:
            log_file.close()
        return False, f"启动失败：{exc}"

    deadline = time.time() + 15
    while time.time() < deadline:
        if local_health()["ok"]:
            if log_file:
                log_file.close()
            return True, "网页服务已启动。"
        if proc.poll() is not None:
            if log_file:
                log_file.close()
            return False, "服务进程已退出，请查看 runtime/service.log。"
        time.sleep(0.5)

    if log_file:
        log_file.close()
    return False, "启动超时，请查看 runtime/service.log。"


def stop_service(pids, port=None):
    port = int(port or service_port())
    candidates = {pid for pid in pids if pid and pid != os.getpid()}

    if end_scheduled_task() and wait_stopped(port=port):
        return True, "服务已通过计划任务停止（" + TASK_NAME + "）。"

    verified = find_server_pids()
    if candidates:
        targets = candidates & verified
        if not targets:
            commands = process_command_lines(candidates)
            targets = {
                pid
                for pid, command_line in commands.items()
                if "server.py" in command_line or "service_entry.py" in command_line
            }
        if not targets:
            if not listening_info(port)[0]:
                return True, "服务已停止。"
            return False, "端口被其他程序占用，未执行停止；请确认进程后手动处理。"
    else:
        targets = verified
    if not targets:
        return False, "未找到正在运行的天枢服务进程，可能已经停止。"

    killed = kill_processes(targets)
    if wait_stopped(4, port=port):
        return True, "服务已停止（PID " + "、".join(map(str, killed or targets)) + "）。"
    if killed:
        return False, "已尝试停止 PID " + "、".join(map(str, killed)) + "，但端口仍被占用。"
    return False, "停止失败，请以管理员身份运行监控台后重试。"


def fmt_duration(seconds):
    try:
        total = max(0, int(seconds))
    except (TypeError, ValueError):
        return "—"
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days} 天 {hours} 小时"
    if hours:
        return f"{hours} 小时 {minutes} 分"
    if minutes:
        return f"{minutes} 分 {secs} 秒"
    return f"{secs} 秒"


def fmt_time(timestamp):
    if not timestamp:
        return "—"
    return datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")


def clear_screen():
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def render(snapshot, public):
    clear_screen()
    width = 76
    print()
    print(
        f"  {BOLD}天枢 · 服务监控管理台{RESET}"
        f"      {GREY}刷新 {datetime.now().strftime('%H:%M:%S')}{RESET}"
    )
    print(f"  {GREY}{'─' * width}{RESET}")

    print(f"\n  {BOLD}【服务状态】{RESET}")
    if snapshot["state"] == "running":
        print(f"  运行状态  {GREEN}● 运行中{RESET}")
    elif snapshot["state"] == "mismatch":
        print(f"  运行状态  {YELLOW}● 协议不一致，需要重启服务{RESET}")
    elif snapshot["state"] == "unresponsive":
        print(f"  运行状态  {YELLOW}● 端口已占用，但健康检查无响应{RESET}")
    else:
        print(f"  运行状态  {RED}● 已停止{RESET}")

    pids = snapshot["pids"]
    if pids:
        pid_text = "、".join(str(pid) for pid in sorted(pids))
        address_text = "、".join(sorted(snapshot["addresses"])) or f"127.0.0.1:{service_port()}"
        color = RED if len(pids) > 1 else GREEN
        print(f"  进程端口  {color}PID {pid_text}{RESET}  {GREY}{address_text}{RESET}")
        if len(pids) > 1:
            print(f"  实例检查  {RED}警告：检测到 {len(pids)} 个监听进程{RESET}")
        else:
            print(f"  实例检查  {GREEN}正常 · 1 个监听实例{RESET}")
    else:
        print(f"  进程端口  {GREY}—{RESET}")
        print(f"  实例检查  {GREY}未发现监听进程{RESET}")

    health = snapshot["health"]
    if health["ok"]:
        print(
            f"  健康检查  {GREEN}HTTP 200 · 已运行 {fmt_duration(snapshot['uptime'])}{RESET}"
            f"  {GREY}日志 {snapshot['count']} 条{RESET}"
        )
    elif snapshot["state"] == "mismatch":
        print(
            f"  健康检查  {YELLOW}端口当前为 "
            f"{(snapshot.get('served_scheme') or '?').upper()}，"
            f"配置要求 {(snapshot.get('expected_scheme') or '?').upper()}；"
            f"请重启服务{RESET}"
        )
    elif snapshot["state"] == "unresponsive":
        print(f"  健康检查  {YELLOW}无法完成 /api/health 请求{RESET}")
    else:
        print(f"  健康检查  {RED}无法连接{RESET}")

    print(f"  本机访问  {CYAN}{local_urls()[0]}{RESET}")
    exposed = any(
        address.startswith(("0.0.0.0", "::", "[::]"))
        for address in snapshot["addresses"]
    )
    if exposed and snapshot["lan"] and snapshot["lan"] != "127.0.0.1":
        print(f"  局域网    {CYAN}{local_scheme()}://{snapshot['lan']}:{service_port()}/{RESET}")
    elif not exposed:
        print(f"  监听范围  {GREY}仅本机（公网需在后台启用后重启）{RESET}")

    lock = snapshot["lock"]
    if lock is True:
        print(f"  多开保护  {GREEN}● 已启用（单实例锁）{RESET}")
    elif lock is False:
        if snapshot["running"]:
            print(f"  多开保护  {YELLOW}未启用（建议重启服务）{RESET}")
        else:
            print(f"  多开保护  {GREY}待命（服务未运行）{RESET}")
    else:
        print(f"  多开保护  {GREY}未知{RESET}")

    print(f"\n  {BOLD}【公网连接】{RESET}")
    url = public.get("url") or ""
    if not url:
        print(f"  配置状态  {GREY}未配置（可在综合管理器「网络与公网」中设置）{RESET}")
    elif public.get("enabled"):
        print(f"  配置状态  {GREEN}已启用公网访问{RESET}")
    else:
        print(f"  配置状态  {YELLOW}未启用（已填写地址）{RESET}")
    print(f"  公网地址  {CYAN}{url or '—'}{RESET}")
    print(f"  DNS 解析  {GREY}{public.get('dns') or '—'}{RESET}")

    state = public.get("state")
    if state == "pending":
        print(f"  连通测试  {YELLOW}等待首次测试…{RESET}")
    elif state == "unconfigured":
        print(f"  连通测试  {GREY}未配置公网地址{RESET}")
    elif state == "ok":
        latency = public.get("latency")
        latency_text = f"{latency} ms" if latency is not None else ""
        print(
            f"  连通测试  {GREEN}● 正常 · HTTP 200{RESET}"
            f"  {GREY}{latency_text}{RESET}"
        )
    elif state == "dns_error":
        print(
            f"  连通测试  {RED}● DNS 解析失败{RESET}"
            f"  {GREY}{public.get('detail', '')}{RESET}"
        )
    else:
        print(
            f"  连通测试  {RED}● 连接失败{RESET}"
            f"  {GREY}{public.get('detail', '')}{RESET}"
        )

    print(
        f"  最近测试  {GREY}{fmt_time(public.get('tested_at'))}{RESET}"
        f"  {DIM}每 {PUBLIC_TEST_SECONDS} 秒自动测试{RESET}"
    )
    if public.get("note"):
        print(f"  备注      {GREY}{public['note']}{RESET}")
    if state in ("fail", "dns_error", "http_error"):
        print(
            f"  {YELLOW}提示：部分路由器不支持 NAT 环回，内网测试失败不代表外网不可用。{RESET}"
        )

    print(f"\n  {GREY}{'─' * width}{RESET}")
    print(
        f"  {BOLD}[S]{RESET} 停止服务   "
        f"{BOLD}[T]{RESET} 立即测试公网   "
        f"{BOLD}[O]{RESET} 打开前台   "
        f"{BOLD}[A]{RESET} 打开后台   "
        f"{BOLD}[R]{RESET} 刷新   "
        f"{BOLD}[Q]{RESET} 退出监控"
    )
    print(
        f"  {GREY}退出监控不会停止服务；误关监控台后可双击「综合管理器.bat」重新查看或停止。{RESET}"
    )
    print()


def read_key(timeout):
    if os.name != "nt":
        time.sleep(timeout)
        return ""
    try:
        import msvcrt
    except ImportError:
        time.sleep(timeout)
        return ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if msvcrt.kbhit():
            key = msvcrt.getwch()
            return key if key and key not in ("\x00", "\xe0") else ""
        time.sleep(0.04)
    return ""


def handle_stop(snapshot):
    if not snapshot["running"]:
        print("\n  服务当前未运行，无需停止。")
        time.sleep(1.2)
        return

    pids = snapshot["pids"] or find_server_pids()
    pid_text = "、".join(str(pid) for pid in sorted(pids)) if pids else "未定位到 PID"
    print(f"\n  即将停止天枢服务：{pid_text}")
    try:
        answer = input("  确认停止？输入 y 确认，直接回车取消：").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return

    if answer not in ("y", "yes"):
        print("  已取消。")
        time.sleep(0.8)
        return

    ok, message = stop_service(pids)
    color = GREEN if ok else RED
    print(f"  {color}{message}{RESET}")
    time.sleep(1.6)


def monitor_loop():
    stop_event = threading.Event()
    wake_event = threading.Event()
    threading.Thread(
        target=public_worker,
        args=(stop_event, wake_event),
        daemon=True,
    ).start()

    snapshot = None
    last_refresh = 0
    try:
        while True:
            now = time.time()
            if snapshot is None or now - last_refresh >= REFRESH_SECONDS:
                snapshot = local_snapshot()
                last_refresh = now
            with public_lock:
                public = dict(public_data)
            render(snapshot, public)

            key = read_key(0.25).lower()
            if key == "q":
                break
            if key == "s":
                handle_stop(snapshot)
                last_refresh = 0
            elif key == "t":
                wake_event.set()
            elif key in ("o", "a"):
                front_url, admin_url = local_urls()
                webbrowser.open(front_url if key == "o" else admin_url)
            elif key == "r":
                last_refresh = 0
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        wake_event.set()

    print("\n监控管理台已退出，后台服务保持运行。")
    print("如需再次查看，可双击「综合管理器.bat」。")
    time.sleep(1.2)


def status_once():
    snapshot = local_snapshot()
    config = load_network_config()
    host = str(config.get("host") or "").strip()
    if host:
        print("正在测试公网连通性，请稍候…")
    public = test_public(config)

    print()
    print("天枢 · 服务状态")
    print("─" * 68)
    if snapshot["state"] == "running":
        print("运行状态：● 运行中")
    elif snapshot["state"] == "mismatch":
        print("运行状态：● 协议不一致，需要重启服务")
    elif snapshot["state"] == "unresponsive":
        print("运行状态：● 端口已占用，但健康检查无响应")
    else:
        print("运行状态：● 已停止")

    if snapshot["pids"]:
        print("监听进程：PID " + "、".join(str(pid) for pid in sorted(snapshot["pids"])))
        print("监听地址：" + ("、".join(sorted(snapshot["addresses"])) or "—"))
        if len(snapshot["pids"]) > 1:
            print("实例检查：警告，检测到多个监听进程")
        else:
            print("实例检查：正常，1 个监听实例")
    else:
        print("监听进程：—")
        print("实例检查：未发现监听进程")

    health = snapshot["health"]
    if health["ok"]:
        print(
            "健康检查：HTTP 200 · 已运行 " + fmt_duration(snapshot["uptime"])
            + " · 日志 " + str(snapshot["count"]) + " 条"
        )
    elif snapshot["state"] == "mismatch":
        print(
            "健康检查：协议不一致 · 端口当前为 "
            + (snapshot.get("served_scheme") or "?").upper()
            + "，配置要求 "
            + (snapshot.get("expected_scheme") or "?").upper()
            + "，请重启服务"
        )
    elif snapshot["state"] == "unresponsive":
        print("健康检查：无法完成 /api/health 请求")
    else:
        print("健康检查：无法连接")

    print("本机访问：" + local_urls()[0])
    exposed = any(
        address.startswith(("0.0.0.0", "::", "[::]"))
        for address in snapshot["addresses"]
    )
    if exposed and snapshot["lan"] and snapshot["lan"] != "127.0.0.1":
        print(f"局域网：{local_scheme()}://{snapshot['lan']}:{service_port()}/")
    elif not exposed:
        print("监听范围：仅本机（公网需在后台启用后重启）")

    lock = snapshot["lock"]
    if lock is True:
        print("多开保护：已启用")
    elif lock is False:
        print("多开保护：" + ("未启用（建议重启服务）" if snapshot["running"] else "待命（服务未运行）"))
    else:
        print("多开保护：未知")

    print()
    url = public.get("url") or ""
    if not url:
        print("公网配置：未配置")
    elif public.get("enabled"):
        print("公网配置：已启用")
    else:
        print("公网配置：未启用（已填写地址）")
    print("公网地址：" + (url or "—"))
    print("DNS 解析：" + (public.get("dns") or "—"))

    state = public.get("state")
    if state == "unconfigured":
        print("公网测试：未配置公网地址")
    elif state == "ok":
        latency = public.get("latency")
        print("公网测试：正常 · HTTP 200" + (f" · {latency} ms" if latency is not None else ""))
    elif state == "dns_error":
        print("公网测试：DNS 解析失败 · " + str(public.get("detail") or ""))
    else:
        print("公网测试：失败 · " + str(public.get("detail") or "未知错误"))
    print("测试时间：" + fmt_time(public.get("tested_at")))
    if public.get("note"):
        print("备注：" + str(public["note"]))
    print("─" * 68)

    if not snapshot["running"]:
        print("服务当前未运行，无需停止。")
        return 0

    try:
        answer = input("输入 S 停止服务，直接回车退出：").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return 0
    if answer != "s":
        return 0

    try:
        confirm = input("确认停止天枢服务？(y/N)：").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return 0
    if confirm not in ("y", "yes"):
        print("已取消。")
        return 0

    ok, message = stop_service(snapshot["pids"])
    print(message)
    return 0 if ok else 1


def main():
    enable_ansi()

    if "--status" in sys.argv:
        return status_once()

    if not acquire_monitor_mutex():
        print("监控管理台已在另一个窗口运行。")
        print("如需快速查看状态，可运行 python monitor.py --status。")
        return 1

    monitor_loop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
