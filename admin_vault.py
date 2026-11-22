#!/usr/bin/env python3
"""兼容 shim：超管凭证库实现已迁移到 core/auth/vault.py。"""

from core.auth.vault import *  # noqa: F401,F403
from core.auth.vault import VaultError  # noqa: F401
