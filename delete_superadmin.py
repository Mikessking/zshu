#!/usr/bin/env python3
"""中枢 · 删除超管账户（彻底清除）

会删除：
- superadmin.vault（以及写入过程中的 .tmp 文件）
- superadmin.key / .legacy-*（旧版本机绑定文件，如果存在）
- users.db 中的超管占位行
- 全部后台会话与超管账户会话

不会删除：普通用户、问卦记录、日志、系统设置、大模型配置。

用法：
    python delete_superadmin.py
    python delete_superadmin.py --yes
    python delete_superadmin.py --status
"""

import argparse
import os
import secrets
import sqlite3
import sys
from pathlib import Path

import auth
from core import dbutil

BASE_DIR = Path(__file__).resolve().parent
VAULT_PATH = Path(os.environ.get("MEIHUA_VAULT", BASE_DIR / "superadmin.vault"))
KEY_PATH = Path(os.environ.get("MEIHUA_VAULT_KEY", BASE_DIR / "superadmin.key"))
TEMP_PATHS = (
    VAULT_PATH.with_name(VAULT_PATH.name + ".tmp"),
    KEY_PATH.with_name(KEY_PATH.name + ".tmp"),
)


def credential_paths() -> list:
    """当前凭证相关文件，包括旧版本机备份。"""
    paths = [VAULT_PATH, KEY_PATH, *TEMP_PATHS]
    for pattern in (VAULT_PATH.name + ".legacy-*", KEY_PATH.name + ".legacy-*"):
        paths.extend(VAULT_PATH.parent.glob(pattern))
    return list(dict.fromkeys(paths))


def secure_delete(path: Path) -> bool:
    """尽量覆盖后删除，避免凭证文件被直接恢复。"""
    if not path.exists():
        return False
    try:
        size = max(1, path.stat().st_size)
        with path.open("r+b") as handle:
            handle.write(secrets.token_bytes(size))
            handle.flush()
            os.fsync(handle.fileno())
        path.unlink()
        return True
    except Exception as exc:
        print("× 覆盖删除失败 " + str(path) + "：" + str(exc))
        try:
            path.unlink()
            return True
        except Exception:
            return False


def admin_rows() -> list:
    if not auth.DB_PATH.exists():
        return []
    try:
        with dbutil.connect(auth.DB_PATH, timeout=5) as conn:
            conn.row_factory = sqlite3.Row
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT id, username FROM users "
                    "WHERE role = 'admin' OR algorithm = 'vault'"
                ).fetchall()
            ]
    except sqlite3.Error:
        return []


def delete_admin_accounts() -> list:
    """删除用户库中的历史超管行，并清空独立管理端会话。"""
    rows = admin_rows()
    try:
        from core.auth import admin_sessions

        auth.purge_admin_rows()
        admin_sessions.clear_all()
    except Exception:
        return rows
    return rows


def show_status() -> int:
    rows = admin_rows()
    print("凭证库：" + ("存在" if VAULT_PATH.exists() else "不存在")
          + "（" + str(VAULT_PATH) + "）")
    print("主密钥：" + ("存在（旧版文件，可删除）" if KEY_PATH.exists() else "不存在")
          + "（" + str(KEY_PATH) + "）")
    if rows:
        print("超管占位行：" + "、".join(
            "#" + str(row["id"]) + " " + str(row["username"]) for row in rows
        ))
    else:
        print("超管占位行：无")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="中枢 · 删除超管账户（彻底清除）")
    parser.add_argument("--yes", action="store_true", help="跳过交互确认")
    parser.add_argument("--status", action="store_true", help="只查看当前状态")
    args = parser.parse_args(argv)

    if args.status:
        return show_status()

    print("=" * 56)
    print("中枢 · 删除超管账户")
    print("将删除：凭证库、旧版本机密钥（如有）、超管占位行、全部后台会话。")
    print("普通用户、问卦记录、日志和系统设置不会删除。")
    print("=" * 56)
    show_status()

    if not args.yes:
        try:
            answer = input("请输入 DELETE 确认删除：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            return 1
        if answer != "DELETE":
            print("已取消。")
            return 0

    deleted_files = []
    for path in credential_paths():
        if secure_delete(path):
            deleted_files.append(str(path))

    if VAULT_PATH.exists() or KEY_PATH.exists():
        print()
        print("× 凭证文件未能完全删除，已停止清理用户数据库。")
        print("  请先停止中枢服务或关闭占用文件的程序，然后重新运行本程序。")
        return 1

    try:
        rows = delete_admin_accounts()
    except Exception as exc:
        print("× 清理用户数据库失败：" + str(exc))
        return 1

    print()
    print("已删除凭证文件：" + ("、".join(deleted_files) if deleted_files else "无（文件本就不存在）"))
    if rows:
        print("已删除超管账户：" + "、".join(str(row["username"]) for row in rows))
    else:
        print("用户数据库中没有超管占位行（已清理后台会话）。")
    print("超管账户已彻底删除；如需重新启用，请运行 python superadmin.py。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
