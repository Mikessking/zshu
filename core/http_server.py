#!/usr/bin/env python3
"""核心 HTTP 服务：路由分发、静态页面、认证 Cookie、TLS 与启动。

路由约定：
- /                     登录界面（未登录唯一入口；已登录 302 到 /me）
- /login                登录界面别名（与 / 行为一致）
- /me                   个人中心（普通用户登录后默认进入）
- /admin                管理端（仅管理员）
- /admin/network/<view> 公网/网关只读视图
- /m/<module_id>/...    业务模块前端
- /api/v1/...           平台与模块标准 API
- /api/...              旧地址兼容（由模块清单 legacy_api 与核心后端处理）
"""

import json
import ipaddress
import mimetypes
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from core import appconfig, bootstrap, config, openapi, ratelimit
from core.logging import store as platform_log
from core.modules import registry as module_registry
from core.admin import backend as admin_backend
from core.auth import service as auth_service
from core.auth import admin_sessions
from core.auth.errors import AuthError
from core.errors import ApiError, PayloadTooLarge
from core.network import public_access
from core.network import admin_view_slugs
from core.network.providers import tls as tls_provider
from core.notify import push as push_service
from core.personal import backend as personal_backend
from core.portal import backend as portal_backend
from core.sessions import store as sessions
from core.settings import store as settings

MAX_BODY = 128 * 1024
BEIJING_TZ = timezone(timedelta(hours=8))
# 统一错误码：所有状态码 >= 400 且未显式提供 code 的响应都会自动补齐。
ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "unprocessable_entity",
    426: "app_upgrade_required",
    429: "rate_limited",
    500: "internal_error",
    502: "upstream_error",
    503: "service_unavailable",
}
SECURE_PATH_EXACT = {
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/password",
    "/api/auth/me",
    "/api/v1/auth/password",
    "/api/casts",
    "/api/logs",
    "/api/ai/divination",
    "/api/ai/divination/quota",
    "/api/prompt-template",
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/logout",
    "/api/v1/auth/me",
    "/api/v1/auth/refresh",
    "/api/v1/me/preferences",
    "/api/v1/me/delete",
    "/api/v1/me/sessions",
    "/api/v1/me/sessions/revoke",
    "/api/v1/me/push",
    "/api/v1/me/push/register",
    "/api/auth/recovery",
    "/api/v1/auth/recovery",
}
STATIC_PAGES = {
    "/": ("core/portal/login.html", True),
    "/login": ("core/portal/login.html", True),
    "/me": ("core/personal/index.html", False),
    "/admin": ("core/admin/index.html", False),
    "/privacy": ("core/portal/legal/privacy.html", True),
    "/terms": ("core/portal/legal/terms.html", True),
    "/support": ("core/portal/legal/support.html", True),
    "/legal/legal.css": ("core/portal/legal/legal.css", True),
}
NETWORK_VIEWS = (
    "public",
    "gateway",
    "tls",
    "cert",
    "esa",
    "firewall",
    "dns",
)


def network_views():
    """以 core/network/manifest.json 为准，缺失时回退内置列表。"""
    return tuple(admin_view_slugs()) or NETWORK_VIEWS


_SINGLE_INSTANCE_HANDLE = None


def acquire_single_instance() -> bool:
    """Windows 命名互斥量：同一用户会话内只允许一个中枢服务实例。"""
    global _SINGLE_INSTANCE_HANDLE
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.CreateMutexW(None, False, config.SINGLE_INSTANCE_MUTEX)
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _SINGLE_INSTANCE_HANDLE = handle
        return True
    except Exception:
        return True


def monitor_is_running() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenMutexW.restype = ctypes.c_void_p
        kernel32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.OpenMutexW(0x00100000, False, config.MONITOR_MUTEX)
        if handle:
            kernel32.CloseHandle(handle)
            return True
        return False
    except Exception:
        return False


def launch_monitor() -> None:
    """服务启动后拉起综合管理器；自动化测试可用 MEIHUA_NO_MONITOR=1 关闭。"""
    if os.name != "nt" or os.environ.get("MEIHUA_NO_MONITOR") == "1":
        return
    if monitor_is_running():
        return
    script = config.BASE_DIR / "manager_gui.py"
    if not script.exists():
        script = config.BASE_DIR / "monitor.py"
    executable = sys.executable
    creationflags = subprocess.CREATE_NEW_CONSOLE
    if script.name == "manager_gui.py":
        pythonw = Path(executable).with_name("pythonw.exe")
        if pythonw.exists():
            executable = str(pythonw)
        creationflags = subprocess.CREATE_NO_WINDOW
    try:
        subprocess.Popen(
            [executable, str(script)],
            cwd=str(config.BASE_DIR),
            creationflags=creationflags,
        )
    except Exception as exc:
        print("监控管理台启动失败：" + str(exc))


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """限制并发请求数；同一端口自动识别 TLS ClientHello 与明文 HTTP。"""

    daemon_threads = True
    request_queue_size = 64
    tls_context = None
    started_at = time.time()

    def __init__(self, *args, max_workers: int = config.MAX_WORKERS, **kwargs):
        self._worker_slots = (
            threading.BoundedSemaphore(max_workers) if max_workers > 0 else None
        )
        super().__init__(*args, **kwargs)

    def get_request(self):
        sock, address = self.socket.accept()
        try:
            sock.settimeout(config.TLS_HANDSHAKE_TIMEOUT)
        except Exception:
            pass
        return sock, address

    def _negotiate(self, sock):
        if self.tls_context is None:
            return sock
        head = sock.recv(1, socket.MSG_PEEK)
        if not head:
            raise ConnectionError("客户端未发送数据")
        if head[0] == 0x16:  # TLS ClientHello
            return self.tls_context.wrap_socket(sock, server_side=True)
        return sock

    def process_request(self, request, client_address):
        if self._worker_slots is not None:
            self._worker_slots.acquire()
        try:
            super().process_request(request, client_address)
        except Exception:
            if self._worker_slots is not None:
                self._worker_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            request = self._negotiate(request)
            super().process_request_thread(request, client_address)
        except Exception:
            try:
                request.close()
            except Exception:
                pass
        finally:
            if self._worker_slots is not None:
                self._worker_slots.release()


class LogServer(SimpleHTTPRequestHandler):
    """平台唯一的 HTTP 处理器；业务逻辑全部下沉到核心后端与模块。"""

    timeout = 30
    SESSION_COOKIE = config.SESSION_COOKIE
    ADMIN_COOKIE = config.ADMIN_COOKIE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(config.BASE_DIR), **kwargs)

    # ------------------------------------------------------------ 基础响应
    def send_json(self, payload: dict, status: int = 200, headers=None) -> None:
        if (
            isinstance(payload, dict)
            and status >= 400
            and "code" not in payload
            and isinstance(payload.get("error"), str)
        ):
            payload = dict(payload)
            payload["code"] = ERROR_CODES.get(status, "error")
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers or []:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def read_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            raise ValueError("invalid body size")
        if length <= 0:
            raise ValueError("invalid body size")
        if length > MAX_BODY:
            raise PayloadTooLarge("请求内容过大")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            raise ValueError("invalid json")
        if not isinstance(data, dict):
            raise ValueError("invalid json")
        return data

    def read_json_body_optional(self) -> dict:
        """允许空请求体；用于退出登录等可带可选参数的接口。"""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            raise ValueError("invalid body size")
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise PayloadTooLarge("请求内容过大")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            raise ValueError("invalid json")
        if not isinstance(data, dict):
            raise ValueError("invalid json")
        return data

    def serve_file(self, path: Path, no_store: bool = False, status: int = 200) -> None:
        try:
            size = path.stat().st_size
            handle = path.open("rb")
        except OSError:
            self.send_error(404)
            return
        try:
            content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in (
                "application/javascript",
                "application/json",
                "image/svg+xml",
            ):
                content_type += "; charset=utf-8"
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            if no_store:
                self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                # 分块发送，避免把大文件整体读入内存。
                shutil.copyfileobj(handle, self.wfile, 64 * 1024)
        finally:
            try:
                handle.close()
            except OSError:
                pass

    def redirect_to(self, target: str, status: int = 302) -> None:
        self.send_response(status)
        self.send_header("Location", target)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()

    def send_denied(self, message: str = "管理端仅允许从服务器本机综合管理器打开") -> None:
        """中文提示必须放在响应体，不能放进 HTTP 状态行（latin-1 限制）。"""
        body = (
            "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<title>403 Forbidden</title></head><body><h1>403</h1><p>"
            + message
            + "</p><p><a href=\"/\">返回中枢</a></p></body></html>"
        ).encode("utf-8")
        self.send_response(403, "Forbidden")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # ------------------------------------------------------------ 会话与安全
    def cookie_token(self, name: str) -> str:
        raw = self.headers.get("Cookie", "")
        if not raw:
            return ""
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:
            return ""
        morsel = cookie.get(name)
        return morsel.value if morsel else ""

    def session_token(self) -> str:
        return self.cookie_token(self.SESSION_COOKIE)

    def admin_token(self) -> str:
        return self.cookie_token(self.ADMIN_COOKIE)

    def bearer_token(self) -> str:
        header = (self.headers.get("Authorization") or "").strip()
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return ""

    def front_user(self):
        """Cookie 与 Bearer Token 双认证：App 使用 Token，H5 使用 Cookie。"""
        token = self.bearer_token()
        if token:
            user = sessions.get_session_user(token, "front")
            if user:
                return user
        return sessions.get_session_user(self.session_token(), "front")

    def admin_user(self):
        user = admin_sessions.get_user(self.admin_token())
        return user if user and user.get("role") == "admin" else None

    def is_https(self) -> bool:
        if isinstance(getattr(self, "connection", None), ssl.SSLSocket):
            return True
        headers = getattr(self, "headers", None)
        if headers is None:
            return False
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        return (headers.get("X-Forwarded-Proto") or "").lower() == "https"

    def tls_active(self) -> bool:
        return isinstance(getattr(self, "connection", None), ssl.SSLSocket) or bool(
            getattr(self.server, "tls_context", None)
        )

    def listen_host(self) -> str:
        return str(self.server.server_address[0])

    def server_started_at(self) -> float:
        return float(getattr(self.server, "started_at", time.time()))

    def client_ip(self) -> str:
        peer = self.client_address[0]
        loopback = peer in ("127.0.0.1", "::1")
        # Cloudflare Tunnel（cloudflared）从本机连入时，CF-Connecting-IP 才是真实客户端；
        # 公网源站也可通过 ZSHU_TRUST_CLOUDFLARE=1 显式信任该头（需把源站限制为 Cloudflare IP）。
        trust_cf = loopback or os.environ.get("ZSHU_TRUST_CLOUDFLARE", "").lower() in (
            "1", "true", "yes", "on",
        )
        if trust_cf:
            forwarded = (self.headers.get("CF-Connecting-IP") or "").strip()
            if forwarded:
                try:
                    ipaddress.ip_address(forwarded)
                    return forwarded[:60]
                except ValueError:
                    pass
        if not loopback:
            return peer
        chain = [
            item.strip()
            for item in (self.headers.get("X-Forwarded-For") or "").split(",")
            if item.strip()
        ]
        fresh = chain[-1][:60] if chain else ""
        return fresh or peer

    def is_local_request(self) -> bool:
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        headers = self.headers
        if (headers.get("X-Forwarded-For") or "").strip():
            return False
        if (headers.get("CF-Connecting-IP") or "").strip():
            return False
        if (headers.get("X-Forwarded-Proto") or "").strip():
            return False
        return True

    def require_secure_channel(self) -> bool:
        if self.is_https() or self.is_local_request():
            return True
        self.send_json(
            {"ok": False, "error": "安全限制：请使用 HTTPS 访问后再登录或进行管理操作"},
            403,
        )
        return False

    def _app_version_guard(self) -> bool:
        """App 携带 X-App-Version 时校验最低版本；H5 不携带，不受影响。"""
        path = (urlparse(self.path).path or "/").rstrip("/") or "/"
        if not path.startswith("/api/v1/") or path in (
            "/api/v1/app/config",
            "/api/v1/openapi.json",
        ):
            return True
        version = (self.headers.get("X-App-Version") or "").strip()
        if not version or appconfig.is_supported(version):
            return True
        self.send_json(
            {
                "ok": False,
                "error": "客户端版本过低，请升级后继续使用",
                "code": "app_upgrade_required",
                "min_app_version": appconfig.MIN_APP_VERSION,
                "update_url": appconfig.UPDATE_URL,
            },
            426,
        )
        return False

    @staticmethod
    def make_cookie(name: str, token: str, secure: bool = False, max_age: int = None) -> str:
        # 普通用户 Cookie 7 天，管理端 Cookie 12 小时；两者不能共用同一个 TTL。
        age = sessions.SESSION_TTL if max_age is None else int(max_age)
        parts = [name + "=" + token, "HttpOnly", "SameSite=Lax", "Path=/", "Max-Age=" + str(age)]
        if secure:
            parts.append("Secure")
        return "; ".join(parts)

    @classmethod
    def session_cookie(cls, token: str, secure: bool = False) -> str:
        return cls.make_cookie(cls.SESSION_COOKIE, token, secure, sessions.SESSION_TTL)

    @classmethod
    def admin_cookie(cls, token: str, secure: bool = False) -> str:
        return cls.make_cookie(cls.ADMIN_COOKIE, token, secure, admin_sessions.SESSION_TTL)

    @staticmethod
    def clear_cookie(name: str, secure: bool = False) -> str:
        parts = [name + "=", "HttpOnly", "SameSite=Lax", "Path=/", "Max-Age=0"]
        if secure:
            parts.append("Secure")
        return "; ".join(parts)

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        if self.is_https():
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        super().end_headers()

    def redirect_to_https(self) -> bool:
        if not self.tls_active() or isinstance(getattr(self, "connection", None), ssl.SSLSocket):
            return False
        network = public_access.load_network_config()
        host = str(network.get("host") or "").strip().strip("[]")
        if host:
            if ":" in host:
                host = "[" + host + "]"
            try:
                public_port = int(network.get("port") or config.PORT)
            except (TypeError, ValueError):
                public_port = config.PORT
            if public_port != 443:
                host = host + ":" + str(public_port)
        else:
            raw = (self.headers.get("Host") or "").strip()
            host = raw if re.match(r"^[A-Za-z0-9._\-:\[\]]+$", raw) else "127.0.0.1:" + str(config.PORT)
        parsed = urlparse(self.path)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        path = re.sub(r"[\r\n]", "", path)
        self.send_response(308)
        self.send_header("Location", "https://" + host + path)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        return True

    # ------------------------------------------------------------ 路由
    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.end_headers()

    def do_HEAD(self) -> None:
        if self.redirect_to_https():
            return
        path = (urlparse(self.path).path.rstrip("/") or "/")
        if not self._app_version_guard():
            return
        if path == "/api/health":
            self.send_json({"ok": True})
            return
        if path == "/admin" and not self.require_secure_channel():
            return
        if path in STATIC_PAGES:
            if path == "/admin" and not self.admin_user():
                self.send_denied("管理端仅允许从服务器本机综合管理器打开")
                return
            if path in ("/", "/login") and self.front_user():
                self.redirect_to("/me")
                return
            if path == "/me" and not self.front_user():
                self.redirect_to("/")
                return
            page = config.BASE_DIR / STATIC_PAGES[path][0]
            self.serve_file(page, no_store=STATIC_PAGES[path][1])
            return
        if path.startswith("/admin/network/"):
            view = path[len("/admin/network/"):].strip("/")
            if view in network_views():
                if not self.admin_user():
                    self.send_denied("管理端仅允许从服务器本机综合管理器打开")
                    return
                self.serve_file(
                    config.BASE_DIR / "core/network/admin" / (view + ".html"),
                    no_store=True,
                )
                return
        if path.startswith("/m/"):
            parts = [item for item in path.split("/") if item]
            module_id = parts[1] if len(parts) > 1 else ""
            relative = "/".join(parts[2:]) or "index.html"
            if ".." in relative.split("/"):
                self.send_error(404)
                return
            if not self._module_guard(module_id, relative=relative):
                return
            target = module_registry.resolve_static(module_id, relative)
            if target is None and "." not in relative.rsplit("/", 1)[-1]:
                target = module_registry.resolve_static(module_id, relative + ".html")
            if target:
                self.serve_file(target, no_store=True)
                return
        self.send_error(404)

    def do_GET(self) -> None:
        if self.redirect_to_https():
            return
        parsed = urlparse(self.path)
        raw_path = parsed.path or "/"
        path = raw_path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        if not self._app_version_guard():
            return
        try:
            secure_api = (
                path in SECURE_PATH_EXACT
                or path.startswith("/api/v1/modules/")
                or path.startswith("/api/v1/me/")
                or path.startswith("/api/v1/auth/")
                or path.startswith("/api/v1/admin/")
                or path.startswith("/api/admin/")
            )
            if secure_api and not self.require_secure_channel():
                return
            # 管理端页面壳同样要求 HTTPS 或本机直连，避免外部明文访问。
            if path == "/admin" and not self.require_secure_channel():
                return
            if path in ("/center", "/center.html"):
                self.redirect_to("/me")
                return
            if path in ("/index.html",):
                self.redirect_to("/login")
                return
            if path in ("/admin.html",):
                self.redirect_to("/admin")
                return
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return

            if path == "/.well-known/apple-app-site-association":
                self.send_json(appconfig.apple_app_site_association())
                return
            if path == "/.well-known/assetlinks.json":
                self.send_json(appconfig.asset_links())
                return

            if path in ("/privacy", "/terms", "/support", "/legal/legal.css"):
                self.serve_file(config.BASE_DIR / STATIC_PAGES[path][0], no_store=True)
                return

            if path == "/api/health":
                self.send_json({
                    "ok": True,
                    "service": "tianshu-service",
                    "count": platform_log.count(),
                    "uptime": int(time.time() - self.server_started_at()),
                    "tls": self.tls_active(),
                    "scheme": "https" if self.tls_active() else "http",
                    "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                })
                return

            if path == "/api/v1/app/config":
                self.send_json(appconfig.payload())
                return

            if path == "/api/v1/openapi.json":
                self.send_json(openapi.spec())
                return

            if path == "/api/v1/modules":
                client = (query.get("client", ["web"])[0] or "web").lower()
                client = "app" if client == "app" else "web"
                preview = str(query.get("preview", ["0"])[0]).lower() in ("1", "true", "yes")
                front = self.front_user()
                admin = self.admin_user()
                if admin or (front and front.get("role") == "admin"):
                    role = "admin"
                elif front:
                    role = "user"
                else:
                    role = "guest"
                modules = module_registry.client_modules(client, role=role, preview=preview)
                self.send_json({
                    "ok": True,
                    "client": client,
                    "role": role,
                    "modules": [
                        {
                            "id": item["id"],
                            "name": item["name"],
                            "version": item["version"],
                            "description": item["description"],
                            "entry": item.get("client_entry") or item["entry"],
                            "api_prefix": item["api_prefix"],
                            "permissions": item["permissions"],
                            "requires_login": bool(item.get("requires_login")),
                            "locked": bool(item.get("locked")),
                            "admin_views": item["admin_views"],
                            "min_app_version": item["min_app_version"],
                        }
                        for item in modules
                    ],
                })
                return

            if path == "/api/v1/auth/me":
                personal_backend.me(self)
                return

            if path == "/api/v1/me/preferences":
                personal_backend.preferences(self, "GET")
                return

            if path == "/api/v1/me/sessions":
                personal_backend.sessions_list(self)
                return

            if path == "/api/v1/me/push":
                personal_backend.push_list(self)
                return

            if path.startswith("/api/v1/admin/"):
                if not self.require_secure_channel():
                    return
                mapped = "/api/admin/" + path[len("/api/v1/admin/"):]
                if admin_backend.handle_get(self, mapped, query):
                    return
                self.send_json({"ok": False, "error": "not found"}, 404)
                return

            if path.startswith("/api/v1/modules/"):
                module_id = path.split("/")[4] if len(path.split("/")) > 4 else ""
                admin_user = self.admin_user()
                self._dispatch_module(module_id, "GET", path, query, admin_user)
                return

            if path.startswith("/api/admin/"):
                if not self.require_secure_channel():
                    return
                if path.startswith("/api/admin/query") and not self.admin_user():
                    self.send_json({"ok": False, "error": "需要超管权限"}, 403)
                    return
                if admin_backend.handle_get(self, path, query):
                    return
                module_id = module_registry.find_legacy_handler(path)
                if module_id:
                    self._dispatch_module(module_id, "GET", path, query, self.admin_user())
                    return
                self.send_json({"ok": False, "error": "not found"}, 404)
                return

            if path.startswith("/api/"):
                if path in SECURE_PATH_EXACT and not self.require_secure_channel():
                    return
                if path == "/api/auth/me":
                    personal_backend.me(self)
                    return
                module_id = module_registry.find_legacy_handler(path)
                if module_id:
                    self._dispatch_module(module_id, "GET", path, query, self.admin_user())
                    return
                self.send_json({"ok": False, "error": "not found"}, 404)
                return

            if path in ("/", "/login"):
                if self.front_user():
                    self.redirect_to("/me")
                    return
                bootstrap.record_page_view(
                    self.client_ip(), self.headers.get("User-Agent", ""), path
                )
                self.serve_file(config.BASE_DIR / "core/portal/login.html", no_store=True)
                return

            if path == "/me":
                if not self.front_user():
                    self.redirect_to("/")
                    return
                self.serve_file(config.BASE_DIR / "core/personal/index.html", no_store=True)
                return

            if path == "/admin":
                ticket = str(query.get("ticket", [""])[0])
                if ticket:
                    if not self.is_local_request():
                        self.send_denied("管理端仅允许在服务器本机打开")
                        return
                    username = admin_sessions.consume_ticket(ticket)
                    if not username:
                        self.send_denied("登录票据无效或已过期，请从综合管理器重新打开")
                        return
                    token = admin_sessions.create_session(username)
                    self.send_response(302)
                    self.send_header("Location", "/admin")
                    self.send_header("Set-Cookie", self.admin_cookie(token, self.is_https()))
                    self.send_header("Content-Length", "0")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    return
                if not self.admin_user():
                    self.send_denied("管理端仅允许从服务器本机综合管理器打开")
                    return
                self.serve_file(config.BASE_DIR / "core/admin/index.html", no_store=True)
                return

            if path.startswith("/admin/network/"):
                view = path[len("/admin/network/"):].strip("/")
                if view in ("network.css", "network.js"):
                    if not self.admin_user():
                        self.send_denied("管理端仅允许从服务器本机综合管理器打开")
                        return
                    self.serve_file(config.NETWORK_DIR / "admin" / view, no_store=True)
                    return
                if view not in network_views():
                    self.send_error(404)
                    return
                if not self.admin_user():
                    self.send_denied("管理端仅允许从服务器本机综合管理器打开")
                    return
                self.serve_file(
                    config.BASE_DIR / "core/network/admin" / (view + ".html"),
                    no_store=True,
                )
                return

            if raw_path.startswith("/m/") and path.startswith("/m/"):
                self._serve_module_static(raw_path)
                return

            self.send_error(404)
        except Exception as exc:
            self._handle_error(exc, path)

    def do_POST(self) -> None:
        if self.redirect_to_https():
            return
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        if not self._app_version_guard():
            return
        try:
            secure_api = (
                path in SECURE_PATH_EXACT
                or path.startswith("/api/v1/modules/")
                or path.startswith("/api/v1/me/")
                or path.startswith("/api/v1/auth/")
                or path.startswith("/api/v1/admin/")
                or path.startswith("/api/admin/")
            )
            if secure_api and not self.require_secure_channel():
                return

            if path in ("/api/auth/register", "/api/v1/auth/register"):
                portal_backend.register(self)
                return
            if path in ("/api/auth/recovery", "/api/v1/auth/recovery"):
                portal_backend.recovery(self)
                return
            if path in ("/api/auth/login", "/api/v1/auth/login"):
                portal_backend.login(self, scope="front")
                return
            if path == "/api/v1/auth/refresh":
                portal_backend.refresh(self)
                return
            if path in ("/api/auth/logout", "/api/v1/auth/logout"):
                personal_backend.logout(self, scope="front")
                return
            if path in ("/api/auth/password", "/api/v1/auth/password"):
                personal_backend.password(self)
                return
            if path == "/api/v1/me/preferences":
                personal_backend.preferences(self, "POST")
                return
            if path == "/api/v1/me/sessions/revoke":
                personal_backend.revoke_session(self)
                return
            if path == "/api/v1/me/push/register":
                personal_backend.push_register(self)
                return
            if path == "/api/v1/me/delete":
                personal_backend.deregister(self)
                return

            if path.startswith("/api/v1/admin/"):
                if not self.require_secure_channel():
                    return
                mapped = "/api/admin/" + path[len("/api/v1/admin/"):]
                if admin_backend.handle_post(self, mapped):
                    return
                self.send_json({"ok": False, "error": "not found"}, 404)
                return

            if path == "/api/logs":
                user = self.front_user()
                if not user:
                    self.send_json({"ok": False, "error": "请先登录"}, 401)
                    return
                if not ratelimit.log_write_allowed(self.client_ip()):
                    self.send_json({"ok": False, "error": "日志写入过于频繁，请稍后再试"}, 429)
                    return
                self._handle_log_post()
                return

            if path.startswith("/api/admin/"):
                if not self.require_secure_channel():
                    return
                if admin_backend.handle_post(self, path):
                    return
                self.send_json({"ok": False, "error": "not found"}, 404)
                return

            if path.startswith("/api/v1/modules/"):
                module_id = path.split("/")[4] if len(path.split("/")) > 4 else ""
                self._dispatch_module(module_id, "POST", path, query, self.admin_user())
                return

            if path.startswith("/api/"):
                module_id = module_registry.find_legacy_handler(path)
                if module_id:
                    self._dispatch_module(module_id, "POST", path, query, self.admin_user())
                    return
                self.send_json({"ok": False, "error": "not found"}, 404)
                return

            self.send_json({"ok": False, "error": "not found"}, 404)
        except Exception as exc:
            self._handle_error(exc, path)

    def do_DELETE(self) -> None:
        if self.redirect_to_https():
            return
        path = urlparse(self.path).path.rstrip("/") or "/"
        if not self._app_version_guard():
            return
        try:
            if not self.require_secure_channel():
                return
            if admin_backend.handle_delete(self, path):
                return
            if path == "/api/v1/me/push/register":
                personal_backend.push_unregister(self)
                return
            if path.startswith("/api/v1/modules/"):
                module_id = path.split("/")[4] if len(path.split("/")) > 4 else ""
                self._dispatch_module(module_id, "DELETE", path, {}, self.admin_user())
                return
            if path.startswith("/api/"):
                module_id = module_registry.find_legacy_handler(path)
                if module_id:
                    self._dispatch_module(module_id, "DELETE", path, {}, self.admin_user())
                    return
            self.send_json({"ok": False, "error": "not found"}, 404)
        except Exception as exc:
            self._handle_error(exc, path)

    # ------------------------------------------------------------ 内部工具
    def _handle_error(self, exc: Exception, path: str) -> None:
        if isinstance(exc, PayloadTooLarge):
            self.send_json({"ok": False, "error": str(exc)}, 413)
            return
        if isinstance(exc, (AuthError, ApiError)):
            payload = {"ok": False, "error": exc.message}
            if getattr(exc, "code", ""):
                payload["code"] = exc.code
            self.send_json(payload, exc.status)
            return
        if isinstance(exc, ValueError):
            message = str(exc)
            if message == "invalid body size":
                message = "请求内容过大"
            elif message == "invalid json":
                message = "请求格式不正确"
            self.send_json({"ok": False, "error": message}, 400)
            return
        platform_log.write(
            "ERROR",
            "服务",
            "接口请求处理失败" if path.startswith("/api/") else "页面请求处理失败",
            path + " · " + str(exc)[:300],
        )
        if path.startswith("/api/"):
            self.send_json({"ok": False, "error": "服务器内部错误"}, 500)
        else:
            self.send_error(500, "Internal Server Error")

    def _module_guard(self, module_id: str, admin_user=None, relative=None) -> bool:
        """校验模块是否存在以及是否需要登录；返回 False 表示已写入响应。

        模块清单中的 permissions 是运行时的唯一权限来源：
        - 含 user 的模块必须持有普通用户或超管会话；
        - 未声明 permissions 的模块按公开模块处理。
        """
        module = module_registry.get_module(module_id)
        if module is None:
            if relative is None:
                self.send_json({"ok": False, "error": "模块不存在或加载失败"}, 404)
            else:
                self.send_error(404)
            return False
        permissions = {
            str(item).strip().lower()
            for item in (module.get("permissions") or [])
            if str(item).strip()
        }
        if not permissions:
            return True
        if admin_user or self.admin_user():
            return True
        if "user" in permissions and self.front_user():
            return True
        if "user" in permissions:
            if relative is not None:
                suffix = Path(relative).suffix.lower()
                if not suffix or suffix == ".html":
                    self.redirect_to("/")
                    return False
            self.send_json({"ok": False, "error": "请先登录"}, 401)
            return False
        if relative is not None:
            self.send_denied("需要管理员权限")
        else:
            self.send_json({"ok": False, "error": "需要管理员权限"}, 403)
        return False

    def _dispatch_module(self, module_id: str, method: str, path: str, query, admin_user) -> None:
        if not module_id:
            self.send_json({"ok": False, "error": "not found"}, 404)
            return
        if not self._module_guard(module_id, admin_user=admin_user):
            return
        backend = module_registry.load_backend(module_id)
        if backend is None:
            self.send_json({"ok": False, "error": "模块不存在或加载失败"}, 404)
            return
        try:
            handled = backend.handle(self, method, path, query, admin_user=admin_user)
        except (AuthError, ApiError, ValueError) as exc:
            self._handle_error(exc, path)
            return
        except Exception as exc:
            platform_log.write("ERROR", "模块", "模块接口异常", module_id + " · " + str(exc)[:300])
            self.send_json({"ok": False, "error": "模块接口异常"}, 500)
            return
        if not handled:
            self.send_json({"ok": False, "error": "not found"}, 404)

    def _serve_module_static(self, path: str) -> None:
        parts = [item for item in path.split("/") if item]
        if len(parts) < 2:
            self.send_error(404)
            return
        module_id = parts[1]
        relative = "/".join(parts[2:])
        if not relative:
            relative = "index.html"
        if ".." in relative.split("/"):
            self.send_error(404)
            return
        if not self._module_guard(module_id, relative=relative):
            return
        target = module_registry.resolve_static(module_id, relative)
        if target is None and "." not in relative.rsplit("/", 1)[-1]:
            target = module_registry.resolve_static(module_id, relative + ".html")
        if target is None:
            self.send_error(404)
            return
        self.serve_file(target, no_store=target.suffix.lower() in (".html", ".js", ".css"))

    def _handle_log_post(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                self.send_json({"ok": False, "error": "日志内容过大"}, 400)
                return
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self.send_json({"ok": False, "error": "日志格式不正确"}, 400)
            return

        entries = data.get("logs") if isinstance(data, dict) and isinstance(data.get("logs"), list) else [data]
        entries = entries[:50]
        now_ms = int(time.time() * 1000)
        received_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rows = []
        for item in entries:
            if not isinstance(item, dict):
                continue
            try:
                ts = int(item.get("t", now_ms))
            except (TypeError, ValueError):
                ts = now_ms
            if ts <= 0 or ts > now_ms + 86400000:
                ts = now_ms
            level = str(item.get("level", "INFO")).upper()[:10]
            if level not in ("INFO", "WARN", "ERROR"):
                level = "INFO"
            rows.append((
                ts,
                level,
                (str(item.get("tag") or "未分类"))[:40],
                (str(item.get("msg") or "(空消息)"))[:500],
                (str(item.get("detail") or ""))[:2000],
                (str(item.get("device") or ""))[:80],
                received_at,
            ))
        if not rows:
            self.send_json({"ok": False, "error": "没有有效日志"}, 400)
            return
        try:
            with platform_log.connect() as conn:
                conn.executemany(
                    "INSERT INTO logs (ts, level, tag, msg, detail, device, received_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    rows,
                )
                platform_log.trim(conn)
            self.send_json({"ok": True, "accepted": len(rows)})
        except Exception as exc:
            platform_log.write("ERROR", "日志", "日志写入失败", str(exc)[:300])
            self.send_json({"ok": False, "error": "日志写入失败"}, 500)


def certificate_watch(server) -> None:
    """监听「140证书」与 runtime/tls 变化，自动导入并热切换 TLS 上下文。"""
    last_signature = None
    last_host = ""
    last_fingerprint = ""
    last_check = time.time()
    while True:
        time.sleep(30)
        try:
            network = public_access.load_network_config()
            if not public_access.tls_enabled(network):
                continue
            host = str(network.get("host") or "")
            signature = tls_provider.source_signature(config.CERT_SOURCE_DIR)
            current_fingerprint = str(
                tls_provider.certificate_info(config.TLS_DIR).get("fingerprint") or ""
            )
            if last_signature is None:
                last_signature = signature
                last_host = host
                last_fingerprint = current_fingerprint
                continue
            if (
                signature == last_signature
                and host == last_host
                and current_fingerprint == last_fingerprint
                and time.time() - last_check < 600
            ):
                continue
            has_active = (config.TLS_DIR / tls_provider.CERT_FILE).exists() and (
                config.TLS_DIR / tls_provider.KEY_FILE
            ).exists()
            if not has_active:
                candidates = [
                    item
                    for item in tls_provider.collect_candidates(config.TLS_DIR, config.CERT_SOURCE_DIR)
                    if not item.get("self_signed")
                ]
                if not tls_provider.pick_best_candidate(candidates, host):
                    last_signature = signature
                    last_host = host
                    last_fingerprint = current_fingerprint
                    last_check = time.time()
                    continue
            info = tls_provider.ensure_certificate(
                config.TLS_DIR,
                tls_provider.collect_hosts(host),
                source_dir=config.CERT_SOURCE_DIR,
                host=host,
            )
            fingerprint = str(info.get("fingerprint") or "")
            if fingerprint and fingerprint != last_fingerprint:
                new_context = tls_provider.server_context(config.TLS_DIR)
                server.tls_context = new_context
                print("[证书] 已自动热更新：" + str(info.get("detail") or ""))
            last_signature = signature
            last_host = host
            last_fingerprint = fingerprint
            last_check = time.time()
        except Exception as exc:
            print("[证书] 自动检查失败：" + str(exc))


def maintenance_loop() -> None:
    """定期清理过期会话与 90 天前的访问/调用记录。"""
    while True:
        time.sleep(6 * 3600)
        try:
            sessions.prune_sessions()
            admin_sessions.prune()
            cutoff = int(time.time()) - 90 * 86400
            with settings.connect() as conn:
                conn.execute("DELETE FROM page_views WHERE ts < ?", (cutoff,))
        except Exception:
            pass


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    if not acquire_single_instance():
        print("中枢服务已在运行，已阻止重复启动。")
        print("请双击「综合管理器.bat」查看状态或停止服务。")
        sys.exit(1)

    migrated = bootstrap.init_platform()
    config.apply_saved_port()
    if migrated:
        for item in migrated:
            print("已迁移：" + item)
    auth_service.startup_admin_sync()
    cleared = sessions.clear_web_sessions()
    kept_app = sessions.count_app_sessions()
    admin_sessions.clear_all()
    if cleared or kept_app:
        print(
            "已清空 " + str(cleared) + " 个网页登录会话，保留 "
            + str(kept_app) + " 个 App 会话；网页端本次启动需重新登录。"
        )

    network = public_access.load_network_config()
    listen_host = config.HOST_ENV or (
        "127.0.0.1"
        if public_access.network_mode(network) == "local" or not network.get("enabled")
        else "0.0.0.0"
    )
    use_tls = public_access.tls_enabled(network)
    cert_info = None
    if use_tls:
        try:
            cert_info = public_access.ensure_tls_certificate(network.get("host", ""))
        except Exception as exc:
            sys.exit("启动失败：无法准备 HTTPS 证书（" + str(exc) + "）")

    try:
        server = BoundedThreadingHTTPServer((listen_host, config.PORT), LogServer)
        server.started_at = time.time()
    except OSError as exc:
        sys.exit("启动失败：无法监听 " + listen_host + ":" + str(config.PORT) + "（" + str(exc) + "）")

    if use_tls:
        try:
            server.tls_context = tls_provider.server_context(config.TLS_DIR)
        except Exception as exc:
            server.server_close()
            sys.exit("启动失败：无法启用 HTTPS（" + str(exc) + "）")
        threading.Thread(target=certificate_watch, args=(server,), daemon=True).start()

    threading.Thread(target=maintenance_loop, daemon=True).start()
    if push_service.start_worker():
        print("推送投递：已启用 relay（" + str(push_service.INTERVAL) + " 秒轮询）")
    else:
        print("推送投递：relay 未配置，消息只入队不发送")

    scheme = "https" if use_tls else "http"
    print("=" * 62)
    print("中枢 · 本地服务已启动")
    print("中枢入口：" + scheme + "://127.0.0.1:" + str(config.PORT) + "/")
    print("个人中心：" + scheme + "://127.0.0.1:" + str(config.PORT) + "/me")
    print("管理端：" + scheme + "://127.0.0.1:" + str(config.PORT) + "/admin")
    print("天枢模块：" + scheme + "://127.0.0.1:" + str(config.PORT) + "/m/tianshu/")
    if cert_info:
        print("HTTPS 证书：" + str(cert_info.get("detail") or "证书"))
    print("服务监听：" + listen_host + ":" + str(config.PORT) + "（" + scheme.upper() + "）")
    print("主数据库：" + str(config.DB_PATH))
    print("日志数据库：" + str(config.JOURNAL_DB_PATH))
    print("用户数据库：" + str(config.USER_DB_PATH))
    print("天枢数据库：" + str(config.TIANSHU_DB_PATH))
    print("公网配置库：" + str(config.NETWORK_DB_PATH))
    print("按 Ctrl+C 停止服务")
    print("=" * 62)

    threading.Timer(1.0, launch_monitor).start()
    print("公网入口：Python 服务直接监听（已取消 Nginx 与内置反向代理）")

    if "--open" in sys.argv:
        import webbrowser

        webbrowser.open(scheme + "://127.0.0.1:" + str(config.PORT) + "/")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止服务…")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
