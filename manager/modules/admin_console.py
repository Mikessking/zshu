#!/usr/bin/env python3
"""从服务器本机综合管理器打开网页管理端。

流程：再次校验超管密码 -> 生成一次性票据 -> 打开本机地址。
网页端不提供登录表单，票据只能从 127.0.0.1 使用一次且 120 秒过期。
"""

import webbrowser
from tkinter import messagebox
from urllib.parse import quote

import admin_vault
from core.auth import admin_sessions
from manager import services
from manager.modules.admin_account import login as admin_login


def open_console(parent=None) -> bool:
    info = admin_vault.status()
    if not info.get("configured"):
        messagebox.showinfo(
            "管理端未启用",
            "尚未设置超管账户，请先完成首次设置。",
            parent=parent,
        )
        return False

    snapshot = services.core.local_snapshot()
    if snapshot.get("state") != "running":
        messagebox.showinfo(
            "服务未运行",
            "请先在「部署与账户」点击一键启动，再打开管理端。",
            parent=parent,
        )
        return False

    if not admin_login(parent, "打开管理端"):
        return False

    username = str(admin_vault.status().get("username") or "")
    if not username:
        messagebox.showerror(
            "无法打开管理端",
            "超管账户信息不可用，请在综合管理器重新设置超管账户。",
            parent=parent,
        )
        return False

    try:
        ticket = admin_sessions.create_ticket(username)
    except Exception as exc:
        messagebox.showerror("无法打开管理端", "生成登录票据失败：" + str(exc), parent=parent)
        return False

    url = services.local_url().rstrip("/") + "/admin?ticket=" + quote(ticket)
    webbrowser.open(url)
    return True
