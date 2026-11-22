#!/usr/bin/env python3
"""平台统一启动入口。

用法：
    python run.py            启动中枢服务
    python run.py --open     启动后打开浏览器
"""

import sys

from core.http_server import main

if __name__ == "__main__":
    sys.exit(main())
