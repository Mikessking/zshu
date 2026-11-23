#!/usr/bin/env python3
"""天游子模块注册表。

每个玩法是 games/<id>/ 下的独立模块：module.json 描述元数据，logic.py 实现
start/public_state/action。启停状态保存在天游数据库，不修改 Git 中的清单文件。
"""

import importlib
import json
import re
from pathlib import Path

from modules.tianyou import store

GAMES_DIR = Path(__file__).resolve().parent
GAME_ID_RE = re.compile(r"^[a-z0-9_]{2,32}$")
FRONTEND_RE = re.compile(r"^[a-z0-9_-]+\.html$")
DISABLED_STATUS = {"disabled", "deleted", "reserved"}


def _safe_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize(path: Path, data: dict):
    folder = path.name
    game_id = str(data.get("id") or folder).strip()
    if not GAME_ID_RE.match(game_id) or game_id != folder:
        return None
    status = str(data.get("status") or "active")
    default_enabled = status not in DISABLED_STATUS and data.get("enabled") is not False
    frontend = str(data.get("frontend") or (game_id + ".html"))
    if not FRONTEND_RE.match(frontend):
        frontend = game_id + ".html"
    return {
        "id": game_id,
        "name": str(data.get("name") or game_id)[:40],
        "version": str(data.get("version") or "")[:20],
        "description": str(data.get("description") or "")[:200],
        "rules": str(data.get("rules") or "")[:300],
        "reward_hint": str(data.get("reward_hint") or "")[:40],
        "frontend": frontend,
        "status": status,
        "default_enabled": default_enabled,
        "sort": _safe_int(data.get("sort"), 100),
        "path": str(path),
    }


def _overrides(conn=None) -> dict:
    if conn is not None:
        rows = conn.execute(
            "SELECT game_id, enabled FROM game_settings"
        ).fetchall()
        return {str(row["game_id"]): bool(row["enabled"]) for row in rows}
    try:
        return store.game_overrides()
    except Exception:
        return {}


def all_games(include_disabled: bool = False, conn=None) -> list:
    overrides = _overrides(conn)
    games = []
    if not GAMES_DIR.exists():
        return games
    for path in sorted(GAMES_DIR.iterdir()):
        if not path.is_dir():
            continue
        manifest = path / "module.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        game = _normalize(path, data)
        if game is None:
            continue
        game["enabled"] = bool(overrides.get(game["id"], game["default_enabled"]))
        if not include_disabled and not game["enabled"]:
            continue
        games.append(game)
    games.sort(key=lambda item: (item["sort"], item["name"]))
    return games


def get_meta(game_id: str, include_disabled: bool = True, conn=None):
    game_id = str(game_id or "").strip()
    if not GAME_ID_RE.match(game_id):
        return None
    for game in all_games(include_disabled=True, conn=conn):
        if game["id"] == game_id:
            if not include_disabled and not game["enabled"]:
                return None
            return game
    return None


def get(game_id: str, include_disabled: bool = False, conn=None):
    meta = get_meta(game_id, include_disabled=include_disabled, conn=conn)
    if meta is None:
        return None
    try:
        module = importlib.import_module(
            "modules.tianyou.games." + meta["id"] + ".logic"
        )
    except Exception:
        return None
    module.GAME_ID = meta["id"]
    module.NAME = meta["name"]
    module.DESCRIPTION = meta["description"]
    module.RULES = meta["rules"]
    module.REWARD_HINT = meta["reward_hint"]
    return module


def catalog(include_disabled: bool = False, conn=None) -> list:
    return [
        {
            "id": game["id"],
            "name": game["name"],
            "description": game["description"],
            "rules": game["rules"],
            "reward_hint": game["reward_hint"],
            "frontend": game["frontend"],
        }
        for game in all_games(include_disabled=include_disabled, conn=conn)
    ]


def admin_catalog(conn=None) -> list:
    return [
        {
            "id": game["id"],
            "name": game["name"],
            "version": game["version"],
            "description": game["description"],
            "frontend": game["frontend"],
            "status": "active" if game["enabled"] else "disabled",
            "enabled": game["enabled"],
            "sort": game["sort"],
        }
        for game in all_games(include_disabled=True, conn=conn)
    ]


def set_game_status(game_id: str, enabled: bool) -> dict:
    game_id = str(game_id or "").strip()
    if not GAME_ID_RE.match(game_id):
        raise ValueError("游戏 ID 不正确")
    if get_meta(game_id, include_disabled=True) is None:
        raise ValueError("游戏模块不存在")
    store.set_game_override(game_id, enabled)
    return {
        "id": game_id,
        "enabled": bool(enabled),
        "status": "active" if enabled else "disabled",
    }
