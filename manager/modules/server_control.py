#!/usr/bin/env python3
"""服务器启动/停止/重启模块。

只封装服务进程生命周期，不包含部署参数和界面。
"""

from manager import services


def snapshot():
    return services.core.local_snapshot()


def start():
    if services.network_mode() == "local":
        return start_local()
    return services.start_service_best()


def start_local():
    """本地部署只启动 Python 服务；平台已取消 Nginx 公网入口。"""
    try:
        services.process_control.remove_legacy_nginx_tasks()
        services.process_control.stop_legacy_nginx()
    except Exception:
        pass
    return services.core.start_service()


def stop():
    snap = services.core.local_snapshot()
    pids = set(snap.get("pids") or set())
    pids.update(services.core.find_server_pids() or set())
    if not pids:
        return True, "服务当前未运行。"
    return services.core.stop_service(pids)


def restart():
    ok, message = stop()
    if not ok:
        return False, "停止旧服务失败：" + message
    return start()
