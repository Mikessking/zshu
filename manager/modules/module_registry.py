#!/usr/bin/env python3
"""综合管理器模块清单。

每个功能对应一个文件；模块管理页据此展示文件状态与跳转页签。
"""

from pathlib import Path

from manager import services

MANAGER_MODULES = [
    {"id": "server_control", "name": "服务器启动", "tab": "deploy", "file": "manager/modules/server_control.py", "desc": "服务启停与重启"},
    {"id": "local_deploy", "name": "本地部署", "tab": "deploy", "file": "manager/modules/local_deploy.py", "desc": "仅本机访问的部署"},
    {"id": "public_deploy", "name": "公网部署", "tab": "deploy", "file": "manager/modules/public_deploy.py", "desc": "公网信息校验与发布"},
    {"id": "deploy_choice", "name": "部署方式选择", "tab": "deploy", "file": "manager/modules/deploy_choice.py", "desc": "一键启动后选择本地或公网"},
    {"id": "admin_account", "name": "超管账户", "tab": "deploy", "file": "manager/modules/admin_account.py", "desc": "首次设置与登录校验"},
    {"id": "admin_console", "name": "管理端入口", "tab": "deploy", "file": "manager/modules/admin_console.py", "desc": "一次性票据打开网页管理端"},
    {"id": "network", "name": "公网配置", "tab": "network", "file": "manager/tabs/network.py", "desc": "公网地址、端口与 ESA"},
    {"id": "certificate", "name": "证书管理", "tab": "cert", "file": "manager/tabs/cert.py", "desc": "扫描、导入、申请与续期"},
    {"id": "environment", "name": "本地环境", "tab": "env", "file": "manager/tabs/env.py", "desc": "文件、权限与磁盘"},
    {"id": "logs", "name": "日志", "tab": "logs", "file": "manager/tabs/logs.py", "desc": "服务与操作日志"},
    {"id": "overview", "name": "总览", "tab": "overview", "file": "manager/tabs/overview.py", "desc": "运行状态与健康评估"},
    {"id": "module_registry", "name": "模块管理", "tab": "modules", "file": "manager/modules/module_registry.py", "desc": "管理器与业务模块清单"},
]


def manager_rows() -> list:
    rows = []
    for module in MANAGER_MODULES:
        path = services.BASE_DIR / module["file"]
        rows.append({
            **module,
            "type": "管理器模块",
            "exists": path.exists(),
            "status": "可用" if path.exists() else "文件缺失",
        })
    return rows


def business_rows() -> list:
    try:
        from core.modules import registry

        modules = registry.list_modules(include_disabled=True)
    except Exception:
        return []
    rows = []
    for module in modules:
        rows.append({
            "id": module["id"],
            "name": module["name"],
            "tab": "",
            "file": module.get("path", ""),
            "desc": module.get("description", ""),
            "type": "业务模块",
            "exists": Path(module.get("path", "")).exists(),
            "status": {
                "active": "启用",
                "disabled": "已禁用",
                "reserved": "预留",
                "deleted": "已删除",
            }.get(module.get("status"), module.get("status", "")),
            "entry": module.get("entry", ""),
        })
    return rows


def all_rows() -> list:
    return manager_rows() + business_rows()
