#!/usr/bin/env python3
"""平台日志库 journal.db：服务日志、前台日志与日志查询。

日志与设置、访问统计分开存放，避免日志膨胀影响主库。
"""

import sqlite3
import time
from datetime import datetime, timezone

from core import config, dbutil


def connect():
    config.JOURNAL_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.JOURNAL_DB_PATH, timeout=5)


def init_db() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                level TEXT NOT NULL,
                tag TEXT NOT NULL,
                msg TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                device TEXT NOT NULL DEFAULT '',
                received_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_ts ON logs(ts)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_level ON logs(level)")


def trim(conn) -> None:
    """按最大 id 保留最近 MAX_LOG_ROWS 条，避免全表排序。"""
    row = conn.execute("SELECT MAX(id) FROM logs").fetchone()
    max_id = int(row[0]) if row and row[0] is not None else 0
    if max_id > config.MAX_LOG_ROWS:
        conn.execute("DELETE FROM logs WHERE id <= ?", (max_id - config.MAX_LOG_ROWS,))


def migrate_legacy_logs() -> None:
    """把旧 logs.db 中的 logs 表迁移到独立日志库后移除旧表。"""
    legacy_path = config.DB_PATH
    if config.JOURNAL_DB_PATH == legacy_path or not legacy_path.exists():
        return
    try:
        with dbutil.connect(legacy_path, timeout=10) as legacy:
            exists = legacy.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'logs'"
            ).fetchone()
            if not exists:
                return
            cursor = legacy.execute(
                "SELECT id, ts, level, tag, msg, detail, device, received_at FROM logs"
            )
            copied = 0
            with connect() as journal:
                while True:
                    batch = cursor.fetchmany(500)
                    if not batch:
                        break
                    journal.executemany(
                        "INSERT OR IGNORE INTO logs "
                        "(id, ts, level, tag, msg, detail, device, received_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        batch,
                    )
                    copied += len(batch)
                trim(journal)
        with dbutil.connect(legacy_path, timeout=10) as legacy:
            legacy.execute("DROP TABLE IF EXISTS logs")
    except Exception as exc:
        print("历史日志迁移失败：" + str(exc))
        return
    if copied:
        print("已将 " + str(copied) + " 条历史日志迁移到 " + config.JOURNAL_DB_PATH.name)


def write(level: str, tag: str, message: str, detail: str = "", device: str = "server") -> None:
    try:
        with connect() as conn:
            conn.execute(
                "INSERT INTO logs (ts, level, tag, msg, detail, device, received_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    int(time.time() * 1000),
                    level,
                    tag,
                    message,
                    detail,
                    device,
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )
            trim(conn)
    except Exception:
        pass


_COUNT_CACHE = {"ts": 0.0, "value": 0}


def count() -> int:
    """健康检查用的日志条数；5 秒缓存，避免每次请求全表统计。"""
    now = time.time()
    if now - _COUNT_CACHE["ts"] < 5:
        return int(_COUNT_CACHE["value"])
    try:
        with connect() as conn:
            value = int(conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0])
    except Exception:
        value = 0
    _COUNT_CACHE["ts"] = now
    _COUNT_CACHE["value"] = value
    return value


def query(level: str = "", limit: int = 300) -> dict:
    limit = max(1, min(int(limit or 300), 2000))
    where, params = [], []
    level = (level or "").upper()
    if level in ("INFO", "WARN", "ERROR"):
        where.append("level = ?")
        params.append(level)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        total = conn.execute("SELECT COUNT(*) FROM logs" + clause, params).fetchone()[0]
        rows = conn.execute(
            "SELECT id, ts AS t, level, tag, msg, detail, device, received_at "
            "FROM logs" + clause + " ORDER BY id DESC LIMIT ?",
            params + [limit],
        ).fetchall()
    return {
        "count": len(rows),
        "total": int(total or 0),
        "max_rows": config.MAX_LOG_ROWS,
        "logs": [dict(row) for row in reversed(rows)],
    }


def clear() -> int:
    with connect() as conn:
        deleted = int(conn.execute("DELETE FROM logs").rowcount or 0)
    _COUNT_CACHE["ts"] = 0.0
    _COUNT_CACHE["value"] = 0
    return deleted
