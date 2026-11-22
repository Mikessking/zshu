#!/usr/bin/env python3
"""天枢 · Windows 计划任务服务入口

由一键部署脚本注册为「开机启动、SYSTEM 账户」的计划任务。
本文件负责把标准输出写入 runtime/service.log，并在异常退出时自动重试。
"""

import json
import os
import runpy
import sys
import time
import traceback

from core import config as core_config

BASE_DIR = core_config.BASE_DIR
RUNTIME_DIR = core_config.RUNTIME_DIR
LOG_PATH = RUNTIME_DIR / "service.log"
CONFIG_PATH = RUNTIME_DIR / "service_config.json"
MAX_LOG_BYTES = 10 * 1024 * 1024
MAX_RETRIES = 5


def rotate_log() -> None:
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > MAX_LOG_BYTES:
            backup = LOG_PATH.with_name("service.log.1")
            if backup.exists():
                backup.unlink()
            LOG_PATH.replace(backup)
    except Exception:
        pass


def main() -> int:
    RUNTIME_DIR.mkdir(exist_ok=True)
    rotate_log()

    os.environ["MEIHUA_NO_MONITOR"] = "1"
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        config = {}
    # 端口以 network.db 保存值为第一优先；环境变量次之；
    # 只有两者都没有时，才回退到旧 service_config.port。
    saved = core_config.saved_port_from_db()
    core_config.apply_saved_port()
    if saved is None and not os.environ.get("MEIHUA_PORT") and config.get("port"):
        try:
            core_config.set_port(int(config["port"]))
        except Exception:
            pass
    os.environ["MEIHUA_PORT"] = str(core_config.PORT)

    try:
        log = open(LOG_PATH, "a", buffering=1, encoding="utf-8", errors="replace")
    except Exception:
        return 1

    sys.stdout = log
    sys.stderr = log
    os.chdir(BASE_DIR)
    print()
    print("===== " + time.strftime("%Y-%m-%d %H:%M:%S") + " 服务启动 =====")
    print("PID：" + str(os.getpid()) + " · 目录：" + str(BASE_DIR))

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            runpy.run_path(str(BASE_DIR / "server.py"), run_name="__main__")
            break
        except SystemExit:
            break
        except Exception:
            print("服务异常退出（第 " + str(attempt) + " 次）：")
            traceback.print_exc()
            if attempt < MAX_RETRIES:
                time.sleep(5)
    else:
        print("服务连续异常，已停止重试。请检查上方日志。")

    print("===== " + time.strftime("%Y-%m-%d %H:%M:%S") + " 服务退出 =====")
    try:
        log.close()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
