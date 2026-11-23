#!/usr/bin/env python3
"""平台设置：通用键值、大模型配置与问卦提示词。

设置保存在 data/logs.db 的 settings 表。业务模块通过 core.settings 读取，
不直接打开平台数据库。
"""

import base64
import json
import re
import time
from urllib.parse import urlparse

from core import config, dbutil
from core.auth import vault as admin_vault

API_KEY_PREFIX = "dpapi:"
API_KEY_ENTROPY = b"Tianshu-LLM-Key-v1"

DEFAULT_PROMPT_TEMPLATE = """你是一位精通《周易》与卦象分析的易学研究者。请依据以下起卦资料，为我解析此卦。

【起卦时间】{time}
【起卦方式】{mode}
【所问之事】{question}

【本卦】{ben_name}（第 {order_no} 卦，{upper_name}上{lower_name}下）
【卦意】{ben_meaning}
【卦象编码】{ben_bin}（自下而上，1=阳，0=阴）
【上卦】{upper_info}
【下卦】{lower_info}
【六爻】自下而上：{lines}
【动爻】{moving}
【互卦】{hu_name}（过程 · 内在）
【变卦】{bian_name}（结果 · 走向）
【错卦】{cuo_name}（反面 · 对境）
【综卦】{zong_name}（换位 · 他观）
【体用】{tiyong}

【解析要求】
1. 先解释本卦卦象与卦意，说明上下卦组合的含义。
2. 重点分析动爻的爻位、阴阳与变化。
3. 以体用生克为主线，参看互卦（过程）、变卦（结果）、错卦与综卦（反面与换位视角）。
4. 结合五行旺衰与卦象类象，但不要堆砌术语。
5. 结论明确，给出可执行的建议；若信息不足，请说明假设。
6. 用简体中文分点作答，控制在 800 字以内。
7. 结尾注明“仅供传统文化参考”。"""

PROMPT_PLACEHOLDER_GUIDE = [
    {"key": "time", "label": "起卦时间", "sample": "2026-11-18 14:32:07"},
    {"key": "mode", "label": "起卦方式", "sample": "均匀随机 · 单动爻"},
    {"key": "question", "label": "所问之事（未填时自动替换为总体运势说明）", "sample": "这次换工作是否顺利？"},
    {"key": "ben_name", "label": "本卦卦名", "sample": "水雷屯"},
    {"key": "order_no", "label": "本卦在通行卦序中的序号", "sample": "3"},
    {"key": "upper_name", "label": "上卦（外卦）卦名", "sample": "坎"},
    {"key": "lower_name", "label": "下卦（内卦）卦名", "sample": "震"},
    {"key": "ben_meaning", "label": "本卦卦意关键词", "sample": "初生·艰难·积累"},
    {"key": "ben_bin", "label": "卦象编码（自下而上，1=阳，0=阴）", "sample": "100010"},
    {"key": "upper_info", "label": "上卦五行、方位、类象", "sample": "坎（水，正北，水）：险陷 · 耳 · 血 · 月 · 盗 · 酒"},
    {"key": "lower_info", "label": "下卦五行、方位、类象", "sample": "震（木，正东，雷）：震动 · 足 · 车 · 竹木 · 惊骇"},
    {"key": "lines", "label": "六爻老少阴阳（自下而上）", "sample": "老阳、少阴、少阴、少阴、少阳、少阴"},
    {"key": "moving", "label": "动爻名称（无动爻时为「无动爻」）", "sample": "初九"},
    {"key": "hu_name", "label": "互卦卦名（过程 · 内在）", "sample": "山地剥"},
    {"key": "bian_name", "label": "变卦卦名（结果 · 走向）", "sample": "水地比"},
    {"key": "cuo_name", "label": "错卦卦名（反面 · 对境）", "sample": "火风鼎"},
    {"key": "zong_name", "label": "综卦卦名（换位 · 他观）", "sample": "山水蒙"},
    {
        "key": "tiyong",
        "label": "体用生克分析（体卦、用卦、关系、变卦参断）",
        "sample": "体卦 坎（水，正北）；用卦 震（木，正东）；关系：体生用——体生用，泄气耗力，付出多于所得，宜量力而行。",
    },
]

DEFAULT_LLM_CONFIG = {
    "provider": "deepseek",
    "base_url": "https://api.deepseek.com/v1",
    "model": "deepseek-chat",
    "api_key": "",
}


_INITIALIZED = set()


def ensure_db() -> None:
    """每个进程只执行一次建表，避免每次连接都做 DDL。"""
    key = str(config.DB_PATH)
    if key in _INITIALIZED:
        return
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with dbutil.connect(config.DB_PATH, timeout=5) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
    _INITIALIZED.add(key)


def connect():
    ensure_db()
    return dbutil.connect(config.DB_PATH, timeout=5)


def load_setting(key: str):
    try:
        with connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def save_setting(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )


def delete_setting(key: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))


def clean(value, limit: int) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    return text.replace("\x00", "").strip()[:limit]


def load_prompt_template() -> str:
    saved = load_setting("ai_prompt_template")
    return saved if saved and saved.strip() else DEFAULT_PROMPT_TEMPLATE


def save_prompt_template(template: str) -> str:
    template = template.strip()
    if not template:
        raise ValueError("提示词不能为空")
    if len(template) > 20000:
        raise ValueError("提示词过长，最多 20000 个字符")
    save_setting("ai_prompt_template", template)
    return template


def reset_prompt_template() -> str:
    delete_setting("ai_prompt_template")
    return DEFAULT_PROMPT_TEMPLATE


def clean_api_key(value) -> str:
    text = "" if value is None else str(value)
    for ch in ("\ufeff", "\u200b", "\u200c", "\u200d"):
        text = text.replace(ch, "")
    text = re.sub(r"\s+", "", text)
    text = text.strip().strip('"').strip("'")
    if text.lower().startswith("bearer "):
        text = text[7:].strip()
    return text[:400]


def _normalize_stored_api_key(value) -> str:
    """规范化已落盘的 API Key；DPAPI 密文不做截断或字符清洗。"""
    text = "" if value is None else str(value).strip()
    if text.startswith(API_KEY_PREFIX):
        return text
    return clean_api_key(text)


def _protect_api_key(value: str) -> str:
    """API Key 使用 DPAPI 加密后落盘；失败时拒绝保存明文。"""
    if not value:
        return ""
    if value.startswith(API_KEY_PREFIX):
        return value
    try:
        encrypted = admin_vault.dpapi_protect(
            value.encode("utf-8"), API_KEY_ENTROPY
        )
    except Exception as exc:
        raise ValueError("当前系统无法安全保存 API Key（DPAPI 不可用），已拒绝明文写入") from exc
    return API_KEY_PREFIX + base64.b64encode(encrypted).decode("ascii")


def _unprotect_api_key(value: str) -> str:
    if not value:
        return ""
    if not value.startswith(API_KEY_PREFIX):
        return value
    try:
        raw = base64.b64decode(value[len(API_KEY_PREFIX):].encode("ascii"), validate=True)
        return admin_vault.dpapi_unprotect(raw, API_KEY_ENTROPY).decode("utf-8")
    except Exception:
        return ""


def load_llm_config() -> dict:
    llm = dict(DEFAULT_LLM_CONFIG)
    raw = load_setting("llm_config")
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                for key in llm:
                    if key in data:
                        llm[key] = (
                            _unprotect_api_key(_normalize_stored_api_key(data[key]))
                            if key == "api_key"
                            else clean(data[key], 300)
                        )
                # 旧版明文 Key 首次读取时自动迁移为 DPAPI 密文。
                stored_key = _normalize_stored_api_key(data.get("api_key"))
                if stored_key and not stored_key.startswith(API_KEY_PREFIX):
                    try:
                        data["api_key"] = _protect_api_key(stored_key)
                        save_setting("llm_config", json.dumps(data, ensure_ascii=False))
                    except ValueError:
                        pass
        except Exception:
            pass
    return llm


def save_llm_config(llm: dict) -> None:
    data = dict(llm or {})
    data["api_key"] = _protect_api_key(_normalize_stored_api_key(data.get("api_key")))
    save_setting("llm_config", json.dumps(data, ensure_ascii=False))
    save_setting("llm_saved_at", str(int(time.time())))


def llm_config_response() -> dict:
    """返回给管理端的配置：只给 Key 提示，不返回完整 API Key。"""
    llm = load_llm_config()
    saved_at = load_setting("llm_saved_at")
    llm["saved_at"] = int(saved_at) if saved_at and saved_at.isdigit() else 0
    key = llm.get("api_key") or ""
    llm["api_key"] = ""
    llm["api_key_configured"] = bool(key)
    llm["api_key_hint"] = ("****" + key[-4:]) if key else ""
    return llm


def ensure_secure_llm_endpoint(base_url: str) -> None:
    """大模型 API 必须走 HTTPS；仅允许本机回环地址使用 HTTP。"""
    parsed = urlparse(base_url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https":
        return
    if scheme == "http" and host in ("127.0.0.1", "localhost", "::1"):
        return
    raise ValueError("大模型 API 地址必须使用 HTTPS（本机回环地址除外）")


def normalize_llm_config(data) -> dict:
    if not isinstance(data, dict):
        raise ValueError("配置格式不正确")

    provider = clean(data.get("provider"), 30) or "deepseek"
    if provider not in ("deepseek", "doubao", "custom"):
        provider = "custom"

    base_url = clean(data.get("base_url"), 300).rstrip("/")
    if not base_url:
        raise ValueError("请填写 API 地址")
    if not re.match(r"^https?://", base_url, re.IGNORECASE):
        raise ValueError("API 地址需以 http:// 或 https:// 开头")
    ensure_secure_llm_endpoint(base_url)

    model = clean(data.get("model"), 120)
    if not model:
        raise ValueError("请填写模型名称")

    api_key = _normalize_stored_api_key(data.get("api_key"))
    if api_key and provider == "deepseek" and not re.match(r"^sk-[A-Za-z0-9]{20,}$", api_key):
        raise ValueError("DeepSeek API Key 格式不正确，应以 sk- 开头且不含空格或隐藏字符")
    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
    }
