#!/usr/bin/env python3
"""登录界面 API：普通用户注册与登录。

/ 与 /login 只显示登录界面；管理端不提供网页直接登录。
"""

from core import ratelimit
from core.auth import service
from core.auth.errors import AuthError
from core.errors import ApiError
from core.logging import store as platform_log
from core.sessions import store as sessions
from core.users import store as users


def register(handler) -> None:
    client = handler.client_ip()
    if not ratelimit.register_allowed(client):
        handler.send_json(
            {
                "ok": False,
                "error": "注册过于频繁，请稍后再试（每 IP 每小时最多 "
                + str(ratelimit.REGISTER_HOURLY_LIMIT) + " 次）",
            },
            429,
        )
        return
    data = handler.read_json_body()
    # 失败注册同样计入限流，避免重复用户名/非法密码无限触发 PBKDF2。
    ratelimit.record_register(client)
    user = users.register_user(data.get("username", ""), data.get("password", ""))
    handler.send_json({"ok": True, "user": user}, 201)


def login(handler, scope: str = "front") -> None:
    client = handler.client_ip()
    data = handler.read_json_body()
    username = data.get("username", "")
    if not isinstance(username, str):
        username = ""
    if not ratelimit.login_allowed(client, username):
        handler.send_json({"ok": False, "error": "尝试过于频繁，请稍后再试"}, 429)
        return
    try:
        token, user = service.authenticate_user(username, data.get("password", ""), scope)
    except AuthError:
        ratelimit.record_login_failure(client, username)
        raise

    is_app = str(data.get("client") or "web").lower() == "app"
    device_id = str(data.get("device_id") or "")[:80]
    if is_app:
        sessions.logout_user(token)
        token, refresh = sessions.create_session(
            user["id"], scope, client="app", device_id=device_id, with_refresh=True
        )
        handler.send_json({
            "ok": True,
            "user": user,
            "access_token": token,
            "refresh_token": refresh,
            "expires_in": sessions.SESSION_TTL,
        })
        return

    payload = {"ok": True, "user": user}
    cookie = handler.session_cookie(token, handler.is_https())
    handler.send_json(payload, headers=[("Set-Cookie", cookie)])


def refresh(handler) -> None:
    data = handler.read_json_body()
    try:
        token, refresh_token, user = sessions.refresh_session(
            str(data.get("refresh_token") or "")
        )
    except ValueError as exc:
        raise ApiError(str(exc), 401)
    if not user:
        raise ApiError("登录状态已失效", 401)
    handler.send_json({
        "ok": True,
        "user": user,
        "access_token": token,
        "refresh_token": refresh_token,
        "expires_in": sessions.SESSION_TTL,
    })


def recovery(handler) -> None:
    """账号找回申请：不直接重置密码，避免被用来枚举账号或绕过验证。

    申请写入待处理队列，由管理员在管理端核实联系方式后重置密码，
    临时密码通过管理员告知用户。公开响应始终一致，不暴露账号是否存在。
    """
    client = handler.client_ip()
    if not ratelimit.recovery_allowed(client):
        handler.send_json(
            {"ok": False, "error": "找回申请过于频繁，请稍后再试"}, 429
        )
        return
    data = handler.read_json_body()
    username = data.get("username", "")
    try:
        result = users.create_recovery_request(
            username, data.get("contact", ""), data.get("note", "")
        )
    except ValueError as exc:
        handler.send_json({"ok": False, "error": str(exc)}, 400)
        return
    ratelimit.record_recovery(client)
    platform_log.write(
        "INFO",
        "账户",
        "收到账号找回申请",
        str(username)[:20] + (" · 已有待处理申请" if result.get("duplicate") else ""),
    )
    handler.send_json({
        "ok": True,
        "message": "找回申请已提交；管理员核实联系方式后会与您联系。",
    })
