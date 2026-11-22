#!/usr/bin/env python3
"""天枢 · 模块数据库 tianshu.db。

只保存本模块的问卦记录与 AI 调用记录；核心用户、会话、平台日志和公网
配置都不在这里读写。
"""

import json
import sqlite3
import time

from core import config, dbutil

RECORD_LIMIT_PER_USER = 100
AI_USAGE_KEEP_DAYS = 90
_INITIALIZED = set()


def connect():
    config.TIANSHU_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.TIANSHU_DB_PATH, timeout=5)


def ensure_db() -> None:
    """确保本模块数据库表存在；迁移来的旧库会补齐缺少的表。"""
    key = str(config.TIANSHU_DB_PATH)
    if key in _INITIALIZED:
        return
    init_db()
    _INITIALIZED.add(key)


def init_db() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL DEFAULT '',
                ts INTEGER NOT NULL,
                mode TEXT NOT NULL DEFAULT '',
                question TEXT NOT NULL DEFAULT '',
                hexagram TEXT NOT NULL DEFAULT '',
                detail TEXT NOT NULL DEFAULT '',
                vals TEXT NOT NULL DEFAULT '',
                analysis TEXT NOT NULL DEFAULT '',
                ai_at INTEGER NOT NULL DEFAULT 0,
                ai_model TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_records_user ON records(user_id, id DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL DEFAULT '',
                ip TEXT NOT NULL DEFAULT '',
                day TEXT NOT NULL,
                ts INTEGER NOT NULL,
                ok INTEGER NOT NULL DEFAULT 0,
                tokens INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_usage_user_day ON ai_usage(user_id, day)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_usage_ip_day ON ai_usage(ip, day)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_usage_ts ON ai_usage(ts)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS record_tombstones (
                record_id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                deleted_at INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tombstones_user "
            "ON record_tombstones(user_id, deleted_at)"
        )


def _trim_records(conn, user_id: int) -> None:
    """超出账号上限的旧记录转为删除墓碑，保证离线客户端能同步删除。"""
    rows = conn.execute(
        "SELECT id FROM records WHERE user_id = ? ORDER BY id DESC LIMIT -1 OFFSET ?",
        (user_id, RECORD_LIMIT_PER_USER),
    ).fetchall()
    if not rows:
        return
    now_ms = int(time.time() * 1000)
    ids = [(int(row[0]), user_id, now_ms) for row in rows]
    conn.executemany(
        "INSERT OR REPLACE INTO record_tombstones (record_id, user_id, deleted_at) "
        "VALUES (?, ?, ?)",
        ids,
    )
    conn.executemany("DELETE FROM records WHERE id = ?", [(item[0],) for item in ids])
    # 每个账号只保留最近 500 条墓碑，避免长期膨胀。
    conn.execute(
        "DELETE FROM record_tombstones WHERE user_id = ? AND record_id NOT IN "
        "(SELECT record_id FROM record_tombstones WHERE user_id = ? "
        "ORDER BY deleted_at DESC LIMIT 500)",
        (user_id, user_id),
    )


def insert_record(
    user_id: int,
    username: str,
    mode: str,
    question: str,
    hexagram: str,
    detail: str,
    vals: str = "",
    analysis: str = "",
    ai_model: str = "",
) -> int:
    ensure_db()
    now_ms = int(time.time() * 1000)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO records "
            "(user_id, username, ts, mode, question, hexagram, detail, vals, "
            "analysis, ai_at, ai_model) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                username,
                now_ms,
                mode,
                question,
                hexagram,
                detail,
                vals,
                analysis,
                now_ms if analysis else 0,
                ai_model,
            ),
        )
        record_id = int(cur.lastrowid)
        _trim_records(conn, user_id)
    return record_id


def update_record_analysis(user_id: int, record_id: int, analysis: str, ai_model: str) -> bool:
    ensure_db()
    with connect() as conn:
        cur = conn.execute(
            "UPDATE records SET analysis = ?, ai_at = ?, ai_model = ? "
            "WHERE id = ? AND user_id = ?",
            (analysis, int(time.time() * 1000), ai_model, record_id, user_id),
        )
        return cur.rowcount > 0


def list_user_records(user: dict, limit: int = 10, offset: int = 0) -> tuple:
    ensure_db()
    limit = max(1, min(int(limit or 10), RECORD_LIMIT_PER_USER))
    offset = max(0, min(int(offset or 0), 100000))
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        total = conn.execute(
            "SELECT COUNT(*) FROM records WHERE user_id = ? AND username = ?",
            (user["id"], user["username"]),
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT id, ts, mode, question, hexagram, detail, analysis, "
            "ai_at, ai_model FROM records "
            "WHERE user_id = ? AND username = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (user["id"], user["username"], limit, offset),
        ).fetchall()
    return [dict(row) for row in rows], int(total or 0)


def get_user_record(user: dict, record_id: int):
    """按 ID 读取当前用户的一条记录；不存在或不属于该用户时返回 None。"""
    ensure_db()
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, ts, mode, question, hexagram, detail, vals, analysis, "
            "ai_at, ai_model FROM records "
            "WHERE id = ? AND user_id = ? AND username = ?",
            (int(record_id), user["id"], user["username"]),
        ).fetchone()
    return dict(row) if row else None


def delete_user_record(user: dict, record_id: int) -> bool:
    """删除当前用户的一条记录；不会触碰其他用户数据。"""
    ensure_db()
    now_ms = int(time.time() * 1000)
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM records WHERE id = ? AND user_id = ? AND username = ?",
            (int(record_id), user["id"], user["username"]),
        ).rowcount
        if int(deleted or 0) > 0:
            conn.execute(
                "INSERT OR REPLACE INTO record_tombstones "
                "(record_id, user_id, deleted_at) VALUES (?, ?, ?)",
                (int(record_id), user["id"], now_ms),
            )
    return int(deleted or 0) > 0


def sync_records(user: dict, since_ms: int = 0, limit: int = 200) -> tuple:
    """离线增量同步：返回 since 之后新建的记录与已删除的记录 ID。

    server_time 是本次同步的服务端毫秒时间，客户端完整合并后用它作为下次 since。
    """
    ensure_db()
    since = max(0, int(since_ms or 0))
    limit = max(1, min(int(limit or 200), 500))
    # 游标必须在查询前取，避免漏掉查询与返回之间新建的记录。
    now_ms = int(time.time() * 1000)
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, ts, mode, question, hexagram, detail, vals, analysis, "
            "ai_at, ai_model FROM records "
            "WHERE user_id = ? AND username = ? AND ts > ? "
            "ORDER BY ts ASC, id ASC LIMIT ?",
            (user["id"], user["username"], since, limit),
        ).fetchall()
        deleted = [
            int(row[0])
            for row in conn.execute(
                "SELECT record_id FROM record_tombstones "
                "WHERE user_id = ? AND deleted_at > ? "
                "ORDER BY deleted_at ASC LIMIT 500",
                (user["id"], since),
            ).fetchall()
        ]
    casts = [dict(row) for row in rows]
    return casts, deleted, now_ms, len(casts) >= limit


def list_records(user_id: int, limit: int = 100, offset: int = 0) -> list:
    ensure_db()
    limit = max(1, min(int(limit or 100), RECORD_LIMIT_PER_USER))
    offset = max(0, min(int(offset or 0), 100000))
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, user_id, username, ts, mode, question, hexagram, "
            "detail, analysis, ai_at, ai_model FROM records "
            "WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
            (user_id, limit, offset),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_user_data(user_id: int) -> dict:
    """账号注销时清理本模块属于该用户的记录与 AI 使用记录。"""
    ensure_db()
    with connect() as conn:
        records = conn.execute(
            "DELETE FROM records WHERE user_id = ?", (int(user_id),)
        ).rowcount
        usage = conn.execute(
            "DELETE FROM ai_usage WHERE user_id = ?", (int(user_id),)
        ).rowcount
        conn.execute(
            "DELETE FROM record_tombstones WHERE user_id = ?", (int(user_id),)
        )
    return {"records": int(records or 0), "ai_usage": int(usage or 0)}


def count_records() -> int:
    ensure_db()
    try:
        with connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM records").fetchone()[0])
    except sqlite3.Error:
        return 0


def count_ai_usage(user_id: int, day: str, ip: str = "") -> int:
    """只统计成功完成的解卦，失败调用不占用每日额度。"""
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


def count_ai_usage_all(day: str) -> int:
    """统计某天全模块成功解卦次数（管理端状态展示用）。"""
    ensure_db()
    with connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM ai_usage WHERE day = ? AND ok = 1", (day,)
        ).fetchone()
    return int(row[0]) if row else 0


def start_ai_usage(user: dict, ip: str, day: str) -> int:
    ensure_db()
    cutoff = int(time.time()) - AI_USAGE_KEEP_DAYS * 86400
    with connect() as conn:
        # 顺带清理过期调用记录，避免 ai_usage 无限增长。
        conn.execute("DELETE FROM ai_usage WHERE ts < ?", (cutoff,))
        cur = conn.execute(
            "INSERT INTO ai_usage (user_id, username, ip, day, ts, ok, tokens) "
            "VALUES (?, ?, ?, ?, ?, 0, 0)",
            (user["id"], user["username"], ip, day, int(time.time())),
        )
        return int(cur.lastrowid)


def finish_ai_usage(usage_id: int, ok: bool, tokens: int = 0) -> None:
    ensure_db()
    try:
        with connect() as conn:
            conn.execute(
                "UPDATE ai_usage SET ok = ?, tokens = ? WHERE id = ?",
                (1 if ok else 0, max(0, int(tokens)), usage_id),
            )
    except Exception:
        pass


def save_vals(vals) -> str:
    try:
        return json.dumps(vals, ensure_ascii=False)
    except Exception:
        return ""
