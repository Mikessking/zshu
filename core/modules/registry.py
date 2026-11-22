#!/usr/bin/env python3
"""模块注册表：扫描 modules/*/module.json，向核心提供模块清单。

核心只通过清单了解模块，不 import 模块内部实现；模块目录缺失、清单损坏
或 API 异常都只影响该模块，不影响 /、/me、/admin 与核心 API。
"""

import importlib
import json
import os
import re
import shutil
import time
from pathlib import Path

from core import config

MODULE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
REGISTRY_SCHEMA = """
CREATE TABLE IF NOT EXISTS data_registry (
    module_id TEXT PRIMARY KEY,
    db_path TEXT NOT NULL DEFAULT '',
    schema_version TEXT NOT NULL DEFAULT '',
    views TEXT NOT NULL DEFAULT '',
    permissions TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL DEFAULT 0
)
"""


def _manifest_files() -> list:
    if not config.MODULES_DIR.exists():
        return []
    files = []
    for item in sorted(config.MODULES_DIR.iterdir()):
        if not item.is_dir() or item.name.startswith("_"):
            continue
        path = item / "module.json"
        if path.exists():
            files.append(path)
    return files


def _normalize(data: dict, path: Path):
    """校验并补齐清单字段；不合法的清单返回 None。"""
    if not isinstance(data, dict):
        return None
    module_id = str(data.get("id") or "").strip()
    if not MODULE_ID_RE.match(module_id) or module_id != path.parent.name:
        return None
    clients = data.get("clients") if isinstance(data.get("clients"), dict) else {}
    views = data.get("admin_views") if isinstance(data.get("admin_views"), list) else []
    clean_views = []
    for view in views:
        if not isinstance(view, dict):
            continue
        view_id = str(view.get("id") or "").strip()
        slug = str(view.get("slug") or "").strip()
        if not view_id or not slug:
            continue
        clean_views.append({
            "id": view_id,
            "slug": slug,
            "name": str(view.get("name") or slug)[:40],
            "index": str(view.get("index") or "")[:8],
            "title": str(view.get("title") or "")[:80],
            "sub": str(view.get("sub") or "")[:200],
        })
    legacy_api = data.get("legacy_api") if isinstance(data.get("legacy_api"), list) else []
    return {
        "id": module_id,
        "name": str(data.get("name") or module_id)[:40],
        "version": str(data.get("version") or "0.1.0")[:20],
        "description": str(data.get("description") or "")[:300],
        "entry": str(data.get("entry") or ("/m/" + module_id + "/"))[:200],
        "api_prefix": str(data.get("api_prefix") or ("/api/v1/modules/" + module_id))[:200],
        "legacy_api": [str(item)[:200] for item in legacy_api],
        "permissions": [str(item)[:40] for item in (data.get("permissions") or [])],
        "clients": clients,
        "data": data.get("data") if isinstance(data.get("data"), dict) else {},
        "admin_views": clean_views,
        "min_app_version": str(data.get("min_app_version") or "")[:20],
        "path": str(path.parent),
        "status": str(data.get("status") or "active")[:20],
    }


def list_modules(include_disabled: bool = False) -> list:
    """按目录扫描模块清单；损坏的清单直接跳过，不抛异常。

    status=disabled/deleted/reserved 或 clients.web.enabled=false 的模块
    默认不进入运行清单，但管理端与注册表可用 include_disabled=True 读取。
    """
    modules = []
    for path in _manifest_files():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        module = _normalize(data, path)
        if not module:
            continue
        if not include_disabled:
            if module.get("status") in ("disabled", "deleted", "reserved"):
                continue
            web = (module.get("clients") or {}).get("web") or {}
            if web.get("enabled") is False:
                continue
        modules.append(module)
    return modules


def get_module(module_id: str, include_disabled: bool = False):
    for module in list_modules(include_disabled=include_disabled):
        if module["id"] == module_id:
            return module
    return None


def client_modules(client: str = "web", role: str = None, preview: bool = False) -> list:
    """按客户端、权限与启用状态过滤模块。

    role 为 guest/user/admin；preview=True 时允许游客看到需要登录的模块，
    并以 locked=True 标记，供 App 等客户端做登录前预览。
    """
    role = role or "guest"
    result = []
    for module in list_modules():
        info = (module.get("clients") or {}).get(client)
        if not isinstance(info, dict) or info.get("enabled") is False:
            continue
        permissions = module.get("permissions") or []
        allowed = (
            not permissions
            or role == "admin"
            or role in permissions
        )
        locked = False
        if not allowed:
            if preview and role == "guest" and "user" in permissions:
                locked = True
            else:
                continue
        item = dict(module)
        item["client_entry"] = info.get("entry") or module["entry"]
        item["locked"] = locked
        item["requires_login"] = "user" in permissions
        result.append(item)
    return result


def module_data_path(module_id: str):
    """返回模块数据库的实际路径；支持 data.db_env 覆盖（测试/临时环境）。"""
    module = get_module(module_id, include_disabled=True)
    if not module:
        return None
    data = module.get("data") or {}
    env_name = str(data.get("db_env") or "")
    if env_name and os.environ.get(env_name):
        return Path(os.environ[env_name])
    relative = str(data.get("db") or "")
    if not relative:
        return None
    return Path(module["path"]) / relative


def frontend_dir(module_id: str):
    module = get_module(module_id)
    if not module:
        return None
    path = Path(module["path"]) / "frontend"
    return path if path.is_dir() else None


def resolve_static(module_id: str, relative: str):
    """把 /m/<id>/... 映射到模块 frontend 内文件，拒绝路径穿越。"""
    root = frontend_dir(module_id)
    if not root:
        return None
    relative = (relative or "").lstrip("/").replace("\\", "/")
    if not relative or relative.endswith("/"):
        relative += "index.html"
    if ".." in relative.split("/"):
        return None
    target = (root / relative).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    if not target.is_file():
        return None
    return target


def admin_views() -> list:
    result = []
    for module in list_modules():
        if not module.get("admin_views"):
            continue
        result.append({
            "moduleId": module["id"],
            "moduleName": module["name"],
            "views": module["admin_views"],
        })
    return result


def find_legacy_handler(path: str):
    """按清单 legacy_api 找到能处理旧地址的模块。"""
    normalized = (path or "").rstrip("/") or "/"
    for module in list_modules():
        for prefix in module.get("legacy_api") or []:
            if normalized == prefix.rstrip("/") or normalized.startswith(prefix.rstrip("/") + "/"):
                return module["id"]
    return None


def load_backend(module_id: str, include_disabled: bool = False):
    """加载模块 backend；任何异常都返回 None，由核心返回 404/503。"""
    module = get_module(module_id, include_disabled=include_disabled)
    if not module:
        return None
    try:
        return importlib.import_module("modules." + module_id + ".backend")
    except Exception:
        return None


def purge_user_data(user_id: int) -> list:
    """调用模块的 purge_user_data 钩子，保证注销时清理模块内用户数据。

    核心不直接读写模块数据库；模块未实现该钩子时跳过，不影响其他模块。
    """
    results = []
    for module in list_modules(include_disabled=True):
        if module.get("status") in ("deleted", "reserved"):
            continue
        backend = load_backend(module["id"], include_disabled=True)
        if backend is None:
            results.append({
                "module": module["id"],
                "ok": False,
                "error": "模块后端加载失败",
            })
            continue
        hook = getattr(backend, "purge_user_data", None)
        if not callable(hook):
            results.append({"module": module["id"], "ok": True, "skipped": True})
            continue
        try:
            detail = hook(int(user_id))
            results.append({"module": module["id"], "ok": True, "detail": detail})
        except Exception as exc:
            results.append({
                "module": module["id"],
                "ok": False,
                "error": str(exc)[:200],
            })
    return results


def _manifest_path(module_id: str):
    """只允许操作 modules/ 下合法 id 的模块目录。"""
    module_id = str(module_id or "").strip()
    if not MODULE_ID_RE.match(module_id):
        raise ValueError("模块 ID 不正确")
    path = config.MODULES_DIR / module_id
    if not path.is_dir():
        raise ValueError("模块不存在")
    manifest = path / "module.json"
    if not manifest.is_file():
        raise ValueError("模块缺少 module.json")
    return path, manifest


def set_module_status(module_id: str, enabled: bool) -> dict:
    """启用或禁用模块：原子修改 module.json，并备份旧清单。"""
    path, manifest = _manifest_path(module_id)
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise ValueError("模块清单无法解析：" + str(exc))
    if not isinstance(data, dict):
        raise ValueError("模块清单格式不正确")

    backup_dir = config.BASE_DIR / "_backup" / "module-manifests"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / (module_id + "-" + time.strftime("%Y%m%d-%H%M%S") + ".json")
    try:
        backup.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass

    data["status"] = "active" if enabled else "disabled"
    clients = data.get("clients")
    if isinstance(clients, dict):
        for info in clients.values():
            if isinstance(info, dict) and "enabled" in info:
                info["enabled"] = bool(enabled)
    temp = manifest.with_name(manifest.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, manifest)
    try:
        init_data_registry()
    except Exception:
        pass
    return {
        "id": module_id,
        "enabled": bool(enabled),
        "status": data["status"],
        "backup": str(backup),
    }


def uninstall_module(module_id: str) -> dict:
    """卸载模块：先完整备份目录，再删除；返回备份位置。"""
    module_id = str(module_id or "").strip()
    if module_id == "_template":
        raise ValueError("模板目录不能卸载")
    path, manifest = _manifest_path(module_id)
    backup_root = config.BASE_DIR / "_backup" / "modules-uninstalled"
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = backup_root / (module_id + "-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copytree(path, backup)
    shutil.rmtree(path)
    try:
        init_data_registry()
    except Exception:
        pass
    return {"id": module_id, "backup": str(backup)}


def init_data_registry() -> None:
    """在核心库维护 data_registry，并在模块删除后清理陈旧记录。"""
    import sqlite3

    from core.users import store as users_store

    try:
        with users_store.connect() as conn:
            conn.execute(REGISTRY_SCHEMA)
            modules = list_modules(include_disabled=True)
            for module in modules:
                data = module.get("data") or {}
                db_path = module_data_path(module["id"])
                views = ",".join(str(item) for item in (data.get("views") or []))
                conn.execute(
                    "INSERT OR REPLACE INTO data_registry "
                    "(module_id, db_path, schema_version, views, permissions, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, strftime('%s','now'))",
                    (
                        module["id"],
                        str(db_path or ""),
                        str(data.get("schema_version") or ""),
                        views,
                        ",".join(module.get("permissions") or []),
                    ),
                )
            module_ids = [module["id"] for module in modules]
            if module_ids:
                marks = ",".join("?" for _ in module_ids)
                conn.execute(
                    "DELETE FROM data_registry WHERE module_id NOT IN (" + marks + ")",
                    module_ids,
                )
            else:
                conn.execute("DELETE FROM data_registry")
    except sqlite3.Error:
        pass
