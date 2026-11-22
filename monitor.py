#!/usr/bin/env python3
"""兼容 shim：服务监控台已迁移到 core/runtime/monitor.py。"""

import sys

from core.runtime.monitor import *  # noqa: F401,F403
from core.runtime.monitor import main

if __name__ == "__main__":
    sys.exit(main())
