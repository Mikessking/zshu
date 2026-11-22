#!/usr/bin/env python3
"""AI 模块配置读取：大模型参数与提示词模板。

只读 core.settings 的配置，不把密钥返回给任何客户端接口。
"""

from core.settings import store as settings


def llm_config() -> dict:
    return settings.load_llm_config()


def prompt_template() -> str:
    return settings.load_prompt_template()
