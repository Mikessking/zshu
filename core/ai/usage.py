#!/usr/bin/env python3
"""AI 模块额度与并发控制。

额度按用户与 IP 双维度限制；同一用户串行、带冷却期；失败调用不占额度。
"""

import os
import threading
import time
from datetime import datetime, timedelta, timezone

from core.errors import ApiError
from core.users.store import get_user_ai_limit

from . import config, store

MIN_INTERVAL = max(5, int(os.environ.get("MEIHUA_AI_INTERVAL", "20")))
IP_DAILY_LIMIT = max(0, int(os.environ.get("MEIHUA_AI_IP_LIMIT", "60")))
BEIJING_TZ = timezone(timedelta(hours=8))

_CALL_LOCK = threading.Lock()
_LAST_CALL = {}
_INFLIGHT = set()


def today() -> str:
    """按北京时间（UTC+8）计算额度日期，每日 00:00 自然重置。"""
    return datetime.now(BEIJING_TZ).strftime("%Y-%m-%d")


def quota(user: dict) -> dict:
    day = today()
    limit = get_user_ai_limit(user["id"])
    used = store.count_usage(user["id"], day)
    return {
        "configured": bool(config.llm_config().get("api_key")),
        "daily_limit": limit,
        "used": used,
        "remaining": max(0, limit - used),
        "min_interval": MIN_INTERVAL,
    }


def acquire_slot(user: dict, ip: str, task: str):
    """同一用户串行、冷却期与每日额度校验，返回 (usage_id, 调用前剩余次数)。"""
    user_id = user["id"]
    day = today()
    daily_limit = get_user_ai_limit(user_id)
    with _CALL_LOCK:
        if len(_LAST_CALL) > 1000:
            cutoff = time.monotonic() - 3600
            for key, called_at in list(_LAST_CALL.items()):
                if called_at < cutoff:
                    _LAST_CALL.pop(key, None)

        if user_id in _INFLIGHT:
            raise ApiError("上一次解卦仍在生成中，请稍候再试", 429)

        wait = MIN_INTERVAL - (time.monotonic() - _LAST_CALL.get(user_id, 0))
        if wait > 0:
            raise ApiError("解卦过于频繁，请 " + str(int(wait) + 1) + " 秒后再试", 429)

        used = store.count_usage(user_id, day)
        if used >= daily_limit:
            raise ApiError(
                "今日 AI 解卦次数已用完（每日 " + str(daily_limit) + " 次），请明日再来",
                429,
            )
        if IP_DAILY_LIMIT and store.count_usage(0, day, ip=ip) >= IP_DAILY_LIMIT:
            raise ApiError("当前网络今日解卦次数过多，请明日再来", 429)

        _INFLIGHT.add(user_id)

    try:
        usage_id = store.start_usage(task, user, ip, day)
    except Exception:
        # 写库失败时必须释放占位，否则该用户会一直被判定为“解卦进行中”。
        release_slot(user_id)
        raise
    # 只有占位真正落库后才进入冷却期，避免存储故障导致重试被误拦截。
    _LAST_CALL[user_id] = time.monotonic()
    return usage_id, daily_limit - used


def release_slot(user_id: int) -> None:
    with _CALL_LOCK:
        _INFLIGHT.discard(user_id)
