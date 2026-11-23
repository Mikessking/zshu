#!/usr/bin/env python3
"""天游 · 模块数据库。

只保存本模块的游戏会话、金币账本、每日额度、道具目录与库存。
所有金币变动必须通过 economy 在事务内写入，禁止直接修改 wallets.coins。
"""

import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from core import dbutil

MODULE_DIR = Path(__file__).resolve().parent
_INITIALIZED = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS wallets (
    user_id INTEGER PRIMARY KEY,
    username TEXT NOT NULL DEFAULT '',
    coins INTEGER NOT NULL DEFAULT 0 CHECK(coins >= 0),
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    ts INTEGER NOT NULL,
    kind TEXT NOT NULL,
    amount INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    ref_type TEXT NOT NULL DEFAULT '',
    ref_id TEXT NOT NULL DEFAULT '',
    request_id TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_ledger_request
    ON ledger(user_id, request_id) WHERE request_id <> '';
CREATE INDEX IF NOT EXISTS idx_ledger_user ON ledger(user_id, id DESC);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    game_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    state TEXT NOT NULL DEFAULT '{}',
    reward INTEGER NOT NULL DEFAULT 0,
    request_id TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    finished_at INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_request
    ON sessions(user_id, request_id) WHERE request_id <> '';
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id, id DESC);

CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    request_id TEXT NOT NULL,
    response TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_actions_request
    ON actions(user_id, request_id);

CREATE TABLE IF NOT EXISTS daily (
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    plays INTEGER NOT NULL DEFAULT 0,
    reward INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(user_id, day)
);

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'title',
    price INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    sort INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS inventory (
    user_id INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    acquired_at INTEGER NOT NULL,
    PRIMARY KEY(user_id, item_id)
);
"""

ITEMS = (
    ("badge_cards", "纸牌徽章", "记忆翻牌玩家的身份徽章", "badge", 60, 10),
    ("badge_dice", "骰子徽章", "猜数字玩家的身份徽章", "badge", 60, 20),
    ("title_roamer", "漫游者", "天游大厅的入门称号", "title", 80, 30),
    ("frame_ink", "墨韵头像框", "深色墨韵风格的头像框", "frame", 120, 40),
    ("title_stargazer", "观星者", "在游戏中保持冷静的称号", "title", 150, 50),
    ("frame_jade", "青玉头像框", "青玉质感的头像框", "frame", 200, 60),
)


def db_path() -> Path:
    env = os.environ.get("MEIHUA_TIANYOU_DB")
    return Path(env) if env else MODULE_DIR / "data" / "tianyou.db"


def connect():
    """统一连接；写操作由 transaction() 显式 BEGIN IMMEDIATE。"""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = dbutil.connect(path, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_db() -> None:
    key = str(db_path())
    if key in _INITIALIZED:
        return
    init_db()
    _INITIALIZED.add(key)


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT OR IGNORE INTO items "
            "(id, name, description, kind, price, enabled, sort) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            ITEMS,
        )


@contextmanager
def transaction():
    """写事务：BEGIN IMMEDIATE 串行化同一数据库上的并发写入。"""
    ensure_db()
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def now_ms() -> int:
    return int(time.time() * 1000)
