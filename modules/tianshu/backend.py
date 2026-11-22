#!/usr/bin/env python3
"""天枢模块 HTTP 入口。

由核心按模块清单把以下路径交给本模块处理，模块只使用自己的数据库：
- GET/POST /api/casts                问卦记录（兼容旧地址）
- POST     /api/v1/modules/tianshu/cast  服务端起卦（App 与新接口）
- POST     /api/ai/divination        AI 解卦
- GET      /api/ai/divination/quota  AI 额度
- GET      /api/admin/records        管理端查看某用户记录（核心已校验管理员）
- GET      /api/prompt-template      当前问卦提示词
- /api/v1/modules/tianshu/*          模块标准 API
"""

import json

from core.logging import store as platform_log
from core.errors import ApiError
from core.sdk import get_user_ai_limit
from core.settings import store as settings
from modules.tianshu import ai, cast as cast_service, engine, store
from modules.tianshu.store import RECORD_LIMIT_PER_USER

PREFIX = "/api/v1/modules/tianshu"


def ensure_data() -> None:
    """供核心在只读查询前补齐模块数据库表（不暴露业务数据）。"""
    store.ensure_db()


def _user(handler):
    user = handler.front_user()
    if not user:
        handler.send_json({"ok": False, "error": "请先登录"}, 401)
        return None
    return user


def _quota_payload(user):
    return ai.quota(user)


def _casts(handler, user, query):
    try:
        limit = int(query.get("limit", ["10"])[0])
    except (TypeError, ValueError):
        limit = 10
    try:
        offset = int(query.get("offset", ["0"])[0])
    except (TypeError, ValueError):
        offset = 0
    offset = max(0, offset)
    casts, total = store.list_user_records(user, limit, offset)
    handler.send_json({
        "ok": True,
        "casts": casts,
        "total": total,
        "limit": RECORD_LIMIT_PER_USER,
        "offset": offset,
        "has_more": offset + len(casts) < total,
    })


def _sync(handler, user, query):
    try:
        since = int(query.get("since", ["0"])[0])
    except (TypeError, ValueError):
        since = 0
    casts, deleted, server_time, has_more = store.sync_records(user, since)
    handler.send_json({
        "ok": True,
        "casts": casts,
        "deleted": deleted,
        "server_time": server_time,
        "has_more": has_more,
    })


def _record_id(sub: str):
    """从 /casts/<id> 或 /api/casts/<id> 中取记录 ID；非法时返回 0。"""
    tail = sub.rstrip("/").rsplit("/", 1)[-1]
    try:
        return max(0, int(tail))
    except (TypeError, ValueError):
        return 0


def _get_record(handler, user, sub):
    record_id = _record_id(sub)
    record = store.get_user_record(user, record_id) if record_id else None
    if not record:
        handler.send_json({"ok": False, "error": "记录不存在"}, 404)
        return
    handler.send_json({"ok": True, "record": record})


def _delete_record(handler, user, sub):
    record_id = _record_id(sub)
    if not record_id or not store.delete_user_record(user, record_id):
        handler.send_json({"ok": False, "error": "记录不存在"}, 404)
        return
    handler.send_json({"ok": True, "deleted": 1, "id": record_id})


def _add_cast(handler, user):
    data = handler.read_json_body()
    mode = engine.clean(data.get("mode"), 60) or "起卦"
    question = engine.clean(data.get("question"), 300)
    hexagram = engine.clean(data.get("hexagram"), 30)
    detail = engine.clean(data.get("detail"), 300)
    vals = data.get("vals")
    vals_json = ""
    derived = None
    if (
        isinstance(vals, list)
        and len(vals) == 6
        and all(
            isinstance(value, int) and not isinstance(value, bool) and value in (6, 7, 8, 9)
            for value in vals
        )
    ):
        derived = engine.build_values({"vals": vals, "mode": mode, "question": question})
        vals_json = json.dumps(vals, ensure_ascii=False)
    if derived:
        hexagram = derived["ben_name"]
        detail = (
            derived["upper_name"] + "上 " + derived["lower_name"] + "下 · 第 "
            + derived["order_no"] + " 卦 · 动爻 " + derived["moving"]
        )
    if not hexagram:
        raise ValueError("卦象信息不完整")
    cast_id = store.insert_record(
        user["id"], user["username"], mode, question, hexagram, detail, vals=vals_json
    )
    handler.send_json({"ok": True, "id": cast_id})


def _cast(handler, user):
    """服务端起卦：H5 与 App 共用同一份权威推导，旧 /api/casts 保持兼容。"""
    data = handler.read_json_body()
    payload = cast_service.cast(data)
    record_id = 0
    if data.get("save") is True:
        # 与 H5 /api/casts 一致：记录保留用户原始问题，空问题不写入默认提示语。
        question = engine.clean(data.get("question"), 300)
        record_id = store.insert_record(
            user["id"],
            user["username"],
            payload["mode"],
            question,
            payload["ben"]["name"],
            payload["detail"],
            vals=json.dumps(payload["vals"], ensure_ascii=False),
        )
    payload["record_id"] = record_id
    handler.send_json({"ok": True, "cast": payload})


def _divination(handler, user):
    config = settings.load_llm_config()
    if not config.get("api_key"):
        raise ApiError("管理员尚未配置大模型 API Key，暂无法解卦", 503)

    data = handler.read_json_body()
    try:
        values = engine.build_values(data)
    except engine.EngineError as exc:
        raise ApiError(str(exc))
    prompt = engine.render_prompt(settings.load_prompt_template(), values)
    usage_id, remaining = ai.acquire_slot(user, handler.client_ip())
    daily_limit = get_user_ai_limit(user["id"])

    try:
        try:
            content, latency = ai.call(config, prompt)
        except ValueError as exc:
            store.finish_ai_usage(usage_id, False)
            platform_log.write(
                "WARN",
                "AI解卦",
                "解卦调用失败",
                user["username"] + " · " + values["ben_name"] + " · " + str(exc)[:300],
            )
            raise ApiError(str(exc), 502)
        store.finish_ai_usage(usage_id, True)
    finally:
        ai.release_slot(user["id"])

    record_id = 0
    try:
        raw_id = data.get("cast_id")
        if isinstance(raw_id, int) and not isinstance(raw_id, bool):
            if store.update_record_analysis(user["id"], raw_id, content, config["model"]):
                record_id = raw_id
    except Exception:
        record_id = 0

    if not record_id:
        try:
            detail = (
                values["upper_name"] + "上 " + values["lower_name"] + "下 · 第 "
                + values["order_no"] + " 卦 · 动爻 " + values["moving"]
            )
            record_id = store.insert_record(
                user["id"],
                user["username"],
                values["mode"],
                engine.clean(data.get("question"), 300),
                values["ben_name"],
                detail,
                vals=store.save_vals(data.get("vals")),
                analysis=content,
                ai_model=config["model"],
            )
        except Exception:
            record_id = 0

    left = max(0, remaining - 1)
    platform_log.write(
        "INFO",
        "AI解卦",
        "解卦完成",
        user["username"] + " · " + values["ben_name"] + " · "
        + str(latency) + " ms · 今日剩余 " + str(left) + " 次",
    )
    handler.send_json({
        "ok": True,
        "content": content,
        "latency_ms": latency,
        "remaining": left,
        "daily_limit": daily_limit,
        "record_id": record_id,
    })


def status() -> dict:
    """管理端模块卡片使用的只读状态。"""
    return {
        "ok": True,
        "module": "tianshu",
        "records": store.count_records(),
        "ai_calls_today": store.count_ai_usage_all(ai.today()),
    }


def purge_user_data(user_id: int) -> dict:
    """账号注销钩子：只清理本模块属于该用户的数据。"""
    return store.delete_user_data(int(user_id))


def handle(handler, method: str, path: str, query, admin_user=None) -> bool:
    """处理天枢路径；不属于本模块时返回 False。"""
    normalized = path.rstrip("/") or "/"
    is_module = normalized.startswith(PREFIX)
    sub = normalized[len(PREFIX):] if is_module else normalized

    if method == "POST" and is_module and sub == "/cast":
        user = _user(handler)
        if user:
            _cast(handler, user)
        return True

    if method == "GET" and sub in ("/casts", "/api/casts"):
        user = _user(handler)
        if user:
            _casts(handler, user, query)
        return True

    if method == "GET" and sub == "/casts/sync":
        user = _user(handler)
        if user:
            _sync(handler, user, query)
        return True

    if method == "GET" and (
        sub.startswith("/casts/") or sub.startswith("/api/casts/")
    ):
        user = _user(handler)
        if user:
            _get_record(handler, user, sub)
        return True

    if method == "DELETE" and (
        sub.startswith("/casts/") or sub.startswith("/api/casts/")
    ):
        user = _user(handler)
        if user:
            _delete_record(handler, user, sub)
        return True

    if method == "POST" and sub in ("/casts", "/api/casts"):
        user = _user(handler)
        if user:
            _add_cast(handler, user)
        return True

    if method == "GET" and sub in ("/ai/divination/quota", "/api/ai/divination/quota"):
        user = _user(handler)
        if user:
            payload = {"ok": True}
            payload.update(_quota_payload(user))
            handler.send_json(payload)
        return True

    if method == "POST" and sub in ("/ai/divination", "/api/ai/divination"):
        user = _user(handler)
        if user:
            _divination(handler, user)
        return True

    if method == "GET" and sub in ("/prompt-template", "/api/prompt-template"):
        user = _user(handler)
        if user:
            handler.send_json({"ok": True, "template": settings.load_prompt_template()})
        return True

    if method == "GET" and normalized == "/api/admin/records":
        if admin_user is None:
            handler.send_json({"ok": False, "error": "需要超管权限"}, 403)
            return True
        try:
            user_id = int(query.get("user_id", ["0"])[0])
        except (TypeError, ValueError):
            user_id = 0
        if user_id <= 0:
            handler.send_json({"ok": False, "error": "请指定用户"}, 400)
            return True
        try:
            limit = int(query.get("limit", ["100"])[0])
        except (TypeError, ValueError):
            limit = 100
        try:
            offset = int(query.get("offset", ["0"])[0])
        except (TypeError, ValueError):
            offset = 0
        handler.send_json({
            "ok": True,
            "records": store.list_records(user_id, limit, max(0, offset)),
            "limit": RECORD_LIMIT_PER_USER,
        })
        return True

    if is_module:
        if method == "GET" and sub in ("", "/", "/status"):
            handler.send_json(status())
            return True
        handler.send_json({"ok": False, "error": "not found"}, 404)
        return True
    return False
