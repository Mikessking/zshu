"""内部 AI 模块。

约束：
- 不注册任何 HTTP 路由、静态页面或模块清单条目；
- 仅允许服务端业务模块通过 core.ai.service 调用；
- 大模型配置、提示词与用量数据只存在服务端，客户端无法直接访问。
"""

from .service import prompt_template, quota, submit, today, today_calls

__all__ = ["prompt_template", "quota", "submit", "today", "today_calls"]
