#!/usr/bin/env python3
"""兼容 shim：一键部署已迁移到 core/deploy/deploy.py。"""

import sys

from core.deploy.deploy import *  # noqa: F401,F403
from core.deploy.deploy import main

if __name__ == "__main__":
    sys.exit(main())
