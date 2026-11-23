#!/usr/bin/env python3
"""OpenAPI 3.1 描述。

单一来源：所有 v1 接口的路径、参数与响应结构都在这里声明，
通过 `GET /api/v1/openapi.json` 公开给客户端、自动化测试和文档工具。
新增 v1 接口时必须同步本文件，否则自测会失败。
"""

from core import appconfig

TAGS = [
    {"name": "system", "description": "健康检查与接口描述"},
    {"name": "auth", "description": "注册、登录、Token 与会话"},
    {"name": "account", "description": "个人资料、偏好、设备、推送与注销"},
    {"name": "modules", "description": "模块清单、天枢与天游业务接口"},
]

ERROR_RESPONSES = {
    "400": {"description": "参数错误", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
    "401": {"description": "未登录或 Token 失效", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
    "403": {"description": "无权限、封禁或非安全通道", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
    "404": {"description": "资源不存在", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
    "409": {"description": "状态冲突或幂等键冲突", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
    "426": {"description": "App 版本过低", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
    "429": {"description": "请求过于频繁", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
}

BEARER = [{"bearerAuth": []}]
COOKIE = [{"cookieAuth": []}]
PUBLIC = []


def _json(schema_ref: str, description: str = "成功") -> dict:
    return {
        "description": description,
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/" + schema_ref}}},
    }


def _path(summary: str, tag: str, security: list, responses: dict = None, **methods) -> dict:
    result = {}
    for method, spec in methods.items():
        item = {"summary": summary, "tags": [tag], "security": security, "responses": responses or {}}
        item.update(spec)
        result[method] = item
    return result


def spec() -> dict:
    error = {code: value for code, value in ERROR_RESPONSES.items()}
    limit_param = {
        "name": "limit",
        "in": "query",
        "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 10},
        "description": "本页数量",
    }
    offset_param = {
        "name": "offset",
        "in": "query",
        "schema": {"type": "integer", "minimum": 0, "default": 0},
        "description": "跳过条数；与 total / has_more 配合翻页",
    }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "天枢 API",
            "version": appconfig.LATEST_APP_VERSION,
            "description": "H5、桌面端与原生 App 共用的同一套后端接口。",
        },
        "servers": [{"url": "/"}],
        "tags": TAGS,
        "components": {
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "opaque"},
                "cookieAuth": {"type": "apiKey", "in": "cookie", "name": "zshu_session"},
            },
            "schemas": {
                "Error": {
                    "type": "object",
                    "required": ["ok", "error", "code"],
                    "properties": {
                        "ok": {"type": "boolean", "const": False},
                        "error": {"type": "string"},
                        "code": {"type": "string", "examples": ["unauthorized", "not_found", "rate_limited"]},
                    },
                },
                "User": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "username": {"type": "string"},
                        "role": {"type": "string"},
                        "banned": {"type": "boolean"},
                        "ai_daily_limit": {"type": "integer"},
                        "created_at": {"type": "integer"},
                    },
                },
                "SessionInfo": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "client": {"type": "string", "enum": ["web", "app"]},
                        "device_id": {"type": "string"},
                        "created_at": {"type": "integer"},
                        "expires_at": {"type": "integer"},
                        "current": {"type": "boolean"},
                    },
                },
                "PushDevice": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "platform": {"type": "string", "enum": ["ios", "android"]},
                        "device_id": {"type": "string"},
                        "app_version": {"type": "string"},
                        "token": {"type": "string", "description": "脱敏后的设备令牌"},
                        "created_at": {"type": "integer"},
                        "last_seen_at": {"type": "integer"},
                        "enabled": {"type": "boolean"},
                    },
                },
                "CastRecord": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "ts": {"type": "integer", "description": "毫秒时间戳"},
                        "mode": {"type": "string"},
                        "question": {"type": "string"},
                        "hexagram": {"type": "string"},
                        "detail": {"type": "string"},
                        "vals": {"type": "string"},
                        "analysis": {"type": "string"},
                        "ai_at": {"type": "integer"},
                        "ai_model": {"type": "string"},
                    },
                },
                "AppConfig": {
                    "type": "object",
                    "properties": {
                        "ok": {"type": "boolean"},
                        "app": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "api_version": {"type": "string"},
                                "min_version": {"type": "string"},
                                "latest_version": {"type": "string"},
                                "update_url": {"type": "string"},
                                "privacy_url": {"type": "string"},
                                "terms_url": {"type": "string"},
                                "support_url": {"type": "string"},
                            },
                        },
                        "deep_link": {"type": "object"},
                        "push": {"type": "object"},
                        "server_time": {"type": "string", "format": "date-time"},
                    },
                },
            },
        },
        "paths": {
            "/api/health": _path(
                "健康检查", "system", PUBLIC,
                {"200": _json("AppConfig", "服务状态")},
                get={},
            ),
            "/api/v1/openapi.json": _path(
                "OpenAPI 描述", "system", PUBLIC,
                {"200": {"description": "OpenAPI 3.1 JSON"}},
                get={},
            ),
            "/api/v1/app/config": _path(
                "App 配置", "system", PUBLIC,
                {"200": _json("AppConfig")},
                get={},
            ),
            "/api/v1/auth/register": _path(
                "注册", "auth", PUBLIC,
                {"201": _json("User", "注册成功"), **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["username", "password"],
                            "properties": {
                                "username": {"type": "string", "minLength": 4, "maxLength": 20},
                                "password": {"type": "string", "minLength": 8, "maxLength": 32},
                            },
                        }}},
                    }
                },
            ),
            "/api/v1/auth/login": _path(
                "登录（App 返回 Token）", "auth", PUBLIC,
                {"200": {"description": "网页写入 Cookie；App 返回 access_token / refresh_token"}},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["username", "password"],
                            "properties": {
                                "username": {"type": "string"},
                                "password": {"type": "string"},
                                "client": {"type": "string", "enum": ["web", "app"]},
                                "device_id": {"type": "string", "maxLength": 80},
                            },
                        }}},
                    }
                },
            ),
            "/api/v1/auth/refresh": _path(
                "刷新 App Token", "auth", PUBLIC,
                {"200": {"description": "返回新的 access_token、refresh_token；保留 device_id"}},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["refresh_token"],
                            "properties": {"refresh_token": {"type": "string"}},
                        }}},
                    }
                },
            ),
            "/api/v1/auth/logout": _path(
                "退出登录", "auth", BEARER + COOKIE,
                {"200": {"description": "清除会话；all=true 时退出全部普通会话"}},
                post={
                    "requestBody": {
                        "required": False,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "properties": {"all": {"type": "boolean", "default": False}},
                        }}},
                    }
                },
            ),
            "/api/v1/auth/password": _path(
                "修改密码", "auth", BEARER + COOKIE,
                {"200": {"description": "App 返回新 Token；网页写入新 Cookie"}},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["old_password", "new_password"],
                            "properties": {
                                "old_password": {"type": "string"},
                                "new_password": {"type": "string"},
                                "device_id": {"type": "string"},
                            },
                        }}},
                    }
                },
            ),
            "/api/v1/auth/recovery": _path(
                "提交账号找回申请", "auth", PUBLIC,
                {"200": {"description": "登记成功；不暴露账号是否存在"}, **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["username", "contact"],
                            "properties": {
                                "username": {"type": "string"},
                                "contact": {"type": "string", "description": "邮箱或手机号"},
                                "note": {"type": "string", "maxLength": 300},
                            },
                        }}},
                    }
                },
            ),
            "/api/v1/me/preferences": _path(
                "个人偏好", "account", BEARER + COOKIE,
                {"200": {"description": "偏好键值"}},
                get={},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"type": "object"}}},
                    }
                },
            ),
            "/api/v1/me/sessions": _path(
                "登录设备列表", "account", BEARER + COOKIE,
                {"200": {"description": "会话数组 + total，current 标记当前设备"}},
                get={},
            ),
            "/api/v1/me/sessions/revoke": _path(
                "设备下线", "account", BEARER + COOKIE,
                {"200": {"description": "revoked 为下线数量"}, **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "oneOf": [
                                {"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "integer"}}},
                                {"type": "object", "required": ["all"], "properties": {
                                    "all": {"type": "boolean"},
                                    "keep_current": {"type": "boolean", "default": True},
                                }},
                            ]
                        }}},
                    }
                },
            ),
            "/api/v1/me/push": _path(
                "推送设备列表", "account", BEARER,
                {"200": {"description": "当前账号已登记的设备，令牌脱敏"}},
                get={},
            ),
            "/api/v1/me/push/register": _path(
                "登记推送令牌", "account", BEARER,
                {"200": {"description": "登记或更新设备令牌"}, **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["token", "platform"],
                            "properties": {
                                "token": {"type": "string", "maxLength": 512},
                                "platform": {"type": "string", "enum": ["ios", "android"]},
                                "device_id": {"type": "string", "maxLength": 80},
                                "app_version": {"type": "string", "maxLength": 20},
                            },
                        }}},
                    }
                },
                delete={
                    "summary": "注销推送令牌",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["token"],
                            "properties": {"token": {"type": "string"}},
                        }}},
                    },
                },
            ),
            "/api/v1/me/delete": _path(
                "永久注销账号", "account", BEARER + COOKIE,
                {"200": {"description": "账号与会话已删除"}, **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["password", "confirm"],
                            "properties": {
                                "password": {"type": "string"},
                                "confirm": {"type": "string", "const": "DELETE"},
                            },
                        }}},
                    }
                },
            ),
            "/api/v1/modules": _path(
                "模块清单", "modules", PUBLIC,
                {"200": {"description": "按客户端与角色过滤后的启用模块"}},
                get={
                    "parameters": [
                        {"name": "client", "in": "query", "schema": {"type": "string", "enum": ["web", "app"], "default": "web"}},
                        {"name": "preview", "in": "query", "schema": {"type": "string", "enum": ["0", "1"]}},
                    ]
                },
            ),
            "/api/v1/modules/tianshu/cast": _path(
                "服务端起卦", "modules", BEARER + COOKIE,
                {"200": {"description": "结构化卦象；save=true 时返回 record_id"}, **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["mode"],
                            "properties": {
                                "mode": {"type": "string", "enum": ["random", "coin", "number"]},
                                "numbers": {
                                    "type": "array", "items": {"type": "integer"},
                                    "minItems": 2, "maxItems": 2,
                                    "description": "mode=number 时两个 1..1000000000 的整数",
                                },
                                "question": {"type": "string", "maxLength": 300},
                                "save": {"type": "boolean", "default": False},
                            },
                        }}},
                    }
                },
            ),
            "/api/v1/modules/tianshu/casts": _path(
                "问卦记录分页", "modules", BEARER + COOKIE,
                {"200": {"description": "casts / total / offset / has_more"}},
                get={"parameters": [limit_param, offset_param]},
            ),
            "/api/v1/modules/tianshu/casts/sync": _path(
                "离线增量同步", "modules", BEARER + COOKIE,
                {"200": {"description": "since 之后的记录与已删除 ID，server_time 作为下次游标"}},
                get={
                    "parameters": [
                        {
                            "name": "since",
                            "in": "query",
                            "schema": {"type": "integer", "minimum": 0, "default": 0},
                            "description": "上次同步返回的 server_time（毫秒）",
                        },
                        {
                            "name": "limit",
                            "in": "query",
                            "schema": {
                                "type": "integer", "minimum": 1,
                                "maximum": 500, "default": 200,
                            },
                            "description": "单次最多同步的记录数",
                        },
                    ]
                },
            ),
            "/api/v1/modules/tianshu/casts/{record_id}": _path(
                "单条记录详情与删除", "modules", BEARER + COOKIE,
                {"200": {"description": "record 或 deleted=1"}, **error},
                get={"parameters": [{"name": "record_id", "in": "path", "required": True, "schema": {"type": "integer"}}]},
                delete={"parameters": [{"name": "record_id", "in": "path", "required": True, "schema": {"type": "integer"}}]},
            ),
            "/api/v1/modules/tianshu/ai/divination/quota": _path(
                "AI 解卦额度", "modules", BEARER + COOKIE,
                {"200": {"description": "configured / daily_limit / used / remaining / min_interval"}, **error},
                get={},
            ),
            "/api/v1/modules/tianshu/ai/divination": _path(
                "AI 解卦（统一网关）", "modules", BEARER + COOKIE,
                {"200": {"description": "content / latency_ms / remaining / daily_limit / record_id"}, **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "properties": {
                                "time": {"type": "string"},
                                "mode": {"type": "string"},
                                "question": {"type": "string", "maxLength": 300},
                                "vals": {"type": "array", "items": {"type": "integer"}},
                                "cast_id": {"type": "integer"},
                            },
                        }}},
                    }
                },
            ),
            "/api/v1/modules/tianshu/ai/prompt-template": _path(
                "当前提示词模板", "modules", BEARER + COOKIE,
                {"200": {"description": "template"}, **error},
                get={},
            ),
            "/api/v1/modules/tianyou/status": _path(
                "天游只读状态", "modules", BEARER + COOKIE,
                {"200": {"description": "版本、玩法数量；管理员额外返回钱包、今日对局、奖励与账本规模"}, **error},
                get={},
            ),
            "/api/v1/modules/tianyou/lobby": _path(
                "天游大厅", "modules", BEARER + COOKIE,
                {"200": {"description": "钱包、每日进度、玩法清单、进行中的对局与已拥有道具"}, **error},
                get={},
            ),
            "/api/v1/modules/tianyou/wallet": _path(
                "天游钱包与每日进度", "modules", BEARER + COOKIE,
                {"200": {"description": "wallet / daily"}, **error},
                get={},
            ),
            "/api/v1/modules/tianyou/ledger": _path(
                "天游金币流水", "modules", BEARER + COOKIE,
                {"200": {"description": "entries / total / limit / offset / has_more"}, **error},
                get={"parameters": [
                    {
                        "name": "limit", "in": "query",
                        "schema": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
                    },
                    offset_param,
                ]},
            ),
            "/api/v1/modules/tianyou/items": _path(
                "天游道具目录", "modules", BEARER + COOKIE,
                {"200": {"description": "items（含 owned 标记）、wallet 与已拥有道具"}, **error},
                get={},
            ),
            "/api/v1/modules/tianyou/sessions/{session_id}": _path(
                "恢复本人对局", "modules", BEARER + COOKIE,
                {"200": {"description": "session（脱敏状态）、wallet、daily"}, **error},
                get={"parameters": [{
                    "name": "session_id", "in": "path", "required": True,
                    "schema": {"type": "integer", "minimum": 1},
                }]},
            ),
            "/api/v1/modules/tianyou/games/{game_id}/start": _path(
                "开始一局", "modules", BEARER + COOKIE,
                {"200": {"description": "session、wallet、daily；request_id 幂等"}, **error},
                post={
                    "parameters": [{
                        "name": "game_id", "in": "path", "required": True,
                        "schema": {"type": "string", "enum": ["guess", "memory"]},
                    }],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["request_id"],
                            "properties": {"request_id": {"type": "string", "minLength": 8, "maxLength": 64}},
                        }}},
                    },
                },
            ),
            "/api/v1/modules/tianyou/games/{game_id}/action": _path(
                "提交游戏操作", "modules", BEARER + COOKIE,
                {"200": {"description": "session、result、reward、reward_capped、wallet、daily；request_id 幂等"}, **error},
                post={
                    "parameters": [{
                        "name": "game_id", "in": "path", "required": True,
                        "schema": {"type": "string", "enum": ["guess", "memory"]},
                    }],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["session_id", "request_id"],
                            "properties": {
                                "session_id": {"type": "integer", "minimum": 1},
                                "request_id": {"type": "string", "minLength": 8, "maxLength": 64},
                                "guess": {"type": "integer", "minimum": 1, "maximum": 100, "description": "猜数字玩法使用"},
                                "index": {"type": "integer", "minimum": 0, "maximum": 15, "description": "记忆翻牌玩法使用"},
                            },
                        }}},
                    },
                },
            ),
            "/api/v1/modules/tianyou/exchange": _path(
                "兑换虚拟道具", "modules", BEARER + COOKIE,
                {"200": {"description": "item、wallet、inventory；request_id 幂等"}, **error},
                post={
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {
                            "type": "object",
                            "required": ["item_id", "request_id"],
                            "properties": {
                                "item_id": {"type": "string", "maxLength": 64},
                                "request_id": {"type": "string", "minLength": 8, "maxLength": 64},
                            },
                        }}},
                    },
                },
            ),
        },
    }
