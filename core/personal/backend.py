#!/usr/bin/env python3
"""个人中心 API：账号信息、改密、偏好、模块入口、设备与推送与退出。

普通用户登录后默认进入 /me；这里不返回管理端与任何网络配置信息。
"""

from urllib.parse import parse_qs, urlparse

from core import ratelimit
from core.auth.errors import AuthError
from core.logging import store as platform_log
from core.modules import registry as module_registry
from core.auth import service
from core.notify import push
from core.sessions import store as sessions
from core.users import store as users


def me(handler) -> None:
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "未登录"}, 401)
        return
    payload = {
        "ok": True,
        "user": user,
        "prefs": users.get_prefs(user["id"]),
        "modules": [
            {
                "id": item["id"],
                "name": item["name"],
                "description": item["description"],
                "entry": item.get("client_entry") or item["entry"],
            }
            for item in module_registry.client_modules("web", role=user.get("role") or "user")
        ],
    }
    handler.send_json(payload)


def password(handler) -> None:
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    client = handler.client_ip()
    action = "password"
    if not ratelimit.sensitive_allowed(user["id"], client, action):
        handler.send_json({"ok": False, "error": "密码尝试过于频繁，请稍后再试"}, 429)
        return
    data = handler.read_json_body()
    bearer = handler.bearer_token()
    bearer_valid = bool(bearer and sessions.get_session_user(bearer, "front"))
    is_app = bearer_valid or str(data.get("client") or "").lower() == "app"
    meta = sessions.get_session_meta(bearer) if bearer_valid else None
    device_id = str(
        data.get("device_id") or (meta or {}).get("device_id") or ""
    )[:80]

    try:
        service.change_password(
            user["id"],
            data.get("old_password", ""),
            data.get("new_password", ""),
            keep_device_id=device_id if is_app else "",
        )
    except AuthError as exc:
        if getattr(exc, "code", "") == "wrong_password":
            ratelimit.record_sensitive_failure(user["id"], client, action)
        raise
    ratelimit.clear_sensitive_failures(user["id"], action)

    if is_app:
        access_token, refresh_token = sessions.create_session(
            user["id"],
            "front",
            client="app",
            device_id=device_id,
            with_refresh=True,
        )
        handler.send_json({
            "ok": True,
            "message": "密码已更新，其他设备已退出登录",
            "client": "app",
            "user": user,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_in": sessions.SESSION_TTL,
        })
        return

    token = sessions.create_session(user["id"], "front")
    handler.send_json(
        {"ok": True, "message": "密码已更新，其他设备的登录已失效"},
        headers=[("Set-Cookie", handler.session_cookie(token, handler.is_https()))],
    )


def push_list(handler) -> None:
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    devices = push.list_devices(user["id"])
    handler.send_json({
        "ok": True,
        "devices": devices,
        "total": len(devices),
        "provider_configured": push.is_configured(),
    })


def push_register(handler) -> None:
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    data = handler.read_json_body()
    try:
        device = push.register_device(
            user["id"],
            data.get("token", ""),
            data.get("platform", ""),
            data.get("device_id", ""),
            data.get("app_version", ""),
        )
    except ValueError as exc:
        handler.send_json({"ok": False, "error": str(exc)}, 400)
        return
    handler.send_json({
        "ok": True,
        "device": device,
        "provider_configured": push.is_configured(),
    })


def push_unregister(handler) -> None:
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    data = handler.read_json_body_optional()
    token = str(data.get("token") or "")
    if not token:
        query = parse_qs(urlparse(handler.path).query)
        token = str((query.get("token") or [""])[0])
    if not token:
        handler.send_json({"ok": False, "error": "请提供设备令牌"}, 400)
        return
    deleted = push.unregister_device(user["id"], token)
    handler.send_json({"ok": True, "deleted": deleted})


def logout(handler, scope: str = "front") -> None:
    if scope == "front":
        bearer = handler.bearer_token()
        token = (
            bearer
            if bearer and sessions.get_session_user(bearer, "front")
            else handler.session_token()
        )
    else:
        token = handler.admin_token()
    data = handler.read_json_body_optional() if scope == "front" else {}
    revoked = 0
    if scope == "front" and data.get("all") is True:
        user = handler.front_user()
        if user:
            # 退出全部设备：只清理普通用户会话，不影响管理端。
            revoked = sessions.delete_user_sessions(user["id"], "front")
    sessions.logout_user(token)
    cookie_name = (
        handler.ADMIN_COOKIE if scope == "admin" else handler.SESSION_COOKIE
    )
    payload = {"ok": True}
    if revoked:
        payload["revoked"] = revoked
    handler.send_json(
        payload,
        headers=[("Set-Cookie", handler.clear_cookie(cookie_name, handler.is_https()))],
    )


def sessions_list(handler) -> None:
    """当前账号的有效登录设备；App 用 Bearer，网页用 Cookie。"""
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    bearer = handler.bearer_token()
    token = (
        bearer
        if bearer and sessions.get_session_user(bearer, "front")
        else handler.session_token()
    )
    items = sessions.list_user_sessions(user["id"], token, "front")
    handler.send_json({"ok": True, "sessions": items, "total": len(items)})


def revoke_session(handler) -> None:
    """下线指定设备，或一次下线其他全部设备。"""
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    bearer = handler.bearer_token()
    token = (
        bearer
        if bearer and sessions.get_session_user(bearer, "front")
        else handler.session_token()
    )
    data = handler.read_json_body()
    headers = []
    if data.get("all") is True:
        keep_current = data.get("keep_current", True) is not False
        if keep_current:
            meta = sessions.get_session_meta(token, "front") if token else None
            revoked = sessions.revoke_other_sessions(user["id"], token, "front")
            push.unregister_devices_except(
                user["id"], (meta or {}).get("device_id") or ""
            )
        else:
            revoked = sessions.delete_user_sessions(user["id"], "front")
            push.unregister_user_devices(user["id"])
        message = "其他设备已全部退出" if keep_current else "全部设备已退出"
    else:
        try:
            session_id = int(data.get("session_id"))
        except (TypeError, ValueError):
            handler.send_json({"ok": False, "error": "请指定要下线的会话"}, 400)
            return
        target = sessions.get_session(user["id"], session_id, "front")
        revoked = sessions.revoke_session(user["id"], session_id, "front")
        if not revoked:
            handler.send_json({"ok": False, "error": "会话不存在或已失效"}, 404)
            return
        if target and target.get("device_id"):
            push.unregister_device_id(user["id"], target["device_id"])
        message = "该设备已下线"

    # 当前会话被下线时同步清理网页 Cookie，避免继续显示已登录。
    if not token or not sessions.get_session_user(token, "front"):
        headers.append(
            ("Set-Cookie", handler.clear_cookie(handler.SESSION_COOKIE, handler.is_https()))
        )
    handler.send_json(
        {"ok": True, "revoked": revoked, "message": message}, headers=headers
    )


def preferences(handler, method: str) -> None:
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    if method == "GET":
        handler.send_json({"ok": True, "prefs": users.get_prefs(user["id"])})
        return
    data = handler.read_json_body()
    handler.send_json({"ok": True, "prefs": users.save_prefs(user["id"], data)})


def deregister(handler) -> None:
    """永久注销当前普通用户，并清理其模块数据。"""
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return
    client = handler.client_ip()
    action = "deregister"
    if not ratelimit.sensitive_allowed(user["id"], client, action):
        handler.send_json({"ok": False, "error": "密码尝试过于频繁，请稍后再试"}, 429)
        return
    data = handler.read_json_body()
    if str(data.get("confirm") or "").strip().upper() != "DELETE":
        handler.send_json({"ok": False, "error": "请输入 DELETE 确认注销"}, 400)
        return
    if not users.verify_user_password(user["id"], data.get("password", "")):
        ratelimit.record_sensitive_failure(user["id"], client, action)
        handler.send_json({"ok": False, "error": "当前密码不正确"}, 400)
        return
    ratelimit.clear_sensitive_failures(user["id"], action)

    # 先删除账号，避免模块清理失败导致“模块数据已删、账号还在”的半完成状态。
    users.delete_user(user["id"])
    module_results = module_registry.purge_user_data(user["id"])
    failures = [item for item in module_results if not item.get("ok")]
    if failures:
        platform_log.write(
            "WARN",
            "账户",
            "注销时模块数据清理失败",
            user["username"] + " · "
            + "、".join(str(item.get("module")) for item in failures),
        )
    platform_log.write(
        "INFO",
        "账户",
        "账号已注销",
        user["username"] + " · 模块 " + str(len(module_results)) + " 个",
    )
    message = "账号已注销，账号、记录与偏好均已删除"
    if failures:
        message += "；" + str(len(failures)) + " 个模块数据清理失败，已记录待处理"
    handler.send_json(
        {
            "ok": True,
            "message": message,
            "cleanup_failures": failures,
        },
        headers=[("Set-Cookie", handler.clear_cookie(handler.SESSION_COOKIE, handler.is_https()))],
    )
