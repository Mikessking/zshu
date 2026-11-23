#!/usr/bin/env python3
"""AI 模块统一入口：所有 AI 提交都从这里进入。

业务模块只传任务名、用户、IP 与业务字段；配置、提示词、额度、并发、
大模型调用与用量记录全部由本模块负责。本模块不注册任何对外路由。
"""

import os

from core.errors import ApiError
from core.logging import store as platform_log
from core.sdk import call_llm
from core.users.store import get_user_ai_limit

from . import config, prompt, store, usage

MAX_TOKENS = max(200, int(os.environ.get("MEIHUA_AI_MAX_TOKENS", "1200")))
TEMPERATURE = 0.6


def today() -> str:
    return usage.today()


def today_calls() -> int:
    return store.count_all(usage.today())


def quota(user: dict) -> dict:
    return usage.quota(user)


def prompt_template() -> str:
    """供业务网关转发给前端“复制提示词”功能；不返回任何密钥。"""
    return config.prompt_template()


def submit(task: str, user: dict, ip: str, values: dict, meta: dict = None) -> dict:
    """统一 AI 提交：返回 content、耗时、额度与模型信息。

    业务数据的持久化由调用方负责；本模块只处理 AI 调用与用量。
    """
    task = str(task or "divination")[:32]
    meta = meta if isinstance(meta, dict) else {}
    cfg = config.llm_config()
    if not cfg.get("api_key"):
        raise ApiError("管理员尚未配置大模型 API Key，暂无法解卦", 503)

    try:
        text = prompt.render(config.prompt_template(), values or {})
    except ValueError as exc:
        raise ApiError("AI 提示词配置异常：" + str(exc), 500)
    # 先完成与额度无关的读取，避免取得占位后异常导致用户被永久判定为“生成中”。
    daily_limit = get_user_ai_limit(user["id"])
    summary = str(meta.get("summary") or task)[:200]
    tag = str(meta.get("log_tag") or "AI解卦")[:16]
    usage_id, remaining = usage.acquire_slot(user, ip, task)

    try:
        try:
            content, latency = call_llm(
                cfg, text, max_tokens=MAX_TOKENS, temperature=TEMPERATURE
            )
        except ValueError as exc:
            store.finish_usage(usage_id, False)
            platform_log.write(
                "WARN",
                tag,
                "AI 调用失败",
                user.get("username", "") + " · " + summary + " · " + str(exc)[:300],
            )
            raise ApiError(str(exc), 502)
        if not store.finish_usage(
            usage_id,
            True,
            latency_ms=latency,
            model=str(cfg.get("model") or ""),
        ):
            platform_log.write(
                "WARN",
                tag,
                "AI 用量写入失败",
                user.get("username", "") + " · " + summary
                + " · 本次调用可能未计入额度",
            )
    finally:
        usage.release_slot(user["id"])

    left = max(0, remaining - 1)
    platform_log.write(
        "INFO",
        tag,
        "AI 调用完成",
        user.get("username", "") + " · " + summary + " · "
        + str(latency) + " ms · 今日剩余 " + str(left) + " 次",
    )
    return {
        "content": content,
        "latency_ms": latency,
        "remaining": left,
        "daily_limit": daily_limit,
        "model": str(cfg.get("model") or ""),
        "usage_id": usage_id,
        "task": task,
    }
