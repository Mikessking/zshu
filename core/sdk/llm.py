#!/usr/bin/env python3
"""核心 SDK：业务模块可以调用的大模型能力。

模块只通过这里访问大模型配置与 HTTP 调用，不直接读取平台数据库，
也不在前端或 App 中保存任何密钥。
"""

import json
import time
import urllib.error
import urllib.request

from core.settings import store as settings


def call_llm(config: dict, prompt: str, max_tokens: int = 1500, temperature: float = 0.7):
    """调用兼容 OpenAI Chat Completions 的接口，返回 (内容, 毫秒)。"""
    base_url = config["base_url"].rstrip("/")
    settings.ensure_secure_llm_endpoint(base_url)
    url = base_url if base_url.endswith("/chat/completions") else base_url + "/chat/completions"
    payload = {
        "model": config["model"],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + config["api_key"],
            "User-Agent": "Tianshu-LLM/1.0",
        },
    )
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read(2 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        body = exc.read(4000).decode("utf-8", "replace")
        message = body
        try:
            parsed = json.loads(body)
            error = parsed.get("error")
            if isinstance(error, dict):
                message = error.get("message") or body
            elif error:
                message = str(error)
        except Exception:
            pass
        if exc.code == 401:
            raise ValueError(
                "认证失败（HTTP 401）：API Key 无效或已失效。"
                "已自动清理空格与隐藏字符，请确认 Key 完整且未过期；"
                "如仍失败，请在服务商控制台重新生成 Key。"
            )
        if exc.code == 402:
            raise ValueError("账户额度不足（HTTP 402）：请检查服务商余额或套餐。")
        raise ValueError("HTTP " + str(exc.code) + "：" + str(message)[:400])
    except urllib.error.URLError as exc:
        raise ValueError("网络错误：" + str(exc.reason))
    except Exception as exc:
        raise ValueError("调用失败：" + str(exc))

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception:
        raise ValueError("大模型返回了无法解析的内容")

    choices = parsed.get("choices") or []
    content = ""
    if choices:
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not content:
            content = choices[0].get("text") or ""
    if not content:
        raise ValueError("大模型未返回内容")
    return str(content).strip(), int((time.time() - started) * 1000)
