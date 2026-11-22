#!/usr/bin/env python3
"""提示词渲染：把业务方提供的卦象字段填入统一模板。

模板由管理端维护，客户端拿不到渲染逻辑之外的任何内部配置。
"""

import re

PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


def render(template: str, values: dict) -> str:
    if not isinstance(template, str) or not template.strip():
        raise ValueError("提示词模板为空")
    values = values if isinstance(values, dict) else {}

    def replace(match):
        key = match.group(1)
        return str(values[key]) if key in values else match.group(0)

    return PLACEHOLDER.sub(replace, template)
