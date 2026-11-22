#!/usr/bin/env python3
"""天枢 · 服务端起卦。

供 H5、App 与 /api/v1/modules/tianshu/cast 共用；三种方式与 H5 原有概率和
数字映射保持一致，最终卦象统一交给 engine.build_cast 推导，服务端是唯一
权威来源。
"""

import secrets

from modules.tianshu import engine

# 先天八卦数：1 乾、2 兑、3 离、4 震、5 巽、6 坎、7 艮、8 坤。
XIAN_TRIGRAMS = {
    1: "111",
    2: "110",
    3: "101",
    4: "100",
    5: "011",
    6: "010",
    7: "001",
    8: "000",
}

MAX_NUMBER = 1_000_000_000


class CastError(ValueError):
    """起卦参数不合法。"""


def random_vals() -> list:
    """均匀随机：64 卦等概率，再随机选择一个动爻。"""
    bin_value = engine.HEXAGRAMS[secrets.randbelow(len(engine.HEXAGRAMS))][0]
    moving_index = secrets.randbelow(6)
    vals = []
    for index, bit in enumerate(bin_value):
        yang = bit == "1"
        if index == moving_index:
            vals.append(9 if yang else 6)
        else:
            vals.append(7 if yang else 8)
    return vals


def coin_vals() -> list:
    """铜钱摇卦：三枚六掷，0 背=6、1 背=7、2 背=8、3 背=9。"""
    vals = []
    for _ in range(6):
        backs = sum(secrets.randbelow(2) for _ in range(3))
        vals.append({0: 6, 1: 7, 2: 8, 3: 9}[backs])
    return vals


def _number(value) -> int:
    """校验数字问卦的单个输入。"""
    if isinstance(value, bool) or not isinstance(value, int):
        raise CastError("数字问卦需要两个正整数")
    if value < 1 or value > MAX_NUMBER:
        raise CastError("数字问卦需要 1–" + str(MAX_NUMBER) + " 之间的正整数")
    return value


def _cycle(value: int, size: int) -> int:
    """把整数映射到 1..size 的循环序号；余数 0 归到 size。"""
    return (int(value) - 1) % size + 1


def number_vals(a: int, b: int) -> list:
    """数字问卦：两数定上下卦，和数定动爻。

    取模使用显式循环映射：1..8 对应先天八卦，1..6 对应六爻；
    余数 0 归到 8（坤）或 6（上爻），不会出现 0 号卦或 0 号爻。
    """
    a = _number(a)
    b = _number(b)
    upper_number = _cycle(a, 8)
    lower_number = _cycle(b, 8)
    moving_number = _cycle(a + b, 6)
    bin_value = XIAN_TRIGRAMS[lower_number] + XIAN_TRIGRAMS[upper_number]
    vals = []
    for index, bit in enumerate(bin_value):
        yang = bit == "1"
        if index == moving_number - 1:
            vals.append(9 if yang else 6)
        else:
            vals.append(7 if yang else 8)
    return vals


def _numbers(data: dict) -> tuple:
    values = data.get("numbers")
    if not isinstance(values, list) or len(values) != 2:
        raise CastError("数字问卦需要两个正整数")
    return _number(values[0]), _number(values[1])


def cast(data: dict) -> dict:
    """按模式生成六爻值，并返回结构化卦象。"""
    if not isinstance(data, dict):
        raise CastError("请求格式不正确")
    mode = str(data.get("mode") or "").strip().lower()
    question = engine.clean(data.get("question"), 300)

    if mode == "random":
        vals = random_vals()
        mode_text = "均匀随机 · 单动爻"
    elif mode == "coin":
        vals = coin_vals()
        mode_text = "铜钱摇卦 · 三枚六掷"
    elif mode == "number":
        a, b = _numbers(data)
        vals = number_vals(a, b)
        mode_text = "数字问卦 · " + str(a) + " / " + str(b)
    else:
        raise CastError("mode 仅支持 random、coin、number")

    return engine.build_cast({"vals": vals, "mode": mode_text, "question": question})
