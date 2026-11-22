#!/usr/bin/env python3
"""天枢 · 卦象推导引擎。

只接收六爻值，由服务端权威推导本卦、变卦、互卦、错卦、综卦与体用，
避免前端伪造卦名或提示词。纯函数，无数据库依赖。
"""

import re
from datetime import datetime, timedelta, timezone

BEIJING_TZ = timezone(timedelta(hours=8))

TRIGRAMS = {
    "111": {"name": "乾", "wx": "金", "dir": "西北", "image": "天", "keys": "刚健 · 君 · 首 · 马 · 圆物 · 官贵"},
    "110": {"name": "兑", "wx": "金", "dir": "正西", "image": "泽", "keys": "喜悦 · 口舌 · 妾 · 羊 · 毁折"},
    "101": {"name": "离", "wx": "火", "dir": "正南", "image": "火", "keys": "光明 · 目 · 文书 · 甲胄 · 干燥"},
    "100": {"name": "震", "wx": "木", "dir": "正东", "image": "雷", "keys": "震动 · 足 · 车 · 竹木 · 惊骇"},
    "011": {"name": "巽", "wx": "木", "dir": "东南", "image": "风", "keys": "顺入 · 股 · 绳直 · 进退 · 僧尼"},
    "010": {"name": "坎", "wx": "水", "dir": "正北", "image": "水", "keys": "险陷 · 耳 · 血 · 月 · 盗 · 酒"},
    "001": {"name": "艮", "wx": "土", "dir": "东北", "image": "山", "keys": "止静 · 手 · 狗 · 门阙 · 楼阁"},
    "000": {"name": "坤", "wx": "土", "dir": "西南", "image": "地", "keys": "柔顺 · 腹 · 牛 · 布帛 · 大众"},
}

# 仅用于 App/前端展示的八卦元数据，不参与推导。
TRIGRAM_META = {
    "111": {"symbol": "☰", "xian": 1, "hou": 6, "family": "父"},
    "110": {"symbol": "☱", "xian": 2, "hou": 7, "family": "少女"},
    "101": {"symbol": "☲", "xian": 3, "hou": 9, "family": "中女"},
    "100": {"symbol": "☳", "xian": 4, "hou": 3, "family": "长男"},
    "011": {"symbol": "☴", "xian": 5, "hou": 4, "family": "长女"},
    "010": {"symbol": "☵", "xian": 6, "hou": 1, "family": "中男"},
    "001": {"symbol": "☶", "xian": 7, "hou": 8, "family": "少男"},
    "000": {"symbol": "☷", "xian": 8, "hou": 2, "family": "母"},
}

HEXAGRAMS = [
    ("111111", "乾为天", "刚健·进取·领导"),
    ("000000", "坤为地", "柔顺·包容·承载"),
    ("100010", "水雷屯", "初生·艰难·积累"),
    ("010001", "山水蒙", "启蒙·教育·混沌初开"),
    ("111010", "水天需", "等待·蓄势·诚信"),
    ("010111", "天水讼", "争讼·分歧·慎争"),
    ("010000", "地水师", "统众·纪律·竞争"),
    ("000010", "水地比", "亲附·合作·团结"),
    ("111011", "风天小畜", "小成·蓄养·待时"),
    ("110111", "天泽履", "践履·谨慎·守礼"),
    ("111000", "地天泰", "通达·和顺·安泰"),
    ("000111", "天地否", "闭塞·阻隔·守正"),
    ("101111", "天火同人", "同心·协作·大同"),
    ("111101", "火天大有", "丰有·收获·守成"),
    ("001000", "地山谦", "谦逊·退让·有终"),
    ("000100", "雷地豫", "愉悦·预谋·顺动"),
    ("100110", "泽雷随", "顺从·随时·跟从"),
    ("011001", "山风蛊", "积弊·整治·革新"),
    ("110000", "地泽临", "莅临·督导·渐进"),
    ("000011", "风地观", "观察·示范·省察"),
    ("100101", "火雷噬嗑", "决断·除障·刑法"),
    ("101001", "山火贲", "文饰·美化·礼仪"),
    ("000001", "山地剥", "剥落·衰退·守本"),
    ("100000", "地雷复", "回复·复苏·归正"),
    ("100111", "天雷无妄", "真实·无妄为·顺天"),
    ("111001", "山天大畜", "大蓄·积蓄·止健"),
    ("100001", "山雷颐", "颐养·饮食·自养"),
    ("011110", "泽风大过", "过甚·担当·非常"),
    ("010010", "坎为水", "险陷·重重·诚信"),
    ("101101", "离为火", "附丽·光明·文明"),
    ("001110", "泽山咸", "感应·交感·婚恋"),
    ("011100", "雷风恒", "恒久·坚持·稳定"),
    ("001111", "天山遁", "退避·隐遁·保全"),
    ("111100", "雷天大壮", "强盛·壮健·守礼"),
    ("000101", "火地晋", "前进·晋升·光明"),
    ("101000", "地火明夷", "晦暗·韬光·守晦"),
    ("101011", "风火家人", "家庭·秩序·和睦"),
    ("110101", "火泽睽", "背离·异同·求同"),
    ("001010", "水山蹇", "艰难·险阻·求助"),
    ("010100", "雷水解", "解除·缓解·释难"),
    ("110001", "山泽损", "减损·损己·益人"),
    ("100011", "风雷益", "增益·受益·施惠"),
    ("111110", "泽天夬", "决断·果决·清除"),
    ("011111", "天风姤", "相遇·邂逅·防微"),
    ("000110", "泽地萃", "汇聚·集结·聚集"),
    ("011000", "地风升", "上升·渐进·积累"),
    ("010110", "泽水困", "困境·受困·守志"),
    ("011010", "水风井", "井养·恒常·惠人"),
    ("101110", "泽火革", "变革·革新·除旧"),
    ("011101", "火风鼎", "鼎新·烹饪·成事"),
    ("100100", "震为雷", "震动·惊惧·奋起"),
    ("001001", "艮为山", "止静·适可而止"),
    ("001011", "风山渐", "渐进·循序·守正"),
    ("110100", "雷泽归妹", "婚嫁·不常·慎行"),
    ("101100", "雷火丰", "丰盛·盛大·日中则昃"),
    ("001101", "火山旅", "旅行·漂泊·守分"),
    ("011011", "巽为风", "顺入·谦逊·渗透"),
    ("110110", "兑为泽", "喜悦·和悦·沟通"),
    ("010011", "风水涣", "涣散·离散·聚心"),
    ("110010", "水泽节", "节制·节度·适度"),
    ("110011", "风泽中孚", "诚信·感通·守信"),
    ("001100", "雷山小过", "小有过越·谨慎"),
    ("101010", "水火既济", "已成·守成·防变"),
    ("010101", "火水未济", "未成·待续·慎进"),
]

HEX_MAP = {item[0]: {"name": item[1], "meaning": item[2]} for item in HEXAGRAMS}
HEX_ORDER = {item[0]: index + 1 for index, item in enumerate(HEXAGRAMS)}

SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
KE = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
RELATIONS = {
    "same": ("体用比和", "体用同属一行，比和相顺，谋事易成，亦得人和。"),
    "yongsheng": ("用生体", "用卦生体卦，外来助力，事有进益，多吉。"),
    "tike": ("体克用", "体克用，事可为而须费力，成之稍迟，终多可成。"),
    "tisheng": ("体生用", "体生用，泄气耗力，付出多于所得，宜量力而行。"),
    "yongke": ("用克体", "用克体，受制于外，阻碍较多，宜守不宜进。"),
}

RELATION_TONES = {
    "same": "good",
    "yongsheng": "good",
    "tike": "mid",
    "tisheng": "bad",
    "yongke": "bad",
}
POS_NAMES = ["初", "二", "三", "四", "五", "上"]
LINE_NAMES = {6: "老阴", 7: "少阳", 8: "少阴", 9: "老阳"}


class EngineError(ValueError):
    """卦象数据不合法。"""


def clean(value, limit: int) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    return text.replace("\x00", "").strip()[:limit]


def relation_of(ti_wx: str, yong_wx: str) -> str:
    if ti_wx == yong_wx:
        return "same"
    if SHENG[yong_wx] == ti_wx:
        return "yongsheng"
    if KE[ti_wx] == yong_wx:
        return "tike"
    if SHENG[ti_wx] == yong_wx:
        return "tisheng"
    return "yongke"


def yao_name(index: int, yang: bool) -> str:
    num = "九" if yang else "六"
    if index == 0:
        return "初" + num
    if index == 5:
        return "上" + num
    return num + POS_NAMES[index]


def build_tiyong_text(ben_bin: str, bian_bin: str, moving: list) -> str:
    if not moving:
        return "无动爻，六爻安静，以本卦卦象与卦辞断之。"

    mi = moving[-1]
    on_upper = mi >= 3
    ti = TRIGRAMS[ben_bin[0:3] if on_upper else ben_bin[3:6]]
    yong = TRIGRAMS[ben_bin[3:6] if on_upper else ben_bin[0:3]]
    label, text = RELATIONS[relation_of(ti["wx"], yong["wx"])]
    result = (
        "体卦 " + ti["name"] + "（" + ti["wx"] + "，" + ti["dir"] + "）；用卦 "
        + yong["name"] + "（" + yong["wx"] + "，" + yong["dir"] + "）；关系："
        + label + "——" + text
    )
    if len(moving) == 1:
        bian_yong = TRIGRAMS[bian_bin[3:6] if on_upper else bian_bin[0:3]]
        bian_label, bian_text = RELATIONS[relation_of(ti["wx"], bian_yong["wx"])]
        result += (
            "\n  变卦参断：变用 " + bian_yong["name"] + "（" + bian_yong["wx"] + "）对体 "
            + ti["name"] + "（" + ti["wx"] + "），为「" + bian_label + "」——" + bian_text
        )
    if len(moving) > 1:
        result += "\n  多爻动，取最上一动爻所在经卦为用，仅供参考。"
    return result


def build_tiyong_detail(ben_bin: str, bian_bin: str, moving: list):
    """结构化体用信息，供 App 与 H5 统一渲染；无动爻时返回 None。"""
    if not moving:
        return None

    mi = moving[-1]
    on_upper = mi >= 3
    ti = TRIGRAMS[ben_bin[0:3] if on_upper else ben_bin[3:6]]
    yong = TRIGRAMS[ben_bin[3:6] if on_upper else ben_bin[0:3]]
    key = relation_of(ti["wx"], yong["wx"])
    label, text = RELATIONS[key]

    def summary(item: dict) -> dict:
        return {"name": item["name"], "wx": item["wx"], "dir": item["dir"]}

    detail = {
        "ti": summary(ti),
        "yong": summary(yong),
        "relation": {
            "key": key,
            "label": label,
            "tone": RELATION_TONES.get(key, "mid"),
            "text": text,
        },
        "bian_yong": None,
        "bian_relation": None,
        "multi": len(moving) > 1,
        "text": build_tiyong_text(ben_bin, bian_bin, moving),
    }

    if len(moving) == 1:
        bian_yong = TRIGRAMS[bian_bin[3:6] if on_upper else bian_bin[0:3]]
        bian_key = relation_of(ti["wx"], bian_yong["wx"])
        bian_label, bian_text = RELATIONS[bian_key]
        detail["bian_yong"] = summary(bian_yong)
        detail["bian_relation"] = {
            "key": bian_key,
            "label": bian_label,
            "tone": RELATION_TONES.get(bian_key, "mid"),
            "text": bian_text,
        }
    return detail


def build_values(data: dict) -> dict:
    """只接收六爻值与文本，服务端重新推导全部卦象信息。"""
    if not isinstance(data, dict):
        raise EngineError("请求格式不正确")
    vals = data.get("vals")
    if not isinstance(vals, list) or len(vals) != 6:
        raise EngineError("卦象数据不完整，请重新起卦")

    clean_vals = []
    for value in vals:
        if isinstance(value, bool) or not isinstance(value, int) or value not in (6, 7, 8, 9):
            raise EngineError("卦象数据不正确，请重新起卦")
        clean_vals.append(value)

    ben_bin = "".join("1" if value in (7, 9) else "0" for value in clean_vals)
    moving = [index for index, value in enumerate(clean_vals) if value in (6, 9)]
    bian_bin = "".join(
        ("0" if ch == "1" else "1") if index in moving else ch
        for index, ch in enumerate(ben_bin)
    )
    hu_bin = ben_bin[1:4] + ben_bin[2:5]
    cuo_bin = "".join("0" if ch == "1" else "1" for ch in ben_bin)
    zong_bin = ben_bin[::-1]

    ben = HEX_MAP.get(ben_bin)
    if not ben:
        raise EngineError("卦象数据不正确，请重新起卦")
    upper = TRIGRAMS[ben_bin[3:6]]
    lower = TRIGRAMS[ben_bin[0:3]]

    def tri_info(tri: dict) -> str:
        return (
            tri["name"] + "（" + tri["wx"] + "，" + tri["dir"] + "，"
            + tri["image"] + "）：" + tri["keys"]
        )

    return {
        "time": clean(data.get("time"), 40) or datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "mode": clean(data.get("mode"), 60) or "起卦",
        "question": clean(data.get("question"), 300) or "（未填写，作总体运势解读）",
        "ben_name": ben["name"],
        "order_no": str(HEX_ORDER[ben_bin]),
        "upper_name": upper["name"],
        "lower_name": lower["name"],
        "ben_meaning": ben["meaning"],
        "ben_bin": ben_bin,
        "upper_info": tri_info(upper),
        "lower_info": tri_info(lower),
        "lines": "、".join(LINE_NAMES[value] for value in clean_vals),
        "moving": (
            "、".join(yao_name(index, ben_bin[index] == "1") for index in moving)
            if moving else "无动爻"
        ),
        "hu_name": HEX_MAP[hu_bin]["name"],
        "bian_name": HEX_MAP[bian_bin]["name"],
        "cuo_name": HEX_MAP[cuo_bin]["name"],
        "zong_name": HEX_MAP[zong_bin]["name"],
        "tiyong": build_tiyong_text(ben_bin, bian_bin, moving),
    }


def _hex_info(bin_value: str) -> dict:
    """完整六十四卦信息，供 App 契约返回。"""
    item = HEX_MAP[bin_value]
    return {
        "name": item["name"],
        "meaning": item["meaning"],
        "bin": bin_value,
        "order_no": HEX_ORDER[bin_value],
    }


def _trigram_info(bin_value: str) -> dict:
    item = TRIGRAMS[bin_value]
    meta = TRIGRAM_META.get(bin_value, {})
    return {
        "name": item["name"],
        "bin": bin_value,
        "wx": item["wx"],
        "dir": item["dir"],
        "image": item["image"],
        "keys": item["keys"],
        "symbol": meta.get("symbol", ""),
        "xian": meta.get("xian"),
        "hou": meta.get("hou"),
        "family": meta.get("family", ""),
    }


def build_cast(data: dict) -> dict:
    """在 build_values 基础上返回结构化卦象，供 H5 与 App 共用。

    不改变 build_values 的既有返回；记录保存与 AI 解卦仍复用该函数。
    """
    values = build_values(data)
    vals = [int(value) for value in data["vals"]]
    ben_bin = values["ben_bin"]
    moving_indexes = [index for index, value in enumerate(vals) if value in (6, 9)]
    bian_bin = "".join(
        ("0" if ch == "1" else "1") if index in moving_indexes else ch
        for index, ch in enumerate(ben_bin)
    )
    hu_bin = ben_bin[1:4] + ben_bin[2:5]
    cuo_bin = "".join("0" if ch == "1" else "1" for ch in ben_bin)
    zong_bin = ben_bin[::-1]

    lines = []
    for index, value in enumerate(vals):
        yang = value in (7, 9)
        lines.append({
            "index": index,
            "position": POS_NAMES[index],
            "name": yao_name(index, yang),
            "value": value,
            "yang": yang,
            "moving": value in (6, 9),
        })

    return {
        "time": values["time"],
        "mode": values["mode"],
        "question": values["question"],
        "vals": vals,
        "ben": _hex_info(ben_bin),
        "upper": _trigram_info(ben_bin[3:6]),
        "lower": _trigram_info(ben_bin[0:3]),
        "lines": lines,
        "moving": [lines[index] for index in moving_indexes],
        "hu": _hex_info(hu_bin),
        "bian": _hex_info(bian_bin),
        "cuo": _hex_info(cuo_bin),
        "zong": _hex_info(zong_bin),
        "tiyong": values["tiyong"],
        "tiyong_detail": build_tiyong_detail(ben_bin, bian_bin, moving_indexes),
        "lines_text": values["lines"],
        "moving_text": values["moving"],
        "detail": (
            values["upper_name"] + "上 " + values["lower_name"] + "下 · 第 "
            + values["order_no"] + " 卦 · 动爻 " + values["moving"]
        ),
    }


def render_prompt(template: str, values: dict) -> str:
    return re.sub(
        r"\{([a-z_]+)\}",
        lambda match: str(values[match.group(1)])
        if match.group(1) in values else match.group(0),
        template,
    )
