#!/usr/bin/env python3
"""天游模块 HTTP 入口。

所有游戏判定、金币发放、每日额度与兑换全部在服务端完成；
客户端只提交「开始 / 操作 / 兑换」意图与幂等 request_id。
"""

import hashlib
import json
import re
import threading
import time

from core.errors import ApiError
from modules.tianyou import economy, store
from modules.tianyou.games import (
    admin_catalog,
    catalog,
    get as get_game,
    get_meta,
    set_game_status,
)

PREFIX = "/api/v1/modules/tianyou"
VERSION = "1.1.0"
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SESSION_TTL_MS = 10 * 60 * 1000
MAX_ACTIVE_SESSIONS = 3
ACTION_INTERVAL = 0.35

_ACTION_LOCK = threading.Lock()
_ACTION_LAST = {}


def ensure_data() -> None:
    """供核心只读查询前补齐表结构。"""
    store.ensure_db()


def _user(handler):
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return None
    return user


def _request_id(data: dict) -> str:
    value = data.get("request_id")
    if not isinstance(value, str) or not REQUEST_ID_RE.match(value.strip()):
        raise ApiError("request_id 不正确", 400, "invalid_request")
    return value.strip()


def _int_field(data: dict, name: str, low: int, high: int) -> int:
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(name + " 必须是整数", 400, "invalid_request")
    value = int(value)
    if value < low or value > high:
        raise ApiError(name + " 超出允许范围", 400, "invalid_request")
    return value


def _query_int(query, name: str, default: int, low: int, high: int) -> int:
    raw = (query or {}).get(name) or [default]
    try:
        value = int(raw[0])
    except (TypeError, ValueError):
        value = default
    return max(low, min(high, value))


def _action_allowed(user_id: int) -> bool:
    """限制单用户操作频率，防止脚本高频刷牌/猜数。"""
    now = time.monotonic()
    uid = int(user_id)
    with _ACTION_LOCK:
        last = _ACTION_LAST.get(uid, 0)
        if last and now - last < ACTION_INTERVAL:
            return False
        _ACTION_LAST[uid] = now
        if len(_ACTION_LAST) > 20000:
            remove = len(_ACTION_LAST) - 10000
            for key, _value in sorted(_ACTION_LAST.items(), key=lambda item: item[1])[:remove]:
                _ACTION_LAST.pop(key, None)
        return True


def _action_fingerprint(game_id: str, session_id: int, data: dict) -> str:
    """把 request_id 绑定到具体玩法、会话与关键参数，防止跨操作复用。"""
    payload = {"game_id": str(game_id), "session_id": int(session_id)}
    for key in ("guess", "index"):
        if key in data:
            payload[key] = data[key]
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _expire_sessions(conn, user_id: int, now: int) -> None:
    conn.execute(
        "UPDATE sessions SET status = 'expired', finished_at = ? "
        "WHERE user_id = ? AND status = 'active' AND expires_at <= ?",
        (now, int(user_id), now),
    )


def _session_payload(row, conn=None) -> dict:
    meta = get_meta(row["game_id"], conn=conn)
    game = get_game(row["game_id"], conn=conn)
    state = economy.decode_state(row["state"])
    return {
        "id": int(row["id"]),
        "game_id": str(row["game_id"]),
        "game_name": (meta or {}).get("name") or str(row["game_id"]),
        "status": str(row["status"]),
        "state": game.public_state(state) if game else {},
        "reward": int(row["reward"]),
        "created_at": int(row["created_at"]),
        "expires_at": int(row["expires_at"]),
        "finished_at": int(row["finished_at"]),
    }


def _active_sessions(conn, user_id: int, now: int) -> list:
    rows = conn.execute(
        "SELECT * FROM sessions WHERE user_id = ? AND status = 'active' "
        "AND expires_at > ? ORDER BY id DESC LIMIT ?",
        (int(user_id), now, MAX_ACTIVE_SESSIONS),
    ).fetchall()
    result = []
    for row in rows:
        meta = get_meta(row["game_id"], conn=conn)
        if meta and meta["enabled"]:
            result.append(_session_payload(row, conn=conn))
    return result


def status(handler=None) -> dict:
    store.ensure_db()
    active_games = catalog()
    all_games = admin_catalog()
    is_admin = bool(handler and handler.admin_user())
    payload = {
        "ok": True,
        "module": "tianyou",
        "version": VERSION,
        "games": len(active_games),
        "game_list": [game["name"] for game in active_games],
    }
    if not is_admin:
        return payload
    payload["games_total"] = len(all_games)
    payload["games_disabled"] = sum(
        1 for game in all_games if not game.get("enabled")
    )
    today_start = economy.day_start_ms()
    now = store.now_ms()
    with store.connect() as conn:
        wallets = conn.execute("SELECT COUNT(*) FROM wallets").fetchone()[0]
        ledger_rows = conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0]
        sessions_today = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE created_at >= ?", (today_start,)
        ).fetchone()[0]
        rewards_today = conn.execute(
            "SELECT COALESCE(SUM(reward), 0) FROM sessions WHERE finished_at >= ?",
            (today_start,),
        ).fetchone()[0]
        active_sessions = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE status = 'active' AND expires_at > ?",
            (now,),
        ).fetchone()[0]
        items = conn.execute(
            "SELECT COUNT(*) FROM items WHERE enabled = 1"
        ).fetchone()[0]
    payload.update({
        "wallets": int(wallets or 0),
        "ledger_rows": int(ledger_rows or 0),
        "sessions_today": int(sessions_today or 0),
        "rewards_today": int(rewards_today or 0),
        "active_sessions": int(active_sessions or 0),
        "items": int(items or 0),
    })
    return payload


def _lobby(handler, user) -> None:
    now = store.now_ms()
    store.maybe_cleanup(now)
    with store.transaction() as conn:
        wallet = economy.wallet_payload(conn, user)
        daily = economy.daily_payload(conn, user["id"])
        _expire_sessions(conn, user["id"], now)
        active = _active_sessions(conn, user["id"], now)
        inventory = economy.inventory_items(conn, user["id"])
        games = catalog(conn=conn)
    handler.send_json({
        "ok": True,
        "wallet": wallet,
        "daily": daily,
        "games": games,
        "active_sessions": active,
        "inventory": inventory,
    })


def _wallet(handler, user) -> None:
    with store.transaction() as conn:
        wallet = economy.wallet_payload(conn, user)
        daily = economy.daily_payload(conn, user["id"])
    handler.send_json({"ok": True, "wallet": wallet, "daily": daily})


def _ledger(handler, user, query) -> None:
    limit = _query_int(query, "limit", 20, 1, 50)
    offset = _query_int(query, "offset", 0, 0, 1000000)
    store.ensure_db()
    with store.connect() as conn:
        entries, total = economy.ledger_page(conn, user["id"], limit, offset)
    handler.send_json({
        "ok": True,
        "entries": entries,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(entries) < total,
    })


def _items(handler, user) -> None:
    with store.transaction() as conn:
        wallet = economy.wallet_payload(conn, user)
        items = economy.items_with_owned(conn, user["id"])
        inventory = economy.inventory_items(conn, user["id"])
    handler.send_json({
        "ok": True,
        "items": items,
        "wallet": wallet,
        "inventory": inventory,
    })


def _session(handler, user, session_id: int) -> None:
    now = store.now_ms()
    with store.transaction() as conn:
        _expire_sessions(conn, user["id"], now)
        row = conn.execute(
            "SELECT * FROM sessions WHERE id = ? AND user_id = ?",
            (int(session_id), int(user["id"])),
        ).fetchone()
        if row is None:
            raise ApiError("会话不存在", 404, "session_not_found")
        meta = get_meta(row["game_id"], conn=conn)
        if meta is None:
            raise ApiError("玩法不存在", 404, "game_not_found")
        if not meta["enabled"]:
            raise ApiError("该玩法已关闭", 409, "game_disabled")
        payload = _session_payload(row, conn=conn)
        wallet = economy.wallet_payload(conn, user)
        daily = economy.daily_payload(conn, user["id"])
    handler.send_json({
        "ok": True,
        "session": payload,
        "wallet": wallet,
        "daily": daily,
    })


def _start(handler, user, game_id: str) -> None:
    meta = get_meta(game_id)
    if meta is None:
        raise ApiError("玩法不存在", 404, "game_not_found")
    if not meta["enabled"]:
        raise ApiError("该玩法已关闭", 409, "game_disabled")
    game = get_game(game_id)
    if game is None:
        raise ApiError("玩法不存在", 404, "game_not_found")
    data = handler.read_json_body()
    request_id = _request_id(data)
    now = store.now_ms()
    store.maybe_cleanup(now)
    with store.transaction() as conn:
        wallet = economy.wallet_payload(conn, user)
        existing = conn.execute(
            "SELECT * FROM sessions WHERE user_id = ? AND request_id = ?",
            (int(user["id"]), request_id),
        ).fetchone()
        if existing is not None:
            if str(existing["game_id"]) != str(game_id):
                raise ApiError(
                    "request_id 已用于其他玩法", 409, "request_id_conflict"
                )
            if str(existing["status"]) == "active" and int(existing["expires_at"]) <= now:
                # 同一 request_id 的旧对局已过期：标记后返回，不再插入新会话，
                # 避免触发 (user_id, request_id) 唯一索引。
                conn.execute(
                    "UPDATE sessions SET status = 'expired', finished_at = ? "
                    "WHERE id = ? AND status = 'active'",
                    (now, int(existing["id"])),
                )
                existing = conn.execute(
                    "SELECT * FROM sessions WHERE id = ?", (int(existing["id"]),)
                ).fetchone()
            daily = economy.daily_payload(conn, user["id"])
            handler.send_json({
                "ok": True,
                "session": _session_payload(existing, conn=conn),
                "wallet": wallet,
                "daily": daily,
            })
            return
        _expire_sessions(conn, user["id"], now)
        active = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE user_id = ? AND status = 'active'",
            (int(user["id"]),),
        ).fetchone()[0]
        if int(active or 0) >= MAX_ACTIVE_SESSIONS:
            raise ApiError("进行中的对局过多，请先完成或等待过期", 429, "too_many_sessions")
        daily = economy.record_play(conn, user["id"])
        state = game.start()
        cursor = conn.execute(
            "INSERT INTO sessions (user_id, game_id, status, state, reward, "
            "request_id, created_at, expires_at, finished_at) "
            "VALUES (?, ?, 'active', ?, 0, ?, ?, ?, 0)",
            (
                int(user["id"]), str(game_id),
                json.dumps(state, ensure_ascii=False),
                request_id, now, now + SESSION_TTL_MS,
            ),
        )
        row = conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (int(cursor.lastrowid),)
        ).fetchone()
        payload = _session_payload(row, conn=conn)
    handler.send_json({
        "ok": True,
        "session": payload,
        "wallet": wallet,
        "daily": daily,
    })


def _action(handler, user, game_id: str) -> None:
    data = handler.read_json_body()
    request_id = _request_id(data)
    session_id = _int_field(data, "session_id", 1, 2 ** 63 - 1)
    fingerprint = _action_fingerprint(game_id, session_id, data)
    now = store.now_ms()
    with store.transaction() as conn:
        cached = conn.execute(
            "SELECT session_id, fingerprint, response FROM actions "
            "WHERE user_id = ? AND request_id = ?",
            (int(user["id"]), request_id),
        ).fetchone()
        if cached is not None:
            if int(cached["session_id"]) != session_id:
                raise ApiError(
                    "request_id 已用于其他操作", 409, "request_id_conflict"
                )
            if cached["fingerprint"] and str(cached["fingerprint"]) != fingerprint:
                raise ApiError(
                    "request_id 已用于其他操作", 409, "request_id_conflict"
                )
            payload = json.loads(cached["response"] or "{}")
            cached_game = str(((payload.get("session") or {}).get("game_id")) or "")
            if cached_game and cached_game != str(game_id):
                raise ApiError(
                    "request_id 已用于其他操作", 409, "request_id_conflict"
                )
            payload["wallet"] = economy.wallet_payload(conn, user)
            payload["daily"] = economy.daily_payload(conn, user["id"])
            handler.send_json(payload)
            return

        row = conn.execute(
            "SELECT * FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, int(user["id"])),
        ).fetchone()
        if row is None:
            raise ApiError("会话不存在", 404, "session_not_found")
        if str(row["status"]) != "active":
            raise ApiError("本局已经结束", 409, "session_finished")
        if int(row["expires_at"]) <= now:
            # 直接返回错误；过期状态由下一次大厅/会话读取时统一清理。
            raise ApiError("本局已过期，请重新开始", 409, "session_expired")
        meta = get_meta(row["game_id"], conn=conn)
        if meta is None:
            raise ApiError("玩法不存在", 400, "game_not_found")
        if not meta["enabled"]:
            raise ApiError("该玩法已关闭", 409, "game_disabled")
        if not _action_allowed(user["id"]):
            raise ApiError("操作过于频繁，请稍后再试", 429, "rate_limited")
        game = get_game(row["game_id"], conn=conn)
        if game is None:
            raise ApiError("该玩法已关闭", 409, "game_disabled")
        if str(row["game_id"]) != str(game_id):
            raise ApiError("玩法不匹配", 400, "invalid_request")
        state = economy.decode_state(row["state"])
        try:
            outcome = game.action(state, data)
        except ValueError as exc:
            raise ApiError(str(exc), 400, "invalid_request")

        finished = bool(outcome.get("finished"))
        won = bool(outcome.get("won"))
        reward = 0
        capped = False
        if finished:
            reward, capped = economy.apply_reward(
                conn,
                user,
                int(outcome.get("reward_base") or 0),
                "game",
                str(session_id),
                "reward:" + request_id,
                "完成 " + game.NAME,
            )
        conn.execute(
            "UPDATE sessions SET state = ?, status = ?, reward = ?, finished_at = ? "
            "WHERE id = ?",
            (
                json.dumps(outcome["state"], ensure_ascii=False),
                "won" if (finished and won) else ("lost" if finished else "active"),
                reward,
                now if finished else 0,
                session_id,
            ),
        )
        fresh = conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        payload = {
            "ok": True,
            "session": _session_payload(fresh, conn=conn),
            "result": outcome.get("result") or {},
            "reward": reward,
            "reward_capped": bool(capped),
            "wallet": economy.wallet_payload(conn, user),
            "daily": economy.daily_payload(conn, user["id"]),
        }
        conn.execute(
            "INSERT INTO actions (session_id, user_id, request_id, fingerprint, "
            "response, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                session_id, int(user["id"]), request_id, fingerprint,
                json.dumps(payload, ensure_ascii=False), now,
            ),
        )
    handler.send_json(payload)


def _exchange(handler, user) -> None:
    data = handler.read_json_body()
    item_id = data.get("item_id")
    if not isinstance(item_id, str) or not item_id.strip() or len(item_id) > 64:
        raise ApiError("道具 ID 不正确", 400, "invalid_request")
    request_id = _request_id(data)
    with store.transaction() as conn:
        result = economy.exchange(conn, user, item_id.strip(), request_id)
        wallet = economy.wallet_payload(conn, user)
        inventory = economy.inventory_items(conn, user["id"])
    handler.send_json({
        "ok": True,
        "item": result["item"],
        "duplicate": bool(result.get("duplicate")),
        "wallet": wallet,
        "inventory": inventory,
    })


def purge_user_data(user_id: int) -> dict:
    store.ensure_db()
    with store.transaction() as conn:
        return economy.purge_user_data(conn, int(user_id))


def admin_submodules() -> list:
    """供核心管理端读取天游子游戏状态。"""
    return admin_catalog()


def set_submodule_status(game_id: str, enabled: bool) -> dict:
    """供核心管理端启停天游子游戏。"""
    return set_game_status(game_id, enabled)


def handle(handler, method: str, path: str, query, admin_user=None) -> bool:
    normalized = path.rstrip("/") or "/"
    if not normalized.startswith(PREFIX):
        return False
    sub = normalized[len(PREFIX):] or "/"

    if method == "GET":
        if sub in ("", "/status"):
            handler.send_json(status(handler))
            return True
        user = _user(handler)
        if user is None:
            return True
        if sub == "/lobby":
            _lobby(handler, user)
            return True
        if sub == "/wallet":
            _wallet(handler, user)
            return True
        if sub == "/ledger":
            _ledger(handler, user, query)
            return True
        if sub == "/items":
            _items(handler, user)
            return True
        if sub.startswith("/sessions/"):
            _session(handler, user, _tail_int(sub))
            return True
        return False

    if method == "POST":
        user = _user(handler)
        if user is None:
            return True
        parts = [item for item in sub.split("/") if item]
        if len(parts) == 3 and parts[0] == "games" and parts[2] in ("start", "action"):
            if parts[2] == "start":
                _start(handler, user, parts[1])
            else:
                _action(handler, user, parts[1])
            return True
        if sub == "/exchange":
            _exchange(handler, user)
            return True
    return False


def _tail_int(sub: str) -> int:
    tail = str(sub).rstrip("/").rsplit("/", 1)[-1]
    try:
        return int(tail)
    except (TypeError, ValueError):
        raise ApiError("会话编号不正确", 400, "invalid_request")
