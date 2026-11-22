#!/usr/bin/env python3
"""兼容 shim：计划任务服务入口已迁移到 core/runtime/service_entry.py。"""

import sys

from core.runtime.service_entry import *  # noqa: F401,F403
from core.runtime.service_entry import main

if __name__ == "__main__":
    sys.exit(main())
