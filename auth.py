#!/usr/bin/env python3
"""兼容 shim：认证实现已迁移到 core/auth、core/users、core/sessions。

旧代码继续 `import auth` 即可，行为与迁移前一致。
"""

from core import config as _config
from core.auth.errors import AuthError
from core.auth.service import (
    authenticate_user,
    change_password,
    create_admin_session_from_front,
    get_session_user,
    login_user,
    logout_user,
    startup_admin_sync,
)
from core.sessions.store import (
    SESSION_TTL,
    clear_admin_sessions,
    clear_all_sessions,
    clear_web_sessions,
    create_session,
    prune_sessions,
)
from core.users.store import (
    DEFAULT_AI_DAILY_LIMIT,
    decrypt_password,
    delete_user,
    demote_legacy_admins,
    disable_all_admins,
    encrypt_password,
    ensure_admin_user,
    get_user_ai_limit,
    get_user_by_username,
    init_db,
    purge_admin_rows,
    register_user,
    reset_user_password,
    set_user_ai_limit,
    set_user_banned,
    touch_login,
    username_taken_by_user,
    validate_password,
    validate_username,
    verify_user_password,
)

DB_PATH = _config.USER_DB_PATH

__all__ = [
    "AuthError",
    "DB_PATH",
    "SESSION_TTL",
    "init_db",
    "register_user",
    "validate_username",
    "validate_password",
    "login_user",
    "change_password",
    "authenticate_user",
    "startup_admin_sync",
    "create_session",
    "create_admin_session_from_front",
    "get_session_user",
    "logout_user",
    "clear_all_sessions",
    "clear_web_sessions",
    "prune_sessions",
    "clear_admin_sessions",
    "ensure_admin_user",
    "purge_admin_rows",
    "demote_legacy_admins",
    "disable_all_admins",
    "username_taken_by_user",
    "get_user_by_username",
    "verify_user_password",
    "delete_user",
    "reset_user_password",
    "set_user_banned",
    "set_user_ai_limit",
    "get_user_ai_limit",
    "touch_login",
    "encrypt_password",
    "decrypt_password",
]
