#!/usr/bin/env python3
"""中枢 · 超管账户设置程序

用法：
    运行 python superadmin.py

本程序只负责超管账户与口令的初始化/重置。凭证写入独立凭证库
（superadmin.vault），不会写入 users.db，也不会出现在任何前端页面或
环境变量中。密码只保存 PBKDF2-SHA256 单向哈希，不绑定本机，可随项目
迁移到其他电脑。重置后旧口令立即失效。

也可用 `python superadmin.py --clear-user-data` 清空全部用户数据
（保留系统设置与超管凭证），自动化场景可追加 `--yes`。
"""

import getpass
import sqlite3
import sys

import admin_vault
import auth
from core import config, dbutil
from core.auth import admin_sessions

BASE_DIR = config.BASE_DIR
LOGS_DB = config.DB_PATH
JOURNAL_DB = config.JOURNAL_DB_PATH
RECORDS_DB = config.TIANSHU_DB_PATH
AI_DB = config.AI_DB_PATH


def _fail(message: str) -> int:
    print("× " + message)
    return 1


def _prompt_username() -> str:
    while True:
        value = input("超管用户名（4–20 位，字母开头，可含数字与下划线）：").strip()
        try:
            auth.validate_username(value)
        except auth.AuthError as exc:
            print("  × " + exc.message)
            continue
        if auth.username_taken_by_user(value):
            print("  × 该用户名已被普通用户占用，请换一个。")
            continue
        return value


def _prompt_password() -> str:
    while True:
        first = getpass.getpass("超管密码（8–32 位，含大写、小写与数字，不能有空格）：")
        try:
            auth.validate_password(first)
        except auth.AuthError as exc:
            print("  × " + exc.message)
            continue
        second = getpass.getpass("再次输入超管密码：")
        if first != second:
            print("  × 两次输入的密码不一致。")
            continue
        return first


def _apply(username: str, password: str) -> int:
    try:
        admin_vault.save_credentials(username, password)
        if not admin_vault.verify(username, password):
            return _fail("凭证写入后校验失败，请重试")
    except Exception as exc:
        return _fail("写入凭证库失败：" + str(exc))

    try:
        auth.purge_admin_rows()
        admin_sessions.clear_all()
    except Exception as exc:
        return _fail("清理旧超管会话失败：" + str(exc))

    info = admin_vault.status()
    print()
    print("=" * 56)
    print("超管账户已写入独立凭证库")
    print("超管用户名：" + info.get("username", username))
    print("凭证保护：" + (info.get("protection") or "PBKDF2 单向哈希"))
    print("凭证文件：" + str(admin_vault.VAULT_PATH))
    if admin_vault.KEY_PATH.exists():
        print("旧版本机密钥：" + str(admin_vault.KEY_PATH) + "（可删除）")
    print("旧超管口令与全部后台会话已立即失效。")
    print("请妥善保管密码；遗忘时重新运行本程序即可重置。")
    print("=" * 56)
    return 0


def _show_status() -> int:
    info = admin_vault.status()
    if info["configured"]:
        print("超管凭证库：已初始化")
        print("超管用户名：" + info["username"])
        print("凭证保护：" + info["protection"])
        if info["updated_at"]:
            from datetime import datetime

            print(
                "最近更新："
                + datetime.fromtimestamp(info["updated_at"]).strftime("%Y-%m-%d %H:%M:%S")
            )
    elif info.get("error"):
        print("超管凭证库：需要重建")
        print("错误信息：" + info["error"])
    else:
        print("超管凭证库：未初始化")
    print("凭证文件：" + str(admin_vault.VAULT_PATH))
    if admin_vault.KEY_PATH.exists():
        print("旧版本机密钥：" + str(admin_vault.KEY_PATH) + "（可删除）")
    return 0


def _interactive() -> int:
    info = admin_vault.status()
    print("=" * 56)
    print("中枢 · 超管账户设置")
    print("超管凭证独立保存，不写入用户数据库，也不进入网页源码。")
    print("密码只保存 PBKDF2 单向哈希，不绑定本机，迁移服务器后可继续使用。")
    print("=" * 56)
    _show_status()
    print()
    if info["configured"]:
        action = "重置"
    elif info.get("error"):
        action = "重建"
    else:
        action = "初始化"
    print("本次操作将" + action + "超管账户与密码。")
    if info.get("error"):
        print("！现有凭证库无法读取：" + str(info["error"]))
        print("  继续将先备份旧文件，再写入新的超管凭证。")
    if info["configured"] or info.get("error"):
        answer = input("继续将覆盖现有超管凭证，确认？(y/N)：").strip().lower()
        if answer not in ("y", "yes"):
            print("已取消。")
            return 0
    username = _prompt_username()
    password = _prompt_password()
    return _apply(username, password)


def _clear_user_data(skip_confirm: bool) -> int:
    """清空所有用户数据，保留系统设置与超管凭证。"""
    targets = [
        (auth.DB_PATH, ("sessions", "users", "user_prefs")),
        (RECORDS_DB, ("records", "record_tombstones")),
        (AI_DB, ("ai_usage",)),
        (JOURNAL_DB, ("logs",)),
        (LOGS_DB, ("logs", "page_views", "ai_usage")),
    ]
    print("将清空：用户、会话、问卦记录、后台日志、访问记录、AI 使用记录。")
    print("系统设置（提示词、模型 API、公网配置）与超管凭证会保留。")
    if not skip_confirm:
        try:
            answer = input("请输入 CLEAR 确认清空：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            return 1
        if answer != "CLEAR":
            print("已取消。")
            return 0

    for path, tables in targets:
        if not path.exists():
            print("跳过（不存在）：" + str(path))
            continue
        try:
            with dbutil.connect(path, timeout=10) as conn:
                removed = 0
                for table in tables:
                    try:
                        removed += conn.execute(
                            "DELETE FROM " + table
                        ).rowcount
                    except sqlite3.Error:
                        pass
                try:
                    marks = ",".join("?" for _ in tables)
                    conn.execute(
                        "DELETE FROM sqlite_sequence WHERE name IN (" + marks + ")",
                        tables,
                    )
                except sqlite3.Error:
                    pass
            print("已清空 " + path.name + "：" + str(removed) + " 行")
        except sqlite3.Error as exc:
            print("× 清空失败 " + str(path) + "：" + str(exc))
            return 1

    print("完成。若服务正在运行，请重启服务以清空内存会话。")
    return 0


def main() -> int:
    auth.init_db()
    args = sys.argv[1:]
    if "--clear-user-data" in args:
        return _clear_user_data("--yes" in args)
    if "--status" in args:
        return _show_status()
    if "--username" in args:
        try:
            username = args[args.index("--username") + 1]
        except IndexError:
            return _fail("--username 缺少参数")
        if "--password-stdin" not in args:
            return _fail("自动化设置必须同时使用 --password-stdin，避免密码留在命令历史中")
        password = sys.stdin.readline().rstrip("\r\n")
        try:
            auth.validate_username(username)
            auth.validate_password(password)
        except auth.AuthError as exc:
            return _fail(exc.message)
        if auth.username_taken_by_user(username):
            return _fail("该用户名已被普通用户占用")
        return _apply(username, password)
    try:
        return _interactive()
    except (EOFError, KeyboardInterrupt):
        print("\n已取消。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
