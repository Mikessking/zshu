#!/usr/bin/env python3
"""Windows 防火墙规则管理（默认 dry-run）。

只放行平台实际监听的 Python 服务端口。默认只返回将要执行的规则计划；
只有调用方明确确认后才真正写规则。所有真实修改写入 network.db 审计表；
不自动删除任何既有规则。
"""

import os
import subprocess

from core import config
from core.network import store

RULE_PREFIX = "Tianshu Web"
LEGACY_PREFIXES = ("Tianshu",)


def _hidden_kwargs():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def rule_name(port: int) -> str:
    return RULE_PREFIX + " " + str(port)


def rule_names(port: int) -> list:
    """当前规则名 + 历史命名，避免迁移后重复添加规则。"""
    names = [rule_name(port)]
    for prefix in LEGACY_PREFIXES:
        candidate = prefix + " " + str(port)
        if candidate not in names:
            names.append(candidate)
    return names


def _show_rule(name: str) -> bool:
    if os.name != "nt":
        return False
    try:
        result = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", "name=" + name],
            capture_output=True,
            text=True,
            encoding="mbcs",
            errors="replace",
            timeout=10,
            **_hidden_kwargs(),
        )
        return result.returncode == 0
    except Exception:
        return False


def existing_rule_name(port: int) -> str:
    for name in rule_names(port):
        if _show_rule(name):
            return name
    return ""


def rule_exists(port: int) -> bool:
    return bool(existing_rule_name(port))


def target_ports() -> list:
    """只放行平台实际监听的端口；端口可随公网配置变化。"""
    return [int(config.PORT)]


def plan(ports=None) -> list:
    """只读生成规则计划，不修改系统。"""
    items = []
    for port in (ports or target_ports()):
        port = int(port)
        existing = existing_rule_name(port)
        items.append(
            {
                "port": port,
                "rule": existing or rule_name(port),
                "exists": bool(existing),
                "action": "已存在" if existing else "待添加",
            }
        )
    return items


def apply(ports=None, confirm: bool = False, actor: str = "manager"):
    """按确认状态放行端口；confirm=False 时仅返回 dry-run 计划。"""
    items = plan(ports)
    if not confirm:
        return {
            "dry_run": True,
            "items": items,
            "message": "dry-run：未修改防火墙规则",
        }
    if os.name != "nt":
        return {"dry_run": False, "items": items, "message": "仅 Windows 支持自动放行"}

    results = []
    for item in items:
        port = item["port"]
        if item["exists"]:
            results.append("TCP " + str(port) + " 已放行")
            continue
        try:
            result = subprocess.run(
                [
                    "netsh", "advfirewall", "firewall", "add", "rule",
                    "name=" + item["rule"], "dir=in", "action=allow",
                    "protocol=TCP", "localport=" + str(port), "profile=any",
                ],
                capture_output=True,
                text=True,
                encoding="mbcs",
                errors="replace",
                timeout=15,
                **_hidden_kwargs(),
            )
            if result.returncode == 0:
                results.append("已放行 TCP " + str(port))
                store.audit(actor, "放行防火墙端口", item["rule"], "TCP " + str(port))
            else:
                results.append("放行 TCP " + str(port) + " 失败")
        except Exception as exc:
            results.append("放行 TCP " + str(port) + " 失败：" + str(exc))
    return {"dry_run": False, "items": items, "message": "\n".join(results)}
