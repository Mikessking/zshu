#!/usr/bin/env python3
"""模块模板 backend：只实现标准 API，核心不需要为新增模块改代码。

复制 modules/_template 为 modules/<id> 并修改 module.json 的 id/name 后，
本文件可直接使用；模块只能访问自己 data/ 下的数据库。
"""

from pathlib import Path

from core import dbutil


def _db_path() -> Path:
    return Path(__file__).resolve().parent / "data" / "demo.db"


def init_db() -> None:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with dbutil.connect(path) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT)"
        )


def status() -> dict:
    init_db()
    return {"ok": True, "module": "demo", "notes": 0}


def purge_user_data(user_id: int) -> dict:
    """账号注销钩子：模块如有用户数据，请在此按 user_id 清理并返回统计。"""
    return {"deleted": 0}


def handle(handler, method: str, path: str, query, admin_user=None) -> bool:
    normalized = path.rstrip("/") or "/"
    prefix = "/api/v1/modules/demo"
    if not normalized.startswith(prefix):
        return False
    if method == "GET" and normalized in (prefix, prefix + "/status"):
        handler.send_json(status())
        return True
    handler.send_json({"ok": False, "error": "not found"}, 404)
    return True
