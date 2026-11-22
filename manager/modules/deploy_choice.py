#!/usr/bin/env python3
"""一键启动前的部署方式选择对话框。"""

import tkinter as tk

from manager.services import (
    BG,
    FONT,
    FONT_CARD,
    INK,
    MUTED,
    make_button,
)


def ask(parent):
    """返回 local / public / None。"""
    result = {"mode": None}
    win = tk.Toplevel(parent)
    win.title("选择部署方式")
    win.configure(bg=BG)
    win.geometry("520x280")
    win.transient(parent)
    win.grab_set()
    win.resizable(False, False)

    tk.Label(
        win,
        text="一键启动前请选择部署方式",
        bg=BG,
        fg=INK,
        font=FONT_CARD,
        anchor="w",
    ).pack(fill="x", padx=24, pady=(22, 6))
    tk.Label(
        win,
        text="本地部署只允许本机访问；公网部署需要完整填写公网域名/IP、端口与协议。",
        bg=BG,
        fg=MUTED,
        font=FONT,
        anchor="w",
        justify="left",
        wraplength=470,
    ).pack(fill="x", padx=24, pady=(0, 16))

    def choose(mode):
        result["mode"] = mode
        win.destroy()

    buttons = tk.Frame(win, bg=BG)
    buttons.pack(fill="x", padx=24)
    make_button(
        buttons,
        "本地部署",
        lambda: choose("local"),
        "primary",
    ).pack(side="left", padx=(0, 10))
    make_button(
        buttons,
        "公网部署",
        lambda: choose("public"),
        "primary",
    ).pack(side="left", padx=(0, 10))
    make_button(buttons, "取消", win.destroy).pack(side="left")

    win.protocol("WM_DELETE_WINDOW", win.destroy)
    win.wait_window()
    return result["mode"]
