"""认证包：错误类型在 errors，登录编排在 service，凭证库在 vault。

包内不放重量级导入，避免 users / sessions / vault 之间形成循环依赖。
"""

from .errors import AuthError

__all__ = ["AuthError"]
