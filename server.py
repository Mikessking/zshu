#!/usr/bin/env python3
"""兼容启动器：HTTP 服务实现已迁移到 core/http_server.py。

monitor、计划任务和部署脚本仍按 server.py 路径启动，行为保持不变。
"""

import sys

from core.http_server import main

if __name__ == "__main__":
    sys.exit(main())
