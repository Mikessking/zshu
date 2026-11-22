#!/usr/bin/env python3
"""推送设备与离线投递队列。

设计边界：
- 平台只负责登记设备令牌、持久化待发消息、按重试策略投递；
- APNs（iOS）与 FCM（Android）的签名需要 HTTP/2 与 ES256/RS256，
  Python 标准库无法完成，因此统一交给可配置的 relay 服务；
- relay 未配置时，消息保留在队列中，不影响登录、起卦等主流程。

环境变量：
- ZSHU_PUSH_RELAY_URL      relay 地址，留空表示未启用
- ZSHU_PUSH_RELAY_SECRET   与 relay 共享的 HMAC 密钥
- ZSHU_PUSH_INTERVAL       后台投递间隔秒数，默认 30
- ZSHU_PUSH_MAX_ATTEMPTS   单条消息最大尝试次数，默认 5
"""

import hashlib
import hmac
import json
import os
import sqlite3
import threading
import time
import urllib.request

from core import config, dbutil

RELAY_URL = os.environ.get("ZSHU_PUSH_RELAY_URL", "").strip()
RELAY_SECRET = os.environ.get("ZSHU_PUSH_RELAY_SECRET", "").strip()
INTERVAL = max(10, int(os.environ.get("ZSHU_PUSH_INTERVAL", "30")))
MAX_ATTEMPTS = max(1, min(int(os.environ.get("ZSHU_PUSH_MAX_ATTEMPTS", "5")), 20))
BATCH = 20
TOKEN_MIN, TOKEN_MAX = 8, 512
_PLATFORMS = ("ios", "android")
_INITIALIZED = set()
_WORKER = None
_STOP = threading.Event()


def connect():
    config.USER_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return dbutil.connect(config.USER_DB_PATH, timeout=5)


def ensure_db() -> None:
    key = str(config.USER_DB_PATH)
    if key in _INITIALIZED:
        return
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS push_devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token TEXT NOT NULL UNIQUE,
                platform TEXT NOT NULL DEFAULT 'ios',
                device_id TEXT NOT NULL DEFAULT '',
                app_version TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_push_devices_user "
            "ON push_devices(user_id, id DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS push_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                data TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'queued',
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                sent_at INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_push_outbox_status "
            "ON push_outbox(status, id)"
        )
    _INITIALIZED.add(key)


def is_configured() -> bool:
    return bool(RELAY_URL)


def register_device(
    user_id: int,
    token: str,
    platform: str,
    device_id: str = "",
    app_version: str = "",
) -> dict:
    ensure_db()
    token = str(token or "").strip()
    platform = str(platform or "").strip().lower()
    if platform not in _PLATFORMS:
        raise ValueError("platform 只能是 ios 或 android")
    if not (TOKEN_MIN <= len(token) <= TOKEN_MAX):
        raise ValueError("设备令牌长度不正确")
    now = int(time.time())
    with connect() as conn:
        # 同一令牌可能因换账号登录而归属变化，直接更新为当前账号。
        conn.execute(
            """
            INSERT INTO push_devices
                (user_id, token, platform, device_id, app_version,
                 created_at, last_seen_at, enabled)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(token) DO UPDATE SET
                user_id = excluded.user_id,
                platform = excluded.platform,
                device_id = excluded.device_id,
                app_version = excluded.app_version,
                last_seen_at = excluded.last_seen_at,
                enabled = 1
            """,
            (
                int(user_id), token, platform, str(device_id or "")[:80],
                str(app_version or "")[:20], now, now,
            ),
        )
    return {"platform": platform, "device_id": str(device_id or "")[:80]}


def unregister_device(user_id: int, token: str) -> int:
    ensure_db()
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM push_devices WHERE user_id = ? AND token = ?",
            (int(user_id), str(token or "").strip()),
        ).rowcount
    return int(deleted or 0)


def _mask(token: str) -> str:
    token = str(token or "")
    if len(token) <= 12:
        return token[:2] + "***"
    return token[:6] + "…" + token[-4:]


def list_devices(user_id: int) -> list:
    ensure_db()
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, platform, device_id, app_version, token, created_at, "
            "last_seen_at, enabled FROM push_devices WHERE user_id = ? "
            "ORDER BY id DESC",
            (int(user_id),),
        ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "platform": row["platform"],
            "device_id": row["device_id"],
            "app_version": row["app_version"],
            "token": _mask(row["token"]),
            "created_at": int(row["created_at"]),
            "last_seen_at": int(row["last_seen_at"]),
            "enabled": bool(row["enabled"]),
        }
        for row in rows
    ]


def enqueue(user_id: int, title: str, body: str, data: dict = None) -> int:
    ensure_db()
    title = str(title or "").strip()[:100]
    body = str(body or "").strip()[:500]
    if not title and not body:
        raise ValueError("推送标题和内容不能同时为空")
    payload = json.dumps(data or {}, ensure_ascii=False)[:4000]
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO push_outbox (user_id, title, body, data, status, created_at) "
            "VALUES (?, ?, ?, ?, 'queued', ?)",
            (int(user_id), title, body, payload, int(time.time())),
        )
        return int(cur.lastrowid)


def outbox_stats() -> dict:
    ensure_db()
    with connect() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) FROM push_outbox GROUP BY status"
        ).fetchall()
    return {str(row[0]): int(row[1]) for row in rows}


def _sign(body: bytes) -> str:
    if not RELAY_SECRET:
        return ""
    digest = hmac.new(RELAY_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def _send_one(device: dict, message: dict) -> None:
    payload = {
        "provider": "apns" if device["platform"] == "ios" else "fcm",
        "token": device["token"],
        "platform": device["platform"],
        "device_id": device["device_id"],
        "title": message["title"],
        "body": message["body"],
        "data": message["data"],
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        RELAY_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "zshu-push/1",
            "X-Zshu-Signature": _sign(body),
        },
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        if response.status >= 300:
            raise RuntimeError("relay 返回 " + str(response.status))


def deliver_pending(limit: int = BATCH) -> dict:
    """投递待发消息；未配置 relay 时保持队列不变。"""
    ensure_db()
    result = {"configured": is_configured(), "delivered": 0, "failed": 0, "skipped": 0}
    if not is_configured():
        return result
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        messages = conn.execute(
            "SELECT id, user_id, title, body, data, attempts FROM push_outbox "
            "WHERE status = 'queued' ORDER BY id ASC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
        for message in messages:
            devices = conn.execute(
                "SELECT token, platform, device_id FROM push_devices "
                "WHERE user_id = ? AND enabled = 1",
                (message["user_id"],),
            ).fetchall()
            if not devices:
                conn.execute(
                    "UPDATE push_outbox SET status = 'skipped', last_error = ? WHERE id = ?",
                    ("no_device", message["id"]),
                )
                result["skipped"] += 1
                continue
            try:
                data = json.loads(message["data"] or "{}")
            except Exception:
                data = {}
            info = {"title": message["title"], "body": message["body"], "data": data}
            try:
                for device in devices:
                    _send_one(dict(device), info)
            except Exception as exc:
                conn.execute(
                    "UPDATE push_outbox SET attempts = attempts + 1, last_error = ? "
                    "WHERE id = ?",
                    (str(exc)[:200], message["id"]),
                )
                result["failed"] += 1
                continue
            conn.execute(
                "UPDATE push_outbox SET status = 'sent', attempts = attempts + 1, "
                "sent_at = ? WHERE id = ?",
                (int(time.time()), message["id"]),
            )
            result["delivered"] += 1
        # 超过最大尝试次数的消息标记失败，避免无限重试。
        conn.execute(
            "UPDATE push_outbox SET status = 'failed' "
            "WHERE status = 'queued' AND attempts >= ?",
            (MAX_ATTEMPTS,),
        )
    return result


def purge_user_data(user_id: int) -> dict:
    """账号注销时清理推送设备与待发消息。"""
    ensure_db()
    with connect() as conn:
        devices = conn.execute(
            "DELETE FROM push_devices WHERE user_id = ?", (int(user_id),)
        ).rowcount
        messages = conn.execute(
            "DELETE FROM push_outbox WHERE user_id = ?", (int(user_id),)
        ).rowcount
    return {"devices": int(devices or 0), "messages": int(messages or 0)}


def _loop() -> None:
    while not _STOP.wait(INTERVAL):
        try:
            deliver_pending()
        except Exception:
            # 后台投递失败不写入用户可见错误，下一轮继续重试。
            pass


def start_worker() -> bool:
    """启动后台投递线程；未配置 relay 时返回 False。"""
    global _WORKER
    if not is_configured():
        return False
    if _WORKER and _WORKER.is_alive():
        return True
    _STOP.clear()
    _WORKER = threading.Thread(target=_loop, name="zshu-push", daemon=True)
    _WORKER.start()
    return True
