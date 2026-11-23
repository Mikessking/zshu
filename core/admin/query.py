#!/usr/bin/env python3
"""管理端统一数据查询：仅管理员、只读、分页、视图白名单。

禁止原始 SQL：只允许查询注册视图中的白名单字段；所有查询写入审计。
"""

import sqlite3

from core import dbutil
from core.logging import store as platform_log
from core.modules import registry as module_registry
from core.network import store as network_store
from core.settings import store as settings_store
from core.users import store as users_store

# 视图定义：字段白名单 + 时间字段 + 过滤器。敏感字段一律不列入。
VIEWS = {
    "core": {
        "users": {
            "label": "用户",
            "db": "users.db",
            "table": "users",
            "fields": ["id", "username", "role", "ai_daily_limit", "banned", "banned_at", "created_at", "last_login_at"],
            "time": "created_at",
            "filters": ["role", "banned"],
        },
        "sessions": {
            "label": "会话",
            "db": "users.db",
            "table": "sessions",
            "fields": ["id", "user_id", "scope", "client", "device_id", "created_at", "expires_at", "refresh_expires_at"],
            "time": "created_at",
            "filters": ["scope", "client", "user_id"],
        },
        "logs": {
            "label": "平台日志",
            "db": "journal.db",
            "table": "logs",
            "fields": ["id", "ts", "level", "tag", "msg", "device", "received_at"],
            "time": "ts",
            "filters": ["level", "tag"],
        },
        "page_views": {
            "label": "访问统计",
            "db": "logs.db",
            "table": "page_views",
            "fields": ["id", "ts", "path", "device"],
            "time": "ts",
            "filters": ["device"],
        },
        "network_audit": {
            "label": "公网操作审计",
            "db": "network.db",
            "table": "audit",
            "fields": ["id", "ts", "actor", "action", "target", "detail", "result"],
            "time": "ts",
            "filters": ["actor", "action"],
        },
        "ai_usage": {
            "label": "AI 调用",
            "db": "ai.db",
            "table": "ai_usage",
            "fields": ["id", "task", "user_id", "username", "day", "ts", "ok", "latency_ms", "model"],
            "time": "ts",
            "filters": ["user_id", "day", "ok", "task"],
        },
    }
}

MODULE_VIEWS = {
    "tianshu": {
        "records": {
            "label": "天枢问卦记录",
            "db": "tianshu",
            "table": "records",
            "fields": ["id", "user_id", "username", "ts", "mode", "question", "hexagram", "detail", "analysis", "ai_at", "ai_model"],
            "time": "ts",
            "filters": ["user_id", "mode"],
        },
    },
    "tianyou": {
        "wallets": {
            "label": "天游钱包",
            "db": "tianyou",
            "table": "wallets",
            "fields": ["user_id", "username", "coins", "created_at", "updated_at"],
            "time": "updated_at",
            "filters": ["user_id"],
        },
        "ledger": {
            "label": "天游金币账本",
            "db": "tianyou",
            "table": "ledger",
            "fields": ["id", "user_id", "username", "ts", "kind", "amount", "balance_after", "ref_type", "ref_id", "note"],
            "time": "ts",
            "filters": ["user_id", "kind"],
        },
        "sessions": {
            "label": "天游对局",
            "db": "tianyou",
            "table": "sessions",
            "fields": ["id", "user_id", "game_id", "status", "reward", "created_at", "finished_at"],
            "time": "created_at",
            "filters": ["user_id", "game_id", "status"],
        },
        "inventory": {
            "label": "天游道具库存",
            "db": "tianyou",
            "table": "inventory",
            "fields": ["user_id", "item_id", "acquired_at"],
            "time": "acquired_at",
            "filters": ["user_id", "item_id"],
        },
    },
}


def list_views() -> list:
    """返回可查询视图清单（不含任何数据）。"""
    result = []
    for module, views in VIEWS.items():
        for name, item in views.items():
            result.append({
                "module": module,
                "view": name,
                "label": item["label"],
                "fields": list(item["fields"]),
                "filters": list(item["filters"]),
            })
    for module, views in MODULE_VIEWS.items():
        meta = module_registry.get_module(module)
        if not meta:
            continue
        registered = (meta.get("data") or {}).get("views") or []
        for name, item in views.items():
            if name not in registered:
                continue
            result.append({
                "module": module,
                "view": name,
                "label": item["label"],
                "fields": list(item["fields"]),
                "filters": list(item["filters"]),
            })
    return result


def _connect(view: dict):
    if view["db"] == "users.db":
        return users_store.connect()
    if view["db"] == "journal.db":
        from core.logging import store as journal

        return journal.connect()
    if view["db"] == "logs.db":
        return settings_store.connect()
    if view["db"] == "network.db":
        return network_store.connect()
    if view["db"] == "ai.db":
        from core.ai import store as ai_store

        ai_store.ensure_db()
        return ai_store.connect()
    if view["db"] in ("tianshu", "tianyou"):
        module_id = view["db"]
        db_path = module_registry.module_data_path(module_id)
        if not db_path:
            raise ValueError("模块未安装")
        backend = module_registry.load_backend(module_id)
        if backend and hasattr(backend, "ensure_data"):
            backend.ensure_data()
        if not db_path.exists():
            raise ValueError("模块数据库不存在")
        return dbutil.connect(db_path, timeout=5)
    raise ValueError("未知数据源")


def _resolve(module: str, name: str):
    if module == "core":
        view = VIEWS["core"].get(name)
    else:
        view = (MODULE_VIEWS.get(module) or {}).get(name)
        if view:
            manifest = module_registry.get_module(module)
            if not manifest:
                view = None
            else:
                registered = (manifest.get("data") or {}).get("views") or []
                if name not in registered:
                    view = None
    if not view:
        raise ValueError("视图未注册")
    return view


def run_query(
    module: str,
    view_name: str,
    page: int = 1,
    page_size: int = 20,
    order: str = "desc",
    fields=None,
    filters=None,
    actor: str = "",
) -> dict:
    """执行一次白名单查询；非法字段、非法过滤器、原始 SQL 全部拒绝。"""
    view = _resolve(module, view_name)
    try:
        page = max(1, int(page))
        page_size = int(page_size)
    except (TypeError, ValueError):
        raise ValueError("分页参数不正确")
    page_size = max(1, min(page_size, 200))
    order = "ASC" if str(order).lower() == "asc" else "DESC"

    selected = view["fields"]
    if fields:
        requested = [item.strip() for item in str(fields).split(",") if item.strip()]
        if any(item not in view["fields"] for item in requested):
            raise ValueError("包含未授权字段")
        selected = requested

    where = []
    params = []
    filters = filters or {}
    for key, value in filters.items():
        if key in ("from", "to"):
            stamp = _parse_time(value)
            if stamp is None:
                raise ValueError("时间参数不正确")
            where.append(view["time"] + (" >= ?" if key == "from" else " <= ?"))
            params.append(stamp)
            continue
        if key not in view["filters"]:
            raise ValueError("过滤器 " + key + " 未授权")
        where.append(key + " = ?")
        params.append(value)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    order_field = "id" if "id" in view["fields"] else view["time"]
    sql = (
        "SELECT " + ", ".join(selected) + " FROM " + view["table"]
        + clause + " ORDER BY " + order_field + " " + order
        + " LIMIT ? OFFSET ?"
    )
    count_sql = "SELECT COUNT(*) FROM " + view["table"] + clause

    try:
        with _connect(view) as conn:
            conn.row_factory = sqlite3.Row
            total = conn.execute(count_sql, params).fetchone()[0]
            rows = conn.execute(sql, params + [page_size, (page - 1) * page_size]).fetchall()
    except Exception as exc:
        raise ValueError("查询失败：" + str(exc))

    platform_log.write(
        "INFO",
        "数据查询",
        "管理员查询视图",
        actor + " · " + module + "." + view_name + " · " + str(len(rows)) + " 行",
    )
    return {
        "ok": True,
        "module": module,
        "view": view_name,
        "label": view["label"],
        "fields": selected,
        "rows": [dict(row) for row in rows],
        "total": int(total or 0),
        "page": page,
        "page_size": page_size,
    }


def count(module: str, view_name: str, filters=None) -> int:
    """只返回视图行数（不返回数据、不写审计），供部署自检与概览使用。"""
    view = _resolve(module, view_name)
    where = []
    params = []
    for key, value in (filters or {}).items():
        if key in ("from", "to"):
            stamp = _parse_time(value)
            if stamp is None:
                raise ValueError("时间参数不正确")
            where.append(view["time"] + (" >= ?" if key == "from" else " <= ?"))
            params.append(stamp)
            continue
        if key not in view["filters"]:
            raise ValueError("过滤器 " + key + " 未授权")
        where.append(key + " = ?")
        params.append(value)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with _connect(view) as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM " + view["table"] + clause, params
        ).fetchone()
    return int(row[0]) if row else 0


def _parse_time(value):
    text = str(value).strip()
    try:
        return int(float(text))
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        from datetime import datetime

        return int(datetime.fromisoformat(text).timestamp())
    except (TypeError, ValueError, OverflowError):
        return None
