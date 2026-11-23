#!/usr/bin/env python3
"""天枢 · 综合管理器

一个窗口完成：服务启停、公网检测、证书管理、本地环境检查、日志查看。
面向非技术用户：顶部直接告诉您“网站现在能不能访问”，并给出下一步操作。
"""

import configparser
import contextlib
import io
import ipaddress
import json
import locale
import os
import platform
import queue
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import quote

from core import config as core_config

core_config.apply_saved_port()

from core.auth import admin_sessions

import admin_vault
import auth
import cert_renew
import delete_superadmin
import deploy
import esa_cache
import monitor as core
import process_control
import tray_icon
import tls_cert

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except Exception:
    tk = None
    filedialog = None
    messagebox = None
    ttk = None

BASE_DIR = Path(__file__).resolve().parents[1]

RUNTIME_DIR = core_config.RUNTIME_DIR
TLS_DIR = core_config.TLS_DIR
SOURCE_DIR = core_config.CERT_SOURCE_DIR
DB_PATH = core_config.DB_PATH
USER_DB = core_config.USER_DB_PATH
RECORD_DB = core_config.TIANSHU_DB_PATH
JOURNAL_DB = core_config.JOURNAL_DB_PATH
AI_DB = core_config.AI_DB_PATH
PORT = core_config.PORT


def service_port() -> int:
    """当前服务端口；保存公网配置后会随 config.PORT 一起更新。"""
    return int(core_config.PORT)


TASK_NAME = core.TASK_NAME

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

BG = "#f4eee2"
CARD = "#fbf7ee"
SOFT = "#faf5e9"
INK = "#241f1a"
INK2 = "#3a332b"
MUTED = "#7d715f"
LINE = "#d9cdb8"
RED = "#9c2b2b"
GREEN = "#2f6b4f"
GOLD = "#8a6d3b"
PAPER = "#f4eee2"
WHITE = "#fffdf8"
BLUE = "#2f5f7f"

FONT = ("Microsoft YaHei UI", 10)
FONT_SM = ("Microsoft YaHei UI", 9)
FONT_TITLE = ("Microsoft YaHei UI", 17, "bold")
FONT_BIG = ("Microsoft YaHei UI", 20, "bold")
FONT_CARD = ("Microsoft YaHei UI", 11, "bold")
FONT_BTN = ("Microsoft YaHei UI", 10)
FONT_MONO = ("Consolas", 9)

LEVEL_COLOR = {"ok": GREEN, "warn": GOLD, "fail": RED, "info": BLUE}
LEVEL_TEXT = {"ok": "正常", "warn": "注意", "fail": "异常", "info": "检测中"}


def make_button(parent, text, command, kind="outline"):
    if kind == "primary":
        bg, fg, active_bg, active_fg = INK, PAPER, INK2, PAPER
    elif kind == "danger":
        bg, fg, active_bg, active_fg = RED, PAPER, "#7e2020", PAPER
    else:
        bg, fg, active_bg, active_fg = WHITE, INK2, "#f1e8d6", INK
    return tk.Button(
        parent,
        text=text,
        command=command,
        font=FONT_BTN,
        bd=1 if kind == "outline" else 0,
        relief="solid" if kind == "outline" else "flat",
        bg=bg,
        fg=fg,
        activebackground=active_bg,
        activeforeground=active_fg,
        disabledforeground="#a89b85",
        padx=15,
        pady=7,
        cursor="hand2",
        highlightthickness=0,
    )


def fmt_time(timestamp):
    if not timestamp:
        return "—"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(timestamp)))
    except Exception:
        return "—"


def fmt_uptime(seconds):
    try:
        seconds = int(seconds or 0)
    except Exception:
        return "—"
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days} 天 {hours} 小时"
    if hours:
        return f"{hours} 小时 {minutes} 分"
    return f"{minutes} 分钟"


def is_ip(value):
    try:
        ipaddress.ip_address(str(value).strip().strip("[]"))
        return True
    except ValueError:
        return False


def read_network():
    """公网配置统一来自 core/network/data/network.db（旧键只读迁移）。"""
    from core.network import public_access

    return public_access.load_network_config()


def save_network(config):
    """保存公网配置到 network.db，并写入审计。"""
    from core.network import public_access
    from core.deploy import deploy as core_deploy

    normalized = public_access.save_network_config(config, actor="manager")
    # 端口立即写入当前进程与子进程环境；重启服务后按新端口监听。
    core_config.set_port(normalized.get("port"))
    global PORT
    PORT = core_config.PORT
    if hasattr(core, "PORT"):
        core.PORT = core_config.PORT
    if hasattr(deploy, "PORT"):
        deploy.PORT = core_config.PORT
    # 兼容 shim 与核心模块是两个对象，必须同时同步核心模块的端口。
    core_deploy.PORT = core_config.PORT
    return normalized


def reconfigure_network(config, old_port=None, old_pids=None):
    """校验 -> 停止旧服务 -> 保存配置；避免保存后旧服务停止失败造成状态不一致。"""
    from core.network import public_access

    try:
        normalized = public_access.normalize_network_config(config)
    except ValueError as exc:
        return False, "配置错误：" + str(exc), config
    ok_stop, stop_message = stop_service_for_reconfigure(old_port, old_pids)
    if not ok_stop:
        return False, "旧服务停止失败，配置未保存：" + stop_message, config
    try:
        saved = save_network(normalized)
    except Exception as exc:
        try:
            start_service_best()
        except Exception:
            pass
        return False, "保存配置失败，已尝试恢复旧服务：" + str(exc), config
    return True, "", saved


def running_service_pids(port=None):
    """收集本项目当前可能仍在运行的服务进程，即使配置端口已经改变。"""
    pids = set()
    try:
        pids.update(core.find_server_pids() or set())
    except Exception:
        pass
    try:
        snapshot = core.local_snapshot() or {}
        pids.update(snapshot.get("pids") or set())
    except Exception:
        pass
    if port is not None:
        try:
            pids.update(core.listening_info(int(port))[0])
        except Exception:
            pass
    return {int(pid) for pid in pids if pid}


def stop_service_for_reconfigure(port=None, pids=None):
    """重新配置前停止旧服务；端口变化后仍按旧端口/PID 定位进程。"""
    targets = {int(pid) for pid in (pids or set()) if pid}
    targets |= running_service_pids(port)
    if not targets:
        return True, "服务未运行"
    try:
        return core.stop_service(targets, port=port)
    except TypeError:
        # 兼容尚未同步参数的旧 monitor 模块。
        return core.stop_service(targets)


def _is_local_ip(value):
    try:
        addr = ipaddress.ip_address(str(value).strip().strip("[]"))
        return addr.is_private or addr.is_loopback or addr.is_link_local
    except ValueError:
        return False


def detect_proxy_mode(host, resolved, public_ip):
    """域名解析到非本机公网 IP 时，视为 CDN/反向代理模式。"""
    host = str(host or "").strip()
    if not host or is_ip(host):
        return False
    public = str(public_ip or "").strip()
    if not public:
        return False
    values = [str(item) for item in (resolved or []) if item]
    if not values:
        return False
    if public in values:
        return False
    if all(_is_local_ip(item) for item in values):
        return False
    return True


def visitor_port(config, proxy_mode=False):
    protocol = str(config.get("protocol") or "https").lower()
    default_port = 443 if protocol == "https" else 80
    if proxy_mode:
        return default_port
    try:
        return int(config.get("port") or service_port())
    except (TypeError, ValueError):
        return service_port()


def public_url(config, proxy_mode=False):
    host = str(config.get("host") or "").strip()
    if not host:
        return ""
    protocol = str(config.get("protocol") or "https")
    port = visitor_port(config, proxy_mode)
    host_part = "[" + host + "]" if ":" in host and not host.startswith("[") else host
    default_port = 443 if protocol == "https" else 80
    suffix = "" if port == default_port else ":" + str(port)
    return protocol + "://" + host_part + suffix + "/"


def state_proxy_mode(state):
    config = state.get("config") or {}
    return detect_proxy_mode(
        config.get("host"),
        state.get("resolved") or [],
        state.get("public_ip") or "",
    )


def network_mode(config=None):
    config = config if config is not None else read_network()
    return "local" if str(config.get("mode") or "").lower() == "local" else "public"


CONFIG_FORMAT_VERSION = "1"


def as_bool(value, default=False):
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if not text:
        return default
    return text in ("1", "true", "yes", "on", "是", "启用")


def normalize_network(data):
    """统一校验公网配置，管理器与 INI 导入共用。"""
    if not isinstance(data, dict):
        raise ValueError("配置格式不正确")
    host = re.sub(
        r"^https?://", "", str(data.get("host") or "").strip(), flags=re.I
    ).strip().strip("/")
    if host and (
        "/" in host
        or any(ch.isspace() for ch in host)
        or not re.match(r"^[A-Za-z0-9._:\-\[\]]+$", host)
    ):
        raise ValueError("对外域名或 IP 格式不正确")
    if host and ":" in host and not is_ip(host):
        raise ValueError("域名不要包含端口，端口请填在端口栏")
    try:
        port = int(data.get("port") or service_port())
    except (TypeError, ValueError):
        raise ValueError("公网端口必须是数字")
    if not (1 <= port <= 65535):
        raise ValueError("公网端口需在 1-65535 之间")
    protocol = str(data.get("protocol") or "https").lower()
    if protocol not in ("http", "https"):
        raise ValueError("协议只能是 http 或 https")
    mode = str(data.get("mode") or "public").lower()
    if mode not in ("public", "local"):
        mode = "public"
    enabled = as_bool(data.get("enabled"), False)
    if enabled and not host:
        raise ValueError("启用公网访问前请填写对外域名或公网 IP")
    return {
        "mode": mode,
        "enabled": enabled,
        "host": host,
        "port": port,
        "protocol": protocol,
        "note": str(data.get("note") or "").strip()[:500],
    }


def config_domains(config=None):
    config = config if config is not None else read_network()
    host = str(config.get("host") or "").strip().strip("[]").lower()
    if not host or is_ip(host):
        return []
    if host.startswith("www."):
        return [host[4:], host]
    return [host, "www." + host]


def build_config_ini():
    """把公网配置全盘导出为 INI（不包含 AccessKey/密码）。"""
    network = read_network()
    cert = cert_renew.load_config()
    parser = configparser.ConfigParser(interpolation=None)
    parser["meta"] = {
        "format": "tianshu-public-config",
        "version": CONFIG_FORMAT_VERSION,
        "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    parser["network"] = {
        "mode": str(network.get("mode") or "public"),
        "enabled": "true" if network.get("enabled") else "false",
        "host": str(network.get("host") or ""),
        "port": str(network.get("port") or service_port()),
        "protocol": str(network.get("protocol") or "https"),
        "note": str(network.get("note") or ""),
    }
    parser["certificate"] = {
        "mode": str(cert.get("mode") or "dns"),
        "domains": ",".join(cert.get("domains") or config_domains(network)),
        "email": str(cert.get("email") or ""),
        "webroot": str(cert.get("webroot") or ""),
        "renew_days": str(cert.get("renew_days") or 30),
        "auto_renew": "true" if cert.get("enabled") else "false",
    }
    buffer = io.StringIO()
    parser.write(buffer)
    return (
        "; 天枢公网配置（完整导出）\n"
        "; 包含：公网入口、证书申请参数\n"
        "; 不包含：AccessKey Secret、超管密码、大模型 API Key\n"
        ";\n"
        "; [network]   mode=public/local, enabled, host, port, protocol, note\n"
        "; [certificate] mode=dns/http, domains, email, webroot, renew_days, auto_renew\n\n"
        + buffer.getvalue()
    )


def parse_config_ini(path):
    """读取 INI，返回 (network, cert_updates, summary)。"""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            parser.read_file(handle)
    except Exception as exc:
        raise ValueError("无法读取 INI 文件：" + str(exc))

    if not parser.has_section("network"):
        raise ValueError("INI 缺少 [network] 段")

    section = parser["network"]
    network = normalize_network(
        {
            "mode": section.get("mode", "public"),
            "enabled": section.get("enabled", "false"),
            "host": section.get("host", ""),
            "port": section.get("port", service_port()),
            "protocol": section.get("protocol", "https"),
            "note": section.get("note", ""),
        }
    )

    cert_updates = {}
    if parser.has_section("certificate"):
        cert_section = parser["certificate"]
        mode = str(cert_section.get("mode", "dns")).lower()
        cert_updates["mode"] = mode if mode in ("dns", "http") else "dns"
        domains = [
            item.strip()
            for item in re.split(r"[,\s、，]+", cert_section.get("domains", ""))
            if item.strip()
        ]
        if any(is_ip(item) for item in domains):
            raise ValueError("证书域名不能是 IP")
        cert_updates["domains"] = domains
        cert_updates["email"] = cert_section.get("email", "").strip()
        cert_updates["webroot"] = cert_section.get("webroot", "").strip()
        try:
            days = int(cert_section.get("renew_days", "30") or 30)
        except ValueError:
            raise ValueError("提前续期天数必须是数字")
        cert_updates["renew_days"] = max(1, min(days, 80))
        cert_updates["enabled"] = as_bool(cert_section.get("auto_renew", "false"))

    summary = [
        "公网入口：" + ("已启用" if network["enabled"] else "未启用")
        + " · " + network["protocol"] + "://" + (network["host"] or "未填写")
        + ("" if network["port"] in (80, 443) else ":" + str(network["port"])),
        "运行模式：" + ("本地测试" if network["mode"] == "local" else "公网发布"),
        "证书配置：" + str(cert_updates.get("mode", "dns")).upper()
        + " · " + ("、".join(cert_updates.get("domains") or []) or "未填写域名"),
    ]
    return network, cert_updates, "\n".join(summary)


def local_scheme(config=None):
    config = config if config is not None else read_network()
    if network_mode(config) == "local":
        return "http"
    if config.get("enabled") and str(config.get("protocol") or "").lower() == "https":
        return "https"
    return "http"


def local_url(config=None):
    return local_scheme(config) + "://127.0.0.1:" + str(service_port()) + "/"


def service_tls_active():
    """当前运行中的服务是否真的在跑 HTTPS，用于证书热加载提示。"""
    try:
        health = core.local_health()
        return bool((health.get("data") or {}).get("tls"))
    except Exception:
        return False


def resolve_host(host):
    if not host:
        return []
    results = queue.Queue(maxsize=1)

    def worker():
        try:
            results.put(socket.getaddrinfo(host, None))
        except Exception as exc:
            results.put(exc)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        infos = results.get(timeout=3)
    except queue.Empty:
        return []
    if isinstance(infos, Exception):
        return []
    values = []
    for info in infos:
        ip = info[4][0]
        if ip not in values:
            values.append(ip)
    return values


def fetch_public_ip():
    urls = (
        "http://ip.3322.net",
        "http://members.3322.org/dyndns/getip",
        "https://api.ipify.org",
        "https://ifconfig.me/ip",
    )
    for url in urls:
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "Tianshu-Manager/1.0"}
            )
            with urllib.request.urlopen(request, timeout=4) as response:
                text = response.read(128).decode("utf-8", "replace").strip()
            match = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", text)
            if match:
                return match.group(1)
        except Exception:
            continue
    return ""


def external_tcp_check(host, port, timeout=26):
    """使用第三方节点验证公网端口是否真的能从外网连上。"""
    result = {
        "state": "unavailable",
        "detail": "第三方检测服务不可用",
        "at": int(time.time()),
    }
    if not host:
        result.update(state="unconfigured", detail="未配置公网地址")
        return result
    try:
        api = (
            "https://check-host.net/check-tcp?host="
            + quote(str(host) + ":" + str(port), safe="")
            + "&max_nodes=2"
        )
        request = urllib.request.Request(
            api,
            headers={
                "Accept": "application/json",
                "User-Agent": "Tianshu-Manager/1.0",
            },
        )
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
        request_id = payload.get("request_id") or ""
        if not request_id:
            result["detail"] = "检测服务未返回任务编号"
            return result
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(5)
            url = "https://check-host.net/check-result/" + quote(request_id)
            request = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "Tianshu-Manager/1.0",
                },
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
            values = [item for item in (data or {}).values() if item]
            if not values:
                continue
            ok, failed, details = 0, 0, []
            for item in values:
                if isinstance(item, list) and item:
                    first = item[0]
                    if isinstance(first, dict) and "time" in first:
                        ok += 1
                        details.append(f"{float(first['time']):.2f}s")
                    else:
                        failed += 1
                        details.append(str(first)[:40])
            if ok or failed:
                if ok:
                    result.update(
                        state="ok",
                        detail=f"{ok}/{ok + failed} 个外部节点连接成功（{', '.join(details[:2])}）",
                    )
                else:
                    result.update(
                        state="fail",
                        detail="外部节点无法连接：" + (details[0] if details else "连接被拒绝"),
                    )
                return result
        result.update(state="pending", detail="外部检测超时，请稍后重试")
        return result
    except Exception as exc:
        result.update(
            state="unavailable", detail="第三方检测不可用：" + str(exc)[:80]
        )
        return result


def is_admin():
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def db_counts():
    def count(path, sql):
        try:
            with sqlite3.connect(path, timeout=2) as conn:
                return int(conn.execute(sql).fetchone()[0])
        except Exception:
            return -1

    def module_ai_count():
        try:
            from core.admin import query as admin_query

            return admin_query.count("core", "ai_usage")
        except Exception:
            return 0

    try:
        admin_count = 1 if admin_vault.status().get("configured") else 0
    except Exception:
        admin_count = 0
    return {
        "users": count(USER_DB, "SELECT COUNT(*) FROM users WHERE role != 'admin'"),
        "admins": admin_count,
        "sessions": count(USER_DB, "SELECT COUNT(*) FROM sessions"),
        "records": count(RECORD_DB, "SELECT COUNT(*) FROM records"),
        "logs": count(JOURNAL_DB, "SELECT COUNT(*) FROM logs"),
        "views": count(DB_PATH, "SELECT COUNT(*) FROM page_views"),
        "ai": module_ai_count(),
    }


def llm_configured():
    try:
        with sqlite3.connect(DB_PATH, timeout=2) as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'llm_config'"
            ).fetchone()
        if not row:
            return False
        return bool(json.loads(row[0]).get("api_key"))
    except Exception:
        return False


def task_registered():
    if os.name != "nt":
        return False
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"],
            capture_output=True,
            text=True,
            timeout=10,
            encoding=locale.getpreferredencoding(False),
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0
    except Exception:
        return False


_TASK_CACHE = {"at": 0.0, "value": None, "warming": False}
_TASK_CACHE_LOCK = threading.Lock()


def _refresh_task_cache() -> None:
    try:
        value = bool(task_registered())
    except Exception:
        value = False
    with _TASK_CACHE_LOCK:
        _TASK_CACHE["value"] = value
        _TASK_CACHE["at"] = time.time()
        _TASK_CACHE["warming"] = False


def warm_task_cache() -> None:
    """后台预热计划任务状态，避免界面线程同步调用 schtasks。"""
    now = time.time()
    with _TASK_CACHE_LOCK:
        if _TASK_CACHE["warming"]:
            return
        if _TASK_CACHE["value"] is not None and now - _TASK_CACHE["at"] <= 30:
            return
        _TASK_CACHE["warming"] = True
        _TASK_CACHE["at"] = now
    threading.Thread(target=_refresh_task_cache, daemon=True).start()


def task_registered_cached():
    """返回缓存的任务状态；首次尚未完成时返回 None，由调用方稍后重试。"""
    now = time.time()
    with _TASK_CACHE_LOCK:
        value = _TASK_CACHE["value"]
        stale = now - _TASK_CACHE["at"] > 30
    if stale:
        warm_task_cache()
    return value


def firewall_rule_exists(port, prefix="Tianshu Web"):
    """统一的防火墙规则检测：兼容历史命名。"""
    try:
        from core.network import firewall

        return firewall.rule_exists(port)
    except Exception:
        return False


def add_firewall_rule(port):
    if os.name != "nt":
        return False, "仅 Windows 支持自动放行防火墙。"
    if not is_admin():
        return False, "需要管理员权限。请右键「综合管理器.bat」以管理员身份运行。"
    try:
        from core.network import firewall

        result = firewall.apply([int(port)], confirm=True, actor="manager")
    except Exception as exc:
        return False, str(exc)
    message = str(result.get("message") or "").strip()
    if result.get("dry_run"):
        return False, message or "防火墙操作未执行。"
    if "失败" in message:
        return False, message
    return True, (
        message
        + "\n如果公网仍无法访问，请检查云服务器安全组是否也放行了该端口。"
    )


_CERT_TASK_CACHE = {"at": 0.0, "value": False}


def invalidate_cert_task_cache() -> None:
    """证书续期任务状态变化后，强制下次重新查询计划任务。"""
    _CERT_TASK_CACHE["at"] = 0.0


def cert_task_registered():
    now = time.time()
    if now - _CERT_TASK_CACHE["at"] > 30:
        # schtasks 在部分机器上会卡住十几秒，不能在界面线程里同步调用。
        _CERT_TASK_CACHE["at"] = now
        previous = bool(_CERT_TASK_CACHE["value"])

        def refresh():
            try:
                value = cert_renew.task_exists()
            except Exception:
                value = False
            _CERT_TASK_CACHE["value"] = bool(value)
            _CERT_TASK_CACHE["at"] = time.time()

        threading.Thread(target=refresh, daemon=True).start()
        return previous
    return _CERT_TASK_CACHE["value"]


def cert_auto_text():
    config = cert_renew.load_config()
    if not config.get("enabled"):
        return "自动续期：未启用（证书到期前需要手动更换）", "warn"
    mode = "阿里云 DNS-01" if config.get("mode") == "dns" else "HTTP-01"
    task = "计划任务已注册" if cert_task_registered() else "计划任务未注册"
    last = str(config.get("last_result") or "尚未运行")
    level = "ok" if cert_task_registered() else "warn"
    return "自动续期：已启用 · " + mode + " · " + task + " · " + last, level


def start_service_best():
    """优先通过开机自启任务启动，失败时回退到直接拉起进程。"""
    ok = False
    message = ""
    if os.name == "nt" and task_registered():
        try:
            subprocess.run(
                ["schtasks", "/Run", "/TN", TASK_NAME],
                capture_output=True,
                text=True,
                timeout=15,
                encoding=locale.getpreferredencoding(False),
                errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception:
            pass
        deadline = time.time() + 12
        while time.time() < deadline:
            try:
                if core.local_health()["ok"]:
                    ok, message = True, "服务已通过开机自启任务启动。"
                    break
            except Exception:
                pass
            time.sleep(0.5)
    if not ok:
        ok, message = core.start_service()
    return ok, message


def db_sizes():
    values = {}
    for name, path in (
        ("users.db", USER_DB),
        ("logs.db", DB_PATH),
        ("journal.db", JOURNAL_DB),
        ("tianshu.db", RECORD_DB),
        ("ai.db", AI_DB),
    ):
        try:
            values[name] = path.stat().st_size if path.exists() else 0
        except Exception:
            values[name] = 0
    return values


def build_environment(snapshot):
    missing = [name for name in REQUIRED_FILES if not (BASE_DIR / name).exists()]
    try:
        disk = shutil.disk_usage(BASE_DIR)
        disk_text = f"{disk.free / 1024 ** 3:.1f} GB 可用 / {disk.total / 1024 ** 3:.1f} GB"
    except Exception:
        disk_text = "—"
    admin = admin_vault.status()
    return {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "platform": platform.platform(),
        "base_dir": str(BASE_DIR),
        "missing_files": missing,
        "files_ok": not missing,
        "is_admin": is_admin(),
        "task_registered": task_registered(),
        "firewall_rule": firewall_rule_exists(service_port()),
        "admin": admin,
        "llm": llm_configured(),
        "counts": db_counts(),
        "db_sizes": db_sizes(),
        "disk": disk_text,
        "hostname": socket.gethostname(),
        "lan_ip": core.lan_ip(),
        "service_state": (snapshot or {}).get("state", "unknown"),
    }

