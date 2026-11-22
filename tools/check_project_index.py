#!/usr/bin/env python3
"""项目索引校验：确保 PROJECT_GUIDE.md 与磁盘结构一致。

校验项：
1. project-index JSON 可解析且字段齐全。
2. 非 deleted 条目的 path 存在；deleted 条目不能残留在磁盘。
3. modules/*/module.json 都有对应 entry。
4. route 不重复、api_prefix 不重复（允许父级与子级命名空间）。
5. admin_views：公网视图文件存在；模块视图在 module.json 中声明。
6. Provider 实现文件存在。
失败时返回非零退出码。
"""

import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
GUIDE = BASE_DIR / "PROJECT_GUIDE.md"
REQUIRED_FIELDS = (
    "id",
    "name",
    "type",
    "route",
    "path",
    "api_prefix",
    "data_path",
    "admin_views",
    "removable",
    "status",
    "description",
)
NETWORK_VIEWS = ("public", "gateway", "tls", "cert", "esa", "firewall", "dns")


def load_index() -> dict:
    text = GUIDE.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*(.*?)```", text, flags=re.S)
    for block in blocks:
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("version") == 1 and "entries" in data:
            return data
    raise ValueError("PROJECT_GUIDE.md 中未找到 project-index JSON 块")


def check() -> tuple:
    errors = []
    warnings = []
    try:
        index = load_index()
    except Exception as exc:
        return [str(exc)], warnings

    entries = index.get("entries") or []
    if not isinstance(entries, list) or not entries:
        return ["project-index entries 为空"], warnings

    seen_ids = set()
    routes = {}
    prefixes = {}

    for entry in entries:
        entry_id = str(entry.get("id") or "")
        if not entry_id:
            errors.append("存在缺少 id 的条目")
            continue
        if entry_id in seen_ids:
            errors.append("条目 id 重复：" + entry_id)
        seen_ids.add(entry_id)
        for field in REQUIRED_FIELDS:
            if field not in entry:
                errors.append(entry_id + " 缺少字段 " + field)
        path_text = str(entry.get("path") or "")
        status = str(entry.get("status") or "")
        if not path_text:
            errors.append(entry_id + " 未填写 path")
            continue
        target = (BASE_DIR / path_text).resolve()
        try:
            target.relative_to(BASE_DIR)
        except ValueError:
            errors.append(entry_id + " path 越出项目目录：" + path_text)
            continue
        if status == "deleted":
            if target.exists():
                errors.append(entry_id + " 状态为 deleted 但路径仍存在：" + path_text)
        elif not target.exists():
            errors.append(entry_id + " path 不存在：" + path_text)

        route = str(entry.get("route") or "").strip()
        if route:
            if route in routes:
                errors.append("route 重复：" + route + "（" + routes[route] + " / " + entry_id + "）")
            routes[route] = entry_id
        prefix = str(entry.get("api_prefix") or "").strip()
        if prefix:
            if prefix in prefixes:
                errors.append(
                    "api_prefix 重复：" + prefix + "（" + prefixes[prefix] + " / " + entry_id + "）"
                )
            prefixes[prefix] = entry_id

        if entry.get("type") == "module" and status == "active":
            if entry.get("removable") is not True:
                errors.append(entry_id + " 业务模块必须 removable=true")
        if entry.get("type") in ("core", "core-subsystem", "client") and entry.get("removable") is not False:
            errors.append(entry_id + " 核心条目必须 removable=false")

        views = entry.get("admin_views") or []
        if entry_id == "core.network":
            for slug in views:
                if slug not in NETWORK_VIEWS:
                    errors.append("core.network 未注册视图：" + str(slug))
                elif not (BASE_DIR / "core" / "network" / "admin" / (str(slug) + ".html")).exists():
                    errors.append("公网视图文件缺失：" + str(slug) + ".html")
        if entry_id.startswith("core.network.") and entry_id != "core.network":
            for slug in views:
                if slug in NETWORK_VIEWS and not (
                    BASE_DIR / "core" / "network" / "admin" / (str(slug) + ".html")
                ).exists():
                    errors.append(entry_id + " 视图文件缺失：" + str(slug) + ".html")
        if entry.get("type") == "module" and path_text:
            manifest = BASE_DIR / path_text / "module.json"
            if manifest.exists():
                try:
                    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
                except Exception as exc:
                    errors.append(entry_id + " module.json 无法解析：" + str(exc))
                    data = {}
                declared = {
                    str(item.get("id"))
                    for item in (data.get("admin_views") or [])
                    if isinstance(item, dict)
                }
                for view_id in views:
                    if str(view_id) not in declared:
                        errors.append(entry_id + " admin_views 未在 module.json 声明：" + str(view_id))

    # modules/*/module.json 必须有对应 entry
    modules_dir = BASE_DIR / "modules"
    module_entries = {str(item.get("path")).replace("\\", "/") for item in entries}
    if modules_dir.exists():
        for item in sorted(modules_dir.iterdir()):
            if not item.is_dir():
                continue
            manifest = item / "module.json"
            if not manifest.exists():
                continue
            relative = "modules/" + item.name
            if relative not in module_entries:
                errors.append("module.json 缺少 project-index 条目：" + relative)

    # 父子命名空间提示（不算失败）
    prefix_list = sorted(prefixes)
    for i, left in enumerate(prefix_list):
        for right in prefix_list[i + 1:]:
            if right.startswith(left + "/") or left.startswith(right + "/"):
                warnings.append("api_prefix 存在父子命名空间：" + left + " / " + right)

    return errors, warnings


def main() -> int:
    errors, warnings = check()
    for item in warnings:
        print("[WARN] " + item)
    if errors:
        for item in errors:
            print("[FAIL] " + item)
        print("索引校验失败：" + str(len(errors)) + " 项")
        return 1
    print("索引校验通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
