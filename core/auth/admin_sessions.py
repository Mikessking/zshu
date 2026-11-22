#!/usr/bin/env python3
"""超管会话与一次性登录票据。

超管账户与口令只保存在 superadmin.vault；本模块只保存：
- admin_sessions：网页管理端会话令牌哈希
- admin_tickets：服务器本机综合管理器签发的一次性登录票据

用户账户与会话仍在 users.db，二者完全分离，互不共用 Cookie 或凭据。
"""

import hashlib
import secrets
import time

from core import config, dbutil

SESSION_TTL = 12 * 3600
TICKET_TTL = 120

SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_hash TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_admin_sessions_expires ON admin_sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_admin_tickets_expires ON admin_tickets(expires_at);
"""

_INITIALIZED = set()


def connect():
    config.ADMIN_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.ADMIN_DB_PATH, timeout=5)


def init_db() -> None:
    key = str(config.ADMIN_DB_PATH)
    if key in _INITIALIZED:
        return
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.execute("DELETE FROM admin_sessions WHERE expires_at <= ?", (int(time.time()),))
        conn.execute("DELETE FROM admin_tickets WHERE expires_at <= ?", (int(time.time()),))
    _INITIALIZED.add(key)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_session(username: str) -> str:
    init_db()
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with connect() as conn:
        conn.execute(
            "INSERT INTO admin_sessions (token_hash, username, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (_hash(token), str(username), now, now + SESSION_TTL),
        )
    return token


def get_user(token: str):
    if not token:
        return None
    init_db()
    with connect() as conn:
        row = conn.execute(
            "SELECT username FROM admin_sessions WHERE token_hash = ? AND expires_at > ?",
            (_hash(token), int(time.time())),
        ).fetchone()
    if not row:
        return None
    return {"id": 0, "username": row[0], "role": "admin"}


def logout(token: str) -> None:
    if not token:
        return
    init_db()
    with connect() as conn:
        conn.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (_hash(token),))


def clear_all() -> int:
    """服务启动或超管凭证变更时清空全部管理端会话。"""
    init_db()
    with connect() as conn:
        deleted = conn.execute("DELETE FROM admin_sessions").rowcount
        conn.execute("DELETE FROM admin_tickets")
    return int(deleted or 0)


def prune() -> int:
    init_db()
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM admin_sessions WHERE expires_at <= ?", (int(time.time()),)
        ).rowcount
        conn.execute(
            "DELETE FROM admin_tickets WHERE expires_at <= ?", (int(time.time()),)
        )
    return int(deleted or 0)


def create_ticket(username: str) -> str:
    """由服务器本机综合管理器调用，签发一次性登录票据。"""
    init_db()
    ticket = secrets.token_urlsafe(32)
    now = int(time.time())
    with connect() as conn:
        conn.execute(
            "INSERT INTO admin_tickets (ticket_hash, username, created_at, expires_at, used) "
            "VALUES (?, ?, ?, ?, 0)",
            (_hash(ticket), str(username), now, now + TICKET_TTL),
        )
    return ticket


def consume_ticket(ticket: str):
    """消费票据并返回超管用户名；票据只能使用一次且必须未过期。"""
    if not ticket:
        return None
    init_db()
    now = int(time.time())
    with connect() as conn:
        row = conn.execute(
            "SELECT id, username FROM admin_tickets "
            "WHERE ticket_hash = ? AND used = 0 AND expires_at > ?",
            (_hash(ticket), now),
        ).fetchone()
        if not row:
            return None
        changed = conn.execute(
            "UPDATE admin_tickets SET used = 1 WHERE id = ? AND used = 0", (row[0],)
        ).rowcount
        if changed != 1:
            return None
        return str(row[1])
