#!/usr/bin/env python3
"""记忆翻牌：4×4 共 8 对牌，服务端洗牌并保存牌面。"""

import secrets

GAME_ID = "memory"
NAME = "记忆翻牌"
DESCRIPTION = "翻开 4×4 的牌阵，找出全部 8 对相同的牌。"
RULES = "每次翻两张；配对成功保持翻开，配对失败自动盖回。配对尝试越少奖励越高。"
REWARD_HINT = "最高 50 金币"

COLUMNS = 4
ROWS = 4
PAIRS = 8
SYMBOLS = ("日", "月", "星", "云", "山", "水", "风", "雷")
FULL_REWARD = 50
MIN_REWARD = 10
PERFECT_ATTEMPTS = PAIRS
STEP_PENALTY = 3


def start() -> dict:
    deck = list(SYMBOLS) * 2
    secrets.SystemRandom().shuffle(deck)
    return {"deck": deck, "matched": [], "first": None, "attempts": 0}


def public_state(state: dict) -> dict:
    matched = state.get("matched") if isinstance(state.get("matched"), list) else []
    return {
        "rows": ROWS,
        "columns": COLUMNS,
        "total": PAIRS,
        "matched": sorted({int(item) for item in matched}),
        "first": int(state["first"]) if state.get("first") is not None else None,
        "attempts": int(state.get("attempts") or 0),
        "cells": ROWS * COLUMNS,
    }


def action(state: dict, payload: dict) -> dict:
    raw = payload.get("index")
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError("请提交有效的卡牌位置")
    index = int(raw)
    cells = ROWS * COLUMNS
    if index < 0 or index >= cells:
        raise ValueError("卡牌位置超出范围")

    deck = state.get("deck")
    if not isinstance(deck, list) or len(deck) != cells:
        raise ValueError("本局状态异常，请重新开始")
    matched = {int(item) for item in (state.get("matched") or [])}
    if index in matched:
        raise ValueError("这张牌已经配对")
    first = state.get("first")

    if first is None:
        state = dict(state)
        state["first"] = index
        state["matched"] = sorted(matched)
        return {
            "state": state,
            "result": {
                "revealed": [{"index": index, "value": str(deck[index])}],
                "pair": False,
                "matched": sorted(matched),
            },
            "finished": False,
            "won": False,
            "reward_base": 0,
        }

    first = int(first)
    if first == index:
        raise ValueError("请选择另一张牌")
    if first < 0 or first >= cells:
        raise ValueError("本局状态异常，请重新开始")

    state = dict(state)
    attempts = int(state.get("attempts") or 0) + 1
    state["attempts"] = attempts
    state["first"] = None
    revealed = [
        {"index": first, "value": str(deck[first])},
        {"index": index, "value": str(deck[index])},
    ]
    pair = str(deck[first]) == str(deck[index])
    if pair:
        matched.update({first, index})
    state["matched"] = sorted(matched)
    finished = len(matched) >= cells
    reward = 0
    if finished:
        reward = max(
            MIN_REWARD,
            FULL_REWARD - STEP_PENALTY * max(0, attempts - PERFECT_ATTEMPTS),
        )
    return {
        "state": state,
        "result": {
            "revealed": revealed,
            "pair": pair,
            "matched": sorted(matched),
            "first": first,
            "second": index,
        },
        "finished": finished,
        "won": finished,
        "reward_base": reward,
    }
