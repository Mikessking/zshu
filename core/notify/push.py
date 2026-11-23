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
import urllib.error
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
                sent_at INTEGER NOT NULL DEFAULT 0,
                claimed_at INTEGER NOT NULL DEFAULT 0,
                sent_devices TEXT NOT NULL DEFAULT '[]'
            )
            """
        )
        columns = {row[1] for row in conn.execute("PRAGMA table_info(push_outbox)")}
        for name, ddl in (
            ("claimed_at", "ALTER TABLE push_outbox ADD COLUMN claimed_at INTEGER NOT NULL DEFAULT 0"),
            ("sent_devices", "ALTER TABLE push_outbox ADD COLUMN sent_devices TEXT NOT NULL DEFAULT '[]'"),
        ):
            if name not in columns:
                conn.execute(ddl)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_push_outbox_status "
            "ON push_outbox(status, id)"
        )
    _INITIALIZED.add(key)


def is_configured() -> bool:
    return bool(RELAY_URL and RELAY_SECRET)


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
    payload = json.dumps(data or {}, ensure_ascii=False)
    if len(payload.encode("utf-8")) > 4000:
        raise ValueError("推送附加数据过大（最多 4000 字节）")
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


class PushDeliveryError(RuntimeError):
    """relay 投递失败；permanent=True 表示设备令牌已失效。"""

    def __init__(self, message: str, permanent: bool = False, status: int = 0, code: str = ""):
        super().__init__(message)
        self.permanent = bool(permanent)
        self.status = int(status or 0)
        self.code = str(code or "")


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
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            if response.status >= 300:
                raise PushDeliveryError("relay 返回 " + str(response.status))
    except urllib.error.HTTPError as exc:
        raw = exc.read(4000).decode("utf-8", "replace")
        try:
            payload_data = json.loads(raw)
        except Exception:
            payload_data = {}
        permanent = bool(payload_data.get("permanent")) or exc.code in (400, 404, 410)
        detail = str(payload_data.get("error") or raw or ("HTTP " + str(exc.code)))[:200]
        raise PushDeliveryError(
            detail,
            permanent=permanent,
            status=exc.code,
            code=str(payload_data.get("provider_code") or ""),
        ) from exc
    except urllib.error.URLError as exc:
        raise PushDeliveryError("relay 网络错误：" + str(exc.reason)) from exc


def _claim_pending(limit: int) -> list:
    """原子领取待发消息；崩溃后超过 30 分钟的 sending 消息允许重新领取。"""
    now = int(time.time())
    stale = now - 1800
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT id, user_id, title, body, data, attempts, sent_devices "
            "FROM push_outbox "
            "WHERE status = 'queued' OR (status = 'sending' AND claimed_at <= ?) "
            "ORDER BY id ASC LIMIT ?",
            (stale, max(1, min(int(limit), 100))),
        ).fetchall()
        claimed = []
        for row in rows:
            changed = conn.execute(
                "UPDATE push_outbox SET status = 'sending', claimed_at = ? "
                "WHERE id = ? AND (status = 'queued' "
                "OR (status = 'sending' AND claimed_at <= ?))",
                (now, row["id"], stale),
            ).rowcount
            if changed:
                claimed.append(dict(row))
    return claimed


def _devices_for_user(user_id: int) -> list:
    with connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT token, platform, device_id FROM push_devices "
            "WHERE user_id = ? AND enabled = 1",
            (int(user_id),),
        ).fetchall()
    return [dict(row) for row in rows]


def _parse_sent(raw) -> set:
    try:
        values = json.loads(raw or "[]")
        if isinstance(values, list):
            return {str(item) for item in values if item}
    except Exception:
        pass
    return set()


def _delete_invalid_token(token: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM push_devices WHERE token = ?", (str(token),))


def _update_outbox(message_id: int, status: str, attempts: int, last_error: str,
                   sent_tokens: set, sent_at: int = 0) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE push_outbox SET status = ?, attempts = ?, last_error = ?, "
            "sent_devices = ?, sent_at = ?, claimed_at = 0 WHERE id = ?",
            (
                status,
                int(attempts),
                str(last_error or "")[:200],
                json.dumps(sorted(sent_tokens), ensure_ascii=False),
                int(sent_at or 0),
                int(message_id),
            ),
        )


def deliver_pending(limit: int = BATCH) -> dict:
    """投递待发消息；未配置 relay 或缺少签名密钥时保持队列不变。"""
    ensure_db()
    result = {"configured": is_configured(), "delivered": 0, "failed": 0, "skipped": 0}
    if not is_configured():
        return result
    for message in _claim_pending(limit):
        devices = _devices_for_user(message["user_id"])
        if not devices:
            _update_outbox(
                message["id"], "skipped", message["attempts"], "no_device", set()
            )
            result["skipped"] += 1
            continue
        sent = _parse_sent(message.get("sent_devices"))
        pending = [item for item in devices if item["token"] not in sent]
        if not pending:
            _update_outbox(
                message["id"], "sent", message["attempts"], "", sent,
                sent_at=int(time.time()),
            )
            result["delivered"] += 1
            continue
        try:
            data = json.loads(message["data"] or "{}")
        except Exception:
            data = {}
        info = {"title": message["title"], "body": message["body"], "data": data}
        errors = []
        success = 0
        for device in pending:
            try:
                _send_one(device, info)
            except PushDeliveryError as exc:
                if exc.permanent:
                    # 删除失效令牌即可，不再加入 sent；若全部失效则消息标记 skipped。
                    _delete_invalid_token(device["token"])
                    continue
                errors.append(str(exc))
            except Exception as exc:
                errors.append(str(exc))
            else:
                sent.add(device["token"])
                success += 1
        attempts = int(message["attempts"] or 0) + 1
        if errors:
            status = "failed" if attempts >= MAX_ATTEMPTS else "queued"
            _update_outbox(
                message["id"], status, attempts, errors[0], sent
            )
            result["failed"] += 1
        elif success == 0 and not sent:
            _update_outbox(
                message["id"], "skipped", attempts, "no_valid_device", set()
            )
            result["skipped"] += 1
        else:
            _update_outbox(
                message["id"], "sent", attempts, "", sent,
                sent_at=int(time.time()),
            )
            result["delivered"] += 1
    return result


def unregister_user_devices(user_id: int) -> int:
    """删除某用户全部推送设备（改密、重置密码、退出全部设备时调用）。"""
    ensure_db()
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM push_devices WHERE user_id = ?", (int(user_id),)
        ).rowcount
    return int(deleted or 0)


def unregister_device_id(user_id: int, device_id: str) -> int:
    """删除某用户指定设备的推送令牌（单设备下线时调用）。"""
    if not device_id:
        return 0
    ensure_db()
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM push_devices WHERE user_id = ? AND device_id = ?",
            (int(user_id), str(device_id)[:80]),
        ).rowcount
    return int(deleted or 0)


def unregister_devices_except(user_id: int, device_id: str) -> int:
    """删除某用户除当前设备外的全部推送令牌。"""
    ensure_db()
    with connect() as conn:
        if device_id:
            deleted = conn.execute(
                "DELETE FROM push_devices WHERE user_id = ? AND device_id != ?",
                (int(user_id), str(device_id)[:80]),
            ).rowcount
        else:
            deleted = conn.execute(
                "DELETE FROM push_devices WHERE user_id = ?", (int(user_id),)
            ).rowcount
    return int(deleted or 0)


def prune_outbox(days: int = 30) -> int:
    """清理已结束的投递记录，避免队列表无限增长。"""
    ensure_db()
    cutoff = int(time.time()) - max(1, int(days)) * 86400
    with connect() as conn:
        deleted = conn.execute(
            "DELETE FROM push_outbox WHERE status IN ('sent', 'failed', 'skipped') "
            "AND created_at < ?",
            (cutoff,),
        ).rowcount
    return int(deleted or 0)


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
            prune_outbox()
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
