#!/usr/bin/env python3
"""天枢 · 综合管理器兼容启动器。

实现已迁移到 manager/app.py 与 manager/tabs/*；本文件保留原入口路径，
「综合管理器.bat」与计划任务均无需修改。首次启动必须设置并校验超管密码。
"""

import sys

try:
    from manager.app import main
except ModuleNotFoundError as exc:
    if exc.name == "tkinter":
        if sys.stdout is not None:
            print("当前 Python 未安装 tkinter，无法打开图形界面。")
        sys.exit(1)
    raise

if __name__ == "__main__":
    sys.exit(main())
