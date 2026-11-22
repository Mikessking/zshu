#!/usr/bin/env python3
"""公网配置库 network.db。

统一保存：公网访问配置、ESA 缓存状态、TLS 元数据与审计记录。
平台已取消 Nginx 与内置反向代理。旧 logs.db settings 键（network / esa_cache）
只在首次读取时一次性迁移到 network.db，之后只读兼容、不双写。
"""

import json
import sqlite3
import time
from copy import deepcopy

from core import config, dbutil

LEGACY_KEYS = {
    "public": "network",
    "esa_cache": "esa_cache",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    actor TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit(ts);
"""

_INITIALIZED = set()


def connect():
    config.NETWORK_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.NETWORK_DB_PATH, timeout=5)


def init_db() -> None:
    """建表；连接串固定，重复调用只执行一次。"""
    key = str(config.NETWORK_DB_PATH)
    if key in _INITIALIZED:
        return
    with connect() as conn:
        conn.executescript(_SCHEMA)
    _INITIALIZED.add(key)


def _legacy_read(legacy_key: str):
    """从旧 logs.db 读取原始字符串；失败返回 None。"""
    path = config.DB_PATH
    try:
        if not path.exists():
            return None
        with dbutil.connect(path, timeout=3) as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (legacy_key,)
            ).fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None


def _decode(raw: str):
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def load_json(key: str, default=None):
    """优先 network.db；缺失时读取旧键并一次性迁移；否则返回默认值。"""
    init_db()
    try:
        with connect() as conn:
            row = conn.execute(
                "SELECT value FROM config WHERE key = ?", (key,)
            ).fetchone()
        if row:
            data = _decode(row[0])
            if isinstance(data, dict):
                return data
    except sqlite3.Error:
        pass

    legacy_key = LEGACY_KEYS.get(key, key)
    raw = _legacy_read(legacy_key)
    data = _decode(raw) if raw else None
    if isinstance(data, dict):
        try:
            save_json(key, data, actor="migration")
            audit("migration", "迁移旧配置", "settings." + legacy_key, "已写入 network.db")
        except sqlite3.Error:
            # 只读磁盘或数据库异常时仍然返回旧配置，不阻断服务启动。
            pass
        return data
    return deepcopy(default) if default is not None else {}


def save_json(key: str, value, actor: str = "local") -> None:
    """只写 network.db；旧 logs.db 保持原样用于回滚。"""
    init_db()
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO config (key, value, updated_at) VALUES (?, ?, ?)",
            (key, json.dumps(value, ensure_ascii=False), int(time.time())),
        )


def audit(actor: str, action: str, target: str = "", detail: str = "", result: str = "ok"):
    """记录公网/网关相关操作；审计表最多保留 2000 条。"""
    try:
        init_db()
        with connect() as conn:
            conn.execute(
                "INSERT INTO audit (ts, actor, action, target, detail, result) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (int(time.time()), actor[:60], action[:80], target[:200], detail[:1000], result[:20]),
            )
            conn.execute(
                "DELETE FROM audit WHERE id NOT IN "
                "(SELECT id FROM audit ORDER BY id DESC LIMIT 2000)"
            )
    except sqlite3.Error:
        pass


def list_audit(limit: int = 100) -> list:
    init_db()
    limit = max(1, min(int(limit or 100), 500))
    try:
        with connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT ts, actor, action, target, detail, result "
                "FROM audit ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error:
        return []


def ensure_migrated() -> list:
    """启动时迁移三个旧配置键，返回迁移说明。"""
    migrated = []
    for key in ("public", "esa_cache"):
        before = load_json(key, {})
        if before:
            migrated.append(key)
    return migrated
