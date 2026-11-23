#!/usr/bin/env python3
"""天游 · 金币经济：钱包、每日额度、账本与虚拟道具兑换。

所有函数都接收已开启写事务的连接；调用方负责 BEGIN IMMEDIATE/COMMIT。
金币只增不减的入口是游戏奖励，减少入口只有道具兑换，且每笔变动都写 ledger。
"""

import json
import os
from datetime import datetime, timedelta, timezone

from core.errors import ApiError

from modules.tianyou import store

BEIJING_TZ = timezone(timedelta(hours=8))
INITIAL_COINS = max(0, int(os.environ.get("MEIHUA_TIANYOU_INITIAL", "100")))
DAILY_REWARD_LIMIT = max(0, int(os.environ.get("MEIHUA_TIANYOU_DAILY_REWARD", "300")))
DAILY_PLAY_LIMIT = max(1, int(os.environ.get("MEIHUA_TIANYOU_DAILY_PLAYS", "30")))

WELCOME_NOTE = "首次进入天游"


def today_key() -> str:
    return datetime.now(BEIJING_TZ).strftime("%Y-%m-%d")


def day_start_ms() -> int:
    now = datetime.now(BEIJING_TZ)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(start.timestamp() * 1000)


def _user_id(user) -> int:
    try:
        return int(user["id"])
    except (KeyError, TypeError, ValueError):
        raise ApiError("登录状态异常", 401, "unauthorized")


def _username(user) -> str:
    return str((user or {}).get("username") or "")[:64]


def ensure_wallet(conn, user) -> int:
    """返回余额；首次创建钱包时发放初始金币并写 welcome 账本。"""
    user_id = _user_id(user)
    row = conn.execute(
        "SELECT coins FROM wallets WHERE user_id = ?", (user_id,)
    ).fetchone()
    if row:
        return int(row[0])
    now = store.now_ms()
    conn.execute(
        "INSERT INTO wallets (user_id, username, coins, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, _username(user), INITIAL_COINS, now, now),
    )
    if INITIAL_COINS > 0:
        conn.execute(
            "INSERT INTO ledger (user_id, username, ts, kind, amount, balance_after, "
            "ref_type, ref_id, request_id, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id, _username(user), now, "welcome", INITIAL_COINS,
                INITIAL_COINS, "wallet", str(user_id), "welcome", WELCOME_NOTE,
            ),
        )
    return INITIAL_COINS


def wallet_payload(conn, user) -> dict:
    coins = ensure_wallet(conn, user)
    row = conn.execute(
        "SELECT updated_at FROM wallets WHERE user_id = ?", (_user_id(user),)
    ).fetchone()
    return {"coins": coins, "updated_at": int(row[0]) if row else 0}


def balance(conn, user_id: int) -> int:
    row = conn.execute(
        "SELECT coins FROM wallets WHERE user_id = ?", (int(user_id),)
    ).fetchone()
    return int(row[0]) if row else 0


def daily_payload(conn, user_id: int) -> dict:
    day = today_key()
    row = conn.execute(
        "SELECT plays, reward FROM daily WHERE user_id = ? AND day = ?",
        (int(user_id), day),
    ).fetchone()
    plays = int(row[0]) if row else 0
    reward = int(row[1]) if row else 0
    return {
        "day": day,
        "plays": plays,
        "plays_limit": DAILY_PLAY_LIMIT,
        "plays_left": max(0, DAILY_PLAY_LIMIT - plays),
        "reward": reward,
        "reward_limit": DAILY_REWARD_LIMIT,
        "reward_left": max(0, DAILY_REWARD_LIMIT - reward),
    }


def record_play(conn, user_id: int) -> dict:
    """开始一局时计入每日游玩次数；达到上限后拒绝新开。"""
    day = today_key()
    row = conn.execute(
        "SELECT plays FROM daily WHERE user_id = ? AND day = ?",
        (int(user_id), day),
    ).fetchone()
    plays = int(row[0]) if row else 0
    if plays >= DAILY_PLAY_LIMIT:
        raise ApiError("今日游玩次数已用完", 429, "daily_play_limit")
    conn.execute(
        "INSERT INTO daily (user_id, day, plays, reward) VALUES (?, ?, 1, 0) "
        "ON CONFLICT(user_id, day) DO UPDATE SET plays = plays + 1",
        (int(user_id), day),
    )
    return daily_payload(conn, user_id)


def apply_reward(conn, user, amount: int, ref_type: str, ref_id: str,
                 request_id: str, note: str) -> tuple:
    """按每日上限发放奖励；返回 (实际发放, 是否被上限截断)。"""
    user_id = _user_id(user)
    coins = ensure_wallet(conn, user)
    day = today_key()
    row = conn.execute(
        "SELECT reward FROM daily WHERE user_id = ? AND day = ?",
        (user_id, day),
    ).fetchone()
    earned = int(row[0]) if row else 0
    remaining = max(0, DAILY_REWARD_LIMIT - earned)
    wish = max(0, int(amount))
    actual = min(wish, remaining)
    if actual <= 0:
        return 0, wish > 0
    now = store.now_ms()
    new_balance = coins + actual
    conn.execute(
        "UPDATE wallets SET coins = ?, updated_at = ?, username = ? WHERE user_id = ?",
        (new_balance, now, _username(user), user_id),
    )
    conn.execute(
        "INSERT INTO ledger (user_id, username, ts, kind, amount, balance_after, "
        "ref_type, ref_id, request_id, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id, _username(user), now, "game_reward", actual, new_balance,
            ref_type, ref_id, request_id, note[:200],
        ),
    )
    conn.execute(
        "INSERT INTO daily (user_id, day, plays, reward) VALUES (?, ?, 0, ?) "
        "ON CONFLICT(user_id, day) DO UPDATE SET reward = reward + ?",
        (user_id, day, actual, actual),
    )
    return actual, actual < wish


def public_item(row, owned: bool = False) -> dict:
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "description": str(row["description"]),
        "kind": str(row["kind"]),
        "price": int(row["price"]),
        "owned": bool(owned),
    }


def items_with_owned(conn, user_id: int) -> list:
    owned = {
        str(row[0])
        for row in conn.execute(
            "SELECT item_id FROM inventory WHERE user_id = ?", (int(user_id),)
        ).fetchall()
    }
    rows = conn.execute(
        "SELECT id, name, description, kind, price FROM items "
        "WHERE enabled = 1 ORDER BY sort ASC, price ASC"
    ).fetchall()
    rows = [dict(row) for row in rows]
    return [public_item(row, str(row["id"]) in owned) for row in rows]


def exchange(conn, user, item_id: str, request_id: str) -> dict:
    """兑换虚拟道具；同一 request_id 幂等，重复请求不重复扣费。"""
    user_id = _user_id(user)
    coins = ensure_wallet(conn, user)
    duplicate = conn.execute(
        "SELECT kind, ref_type, ref_id FROM ledger "
        "WHERE user_id = ? AND request_id = ?",
        (user_id, request_id),
    ).fetchone()
    item_row = conn.execute(
        "SELECT id, name, description, kind, price FROM items "
        "WHERE id = ? AND enabled = 1",
        (str(item_id),),
    ).fetchone()
    if item_row is None:
        raise ApiError("道具不存在或已下架", 404, "item_not_found")
    item = public_item(item_row)
    if duplicate:
        if (
            str(duplicate["kind"]) != "exchange"
            or str(duplicate["ref_type"]) != "item"
            or str(duplicate["ref_id"]) != str(item_id)
        ):
            raise ApiError(
                "request_id 已用于其他操作", 409, "request_id_conflict"
            )
        return {"item": dict(item, owned=True), "balance": coins, "duplicate": True}
    owned = conn.execute(
        "SELECT 1 FROM inventory WHERE user_id = ? AND item_id = ?",
        (user_id, str(item_id)),
    ).fetchone()
    if owned:
        raise ApiError("已经拥有该道具", 409, "already_owned")
    price = int(item_row["price"])
    if price < 0:
        raise ApiError("道具价格异常", 500, "item_price_invalid")
    if coins < price:
        raise ApiError("金币不足", 400, "insufficient_coins")
    now = store.now_ms()
    new_balance = coins - price
    conn.execute(
        "UPDATE wallets SET coins = ?, updated_at = ?, username = ? WHERE user_id = ?",
        (new_balance, now, _username(user), user_id),
    )
    conn.execute(
        "INSERT INTO inventory (user_id, item_id, acquired_at) VALUES (?, ?, ?)",
        (user_id, str(item_id), now),
    )
    conn.execute(
        "INSERT INTO ledger (user_id, username, ts, kind, amount, balance_after, "
        "ref_type, ref_id, request_id, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id, _username(user), now, "exchange", -price, new_balance,
            "item", str(item_id), request_id, "兑换 " + str(item_row["name"]),
        ),
    )
    return {"item": dict(item, owned=True), "balance": new_balance, "duplicate": False}


def inventory_items(conn, user_id: int) -> list:
    rows = conn.execute(
        "SELECT items.id, items.name, items.description, items.kind, items.price, "
        "inventory.acquired_at FROM inventory "
        "JOIN items ON items.id = inventory.item_id "
        "WHERE inventory.user_id = ? ORDER BY inventory.acquired_at DESC",
        (int(user_id),),
    ).fetchall()
    result = []
    for row in rows:
        item = public_item(dict(row), True)
        item["acquired_at"] = int(row["acquired_at"])
        result.append(item)
    return result


def ledger_page(conn, user_id: int, limit: int, offset: int) -> tuple:
    total = conn.execute(
        "SELECT COUNT(*) FROM ledger WHERE user_id = ?", (int(user_id),)
    ).fetchone()[0]
    rows = conn.execute(
        "SELECT id, ts, kind, amount, balance_after, ref_type, ref_id, note "
        "FROM ledger WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
        (int(user_id), int(limit), int(offset)),
    ).fetchall()
    return [dict(row) for row in rows], int(total or 0)


def purge_user_data(conn, user_id: int) -> dict:
    uid = int(user_id)
    detail = {}
    for table in ("wallets", "ledger", "sessions", "actions", "daily", "inventory"):
        cur = conn.execute("DELETE FROM " + table + " WHERE user_id = ?", (uid,))
        detail[table] = int(cur.rowcount or 0)
    return detail


def decode_state(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
