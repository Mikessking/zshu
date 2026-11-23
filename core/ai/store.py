#!/usr/bin/env python3
"""AI 模块独立存储：调用用量、额度统计与用户清理（data/ai.db）。"""

import time

from core import config, dbutil

KEEP_DAYS = 90
_INITIALIZED = set()


def connect():
    config.AI_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.AI_DB_PATH, timeout=5)


def ensure_db() -> None:
    key = str(config.AI_DB_PATH)
    if key in _INITIALIZED:
        return
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task TEXT NOT NULL DEFAULT 'divination',
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL DEFAULT '',
                ip TEXT NOT NULL DEFAULT '',
                day TEXT NOT NULL,
                ts INTEGER NOT NULL,
                ok INTEGER NOT NULL DEFAULT 0,
                latency_ms INTEGER NOT NULL DEFAULT 0,
                tokens INTEGER NOT NULL DEFAULT 0,
                model TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_usage_user "
            "ON ai_usage(user_id, day, ok)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_usage_ip "
            "ON ai_usage(ip, day, ok)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_usage_day ON ai_usage(day, ok)"
        )
    _INITIALIZED.add(key)


def count_usage(user_id: int, day: str, ip: str = "") -> int:
    """只统计成功完成的调用，失败调用不占用每日额度。"""
    ensure_db()
    with connect() as conn:
        if ip:
            row = conn.execute(
                "SELECT COUNT(*) FROM ai_usage WHERE ip = ? AND day = ? AND ok = 1",
                (ip, day),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) FROM ai_usage WHERE user_id = ? AND day = ? AND ok = 1",
                (user_id, day),
            ).fetchone()
    return int(row[0]) if row else 0


def count_all(day: str) -> int:
    ensure_db()
    with connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM ai_usage WHERE day = ? AND ok = 1", (day,)
        ).fetchone()
    return int(row[0]) if row else 0


def start_usage(task: str, user: dict, ip: str, day: str) -> int:
    ensure_db()
    cutoff = int(time.time()) - KEEP_DAYS * 86400
    with connect() as conn:
        conn.execute("DELETE FROM ai_usage WHERE ts < ?", (cutoff,))
        cur = conn.execute(
            "INSERT INTO ai_usage (task, user_id, username, ip, day, ts, ok) "
            "VALUES (?, ?, ?, ?, ?, ?, 0)",
            (
                str(task)[:32],
                int(user["id"]),
                str(user.get("username") or "")[:64],
                str(ip or "")[:64],
                day,
                int(time.time()),
            ),
        )
        return int(cur.lastrowid)


def finish_usage(
    usage_id: int,
    ok: bool,
    latency_ms: int = 0,
    tokens: int = 0,
    model: str = "",
) -> bool:
    """写入调用结果；失败返回 False，由调用方记录告警，避免静默吞错。"""
    ensure_db()
    for attempt in (1, 2):
        try:
            with connect() as conn:
                conn.execute(
                    "UPDATE ai_usage SET ok = ?, latency_ms = ?, tokens = ?, model = ? "
                    "WHERE id = ?",
                    (
                        1 if ok else 0,
                        max(0, int(latency_ms)),
                        max(0, int(tokens)),
                        str(model or "")[:64],
                        int(usage_id),
                    ),
                )
            return True
        except Exception:
            if attempt == 2:
                return False


def delete_user_data(user_id: int) -> dict:
    """账号注销时清理该用户的 AI 用量记录。"""
    ensure_db()
    with connect() as conn:
        count = conn.execute(
            "DELETE FROM ai_usage WHERE user_id = ?", (int(user_id),)
        ).rowcount
    return {"ai_usage": int(count or 0)}
