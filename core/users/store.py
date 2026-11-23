#!/usr/bin/env python3
"""用户存储：账户、口令哈希、本机口令副本、配额与封禁状态。

安全规则（后续审查不再重复讨论）：
- 用户口令只允许保存 PBKDF2 单向哈希用于登录校验。
- password_enc 是本机管理场景的可逆副本，仅使用 Windows DPAPI
  （机器绑定）保存；非 Windows 或 DPAPI 不可用时一律不保存可逆副本。
- 网页管理端（包括本机浏览器访问的管理页面）永远不返回可逆口令；
  只有服务器本机进程在明确传入 local_only=True 时才能解密。
- 该规则为最终约定，之后的代码审查不再把“网页端看不到密码”列为问题。
"""

import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import string
import time

from core import config, dbutil
from core.auth import vault as admin_vault
from core.sessions import store as sessions

PBKDF2_ITERATIONS = 240_000
DEFAULT_AI_DAILY_LIMIT = 5
USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,19}$")
# 超管凭证不存放在本库中，此行仅用于占位，任何口令都无法匹配。
VAULT_SENTINEL = "!vault-managed"
# 密码副本使用 Windows DPAPI（系统级 AES-256，机器绑定）加密。
DPAPI_PREFIX = "dpapi1:"
PASSWORD_ENTROPY = b"Tianshu-User-Password-v1"


def connect():
    config.USER_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.USER_DB_PATH, timeout=5)


def init_db() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                username_lower TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                iterations INTEGER NOT NULL,
                algorithm TEXT NOT NULL DEFAULT 'pbkdf2_sha256',
                password_enc TEXT NOT NULL DEFAULT '',
                ai_daily_limit INTEGER NOT NULL DEFAULT 5,
                banned INTEGER NOT NULL DEFAULT 0,
                banned_at INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                last_login_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS secrets (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_prefs (
                user_id INTEGER NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (user_id, key)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recovery_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                username TEXT NOT NULL DEFAULT '',
                contact TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                created_at INTEGER NOT NULL,
                handled_at INTEGER NOT NULL DEFAULT 0,
                handled_by TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_recovery_status "
            "ON recovery_requests(status, id DESC)"
        )
        columns = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        for name, ddl in (
            ("role", "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'"),
            ("password_enc", "ALTER TABLE users ADD COLUMN password_enc TEXT NOT NULL DEFAULT ''"),
            ("ai_daily_limit", "ALTER TABLE users ADD COLUMN ai_daily_limit INTEGER NOT NULL DEFAULT 5"),
            ("banned", "ALTER TABLE users ADD COLUMN banned INTEGER NOT NULL DEFAULT 0"),
            ("banned_at", "ALTER TABLE users ADD COLUMN banned_at INTEGER NOT NULL DEFAULT 0"),
        ):
            if name not in columns:
                conn.execute(ddl)
    sessions.init_db()
    _migrate_password_enc()


def _migrate_password_enc() -> None:
    """清理历史自研流加密副本；可迁移的改为 DPAPI，否则直接丢弃。"""
    try:
        with connect() as conn:
            rows = conn.execute(
                "SELECT id, password_enc FROM users WHERE password_enc != ''"
            ).fetchall()
            for user_id, token in rows:
                token = str(token or "")
                if not token:
                    continue
                replacement = ""
                if os.name == "nt" and not token.startswith(DPAPI_PREFIX):
                    plain = _decrypt_legacy(token)
                    if plain:
                        try:
                            replacement = _encrypt_dpapi(plain)
                        except Exception:
                            replacement = ""
                elif token.startswith(DPAPI_PREFIX):
                    continue
                conn.execute(
                    "UPDATE users SET password_enc = ? WHERE id = ?",
                    (replacement, user_id),
                )
            # 旧版可逆密钥不再使用，必须移除，避免数据库被复制后还原口令。
            conn.execute("DELETE FROM secrets WHERE key = 'password_key'")
    except sqlite3.Error:
        pass


def _get_secret_key() -> bytes:
    """读取或生成本机密码可逆加密密钥，密钥保存在用户数据库内。"""
    with connect() as conn:
        row = conn.execute(
            "SELECT value FROM secrets WHERE key = 'password_key'"
        ).fetchone()
        if row and row[0]:
            try:
                return bytes.fromhex(row[0])
            except ValueError:
                pass
        key = secrets.token_bytes(32)
        conn.execute(
            "INSERT OR REPLACE INTO secrets (key, value) VALUES ('password_key', ?)",
            (key.hex(),),
        )
        return key


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    stream = bytearray()
    counter = 0
    while len(stream) < length:
        stream.extend(
            hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        )
        counter += 1
    return bytes(stream[:length])


def _decrypt_legacy(token: str) -> str:
    if not token:
        return ""
    try:
        raw = base64.b64decode(token.encode("ascii"))
        if len(raw) < 33:
            return ""
        nonce, tag, cipher = raw[:16], raw[16:32], raw[32:]
        key = _get_secret_key()
        expected = hmac.new(key, nonce + cipher, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expected):
            return ""
        plain = bytes(a ^ b for a, b in zip(cipher, _keystream(key, nonce, len(cipher))))
        return plain.decode("utf-8")
    except Exception:
        return ""


def _encrypt_dpapi(password: str) -> str:
    raw = admin_vault.dpapi_protect(password.encode("utf-8"), PASSWORD_ENTROPY)
    return DPAPI_PREFIX + base64.b64encode(raw).decode("ascii")


def _decrypt_dpapi(token: str) -> str:
    try:
        raw = base64.b64decode(token[len(DPAPI_PREFIX):].encode("ascii"), validate=True)
        return admin_vault.dpapi_unprotect(raw, PASSWORD_ENTROPY).decode("utf-8")
    except Exception:
        return ""


def encrypt_password(password: str) -> str:
    """只使用 DPAPI 保存本机可逆副本；失败时返回空，绝不回退到数据库内密钥。"""
    if os.name != "nt":
        return ""
    try:
        return _encrypt_dpapi(password)
    except Exception:
        return ""


def decrypt_password(token: str, local_only: bool = False) -> str:
    """解密本机口令副本；网页管理端必须保持 local_only=False。"""
    if not local_only or not token:
        return ""
    if token.startswith(DPAPI_PREFIX):
        return _decrypt_dpapi(token)
    # 旧版自研流加密副本不再允许通过公共接口解密。
    return ""


def validate_username(username: str) -> None:
    from core.auth.errors import AuthError

    if not isinstance(username, str) or not username:
        raise AuthError("请输入用户名")
    if not (4 <= len(username) <= 20):
        raise AuthError("用户名需为 4–20 个字符")
    if not USERNAME_RE.match(username):
        raise AuthError("用户名需以字母开头，且只能包含字母、数字和下划线")


def validate_password(password: str) -> None:
    from core.auth.errors import AuthError

    if not isinstance(password, str) or not password:
        raise AuthError("请输入密码")
    if not (8 <= len(password) <= 32):
        raise AuthError("密码需为 8–32 个字符")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in password):
        raise AuthError("密码只能包含英文字母、数字和符号，且不能有空格")
    if not re.search(r"[A-Z]", password):
        raise AuthError("密码需包含至少一个大写字母")
    if not re.search(r"[a-z]", password):
        raise AuthError("密码需包含至少一个小写字母")
    if not re.search(r"[0-9]", password):
        raise AuthError("密码需包含至少一个数字")


def _hash_password(password: str, salt_hex: str, iterations: int) -> str:
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iterations
    )
    return digest.hex()


def register_user(username: str, password: str) -> dict:
    from core.auth.errors import AuthError

    username = username.strip() if isinstance(username, str) else ""
    validate_username(username)
    validate_password(password)

    # 超管用户名由独立凭证库管理，普通注册不得占用，否则会产生永远无法登录的账号。
    try:
        vault_info = admin_vault.status()
    except Exception:
        vault_info = {}
    vault_name = str(vault_info.get("username") or "")
    if (
        vault_info.get("configured")
        and vault_name
        and username.lower() == vault_name.lower()
    ):
        raise AuthError("用户名已被使用", 409)

    salt = secrets.token_hex(16)
    password_hash = _hash_password(password, salt, PBKDF2_ITERATIONS)
    password_enc = encrypt_password(password)
    now = int(time.time())

    try:
        with connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO users
                    (username, username_lower, password_hash, salt, iterations,
                     algorithm, password_enc, ai_daily_limit, created_at)
                VALUES (?, ?, ?, ?, ?, 'pbkdf2_sha256', ?, ?, ?)
                """,
                (
                    username,
                    username.lower(),
                    password_hash,
                    salt,
                    PBKDF2_ITERATIONS,
                    password_enc,
                    DEFAULT_AI_DAILY_LIMIT,
                    now,
                ),
            )
            user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise AuthError("用户名已被使用", 409)

    return {
        "id": user_id,
        "username": username,
        "role": "user",
        "ai_daily_limit": DEFAULT_AI_DAILY_LIMIT,
    }


def get_user_by_username(username: str):
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, username, role FROM users WHERE username_lower = ?",
            (username.strip().lower(),),
        ).fetchone()
    return dict(row) if row else None


def verify_user_password(user_id: int, password: str) -> bool:
    """校验普通用户当前口令，用于改密/注销前的二次确认。"""
    if not isinstance(password, str) or not password:
        return False
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT password_hash, salt, iterations, role, algorithm, banned "
            "FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    if row is None:
        return False
    if row["role"] == "admin" or str(row["algorithm"]).startswith("vault") or row["banned"]:
        return False
    candidate = _hash_password(password, row["salt"], row["iterations"])
    return hmac.compare_digest(candidate, row["password_hash"])


def delete_user(user_id: int) -> dict:
    """永久删除普通用户、其会话与偏好；模块数据由 registry 钩子清理。"""
    from core.auth.errors import AuthError

    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, username, role, algorithm FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    if row is None:
        raise AuthError("用户不存在", 404)
    if row["role"] == "admin" or str(row["algorithm"]).startswith("vault"):
        raise AuthError("超管账户不能在用户端注销", 400)

    sessions.delete_for_user(int(user_id))
    from core.notify import push
    from core.ai import store as ai_store

    push.purge_user_data(int(user_id))
    ai_store.delete_user_data(int(user_id))
    with connect() as conn:
        conn.execute("DELETE FROM user_prefs WHERE user_id = ?", (int(user_id),))
        conn.execute("DELETE FROM recovery_requests WHERE user_id = ?", (int(user_id),))
        conn.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
    return {"id": int(row["id"]), "username": row["username"]}


def ensure_admin_user(username: str) -> dict:
    """建立超管的占位账户行：只用于会话关联，口令永远不写入本库。"""
    from core.auth.errors import AuthError

    username = username.strip()
    validate_username(username)
    now = int(time.time())

    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM users WHERE username_lower = ?", (username.lower(),)
        ).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO users (username, username_lower, password_hash, salt, "
                "iterations, algorithm, password_enc, ai_daily_limit, created_at, role) "
                "VALUES (?, ?, ?, '', ?, 'vault', '', ?, ?, 'admin')",
                (
                    username,
                    username.lower(),
                    VAULT_SENTINEL,
                    PBKDF2_ITERATIONS,
                    DEFAULT_AI_DAILY_LIMIT,
                    now,
                ),
            )
            user_id = int(cur.lastrowid)
        else:
            if row["role"] != "admin" and row["password_hash"] != VAULT_SENTINEL:
                raise AuthError("该用户名已被普通用户占用，请更换超管用户名", 409)
            conn.execute(
                "UPDATE users SET username = ?, role = 'admin', password_hash = ?, "
                "salt = '', iterations = ?, algorithm = 'vault', password_enc = '' "
                "WHERE id = ?",
                (username, VAULT_SENTINEL, PBKDF2_ITERATIONS, row["id"]),
            )
            user_id = int(row["id"])

    return {"id": user_id, "username": username, "role": "admin"}


def demote_legacy_admins(keep_username: str = "") -> int:
    """清除不在凭证库中的历史超管：降级、抹除可逆口令、终止会话。"""
    keep = keep_username.strip().lower()
    with connect() as conn:
        rows = conn.execute(
            "SELECT id FROM users WHERE role = 'admin' AND username_lower != ?", (keep,)
        ).fetchall()
        user_ids = [int(row[0]) for row in rows]
        if not user_ids:
            return 0
        placeholders = ",".join("?" for _ in user_ids)
        conn.execute(
            "DELETE FROM sessions WHERE user_id IN (" + placeholders + ")", user_ids
        )
        conn.execute(
            "UPDATE users SET role = 'user', password_hash = ?, salt = '', "
            "algorithm = 'vault-disabled', password_enc = '' WHERE id IN ("
            + placeholders + ")",
            [VAULT_SENTINEL] + user_ids,
        )
    return len(user_ids)


def purge_admin_rows() -> int:
    """从用户库清除超管占位行及其会话；超管只保存在独立凭证库。"""
    with connect() as conn:
        admin_ids = [
            int(row[0])
            for row in conn.execute(
                "SELECT id FROM users WHERE role = 'admin' OR algorithm LIKE 'vault%'"
            ).fetchall()
        ]
        if admin_ids:
            marks = ",".join("?" for _ in admin_ids)
            conn.execute(
                "DELETE FROM sessions WHERE user_id IN (" + marks + ")", admin_ids
            )
            conn.execute(
                "DELETE FROM user_prefs WHERE user_id IN (" + marks + ")", admin_ids
            )
        deleted = conn.execute(
            "DELETE FROM users WHERE role = 'admin' OR algorithm LIKE 'vault%'"
        ).rowcount
    return int(deleted or 0)


def disable_all_admins() -> int:
    """凭证库未初始化时，确保用户库中没有任何可用的超管账户。"""
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM sessions WHERE scope = 'admin' OR user_id IN "
            "(SELECT id FROM users WHERE role = 'admin')"
        ).rowcount
        changed = conn.execute(
            "UPDATE users SET role = 'user', password_hash = ?, salt = '', "
            "algorithm = 'vault-disabled', password_enc = '' WHERE role = 'admin'",
            (VAULT_SENTINEL,),
        ).rowcount
    return int(changed or 0) + int(deleted or 0)


def set_user_banned(user_id: int, banned: bool) -> dict:
    """按账户封禁/解封；封禁时立即删除该用户全部会话。超管不可封禁。"""
    from core.auth.errors import AuthError

    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, username, role, algorithm FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    if row is None:
        raise AuthError("用户不存在", 404)
    if row["role"] == "admin" or row["algorithm"] == "vault":
        raise AuthError("不能封禁超管账户", 400)

    value = 1 if banned else 0
    banned_at = int(time.time()) if value else 0
    with connect() as conn:
        conn.execute(
            "UPDATE users SET banned = ?, banned_at = ? WHERE id = ?",
            (value, banned_at, user_id),
        )
    if value:
        sessions.delete_for_user(user_id)
    return {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "banned": bool(value),
        "banned_at": banned_at,
    }


def _generate_temp_password(length: int = 16) -> str:
    """生成同时包含大写、小写与数字的临时密码。"""
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(ch.islower() for ch in password)
            and any(ch.isupper() for ch in password)
            and any(ch.isdigit() for ch in password)
        ):
            return password


def reset_user_password(user_id: int):
    from core.auth.errors import AuthError

    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if row is None:
        raise AuthError("用户不存在", 404)
    if row["role"] == "admin":
        raise AuthError("超管密码请在项目目录运行 python superadmin.py 重置", 400)

    temporary = _generate_temp_password()
    salt = secrets.token_hex(16)
    password_hash = _hash_password(temporary, salt, PBKDF2_ITERATIONS)
    password_enc = encrypt_password(temporary)
    with connect() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, salt = ?, iterations = ?, "
            "algorithm = 'pbkdf2_sha256', password_enc = ? WHERE id = ?",
            (password_hash, salt, PBKDF2_ITERATIONS, password_enc, user_id),
        )
    sessions.delete_for_user(user_id)
    try:
        from core.notify import push

        push.unregister_user_devices(user_id)
    except Exception:
        pass
    return row["username"], temporary


def get_user_ai_limit(user_id: int) -> int:
    with connect() as conn:
        row = conn.execute(
            "SELECT ai_daily_limit FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if not row or row[0] is None:
        return DEFAULT_AI_DAILY_LIMIT
    return max(1, int(row[0]))


def set_user_ai_limit(user_id: int, limit: int) -> dict:
    from core.auth.errors import AuthError

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        raise AuthError("每日次数必须是数字", 400)
    if not (1 <= limit <= 100):
        raise AuthError("每日次数需在 1–100 之间", 400)

    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            raise AuthError("用户不存在", 404)
        conn.execute(
            "UPDATE users SET ai_daily_limit = ? WHERE id = ?", (limit, user_id)
        )
    return {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "ai_daily_limit": limit,
    }


def username_taken_by_user(username: str) -> bool:
    """判断用户名是否已被普通用户占用；超管相关历史行不算占用。

    vault / vault-disabled 行是旧版超管迁移留下的不可登录占位行，
    启动清理前可能仍然存在；它们不应阻止重新设置超管用户名。
    """
    with connect() as conn:
        row = conn.execute(
            "SELECT role, algorithm FROM users WHERE username_lower = ?",
            (username.strip().lower(),),
        ).fetchone()
    if not row:
        return False
    role, algorithm = row
    return not (
        role == "admin" or str(algorithm or "").lower().startswith("vault")
    )


def touch_login(user_id: int) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE users SET last_login_at = ? WHERE id = ?",
            (int(time.time()), user_id),
        )


PREFS_KEYS = ("theme", "language", "notify", "default_mode")


def get_prefs(user_id: int) -> dict:
    """读取个人中心偏好；只返回白名单键。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT key, value FROM user_prefs WHERE user_id = ?", (user_id,)
        ).fetchall()
    data = {key: "" for key in PREFS_KEYS}
    for key, value in rows:
        if key in data:
            data[key] = value
    return data


def save_prefs(user_id: int, data) -> dict:
    """保存个人中心偏好；未知键直接忽略，避免写入任意配置。"""
    if not isinstance(data, dict):
        raise ValueError("偏好格式不正确")
    with connect() as conn:
        for key in PREFS_KEYS:
            if key not in data:
                continue
            value = str(data.get(key) or "")[:200]
            conn.execute(
                "INSERT OR REPLACE INTO user_prefs (user_id, key, value) VALUES (?, ?, ?)",
                (user_id, key, value),
            )
    return get_prefs(user_id)


RECOVERY_DEDUPE_SECONDS = 24 * 3600


def create_recovery_request(username: str, contact: str, note: str = "") -> dict:
    """记录一条账号找回申请；24 小时内同一账号只保留一条待处理请求。

    返回值中的 user_found 仅供服务端与管理端使用，公开接口不会回显，
    以免被用来枚举用户名。
    """
    username = str(username or "").strip()[:20]
    contact = str(contact or "").strip()[:120]
    note = str(note or "").strip()[:300]
    if not username:
        raise ValueError("请输入用户名")
    if not contact:
        raise ValueError("请填写可联系到您的邮箱或手机号")

    now = int(time.time())
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id FROM users WHERE username_lower = ? AND role != 'admin'",
            (username.lower(),),
        ).fetchone()
        user_id = int(row["id"]) if row else 0
        if user_id:
            recent = conn.execute(
                "SELECT id FROM recovery_requests WHERE user_id = ? "
                "AND status = 'pending' AND created_at >= ? ORDER BY id DESC LIMIT 1",
                (user_id, now - RECOVERY_DEDUPE_SECONDS),
            ).fetchone()
            if recent:
                return {"id": int(recent["id"]), "duplicate": True, "user_found": True}
        cur = conn.execute(
            "INSERT INTO recovery_requests (user_id, username, contact, note, status, created_at) "
            "VALUES (?, ?, ?, ?, 'pending', ?)",
            (user_id, username, contact, note, now),
        )
        return {
            "id": int(cur.lastrowid),
            "duplicate": False,
            "user_found": bool(user_id),
        }


def get_recovery_request(request_id: int):
    """读取单条找回申请；不存在时返回 None。"""
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, user_id, username, contact, note, status, created_at, "
            "handled_at, handled_by FROM recovery_requests WHERE id = ?",
            (int(request_id),),
        ).fetchone()
    return dict(row) if row else None


def list_recovery_requests(status: str = "pending", limit: int = 50) -> list:
    """管理端查看找回申请；status 为空时返回全部。"""
    limit = max(1, min(int(limit or 50), 200))
    sql = (
        "SELECT id, user_id, username, contact, note, status, created_at, "
        "handled_at, handled_by FROM recovery_requests"
    )
    params = []
    if status:
        sql += " WHERE status = ?"
        params.append(str(status))
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def resolve_recovery_request(request_id: int, status: str, handled_by: str = "") -> dict:
    """把找回申请标记为 handled / rejected，并返回该申请。"""
    from core.auth.errors import AuthError

    status = str(status or "").strip().lower()
    if status not in ("handled", "rejected"):
        raise ValueError("处理结果只能是 handled 或 rejected")
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, user_id, username, contact, note, status FROM recovery_requests "
            "WHERE id = ?",
            (int(request_id),),
        ).fetchone()
        if row is None:
            raise AuthError("找回申请不存在", 404)
        conn.execute(
            "UPDATE recovery_requests SET status = ?, handled_at = ?, handled_by = ? "
            "WHERE id = ?",
            (status, int(time.time()), str(handled_by or "")[:40], int(request_id)),
        )
    result = dict(row)
    result["status"] = status
    return result
