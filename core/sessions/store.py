#!/usr/bin/env python3
"""会话存储：Cookie 会话与 App Token 会话共用 sessions 表。

- scope：front（普通用户）/ admin（管理员），两者互不影响。
- client：web / app，便于后续 App 化区分终端。
- device_id：App 设备标识，可为空。
- refresh_hash：App 刷新令牌的哈希，只存哈希不存明文。
- refresh_expires_at：刷新令牌过期时间；访问令牌仍按 expires_at 的 7 天校验。
"""

import hashlib
import secrets
import sqlite3
import time

from core import config, dbutil

SESSION_TTL = 7 * 24 * 3600
REFRESH_TTL = 30 * 24 * 3600


def connect():
    config.USER_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.USER_DB_PATH, timeout=5)


def init_db() -> None:
    """建表并补齐 client / device_id / refresh_hash / refresh_expires_at 字段。"""
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                scope TEXT NOT NULL DEFAULT 'front',
                client TEXT NOT NULL DEFAULT 'web',
                device_id TEXT NOT NULL DEFAULT '',
                refresh_hash TEXT NOT NULL DEFAULT '',
                refresh_expires_at INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )
        columns = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
        for name, ddl in (
            ("client", "ALTER TABLE sessions ADD COLUMN client TEXT NOT NULL DEFAULT 'web'"),
            ("device_id", "ALTER TABLE sessions ADD COLUMN device_id TEXT NOT NULL DEFAULT ''"),
            ("refresh_hash", "ALTER TABLE sessions ADD COLUMN refresh_hash TEXT NOT NULL DEFAULT ''"),
            (
                "refresh_expires_at",
                "ALTER TABLE sessions ADD COLUMN refresh_expires_at INTEGER NOT NULL DEFAULT 0",
            ),
        ):
            if name not in columns:
                conn.execute(ddl)
        # 旧库只有 refresh_hash：按原创建时间补出 30 天刷新有效期。
        conn.execute(
            "UPDATE sessions SET refresh_expires_at = expires_at + ? "
            "WHERE refresh_hash != '' AND refresh_expires_at = 0",
            (REFRESH_TTL - SESSION_TTL,),
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_refresh ON sessions(refresh_hash)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_refresh_expires "
            "ON sessions(refresh_expires_at)"
        )
        _delete_expired(conn, int(time.time()))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _delete_expired(conn, now: int) -> int:
    """删除已经彻底失效的会话：无刷新令牌按访问期限，有刷新令牌按刷新期限。"""
    deleted = conn.execute(
        "DELETE FROM sessions WHERE "
        "(refresh_expires_at != 0 AND refresh_expires_at <= ?) OR "
        "(refresh_expires_at = 0 AND expires_at <= ?)",
        (int(now), int(now)),
    ).rowcount
    return int(deleted or 0)


def _insert_session(conn, user_id, scope, client, device_id, token, refresh, now):
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, scope, "
        "client, device_id, refresh_hash, refresh_expires_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            _hash(token),
            int(user_id),
            now,
            now + SESSION_TTL,
            scope,
            "app" if client == "app" else "web",
            str(device_id or "")[:80],
            _hash(refresh) if refresh else "",
            now + REFRESH_TTL if refresh else 0,
        ),
    )


def create_session(
    user_id: int,
    scope: str = "front",
    client: str = "web",
    device_id: str = "",
    with_refresh: bool = False,
):
    """创建会话；with_refresh=True 时同时返回 App 刷新令牌。"""
    if scope not in ("front", "admin"):
        raise ValueError("invalid session scope")
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    refresh = secrets.token_urlsafe(48) if with_refresh else ""
    with connect() as conn:
        _delete_expired(conn, now)
        _insert_session(
            conn, user_id, scope, client, device_id, token, refresh, now
        )
    if with_refresh:
        return token, refresh
    return token


def get_session_user(token: str, scope: str = "front"):
    if not token:
        return None
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT u.id, u.username, u.role
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ? AND s.scope = ?
              AND u.banned = 0
            """,
            (_hash(token), int(time.time()), scope),
        ).fetchone()
    return {"id": row["id"], "username": row["username"], "role": row["role"]} if row else None


def get_session_meta(token: str, scope: str = "front"):
    """返回会话的 client/device_id 等元数据，不返回用户名。"""
    if not token:
        return None
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT user_id, client, device_id FROM sessions "
            "WHERE token_hash = ? AND expires_at > ? AND scope = ?",
            (_hash(token), int(time.time()), scope),
        ).fetchone()
    return dict(row) if row else None


def refresh_session(refresh_token: str):
    """用刷新令牌换新访问令牌，旧会话记录立即失效。

    轮换后保留原会话的 client 与 device_id，避免刷新一次就丢失设备标识。
    删除旧会话与写入新会话在同一事务内完成：任一步失败都会回滚，
    不会出现“旧令牌已失效、新令牌未写入”的登出状态。
    """
    if not refresh_token:
        raise ValueError("缺少刷新令牌")
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    refresh = secrets.token_urlsafe(48)
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, user_id, scope, client, device_id FROM sessions "
            "WHERE refresh_hash = ? AND refresh_expires_at > ?",
            (_hash(refresh_token), now),
        ).fetchone()
        if row is None:
            raise ValueError("刷新令牌无效或已过期")
        # 原子消费：只有真正删除成功的一方才允许签发新令牌，
        # 并发重放同一 refresh_token 时另一方 rowcount=0，直接拒绝。
        consumed = conn.execute(
            "DELETE FROM sessions WHERE id = ?", (row["id"],)
        ).rowcount
        if int(consumed or 0) != 1:
            raise ValueError("刷新令牌无效或已过期")
        _insert_session(
            conn,
            row["user_id"],
            row["scope"],
            row["client"] or "app",
            row["device_id"] or "",
            token,
            refresh,
            now,
        )
    user = get_session_user(token, row["scope"])
    return token, refresh, user


def logout_user(token: str) -> None:
    if not token:
        return
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def logout_refresh(refresh_token: str) -> None:
    if not refresh_token:
        return
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE refresh_hash = ?", (_hash(refresh_token),))


def delete_for_user(user_id: int) -> int:
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM sessions WHERE user_id = ?", (user_id,)
        ).rowcount
    return int(deleted or 0)


def list_user_sessions(user_id: int, current_token: str = "", scope: str = "front") -> list:
    """列出用户当前有效的会话（网页与 App），并标记当前请求所用会话。"""
    current_hash = _hash(current_token) if current_token else ""
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        now = int(time.time())
        rows = conn.execute(
            "SELECT id, client, device_id, created_at, expires_at, "
            "refresh_expires_at, token_hash "
            "FROM sessions WHERE user_id = ? AND scope = ? "
            "AND (expires_at > ? OR refresh_expires_at > ?) "
            "ORDER BY id DESC",
            (int(user_id), scope, now, now),
        ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "client": row["client"],
            "device_id": row["device_id"],
            "created_at": int(row["created_at"]),
            "expires_at": int(row["expires_at"]),
            "refresh_expires_at": int(row["refresh_expires_at"] or 0),
            "current": bool(current_hash) and row["token_hash"] == current_hash,
        }
        for row in rows
    ]


def get_session(user_id: int, session_id: int, scope: str = "front"):
    """按 ID 读取属于该用户的会话元数据，用于下线前定位推送设备。"""
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, client, device_id FROM sessions "
            "WHERE id = ? AND user_id = ? AND scope = ?",
            (int(session_id), int(user_id), scope),
        ).fetchone()
    return dict(row) if row else None


def revoke_session(user_id: int, session_id: int, scope: str = "front") -> int:
    """下线指定会话；只能删除属于该用户、指定 scope 的会话。"""
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM sessions WHERE id = ? AND user_id = ? AND scope = ?",
            (int(session_id), int(user_id), scope),
        ).rowcount
    return int(deleted or 0)


def revoke_other_sessions(user_id: int, keep_token: str, scope: str = "front") -> int:
    """下线该用户除当前令牌外的全部会话。"""
    with connect() as conn:
        if keep_token:
            deleted = conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND scope = ? AND token_hash != ?",
                (int(user_id), scope, _hash(keep_token)),
            ).rowcount
        else:
            deleted = conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND scope = ?",
                (int(user_id), scope),
            ).rowcount
    return int(deleted or 0)


def delete_user_sessions(user_id: int, scope: str = "front") -> int:
    """退出全部设备：删除该用户指定 scope 的所有会话（不影响管理端会话）。"""
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM sessions WHERE user_id = ? AND scope = ?",
            (int(user_id), scope),
        ).rowcount
    return int(deleted or 0)


def clear_all_sessions() -> int:
    """显式清空全部会话（后台清理、重置等场景使用）。"""
    with connect() as conn:
        deleted = conn.execute("DELETE FROM sessions").rowcount
    return int(deleted or 0)


def clear_web_sessions() -> int:
    """服务启动时调用：只清空网页会话，保留 App 会话。

    App 使用 Bearer Token，跨服务重启保留可以避免用户每次部署/重启都被踢下线；
    网页 Cookie 仍按原安全策略在启动时清空。
    """
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM sessions WHERE NOT (scope = 'front' AND client = 'app')"
        ).rowcount
    return int(deleted or 0)


def count_app_sessions() -> int:
    """当前有效的 App 会话数（用于启动日志）。"""
    with connect() as conn:
        now = int(time.time())
        row = conn.execute(
            "SELECT COUNT(*) FROM sessions "
            "WHERE scope = 'front' AND client = 'app' "
            "AND (expires_at > ? OR refresh_expires_at > ?)",
            (now, now),
        ).fetchone()
    return int(row[0] or 0) if row else 0


def prune_sessions() -> int:
    with connect() as conn:
        return _delete_expired(conn, int(time.time()))


def clear_admin_sessions(username: str = "") -> int:
    with connect() as conn:
        if username:
            deleted = conn.execute(
                "DELETE FROM sessions WHERE scope = 'admin' OR user_id = "
                "(SELECT id FROM users WHERE username_lower = ?)",
                (username.strip().lower(),),
            ).rowcount
        else:
            deleted = conn.execute("DELETE FROM sessions WHERE scope = 'admin'").rowcount
    return int(deleted or 0)


def active_count() -> int:
    with connect() as conn:
        now = int(time.time())
        row = conn.execute(
            "SELECT COUNT(*) FROM sessions "
            "WHERE expires_at > ? OR refresh_expires_at > ?",
            (now, now),
        ).fetchone()
    return int(row[0]) if row else 0
