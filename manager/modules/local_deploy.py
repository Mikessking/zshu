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
    env = services.build_environment({})
    if not env.get("files_ok", True):
        return False, "必需文件缺失：" + "、".join(env.get("missing_files") or []), config
    return True, "", config


def deploy(app):
    ok, message, config = validate()
    if not ok:
        messagebox.showerror("本地部署校验失败", message, parent=app.root)
        return False
    config["mode"] = "local"
    config["enabled"] = False
    try:
        services.save_network(config)
    except Exception as exc:
        messagebox.showerror("保存运行模式失败", str(exc), parent=app.root)
        return False

    def task():
        try:
            services.process_control.remove_legacy_nginx_tasks()
            services.process_control.stop_legacy_nginx()
        except Exception:
            pass
        snap = services.core.local_snapshot()
        if snap.get("pids"):
            services.core.stop_service(snap.get("pids"))
        return services.core.start_service()

    app.run_async(task, "本地部署")
    return True
