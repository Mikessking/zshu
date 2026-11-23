#!/usr/bin/env python3
"""本地部署模块：仅本机访问，不要求公网域名。

校验监听端口与必需文件，切换运行模式为 local，停止旧服务与旧版 Nginx 任务，
然后启动 Python 服务。
"""

from tkinter import messagebox

from manager import services


def validate():
    config = services.read_network()
    try:
        port = int(config.get("port") or services.service_port())
    except (TypeError, ValueError):
        return False, "监听端口必须是数字", config
    if not (1 <= port <= 65535):
        return False, "监听端口需在 1–65535 之间", config
    # 只做轻量文件检查，避免在 Tk 主线程同步执行 schtasks/netsh。
    missing = [
        name for name in services.REQUIRED_FILES
        if not (services.BASE_DIR / name).exists()
    ]
    if missing:
        return False, "必需文件缺失：" + "、".join(missing), config
    return True, "", config


def deploy(app):
    ok, message, config = validate()
    if not ok:
        messagebox.showerror("本地部署校验失败", message, parent=app.root)
        return False
    config["mode"] = "local"
    config["enabled"] = False
    old_port = services.service_port()
    old_pids = services.running_service_pids(old_port)

    def task():
        ok_config, config_message, _saved = services.reconfigure_network(
            config, old_port, old_pids
        )
        if not ok_config:
            return False, config_message
        try:
            services.process_control.remove_legacy_nginx_tasks()
            services.process_control.stop_legacy_nginx()
        except Exception:
            pass
        return services.core.start_service()

    app.run_async(task, "本地部署")
    return True
