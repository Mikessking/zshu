#!/usr/bin/env python3
"""管理端 API：总览、日志、用户、大模型、提示词、部署自检与只读网络状态。

公网/网关/证书/ESA 在本模块中只读；保存与应用接口固定返回 403，
修改入口只允许服务器本机的综合管理器。
"""

import platform
import secrets
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from core import config
from core.logging import store as platform_log
from core.modules import registry as module_registry
from core.admin import query as admin_query
from core.auth import vault as admin_vault
from core.errors import ApiError
from core.network import gateway, public_access
from core.network import store as network_store
from core.network.dns_tls import BEIJING_TZ, lan_ip
from core.network.dns_tls import test_network as run_network_test
from core.notify import push as push_service
from core.settings import store as settings
from core.sdk import llm as sdk_llm
from core.users import store as users

NETWORK_TEST_JOBS = {}
NETWORK_TEST_LOCK = threading.Lock()
NETWORK_TEST_MAX_RUNNING = 3
NETWORK_TEST_KEEP = 300


def _clean(value, limit: int) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    return text.replace("\x00", "").strip()[:limit]


def _admin(handler):
    user = handler.admin_user()
    if not user:
        handler.send_json({"ok": False, "error": "需要超管权限"}, 403)
        return None
    return user


def _module_enabled(module) -> bool:
    status = str(module.get("status") or "active")
    web = (module.get("clients") or {}).get("web") or {}
    return (
        status not in ("disabled", "deleted", "reserved")
        and web.get("enabled") is not False
    )


def _module_control_payload() -> dict:
    """大模块 + 可选子模块的启停状态，供中枢「模块控制」页使用。"""
    modules = []
    for module in module_registry.list_modules(include_disabled=True):
        path = Path(module.get("path") or "")
        if path.name == "_template":
            continue
        item = {
            "id": module["id"],
            "name": module["name"],
            "description": module.get("description", ""),
            "version": module.get("version", ""),
            "status": module.get("status", "active"),
            "enabled": _module_enabled(module),
            "entry": module.get("entry", ""),
            "submodules": [],
        }
        backend = module_registry.load_backend(
            module["id"], include_disabled=True
        )
        if backend and hasattr(backend, "admin_submodules"):
            try:
                submodules = backend.admin_submodules()
                if isinstance(submodules, list):
                    item["submodules"] = submodules
            except Exception:
                item["submodules"] = []
        modules.append(item)
    return {"ok": True, "modules": modules}


def _listen_port(handler):
    try:
        return int(handler.server.server_address[1])
    except Exception:
        return None


def _overview(handler) -> None:
    now = int(time.time())
    now_bj = datetime.now(BEIJING_TZ)
    today_start = int(now_bj.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    week_start = int((now_bj.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6)).timestamp())

    with users.connect() as conn:
        conn.row_factory = sqlite3.Row
        users_total = conn.execute("SELECT COUNT(*) FROM users WHERE role != 'admin'").fetchone()[0]
        # 超管已迁移到独立凭证库，用户库不再保存 role=admin 的行。
        try:
            admins_total = 1 if admin_vault.status().get("configured") else 0
        except Exception:
            admins_total = 0
        users_today = conn.execute(
            "SELECT COUNT(*) FROM users WHERE created_at >= ? AND role != 'admin'",
            (today_start,),
        ).fetchone()[0]
        sessions_active = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE expires_at > ?", (now,)
        ).fetchone()[0]
        recent_users = [
            dict(row)
            for row in conn.execute(
                "SELECT id, username, role, created_at, last_login_at, algorithm, iterations "
                "FROM users ORDER BY id DESC LIMIT 8"
            ).fetchall()
        ]

    with platform_log.connect() as conn:
        logs_total = conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
        logs_error = conn.execute("SELECT COUNT(*) FROM logs WHERE level = 'ERROR'").fetchone()[0]
        logs_warn = conn.execute("SELECT COUNT(*) FROM logs WHERE level = 'WARN'").fetchone()[0]

    with settings.connect() as conn:
        conn.row_factory = sqlite3.Row
        views_total = conn.execute("SELECT COUNT(*) FROM page_views").fetchone()[0]
        views_today = conn.execute(
            "SELECT COUNT(*) FROM page_views WHERE ts >= ?", (today_start,)
        ).fetchone()[0]
        visitors_today = conn.execute(
            "SELECT COUNT(DISTINCT ip || '|' || user_agent) FROM page_views WHERE ts >= ?",
            (today_start,),
        ).fetchone()[0]
        recent_visits = [
            dict(row)
            for row in conn.execute(
                "SELECT ts, path, ip, device FROM page_views ORDER BY id DESC LIMIT 10"
            ).fetchall()
        ]
        daily_rows = conn.execute(
            "SELECT date(ts, 'unixepoch', '+8 hours') AS day, COUNT(*) AS count "
            "FROM page_views WHERE ts >= ? GROUP BY day",
            (week_start,),
        ).fetchall()

    view_counts = {row["day"]: row["count"] for row in daily_rows}
    daily_views = []
    base_day = now_bj.date()
    for offset in range(6, -1, -1):
        day = (base_day - timedelta(days=offset)).isoformat()
        daily_views.append({"date": day, "count": view_counts.get(day, 0)})

    for user in recent_users:
        # 网页管理端不返回任何口令字段，包括哈希前缀。
        user.pop("password_hash", None)

    handler.send_json({
        "ok": True,
        "overview": {
            "users_total": users_total,
            "admins_total": admins_total,
            "users_today": users_today,
            "sessions_active": sessions_active,
            "logs_total": logs_total,
            "logs_error": logs_error,
            "logs_warn": logs_warn,
            "log_limit": config.MAX_LOG_ROWS,
            "views_total": views_total,
            "views_today": views_today,
            "visitors_today": visitors_today,
            "uptime_seconds": int(time.time() - handler.server_started_at()),
            "server_time": now_bj.isoformat(timespec="seconds"),
            "logs_db_size": config.DB_PATH.stat().st_size if config.DB_PATH.exists() else 0,
            "journal_db_size": (
                config.JOURNAL_DB_PATH.stat().st_size if config.JOURNAL_DB_PATH.exists() else 0
            ),
            "users_db_size": (
                config.USER_DB_PATH.stat().st_size if config.USER_DB_PATH.exists() else 0
            ),
        },
        "daily_views": daily_views,
        "recent_users": recent_users,
        "recent_visits": recent_visits,
    })


def _deploy_check(handler) -> None:
    network = public_access.load_network_config()
    llm = settings.load_llm_config()
    key = llm.get("api_key") or ""
    now = int(time.time())

    with users.connect() as conn:
        sessions_active = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE expires_at > ?", (now,)
        ).fetchone()[0]
        users_total = conn.execute("SELECT COUNT(*) FROM users WHERE role != 'admin'").fetchone()[0]
    with platform_log.connect() as conn:
        logs_total = conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
        logs_error = conn.execute("SELECT COUNT(*) FROM logs WHERE level = 'ERROR'").fetchone()[0]
    try:
        ai_usage_today = admin_query.count(
            "core",
            "ai_usage",
            {"day": datetime.now(BEIJING_TZ).strftime("%Y-%m-%d"), "ok": 1},
        )
    except Exception:
        ai_usage_today = 0

    def dir_writable(path: Path) -> bool:
        try:
            with tempfile.NamedTemporaryFile(dir=str(path.parent), prefix=".write_probe_", delete=True):
                pass
            return True
        except Exception:
            return False

    db_writable = (
        dir_writable(config.DB_PATH)
        and dir_writable(config.JOURNAL_DB_PATH)
        and dir_writable(config.USER_DB_PATH)
        and dir_writable(config.ADMIN_DB_PATH)
        and dir_writable(config.NETWORK_DB_PATH)
        and dir_writable(config.AI_DB_PATH)
    )
    forwarded_proto = (handler.headers.get("X-Forwarded-Proto") or "").lower()
    https = handler.is_https()
    listen = public_access.listen_info(
        network, handler.listen_host(), handler.tls_active(), _listen_port(handler)
    )
    host_exposed = listen["direct"]
    local_mode = public_access.network_mode(network) == "local"
    direct_mode = bool(network.get("enabled")) and not config.HOST_ENV and not local_mode
    http_direct = direct_mode and str(network.get("protocol", "")).lower() == "http"
    cert = public_access.certificate_status(network, tls_active=handler.tls_active())
    vault = admin_vault.status()
    disk = shutil.disk_usage(config.BASE_DIR)
    public_url = public_access.build_public_url(network)

    warnings = []
    if local_mode:
        warnings.append("当前为本地测试模式：仅监听 127.0.0.1，公网无法访问；需要发布时请在综合管理器切换到公网模式。")
    if http_direct and host_exposed:
        warnings.append("当前为 HTTP 公网直连。登录、注册、AI 解卦与后台管理已被服务端拒绝；请改用 HTTPS。")
    elif direct_mode and not host_exposed:
        warnings.append("公网配置已保存，重启服务后将监听 0.0.0.0 并启用 " + str(network.get("protocol", "http")).upper() + "。")
    if (
        direct_mode
        and str(network.get("protocol", "")).lower() == "https"
        and host_exposed
        and cert.get("available")
        and cert.get("self_signed")
    ):
        warnings.append("当前正在使用备用自签名证书：浏览器会提示证书不受信任。")
    if not https and not local_mode:
        warnings.append("当前访问未启用 HTTPS。服务端已拒绝非本机的明文登录、注册、AI 解卦与后台管理请求。")
    if not vault.get("configured"):
        warnings.append(vault.get("error") or "超管账户尚未初始化，请在综合管理器「部署与账户」中设置。")
    if not key:
        warnings.append("尚未配置大模型 API Key，用户端 AI 解卦不可用。")

    checks = [
        {
            "name": "超管凭证",
            "ok": bool(vault.get("configured")),
            "detail": (
                vault.get("username", "") + " · " + vault.get("protection", "")
                if vault.get("configured")
                else (vault.get("error") or "未初始化")
            ),
        },
        {
            "name": "访问协议",
            "ok": https,
            "detail": (
                "HTTPS · 内置 TLS"
                if handler.tls_active()
                else ("HTTPS" if https else "HTTP（非本机登录与后台管理已被拒绝）")
            ),
        },
        {
            "name": "服务监听",
            "ok": (direct_mode and host_exposed) or (not direct_mode and not host_exposed) or bool(config.HOST_ENV),
            "detail": handler.listen_host() + ":" + str(config.PORT)
            + ((" · HTTPS 直连" if handler.tls_active() else " · HTTP 直连") if host_exposed else " · 仅本机")
            + (" · 环境变量强制指定" if config.HOST_ENV else ""),
        },
        {
            "name": "大模型 API",
            "ok": bool(key),
            "detail": ("Key ****" + key[-4:]) if key else "未配置",
        },
        {
            "name": "数据库可写",
            "ok": db_writable,
            "detail": str(config.DB_PATH.parent) if db_writable else "数据目录不可写",
        },
    ]
    if cert.get("wanted") or cert.get("available"):
        not_after = int(cert.get("not_after") or 0)
        expires = (
            datetime.fromtimestamp(not_after, BEIJING_TZ).strftime("%Y-%m-%d")
            if not_after else "未知"
        )
        checks.insert(3, {
            "name": "TLS 证书",
            "ok": bool(cert.get("available")) and bool(cert.get("host_covered")) and not_after > time.time(),
            "detail": (cert.get("detail") or "证书") + " · 有效期至 " + expires,
        })

    handler.send_json({
        "ok": True,
        "environment": {
            "os": platform.platform(),
            "python": sys.version.split()[0],
            "host": handler.listen_host(),
            "listen_host": handler.listen_host(),
            "listen_mode": listen["mode"],
            "listen_scheme": listen["scheme"],
            "port": config.PORT,
            "base_dir": str(config.BASE_DIR),
            "logs_db": str(config.DB_PATH),
            "journal_db": str(config.JOURNAL_DB_PATH),
            "users_db": str(config.USER_DB_PATH),
            "records_db": str(config.TIANSHU_DB_PATH),
            "ai_db": str(config.AI_DB_PATH),
            "logs_db_size": config.DB_PATH.stat().st_size if config.DB_PATH.exists() else 0,
            "journal_db_size": config.JOURNAL_DB_PATH.stat().st_size if config.JOURNAL_DB_PATH.exists() else 0,
            "log_max_rows": config.MAX_LOG_ROWS,
            "users_db_size": config.USER_DB_PATH.stat().st_size if config.USER_DB_PATH.exists() else 0,
            "timezone": "Asia/Shanghai (UTC+8)",
            "server_time": datetime.now(BEIJING_TZ).isoformat(timespec="seconds"),
            "uptime_seconds": int(time.time() - handler.server_started_at()),
            "disk_total": disk.total,
            "disk_free": disk.free,
        },
        "security": {
            "https": https,
            "forwarded_proto": forwarded_proto,
            "host_exposed": host_exposed,
            "direct_mode": direct_mode,
            "listen_direct": host_exposed,
            "needs_restart": listen["needs_restart"],
            "tls": handler.tls_active(),
            "tls_self_signed": bool(cert.get("self_signed")),
            "tls_wanted": bool(cert.get("wanted")),
            "api_key_configured": bool(key),
            "api_key_hint": ("****" + key[-4:]) if key else "",
            "llm_provider": llm.get("provider", ""),
            "llm_model": llm.get("model", ""),
            "prompt_customized": settings.load_setting("ai_prompt_template") is not None,
            "superadmin_configured": bool(vault.get("configured")),
            "superadmin_username": vault.get("username", ""),
            "sessions_active": sessions_active,
            "users_total": users_total,
            "logs_total": logs_total,
            "logs_error": logs_error,
            "ai_usage_today": ai_usage_today,
            "db_writable": db_writable,
        },
        "network": network,
        "listen": listen,
        "public_url": public_url,
        "superadmin_user": vault.get("username", ""),
        "superadmin_configured": bool(vault.get("configured")),
        "warnings": warnings,
        "checks": checks,
    })


def _users(handler, query) -> None:
    keyword = _clean(query.get("q", [""])[0], 40)
    try:
        limit = int(query.get("limit", ["20"])[0])
    except (TypeError, ValueError):
        limit = 20
    try:
        offset = int(query.get("offset", ["0"])[0])
    except (TypeError, ValueError):
        offset = 0
    limit = max(1, min(limit, 100))
    offset = max(0, min(offset, 1000000))

    where, params = "", []
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where = " WHERE username LIKE ? ESCAPE '\\'"
        params.append("%" + escaped + "%")

    with users.connect() as conn:
        conn.row_factory = sqlite3.Row
        total = conn.execute("SELECT COUNT(*) FROM users" + where, params).fetchone()[0]
        rows = conn.execute(
            "SELECT id, username, role, created_at, last_login_at, algorithm, "
            "iterations, ai_daily_limit, banned, banned_at "
            "FROM users" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()

    result = []
    for row in rows:
        item = dict(row)
        # 安全规则：网页管理端永不返回 password_hash/password_enc/password_plain。
        item.pop("password_hash", None)
        result.append(item)
    handler.send_json({
        "ok": True,
        "users": result,
        "total": int(total or 0),
        "limit": limit,
        "offset": offset,
    })


def _network_status(handler) -> None:
    network = public_access.load_network_config()
    listen = public_access.listen_info(
        network, handler.listen_host(), handler.tls_active(), _listen_port(handler)
    )
    gateway_status = gateway.overview(detail=False)
    handler.send_json({
        "ok": True,
        "read_only": True,
        "config": network,
        "listen": listen,
        "tls": public_access.certificate_status(network, tls_active=handler.tls_active()),
        "public_url": public_access.build_public_url(network),
        "entry": gateway_status["entry"],
        "entry_label": gateway_status["entry_label"],
        "gateway": gateway_status,
        "local": {
            "ip": lan_ip(),
            "port": listen["port"],
            "scheme": listen["scheme"],
            "front_url": listen["scheme"] + "://" + lan_ip() + ":" + str(listen["port"]) + "/",
            "admin_url": listen["scheme"] + "://" + lan_ip() + ":" + str(listen["port"]) + "/admin",
        },
        "audit": network_store.list_audit(20),
    })


def _start_network_test(handler) -> None:
    data = handler.read_json_body()
    network = public_access.normalize_network_config(data)
    job_id = secrets.token_urlsafe(12)
    now = time.time()
    with NETWORK_TEST_LOCK:
        for key, job in list(NETWORK_TEST_JOBS.items()):
            if now - job.get("started", now) > NETWORK_TEST_KEEP:
                NETWORK_TEST_JOBS.pop(key, None)
        running = sum(1 for job in NETWORK_TEST_JOBS.values() if job.get("status") == "running")
        if running >= NETWORK_TEST_MAX_RUNNING:
            raise ApiError("已有多个连通性测试在运行，请稍后再试", 429)
        NETWORK_TEST_JOBS[job_id] = {"status": "running", "started": now, "result": None}

    listen_host = handler.listen_host()
    tls_active = handler.tls_active()

    def worker() -> None:
        tested_at = datetime.now(BEIJING_TZ).isoformat(timespec="seconds")
        try:
            public_url, checks = run_network_test(network, listen_host, tls_active)
            result = {"ok": True, "public_url": public_url, "checks": checks, "tested_at": tested_at}
        except Exception as exc:
            result = {"ok": False, "error": str(exc), "checks": [], "tested_at": tested_at}
        with NETWORK_TEST_LOCK:
            job = NETWORK_TEST_JOBS.get(job_id)
            if job is not None:
                job["status"] = "done"
                job["result"] = result
                job["finished"] = time.time()

    threading.Thread(target=worker, daemon=True).start()
    handler.send_json({"ok": True, "job_id": job_id, "status": "running"}, 202)


def handle_get(handler, path: str, query) -> bool:
    """处理管理端 GET；返回 False 表示路径不属于管理端。"""
    normalized = path.rstrip("/") or "/"

    if normalized == "/api/admin/auth/me":
        user = handler.admin_user()
        if user and user.get("role") == "admin":
            handler.send_json({"ok": True, "user": user})
        else:
            handler.send_json({"ok": False, "error": "未登录"}, 401)
        return True

    if normalized == "/api/admin/lifecycle":
        if not _admin(handler):
            return True
        handler.send_json({
            "ok": True,
            "enabled": False,
            "fixed": True,
            "mode": "tray",
            "note": "关闭窗口固定最小化到托盘；右键托盘图标彻底退出。",
        })
        return True

    admin_gets = {
        "/api/admin/overview": _overview,
        "/api/admin/deploy/check": _deploy_check,
        "/api/admin/network": _network_status,
        "/api/admin/llm/config": lambda h: h.send_json({"ok": True, "config": settings.llm_config_response()}),
        "/api/admin/prompt": lambda h: h.send_json({
            "ok": True,
            "template": settings.load_prompt_template(),
            "default": settings.DEFAULT_PROMPT_TEMPLATE,
            "placeholders": settings.PROMPT_PLACEHOLDER_GUIDE,
        }),
        "/api/admin/modules": lambda h: h.send_json({"ok": True, "modules": module_registry.admin_views()}),
        "/api/admin/module-control": lambda h: h.send_json(_module_control_payload()),
        "/api/admin/query/views": lambda h: h.send_json({"ok": True, "views": admin_query.list_views()}),
    }
    if normalized in admin_gets:
        if not _admin(handler):
            return True
        admin_gets[normalized](handler)
        return True

    if normalized == "/api/admin/users":
        if not _admin(handler):
            return True
        _users(handler, query)
        return True

    if normalized == "/api/admin/push/status":
        if not _admin(handler):
            return True
        handler.send_json({
            "ok": True,
            "configured": push_service.is_configured(),
            "outbox": push_service.outbox_stats(),
            "interval": push_service.INTERVAL,
            "max_attempts": push_service.MAX_ATTEMPTS,
        })
        return True

    if normalized == "/api/admin/recovery":
        if not _admin(handler):
            return True
        status = _clean(query.get("status", ["pending"])[0], 20)
        try:
            limit = int(query.get("limit", ["50"])[0])
        except (TypeError, ValueError):
            limit = 50
        handler.send_json({
            "ok": True,
            "requests": users.list_recovery_requests(status, limit),
        })
        return True

    if normalized == "/api/admin/network/cert":
        if not _admin(handler):
            return True
        from core.network.providers import cert_renew

        try:
            status_text = cert_renew.status_text()
        except Exception as exc:
            status_text = "读取失败：" + str(exc)
        raw = cert_renew.load_config()
        config = {
            "enabled": bool(raw.get("enabled")),
            "mode": raw.get("mode", ""),
            "domains": raw.get("domains") or [],
            "renew_days": raw.get("renew_days", 0),
            "region": raw.get("region", ""),
            "last_run": raw.get("last_run", 0),
            "last_result": raw.get("last_result", ""),
            "last_success": raw.get("last_success", 0),
            "key_configured": bool(raw.get("aliyun_key_id") and raw.get("aliyun_secret_enc")),
        }
        handler.send_json({"ok": True, "read_only": True, "status": status_text, "config": config})
        return True

    if normalized == "/api/admin/network/esa":
        if not _admin(handler):
            return True
        from core.network.providers import esa

        config = esa.load_config()
        handler.send_json({
            "ok": True,
            "read_only": True,
            "config": {
                "site_id": config.get("site_id", ""),
                "last_purge": config.get("last_purge", 0),
                "last_type": config.get("last_type", ""),
                "last_task_id": config.get("last_task_id", ""),
                "last_result": config.get("last_result", ""),
            },
        })
        return True

    if normalized == "/api/admin/network/firewall":
        if not _admin(handler):
            return True
        from core.network import firewall

        handler.send_json({"ok": True, "read_only": True, "dry_run": True, "items": firewall.plan()})
        return True

    if normalized == "/api/admin/network/dns":
        if not _admin(handler):
            return True
        from core.network import dns_tls

        network = public_access.load_network_config()
        host = str(network.get("host") or "")
        port = int(network.get("port") or config.PORT)
        checks = [dns_tls.dns_check(host, port), dns_tls.port_open(host or "127.0.0.1", port)]
        if public_access.tls_enabled(network):
            checks.append(dns_tls.certificate_expiry(network, handler.tls_active()))
        handler.send_json({
            "ok": True,
            "read_only": True,
            "host": host,
            "port": port,
            "checks": checks,
        })
        return True

    if normalized == "/api/admin/logs":
        if not _admin(handler):
            return True
        try:
            limit = int(query.get("limit", ["300"])[0])
        except (TypeError, ValueError):
            limit = 300
        handler.send_json({"ok": True, **platform_log.query(query.get("level", [""])[0], limit)})
        return True

    if normalized == "/api/admin/network/test/result":
        if not _admin(handler):
            return True
        job_id = query.get("job_id", [""])[0]
        with NETWORK_TEST_LOCK:
            job = dict(NETWORK_TEST_JOBS.get(job_id) or {})
        if not job:
            handler.send_json({"ok": False, "error": "测试任务不存在或已过期"}, 404)
            return True
        handler.send_json({
            "ok": True,
            "status": job.get("status", "unknown"),
            "result": job.get("result"),
        })
        return True

    if normalized == "/api/admin/query":
        if not _admin(handler):
            return True
        filters = {}
        for key in query:
            if key in ("module", "view", "page", "page_size", "order", "fields"):
                continue
            filters[key] = query.get(key, [""])[0]
        user = handler.admin_user() or {}
        handler.send_json(admin_query.run_query(
            query.get("module", ["core"])[0],
            query.get("view", [""])[0],
            page=query.get("page", ["1"])[0],
            page_size=query.get("page_size", ["20"])[0],
            order=query.get("order", ["desc"])[0],
            fields=query.get("fields", [""])[0],
            filters=filters,
            actor=user.get("username", ""),
        ))
        return True

    return False


def handle_post(handler, path: str) -> bool:
    """处理管理端 POST；返回 False 表示路径不属于管理端。"""
    normalized = path.rstrip("/") or "/"

    if normalized in ("/api/admin/auth/login", "/api/admin/auth/enter"):
        handler.send_json(
            {
                "ok": False,
                "error": "管理端取消了网页直接登录，请在服务器本机综合管理器点击「打开管理端」进入",
            },
            403,
        )
        return True

    if normalized == "/api/admin/auth/logout":
        from core.auth import admin_sessions

        admin_sessions.logout(handler.admin_token())
        handler.send_json(
            {"ok": True},
            headers=[("Set-Cookie", handler.clear_cookie(handler.ADMIN_COOKIE, handler.is_https()))],
        )
        return True

    if normalized == "/api/admin/lifecycle":
        if not _admin(handler):
            return True
        handler.send_json(
            {
                "ok": False,
                "enabled": False,
                "fixed": True,
                "error": "该规则已固定：关闭窗口最小化到托盘，右键托盘图标彻底退出，不能通过接口修改。",
            },
            403,
        )
        return True

    if normalized == "/api/admin/llm/config":
        if not _admin(handler):
            return True
        data = handler.read_json_body()
        existing = settings.load_llm_config()
        payload = dict(data)
        if not settings.clean_api_key(payload.get("api_key")):
            # 管理端不再回显完整 Key：留空表示保留已保存的 Key。
            if data.get("clear_api_key") is True:
                payload["api_key"] = ""
            elif existing.get("api_key"):
                payload["api_key"] = existing["api_key"]
        llm = settings.normalize_llm_config(payload)
        settings.save_llm_config(llm)
        platform_log.write("INFO", "大模型", "API 配置已保存", llm["provider"] + " · " + llm["model"])
        handler.send_json({"ok": True, "config": settings.llm_config_response()})
        return True

    if normalized == "/api/admin/llm/test":
        if not _admin(handler):
            return True
        data = handler.read_json_body()
        saved = settings.load_llm_config()
        merged = dict(saved)
        for key in ("provider", "base_url", "model", "api_key"):
            if key not in data:
                continue
            if key == "api_key" and not settings.clean_api_key(data.get(key)):
                continue  # 空值表示沿用已保存的 Key
            merged[key] = data.get(key)
        if not settings.clean_api_key(merged.get("api_key")):
            raise ValueError("请先填写 API Key")
        llm = settings.normalize_llm_config(merged)
        prompt = _clean(data.get("prompt"), 4000)
        if not prompt:
            raise ValueError("请输入测试提示词")
        try:
            content, latency = sdk_llm.call_llm(llm, prompt)
        except ValueError as exc:
            platform_log.write("WARN", "大模型", "API 调用失败", llm["provider"] + " · " + str(exc))
            handler.send_json({"ok": False, "error": str(exc)}, 502)
            return True
        platform_log.write("INFO", "大模型", "API 调用成功", llm["provider"] + " · " + str(latency) + " ms")
        handler.send_json({
            "ok": True,
            "provider": llm["provider"],
            "model": llm["model"],
            "content": content,
            "latency_ms": latency,
        })
        return True

    if normalized == "/api/admin/prompt":
        if not _admin(handler):
            return True
        data = handler.read_json_body()
        if data.get("reset") is True:
            template = settings.reset_prompt_template()
            platform_log.write("INFO", "提示词", "已恢复默认问卦提示词", "")
        else:
            template = settings.save_prompt_template(
                data.get("template") if isinstance(data.get("template"), str) else ""
            )
            platform_log.write("INFO", "提示词", "问卦提示词已更新", "长度 " + str(len(template)) + " 字符")
        handler.send_json({
            "ok": True,
            "template": template,
            "default": settings.DEFAULT_PROMPT_TEMPLATE,
            "placeholders": settings.PROMPT_PLACEHOLDER_GUIDE,
        })
        return True

    if normalized == "/api/admin/network":
        handler.send_json(
            {"ok": False, "error": "公网配置为只读：请在服务器本机打开「天枢 · 综合管理器 → 网络与公网」修改"},
            403,
        )
        return True

    if normalized == "/api/admin/network/test":
        if not _admin(handler):
            return True
        _start_network_test(handler)
        return True

    if normalized == "/api/admin/users/reset-password":
        admin_user = _admin(handler)
        if not admin_user:
            return True
        data = handler.read_json_body()
        try:
            user_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            raise ValueError("用户 ID 不正确")
        username, temporary = users.reset_user_password(user_id)
        platform_log.write("INFO", "账户管理", "重置用户密码", "操作者：" + admin_user["username"] + " · 目标：" + username)
        handler.send_json({"ok": True, "username": username, "password": temporary})
        return True

    if normalized == "/api/admin/push/test":
        admin_user = _admin(handler)
        if not admin_user:
            return True
        data = handler.read_json_body()
        username = str(data.get("username") or "").strip()
        target = users.get_user_by_username(username) if username else None
        if not target:
            handler.send_json({"ok": False, "error": "用户不存在"}, 404)
            return True
        try:
            message_id = push_service.enqueue(
                int(target["id"]),
                data.get("title") or "天枢通知",
                data.get("body") or "这是一条测试推送",
                data.get("data") if isinstance(data.get("data"), dict) else {},
            )
        except ValueError as exc:
            handler.send_json({"ok": False, "error": str(exc)}, 400)
            return True
        delivery = push_service.deliver_pending()
        platform_log.write(
            "INFO", "推送", "管理端发送测试推送",
            "操作者：" + admin_user["username"] + " · 目标：" + target["username"],
        )
        handler.send_json({
            "ok": True,
            "message_id": message_id,
            "queued": 1,
            "delivered": delivery.get("delivered", 0),
            "provider_configured": delivery.get("configured", False),
        })
        return True

    if normalized == "/api/admin/recovery/resolve":
        admin_user = _admin(handler)
        if not admin_user:
            return True
        data = handler.read_json_body()
        try:
            request_id = int(data.get("request_id"))
        except (TypeError, ValueError):
            raise ValueError("找回申请 ID 不正确")
        action = str(data.get("action") or "").strip().lower()
        if action == "reject":
            result = users.resolve_recovery_request(
                request_id, "rejected", admin_user["username"]
            )
            platform_log.write(
                "INFO", "账户管理", "拒绝账号找回申请",
                "操作者：" + admin_user["username"] + " · 申请 #" + str(request_id),
            )
            handler.send_json({"ok": True, "request": result})
            return True
        if action != "reset":
            raise ValueError("请选择处理方式：reset 或 reject")
        request = users.get_recovery_request(request_id)
        if request is None:
            raise ValueError("找回申请不存在")
        if not request.get("user_id"):
            handler.send_json(
                {"ok": False, "error": "该申请没有匹配到可重置的账号，请改为拒绝"}, 400
            )
            return True
        username, temporary = users.reset_user_password(int(request["user_id"]))
        result = users.resolve_recovery_request(
            request_id, "handled", admin_user["username"]
        )
        platform_log.write(
            "INFO", "账户管理", "账号找回已重置密码",
            "操作者：" + admin_user["username"] + " · 目标：" + username,
        )
        handler.send_json({
            "ok": True,
            "username": username,
            "password": temporary,
            "request": result,
        })
        return True

    if normalized == "/api/admin/users/quota":
        admin_user = _admin(handler)
        if not admin_user:
            return True
        data = handler.read_json_body()
        try:
            user_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            raise ValueError("用户 ID 不正确")
        result = users.set_user_ai_limit(user_id, data.get("daily_limit"))
        platform_log.write(
            "INFO", "账户管理", "调整每日询问次数",
            "操作者：" + admin_user["username"] + " · 目标：" + result["username"] + " · 每日 " + str(result["ai_daily_limit"]) + " 次",
        )
        handler.send_json({"ok": True, "user": result})
        return True

    if normalized == "/api/admin/module-control":
        admin_user = _admin(handler)
        if not admin_user:
            return True
        data = handler.read_json_body()
        module_id = _clean(data.get("module_id"), 40)
        submodule_id = _clean(data.get("submodule_id"), 40)
        enabled = data.get("enabled")
        if not isinstance(enabled, bool):
            raise ValueError("enabled 必须是布尔值")
        if not module_id:
            raise ValueError("module_id 不能为空")
        module = module_registry.get_module(module_id, include_disabled=True)
        if not module:
            handler.send_json({"ok": False, "error": "模块不存在"}, 404)
            return True
        if Path(module.get("path") or "").name == "_template":
            handler.send_json({"ok": False, "error": "模板模块不能启停"}, 403)
            return True
        action = "启用" if enabled else "禁用"
        if submodule_id:
            backend = module_registry.load_backend(
                module_id, include_disabled=True
            )
            if not backend or not hasattr(backend, "set_submodule_status"):
                handler.send_json(
                    {"ok": False, "error": "该模块不支持子模块启停"}, 400
                )
                return True
            try:
                result = backend.set_submodule_status(submodule_id, enabled)
            except ValueError as exc:
                handler.send_json({"ok": False, "error": str(exc)}, 400)
                return True
            platform_log.write(
                "INFO" if enabled else "WARN",
                "模块管理",
                action + "子游戏",
                "操作者：" + admin_user["username"] + " · "
                + module_id + "/" + submodule_id,
            )
        else:
            result = module_registry.set_module_status(module_id, enabled)
            platform_log.write(
                "INFO" if enabled else "WARN",
                "模块管理",
                action + "模块",
                "操作者：" + admin_user["username"] + " · " + module_id,
            )
        payload = _module_control_payload()
        payload["result"] = result
        handler.send_json(payload)
        return True

    if normalized == "/api/admin/users/ban":
        admin_user = _admin(handler)
        if not admin_user:
            return True
        data = handler.read_json_body()
        try:
            user_id = int(data.get("user_id"))
        except (TypeError, ValueError):
            raise ValueError("用户 ID 不正确")
        banned = data.get("banned", True)
        if not isinstance(banned, bool):
            banned = str(banned).lower() in ("1", "true", "yes", "on")
        result = users.set_user_banned(user_id, banned)
        platform_log.write(
            "WARN" if banned else "INFO", "账户管理",
            "封禁用户" if banned else "解除封禁",
            "操作者：" + admin_user["username"] + " · 目标：" + result["username"],
        )
        handler.send_json({
            "ok": True,
            "user": result,
            "message": "用户已封禁，登录状态已失效" if banned else "用户已解除封禁",
        })
        return True

    return False


def handle_delete(handler, path: str) -> bool:
    if (path.rstrip("/") or "/") != "/api/admin/logs":
        return False
    if not _admin(handler):
        return True
    deleted = platform_log.clear()
    handler.send_json({"ok": True, "deleted": deleted})
    return True
