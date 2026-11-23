#!/usr/bin/env python3
"""猜数字：服务端生成 1–100 的秘密数，最多猜 7 次。"""

import secrets

GAME_ID = "guess"
NAME = "猜数字"
DESCRIPTION = "在 7 次机会内猜中 1–100 之间的数字，猜得越快奖励越高。"
RULES = "每次提交后会给出一高一低提示；7 次未猜中本局结束。"
REWARD_HINT = "最高 60 金币"

MAX_ATTEMPTS = 7
REWARDS = {1: 60, 2: 50, 3: 45, 4: 40, 5: 30, 6: 20, 7: 10}


def start() -> dict:
    return {
        "secret": secrets.randbelow(100) + 1,
        "low": 1,
        "high": 100,
        "guesses": [],
        "attempts": 0,
    }


def public_state(state: dict) -> dict:
    guesses = state.get("guesses") if isinstance(state.get("guesses"), list) else []
    attempts = int(state.get("attempts") or 0)
    return {
        "min": 1,
        "max": 100,
        "low": int(state.get("low") or 1),
        "high": int(state.get("high") or 100),
        "guesses": [int(item) for item in guesses][-20:],
        "attempts": attempts,
        "attempts_left": max(0, MAX_ATTEMPTS - attempts),
        "max_attempts": MAX_ATTEMPTS,
    }


def action(state: dict, payload: dict) -> dict:
    raw = payload.get("guess")
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError("请提交 1–100 的整数")
    guess = int(raw)
    if guess < 1 or guess > 100:
        raise ValueError("猜测数字必须在 1–100 之间")

    secret = int(state.get("secret") or 0)
    if secret < 1 or secret > 100:
        raise ValueError("本局状态异常，请重新开始")

    state = dict(state)
    guesses = list(state.get("guesses") or [])
    attempts = int(state.get("attempts") or 0) + 1
    guesses.append(guess)
    state["guesses"] = guesses
    state["attempts"] = attempts

    if guess == secret:
        hint = "correct"
        state["low"] = state["high"] = secret
    elif guess < secret:
        hint = "low"
        state["low"] = max(int(state.get("low") or 1), guess + 1)
    else:
        hint = "high"
        state["high"] = min(int(state.get("high") or 100), guess - 1)

    won = hint == "correct"
    finished = won or attempts >= MAX_ATTEMPTS
    reward = REWARDS.get(attempts, 0) if won else 0
    return {
        "state": state,
        "result": {
            "guess": guess,
            "hint": hint,
            "attempts": attempts,
            "attempts_left": max(0, MAX_ATTEMPTS - attempts),
        },
        "finished": finished,
        "won": won,
        "reward_base": reward,
    }
