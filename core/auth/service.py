#!/usr/bin/env python3
"""认证编排：普通用户登录、改密、超管凭证校验与会话签发。

超管走独立凭证库 core/auth/vault.py，普通用户走 users 表；两者不交叉。
"""

import hmac
import sqlite3
import time

from core.auth import admin_sessions, vault as admin_vault
from core.auth.errors import AuthError
from core.errors import ApiError
from core.sessions import store as sessions
from core.users import store as users

SESSION_TTL = sessions.SESSION_TTL


def login_user(username: str, password: str):
    """普通用户登录。超管账户由独立凭证库校验，不经过本函数。"""
    username = username.strip() if isinstance(username, str) else ""
    if not username or not isinstance(password, str) or not password:
        raise AuthError("用户名或密码错误", 401)

    with users.connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM users WHERE username_lower = ?", (username.lower(),)
        ).fetchone()

    if row is None:
        users._hash_password(password, "0" * 32, users.PBKDF2_ITERATIONS)
        raise AuthError("用户名或密码错误", 401)

    # 超管行仅用于会话关联，不允许通过用户库口令登录。
    if row["role"] == "admin" or row["algorithm"] == "vault":
        users._hash_password(password, "0" * 32, users.PBKDF2_ITERATIONS)
        raise AuthError("用户名或密码错误", 401)

    candidate = users._hash_password(password, row["salt"], row["iterations"])
    if not hmac.compare_digest(candidate, row["password_hash"]):
        raise AuthError("用户名或密码错误", 401)

    if row["banned"]:
        raise AuthError("该用户已被封禁，无法登录", 403)

    backfill_enc = users.encrypt_password(password) if not row["password_enc"] else ""
    now = int(time.time())
    token = sessions.create_session(row["id"], "front", client="web")
    with users.connect() as conn:
        conn.execute(
            "UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"])
        )
        if backfill_enc:
            conn.execute(
                "UPDATE users SET password_enc = ? WHERE id = ?",
                (backfill_enc, row["id"]),
            )
    return token, {"id": row["id"], "username": row["username"], "role": row["role"]}


def change_password(
    user_id: int, old_password: str, new_password: str, keep_device_id: str = ""
) -> str:
    """普通用户自助修改密码；成功后清除该用户全部会话与推送设备。"""
    if not isinstance(old_password, str) or not old_password:
        raise AuthError("请输入原密码", 400)
    users.validate_password(new_password)
    if old_password == new_password:
        raise AuthError("新密码不能与原密码相同", 400)

    with users.connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise AuthError("用户不存在", 404)
    if row["role"] == "admin" or row["algorithm"] == "vault":
        raise AuthError("超管密码请在项目目录运行 python superadmin.py 修改", 400)
    if row["banned"]:
        raise AuthError("该用户已被封禁，无法修改密码", 403)

    candidate = users._hash_password(old_password, row["salt"], row["iterations"])
    if not hmac.compare_digest(candidate, row["password_hash"]):
        raise AuthError("原密码不正确", 400, "wrong_password")

    salt = users.secrets.token_hex(16)
    password_hash = users._hash_password(new_password, salt, users.PBKDF2_ITERATIONS)
    password_enc = users.encrypt_password(new_password)
    with users.connect() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, salt = ?, iterations = ?, "
            "algorithm = 'pbkdf2_sha256', password_enc = ? WHERE id = ?",
            (password_hash, salt, users.PBKDF2_ITERATIONS, password_enc, user_id),
        )
    sessions.delete_for_user(user_id)
    try:
        from core.notify import push

        push.unregister_devices_except(user_id, keep_device_id)
    except Exception:
        pass
    return row["username"]


def get_session_user(token: str, scope: str = "front"):
    return sessions.get_session_user(token, scope)


def logout_user(token: str) -> None:
    sessions.logout_user(token)


def create_admin_session_from_front(front_token: str):
    """兼容入口：网页端不再允许直接进入管理端。"""
    raise AuthError("管理端仅允许从服务器本机综合管理器进入", 403)


def startup_admin_sync() -> dict:
    """启动时清理用户库中的历史超管行，并初始化独立管理端会话库。"""
    admin_sessions.init_db()
    users.purge_admin_rows()
    return admin_vault.status()


def verify_superadmin(username: str, password: str) -> bool:
    """服务器本机校验超管凭证；网页端不调用此函数。"""
    info = admin_vault.status()
    if not info.get("configured"):
        raise ApiError(
            "超管账户尚未初始化，请在服务器本机综合管理器中完成首次设置",
            503,
        )
    vault_name = info.get("username") or ""
    if not vault_name or (username or "").strip().lower() != vault_name.lower():
        return False
    try:
        return admin_vault.verify(vault_name, password)
    except admin_vault.VaultError as exc:
        raise ApiError(str(exc), 503)


def authenticate_user(username: str, password: str, scope: str):
    """普通用户走用户库；超管只允许服务器本机综合管理器进入。"""
    username = username.strip() if isinstance(username, str) else ""
    if not username or not isinstance(password, str) or not password:
        raise AuthError("用户名或密码错误", 401)

    if scope == "admin":
        raise AuthError("管理端仅允许从服务器本机综合管理器进入", 403)

    info = admin_vault.status()
    vault_name = info.get("username") or ""
    if info.get("configured") and vault_name and username.lower() == vault_name.lower():
        try:
            valid = admin_vault.verify(vault_name, password)
        except admin_vault.VaultError as exc:
            raise ApiError(str(exc), 503)
        if not valid:
            raise AuthError("用户名或密码错误", 401)
        raise AuthError("管理员请从服务器本机综合管理器进入管理端", 403)

    return login_user(username, password)
