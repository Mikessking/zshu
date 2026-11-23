#!/usr/bin/env python3
"""天游游戏注册表：新增玩法只需实现同名接口并加入 GAMES。"""

from modules.tianyou.games import guess, memory

GAMES = {
    guess.GAME_ID: guess,
    memory.GAME_ID: memory,
}


def get(game_id: str):
    return GAMES.get(str(game_id or ""))


def catalog() -> list:
    return [
        {
            "id": game.GAME_ID,
            "name": game.NAME,
            "description": game.DESCRIPTION,
            "rules": game.RULES,
            "reward_hint": game.REWARD_HINT,
        }
        for game in GAMES.values()
    ]
