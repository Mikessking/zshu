#!/usr/bin/env python3
"""管理端超管账户：首次设置与本机登录校验。

超管账户只写入 superadmin.vault，口令仅保存 PBKDF2-SHA256 单向哈希，
不保存明文、不保存可逆密文，也不绑定本机。

首次运行必须设置超管密码；已有账户时弹出登录框，列出账户名，
选择账户后输入密码即可进入管理器。所有校验只在本机完成，
网页端不存在直接登录入口。
"""

import tkinter as tk
from tkinter import messagebox, simpledialog

import admin_vault
import auth
from core import bootstrap
from core.auth import admin_sessions
from manager.services import (
    BG,
    CARD,
    FONT,
    FONT_CARD,
    INK,
    INK2,
    LINE,
    MUTED,
    RED,
    make_button,
)


def _ask(parent, title, prompt, show=None):
    return simpledialog.askstring(title, prompt, show=show, parent=parent)


def _center(win, width, height):
    win.update_idletasks()
    x = max(0, (win.winfo_screenwidth() - width) // 2)
    y = max(0, (win.winfo_screenheight() - height) // 2)
    win.geometry(str(width) + "x" + str(height) + "+" + str(x) + "+" + str(y))


def login(parent=None, title="管理端登录") -> bool:
    """列出已有超管账户，选择后输入密码完成本机校验。"""
    info = admin_vault.status()
    if not info.get("configured"):
        return False
    username = str(info.get("username") or "")
    if not username:
        return False

    result = {"ok": False}
    win = tk.Toplevel(parent)
    win.title(title)
    win.configure(bg=BG)
    win.resizable(False, False)
    try:
        if parent is not None and parent.state() != "withdrawn":
            win.transient(parent)
    except Exception:
        pass

    tk.Label(
        win,
        text="选择超管账户",
        bg=BG,
        fg=INK,
        font=FONT_CARD,
        anchor="w",
    ).pack(fill="x", padx=24, pady=(20, 4))
    tk.Label(
        win,
        text="账户来自本机独立凭证库；密码只保存单向哈希，不绑定本机。",
        bg=BG,
        fg=MUTED,
        font=FONT,
        anchor="w",
        justify="left",
        wraplength=420,
    ).pack(fill="x", padx=24, pady=(0, 10))

    account_box = tk.Frame(win, bg=CARD, highlightbackground=LINE, highlightthickness=1)
    account_box.pack(fill="x", padx=24)
    account_list = tk.Listbox(
        account_box,
        font=FONT,
        activestyle="none",
        exportselection=False,
        bg=CARD,
        fg=INK,
        selectbackground="#e6dccb",
        selectforeground=INK,
        borderwidth=0,
        highlightthickness=0,
        height=1,
    )
    account_list.insert("end", username)
    account_list.selection_set(0)
    account_list.pack(fill="x", padx=8, pady=6)

    tk.Label(
        win,
        text="密码",
        bg=BG,
        fg=INK2,
        font=FONT,
        anchor="w",
    ).pack(fill="x", padx=24, pady=(12, 2))
    password_var = tk.StringVar()
    password_entry = tk.Entry(
        win,
        textvariable=password_var,
        show="*",
        font=FONT,
        relief="solid",
        borderwidth=1,
    )
    password_entry.pack(fill="x", padx=24, ipady=4)

    message = tk.Label(
        win,
        text="",
        bg=BG,
        fg=RED,
        font=FONT,
        anchor="w",
        justify="left",
        wraplength=420,
    )
    message.pack(fill="x", padx=24, pady=(8, 0))

    buttons = tk.Frame(win, bg=BG)
    buttons.pack(fill="x", padx=24, pady=(10, 18))

    def submit(event=None):
        password = password_var.get()
        if not password:
            message.config(text="请输入超管密码", fg=RED)
            password_entry.focus_set()
            return
        try:
            valid = admin_vault.verify(username, password)
        except admin_vault.VaultError as exc:
            message.config(text=str(exc), fg=RED)
            return
        if valid:
            result["ok"] = True
            win.destroy()
            return
        message.config(text="密码错误，请重试", fg=RED)
        password_var.set("")
        password_entry.focus_set()

    def cancel(event=None):
        win.destroy()

    account_list.bind("<<ListboxSelect>>", lambda event: password_entry.focus_set())
    account_list.bind("<Double-Button-1>", lambda event: password_entry.focus_set())
    make_button(buttons, "登录", submit, "primary").pack(side="left")
    make_button(buttons, "取消", cancel).pack(side="left", padx=(10, 0))
    win.bind("<Return>", submit)
    win.bind("<Escape>", cancel)
    win.protocol("WM_DELETE_WINDOW", cancel)
    _center(win, 480, 336)
    win.grab_set()
    win.lift()
    win.after(60, password_entry.focus_force)
    win.wait_window()
    return result["ok"]


def prepare_storage() -> None:
    """初始化平台表并清理旧版超管行，首次设置前必须调用。"""
    bootstrap.init_platform()
    auth.startup_admin_sync()


def apply_credentials(username: str, password: str) -> None:
    """保存超管凭证，并让旧超管行与全部管理端会话立即失效。"""
    admin_vault.save_credentials(username, password)
    if not admin_vault.verify(username, password):
        raise RuntimeError("凭证写入后校验失败，请重试")
    auth.purge_admin_rows()
    admin_sessions.clear_all()


def setup(parent=None, force=False) -> bool:
    """首次设置超管账户；已配置时直接返回 True。"""
    prepare_storage()
    info = admin_vault.status()
    if info.get("configured") and not force:
        return True
    if info.get("error"):
        if not messagebox.askyesno(
            "超管凭证需要重建",
            str(info.get("error"))
            + "\n\n是否现在重新设置超管账户？\n"
              "旧文件会先备份为 .legacy-*，不会直接丢失。",
            parent=parent,
        ):
            return False

    messagebox.showinfo(
        "首次使用",
        "首次使用必须设置管理端超管账户。\n"
        "密码只保存为不可逆的 PBKDF2 哈希，不绑定本机，也不会进入网页或用户库。",
        parent=parent,
    )
    while True:
        username = _ask(parent, "设置超管账户", "超管用户名（4–20 位，字母开头）：")
        if username is None:
            return False
        username = username.strip()
        try:
            auth.validate_username(username)
        except Exception as exc:
            messagebox.showerror(
                "用户名不正确", getattr(exc, "message", str(exc)), parent=parent
            )
            continue
        if auth.username_taken_by_user(username):
            messagebox.showerror(
                "用户名已被占用", "该用户名已被普通用户使用，请换一个。", parent=parent
            )
            continue
        password = _ask(parent, "设置超管账户", "超管密码（8–32 位，含大小写与数字）：", show="*")
        if password is None:
            return False
        try:
            auth.validate_password(password)
        except Exception as exc:
            messagebox.showerror(
                "密码不符合要求", getattr(exc, "message", str(exc)), parent=parent
            )
            continue
        confirm = _ask(parent, "设置超管账户", "再次输入超管密码：", show="*")
        if confirm is None:
            return False
        if password != confirm:
            messagebox.showerror("两次密码不一致", "请重新输入。", parent=parent)
            continue
        try:
            apply_credentials(username, password)
        except Exception as exc:
            messagebox.showerror("设置失败", str(exc), parent=parent)
            continue
        messagebox.showinfo(
            "超管账户已设置",
            "超管用户名：" + username
            + "\n密码已保存为不可逆哈希，不绑定本机。\n"
              "请牢记密码；遗忘后需在服务器本机重置。",
            parent=parent,
        )
        return True


def unlock(parent=None) -> bool:
    """已有账户时执行登录校验。"""
    return login(parent)


def ensure_admin_login(parent=None) -> bool:
    """首次设置或登录校验；未通过时管理端不得执行任何操作。"""
    try:
        prepare_storage()
        info = admin_vault.status()
        if info.get("configured"):
            return login(parent)
        return setup(parent)
    except Exception as exc:
        messagebox.showerror("管理端登录失败", str(exc), parent=parent)
        return False


def verify_password(password: str) -> bool:
    """无界面校验（自动化测试与打开管理端前复用）。"""
    info = admin_vault.status()
    if not info.get("configured"):
        return False
    try:
        return admin_vault.verify(str(info.get("username") or ""), password)
    except admin_vault.VaultError:
        return False
