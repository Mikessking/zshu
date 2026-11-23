# zshu App API 契约

- 契约版本：v1.2.2
- 更新时间：2026-11-23
- 适用客户端：iOS / Android 原生客户端
- 服务端：zshu Python 服务
- 机器可读描述：`GET /api/v1/openapi.json`（OpenAPI 3.1）
- 兼容承诺：H5 已切换到 `/api/v1/modules/tianshu/cast`；旧 `/api/casts` 读取保留，写入接口已下线（410）。

## 1. 基础约定

### 1.1 Base URL

生产环境必须使用 HTTPS：

```
https://<你的域名>
```

非本机 HTTP 请求会被服务端拒绝（403），因此 App 不能连接 `127.0.0.1` 或明文 HTTP。

### 1.2 认证方式

原生 App 使用 Bearer Token，不使用 Cookie：

```
Authorization: Bearer <access_token>
```

H5 继续使用 `meihua_session` Cookie；两套认证共享同一个用户与会话表。

### 1.3 通用响应

成功：

```json
{ "ok": true }
```

失败：

```json
{ "ok": false, "error": "错误说明", "code": "unauthorized" }
```

HTTP 状态码是主要判断依据；`error` 用于展示给用户；`code` 是稳定的机器可读错误码，
客户端应基于 `code` 做分支判断，不要依赖中文文案。

| code | 典型状态码 |
|---|---|
| `bad_request` | 400 |
| `unauthorized` | 401 |
| `forbidden` | 403 |
| `not_found` | 404 |
| `conflict` | 409 |
| `rate_limited` | 429 |
| `app_upgrade_required` | 426 |
| `internal_error` | 500 |
| `upstream_error` | 502 |
| `service_unavailable` | 503 |

### 1.4 时间与时区

- `time` 字段为北京时间，格式 `YYYY-MM-DD HH:MM:SS`。
- 记录时间戳由服务端生成，客户端不要自行覆盖。

## 2. 认证流程

### 2.1 App 登录

```
POST /api/v1/auth/login
Content-Type: application/json
```

请求：

```json
{
  "username": "alice01",
  "password": "Passw0rd",
  "client": "app",
  "device_id": "ios-6F3A2C1B"
}
```

响应：

```json
{
  "ok": true,
  "user": { "id": 2, "username": "alice01", "role": "user" },
  "access_token": "…",
  "refresh_token": "…",
  "expires_in": 604800
}
```

- `access_token` 默认 7 天有效。
- `refresh_token` 默认 30 天有效。
- 服务端只保存 Token 哈希，不保存明文。
- `device_id` 由客户端生成并持久化，建议放在 Keychain。

### 2.2 刷新 Token

```
POST /api/v1/auth/refresh
Content-Type: application/json
```

请求：

```json
{ "refresh_token": "…" }
```

响应返回新的 `access_token`、`refresh_token` 与 `expires_in`。旧刷新令牌立即失效，客户端必须原子替换本地保存的两个 Token。
轮换后的新会话会保留原会话的 `client` 与 `device_id`，设备管理不会因刷新而丢失标识。

### 2.3 退出

```
POST /api/v1/auth/logout
Authorization: Bearer <access_token>
Content-Type: application/json
```

请求体可选：

```json
{ "all": true }
```

- 不带请求体或 `all=false`：只删除当前会话。
- `all=true`：删除该账号全部普通用户会话（含其他 App 设备与网页会话），管理端会话不受影响。
- 响应在批量退出时返回 `revoked` 数量。
- 客户端同时清空 Keychain。

### 2.4 当前用户

```
GET /api/v1/auth/me
Authorization: Bearer <access_token>
```

返回：

```json
{
  "ok": true,
  "user": { "id": 2, "username": "alice01", "role": "user" },
  "prefs": {},
  "modules": [
    {
      "id": "tianshu",
      "name": "天枢",
      "description": "卦象起卦、AI 解卦、问卦历史与天枢后台视图",
      "entry": "/m/tianshu/"
    }
  ]
}
```

原生 App 应使用返回的 `modules` 构建首页入口，不要硬编码模块列表。

### 2.5 修改密码

```
POST /api/v1/auth/password
Authorization: Bearer <access_token>
Content-Type: application/json
```

请求：

```json
{
  "old_password": "Passw0rd",
  "new_password": "NewPassw0rd1",
  "device_id": "ios-6F3A2C1B"
}
```

App 响应：

```json
{
  "ok": true,
  "message": "密码已更新，其他设备已退出登录",
  "client": "app",
  "user": { "id": 2, "username": "alice01", "role": "user" },
  "access_token": "…",
  "refresh_token": "…",
  "expires_in": 604800
}
```

- 改密成功后，该用户全部旧会话立即失效。
- 原生 App 必须使用响应中的新 Token 替换 Keychain 中的旧 Token。
- 网页端继续使用 `/api/auth/password`，响应仍通过 `Set-Cookie` 写入新会话。
- 新密码需 8–32 位，包含大写、小写与数字，不能有空格。

### 2.6 注销账号

```
POST /api/v1/me/delete
Authorization: Bearer <access_token>
Content-Type: application/json
```

请求：

```json
{ "password": "NewPassw0rd1", "confirm": "DELETE" }
```

成功：

```json
{ "ok": true, "message": "账号已注销，账号、记录与偏好均已删除" }
```

- 必须同时提供当前密码与 `DELETE` 确认。
- 删除范围：账号、会话、偏好、天枢问卦记录、AI 使用记录。
- 删除后不可恢复；旧 Token 立即失效。
- 密码错误或确认文本错误返回 400。
- 若某个模块的数据清理失败，账号仍会注销并返回 `ok: true`，同时附带
  `cleanup_failures` 列表，服务端会记录失败模块供后续处理。

### 2.7 App 配置与版本

```
GET /api/v1/app/config
```

无需登录，供 App 在登录前读取：

```json
{
  "ok": true,
  "app": {
    "name": "zshu",
    "api_version": "v1",
    "min_version": "0.1.0",
    "latest_version": "0.1.0",
    "update_url": "",
    "privacy_url": "/privacy",
    "terms_url": "/terms",
    "support_url": "/support"
  },
  "server_time": "2026-11-20T09:30:00+00:00"
}
```

版本策略：

- App 请求 `/api/v1/**` 时携带 `X-App-Version`。
- 未携带该头的 H5/旧客户端不强制版本。
- 低于 `min_version` 时返回 HTTP 426：
  ```json
  {
    "ok": false,
    "error": "客户端版本过低，请升级后继续使用",
    "code": "app_upgrade_required",
    "min_app_version": "0.1.0",
    "update_url": ""
  }
  ```
- `/api/v1/app/config` 不受版本拦截，保证旧客户端仍能读取升级信息。
- `X-App-Version` 由客户端自报，只用于升级提示，不能作为安全边界；权限与数据安全仍依赖 Token、HTTPS 与服务端校验。

### 2.8 登录设备管理

```
GET /api/v1/me/sessions
Authorization: Bearer <access_token>
```

```json
{
  "ok": true,
  "sessions": [
    {
      "id": 12,
      "client": "app",
      "device_id": "ios-6F3A2C1B",
      "created_at": 1763600000,
      "expires_at": 1764204800,
      "refresh_expires_at": 1766192000,
      "current": true
    }
  ],
  "total": 1
}
```

`expires_at` 是访问令牌/网页会话的过期时间（7 天）；`refresh_expires_at` 仅 App 会话有值，
表示刷新令牌的过期时间（30 天）。

下线指定设备或批量下线：

```
POST /api/v1/me/sessions/revoke
Authorization: Bearer <access_token>
Content-Type: application/json
```

```json
{ "session_id": 11 }
```

```json
{ "all": true, "keep_current": true }
```

- `keep_current` 默认 `true`；为 `false` 时连同当前设备一起退出。
- 响应：`{ "ok": true, "revoked": 1, "message": "该设备已下线" }`。
- 只能操作当前账号自己的会话；会话不存在或不属于自己返回 404。

### 2.9 账号找回

```
POST /api/v1/auth/recovery
Content-Type: application/json
```

```json
{
  "username": "alice01",
  "contact": "13800000000",
  "note": "忘记密码"
}
```

- 公开接口，无需登录；每 IP 每小时最多 3 次，24 小时内同一账号只保留一条待处理申请。
- 响应始终为 `{ "ok": true, "message": "找回申请已提交；管理员核实联系方式后会与您联系。" }`，
  不暴露账号是否存在。
- 服务端不会自动重置密码；管理员在管理端核实联系方式后重置，临时密码由运营方交付用户。

### 2.10 推送设备登记

```
POST /api/v1/me/push/register
Authorization: Bearer <access_token>
Content-Type: application/json
```

```json
{
  "token": "apns-or-fcm-device-token",
  "platform": "ios",
  "device_id": "ios-6F3A2C1B",
  "app_version": "0.1.0"
}
```

- `platform` 只能是 `ios`（APNs）或 `android`（FCM）。
- 同一令牌换账号登录时会自动改归属，不会重复写入。
- 响应：`{ "ok": true, "device": {...}, "provider_configured": false }`；
  `provider_configured=false` 表示平台尚未配置推送 relay，令牌仍会保存，后续可直接补发。
- relay 实现见 `tools/push_relay.py`（依赖 `tools/push_relay_requirements.txt`），
  校验 `X-Zshu-Signature` 后转发 APNs/FCM；未安装依赖或未配置密钥时返回 503。

查看与注销：

```
GET    /api/v1/me/push
DELETE /api/v1/me/push/register
```

删除请求体：`{ "token": "..." }`（也支持 `?token=...`）。列表中的令牌是脱敏值。

### 2.11 深链与校验文件

`GET /api/v1/app/config` 新增：

```json
{
  "deep_link": {
    "scheme": "zshu",
    "universal_link_host": "example.com",
    "paths": ["/m/tianshu/*", "/me/*", "/login/*"],
    "routes": {
      "cast": "/m/tianshu/",
      "history": "/m/tianshu/history",
      "me": "/me",
      "login": "/login"
    }
  },
  "push": { "enabled": false, "providers": ["apns", "fcm"] }
}
```

公开校验文件（无认证、不校验 App 版本）：

| 路径 | 用途 |
|---|---|
| `/.well-known/apple-app-site-association` | iOS Universal Links；`ZSHU_IOS_APP_ID` 未配置时返回空 details |
| `/.well-known/assetlinks.json` | Android App Links；`ZSHU_ANDROID_PACKAGE` 与指纹未配置时返回空数组 |

服务端约定的深链：`zshu://cast`、`zshu://history`、`zshu://me`；
Universal Links 为 `https://<域名>/m/tianshu/`、`/m/tianshu/history`、`/me`。

## 3. 模块清单

```
GET /api/v1/modules?client=app
Authorization: Bearer <access_token>
```

返回当前 App 可用的模块、版本、权限与最低 App 版本：

```json
{
  "ok": true,
  "client": "app",
  "role": "user",
  "modules": [
    {
      "id": "tianshu",
      "name": "天枢",
      "version": "1.0.0",
      "description": "…",
      "entry": "/m/tianshu/",
      "api_prefix": "/api/v1/modules/tianshu",
      "permissions": ["user"],
      "requires_login": true,
      "locked": false,
      "admin_views": [],
      "min_app_version": "0.1.0"
    }
  ]
}
```

原生 App 应校验 `min_app_version`；服务端会对携带 `X-App-Version` 的请求强制版本限制。

## 4. 服务端起卦 `/cast`

这是 H5 与 App 共用的核心起卦接口，服务端是唯一卦象推导来源。

```
POST /api/v1/modules/tianshu/cast
Authorization: Bearer <access_token>
Content-Type: application/json
```

### 4.1 请求

```json
{
  "mode": "number",
  "question": "这次换工作是否顺利？",
  "numbers": [12, 27],
  "save": false
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `mode` | string | 是 | `random`：随机抽卦；`coin`：铜钱摇卦；`number`：数字问卦 |
| `question` | string | 否 | 所问之事，最多 300 字；为空时服务端使用默认说明 |
| `numbers` | int[2] | `number` 必填 | 两个 1–1000000000 的正整数 |
| `save` | boolean | 否 | 默认 `false`；`true` 时同时写入问卦记录 |

### 4.2 成功响应

```json
{
  "ok": true,
  "cast": {
    "time": "2026-11-20 17:14:54",
    "mode": "数字问卦 · 12 / 27",
    "question": "这次换工作是否顺利？",
    "vals": [7, 8, 9, 7, 8, 8],
    "ben": {
      "name": "雷火丰",
      "meaning": "丰盛·盛大·日中则昃",
      "bin": "101100",
      "order_no": 55
    },
    "upper": {
      "name": "震",
      "bin": "100",
      "wx": "木",
      "dir": "正东",
      "image": "雷",
      "keys": "震动 · 足 · 车 · 竹木 · 惊骇"
    },
    "lower": {
      "name": "离",
      "bin": "101",
      "wx": "火",
      "dir": "正南",
      "image": "火",
      "keys": "光明 · 目 · 文书 · 甲胄 · 干燥"
    },
    "lines": [
      { "index": 0, "position": "初", "name": "初九", "value": 7, "yang": true, "moving": false },
      { "index": 1, "position": "二", "name": "六二", "value": 8, "yang": false, "moving": false },
      { "index": 2, "position": "三", "name": "九三", "value": 9, "yang": true, "moving": true },
      { "index": 3, "position": "四", "name": "九四", "value": 7, "yang": true, "moving": false },
      { "index": 4, "position": "五", "name": "六五", "value": 8, "yang": false, "moving": false },
      { "index": 5, "position": "上", "name": "上六", "value": 8, "yang": false, "moving": false }
    ],
    "moving": [
      { "index": 2, "position": "三", "name": "九三", "value": 9, "yang": true, "moving": true }
    ],
    "hu": { "name": "泽风大过", "meaning": "过甚·担当·非常", "bin": "011110", "order_no": 28 },
    "bian": { "name": "震为雷", "meaning": "震动·惊惧·奋起", "bin": "100100", "order_no": 51 },
    "cuo": { "name": "风水涣", "meaning": "涣散·离散·聚心", "bin": "010011", "order_no": 59 },
    "zong": { "name": "火山旅", "meaning": "旅行·漂泊·守分", "bin": "001101", "order_no": 56 },
    "tiyong": "体卦 震（木，正东）；用卦 离（火，正南）；关系：体生用——…",
    "tiyong_detail": {
      "ti": { "name": "震", "wx": "木", "dir": "正东" },
      "yong": { "name": "离", "wx": "火", "dir": "正南" },
      "relation": { "key": "tisheng", "label": "体生用", "tone": "bad", "text": "体生用，泄气耗力，付出多于所得，宜量力而行。" },
      "bian_yong": { "name": "震", "wx": "木", "dir": "正东" },
      "bian_relation": { "key": "same", "label": "体用比和", "tone": "good", "text": "体用同属一行，比和相顺，谋事易成，亦得人和。" },
      "multi": false,
      "text": "体卦 震（木，正东）；用卦 离（火，正南）……"
    },
    "lines_text": "少阳、少阴、老阳、少阳、少阴、少阴",
    "moving_text": "九三",
    "detail": "震上 离下 · 第 55 卦 · 动爻 九三",
    "record_id": 0
  }
}
```

### 4.3 字段说明

| 字段 | 说明 |
|---|---|
| `vals` | 六爻值，自下而上；6 老阴、7 少阳、8 少阴、9 老阳 |
| `lines` | 六爻结构化数据，`index=0` 为初爻，`index=5` 为上爻 |
| `moving` | 动爻数组，可能为空；随机/数字模式通常一个动爻 |
| `ben` | 本卦 |
| `hu` | 互卦 |
| `bian` | 变卦 |
| `cuo` | 错卦 |
| `zong` | 综卦 |
| `tiyong` | 体用关系文本 |
| `tiyong_detail` | 结构化体用信息；无动爻时为 `null` |
| `lines_text` | 六爻阴阳文本，供提示词/展示使用 |
| `moving_text` | 动爻文本，如 `九三`；无动爻为 `无动爻` |
| `upper` / `lower` | 上下卦；含 `symbol`、`xian`、`hou`、`family` 展示字段 |
| `detail` | 与 H5 记录一致的详情文本 |
| `record_id` | `save=true` 时为记录 ID；`save=false` 时为 0 |

### 4.4 行为约定

- 服务端使用加密安全随机数生成随机/铜钱结果。
- 数字问卦映射与 H5 完全一致：先取两个数定上下卦，再以两数之和定动爻；
  取模使用 1..8 / 1..6 循环映射，余数 0 归到 8（坤）或 6（上爻）。
- 卦象由 `engine.build_cast()` 统一推导；客户端提交的卦名不会被信任。
- `save=true` 时写入与 H5 相同的 `records` 表，后续 `/api/v1/modules/tianshu/casts` 可读取。
- 该接口不调用 AI，不消耗 AI 额度。
- 接口要求登录；未登录返回 401。

## 5. 问卦记录

### 5.1 读取

```
GET /api/v1/modules/tianshu/casts?limit=10&offset=0
Authorization: Bearer <access_token>
```

返回：

```json
{
  "ok": true,
  "casts": [],
  "total": 0,
  "limit": 100,
  "offset": 0,
  "has_more": false
}
```

- `limit` 最大 100，`offset` 最大 100000。
- `has_more` 为 `true` 表示还有下一页，用 `offset = offset + len(casts)` 继续请求。
- `total` 是该账号当前保留的全部记录数（每账号最多 100 条）。

### 5.2 单条记录与删除

```
GET    /api/v1/modules/tianshu/casts/<id>
DELETE /api/v1/modules/tianshu/casts/<id>
Authorization: Bearer <access_token>
```

- 详情响应：`{ "ok": true, "record": { "id": 123, "question": "…", "analysis": "…" } }`。
- 删除响应：`{ "ok": true, "deleted": 1, "id": 123 }`。
- 只能访问或删除当前账号自己的记录；不存在返回 404 `not_found`。

### 5.3 离线增量同步

```
GET /api/v1/modules/tianshu/casts/sync?since=<server_time>
Authorization: Bearer <access_token>
```

```json
{
  "ok": true,
  "casts": [],
  "deleted": [31, 32],
  "server_time": 1795300000000,
  "has_more": false
}
```

- `since` 使用上一次响应的 `server_time`（毫秒）；首次传 `0`。
- `casts` 是 `ts > since` 的新增记录；`deleted` 是 `deleted_at > since` 的记录 ID。
- `server_time` 在查询前取值，客户端完整合并后保存为下次 `since`。
- 每账号最多保留 100 条记录与 500 条删除墓碑；`has_more=true` 时用同一 `since` 继续拉取。

### 5.4 旧流程写入已下线

```
POST /api/v1/modules/tianshu/casts
POST /api/casts
```

这两个旧写入地址现在统一返回：

```json
{
  "ok": false,
  "error": "旧写入接口已下线，请使用 POST /api/v1/modules/tianshu/cast 并设置 save=true",
  "code": "legacy_cast_removed",
  "replacement": "/api/v1/modules/tianshu/cast"
}
```

HTTP 状态码为 `410 Gone`。旧接口允许客户端自带六爻或卦名，无法保证服务端权威，
因此不再接受写入；读取历史仍可使用 `GET /api/v1/modules/tianshu/casts`。

## 6. AI 解卦

### 6.1 额度

```
GET /api/v1/modules/tianshu/ai/divination/quota
Authorization: Bearer <access_token>
```

```json
{
  "ok": true,
  "configured": true,
  "daily_limit": 5,
  "used": 0,
  "remaining": 5,
  "min_interval": 20
}
```

### 6.2 解卦

```
POST /api/v1/modules/tianshu/ai/divination
Authorization: Bearer <access_token>
Content-Type: application/json
```

请求：

```json
{
  "vals": [7, 8, 9, 7, 8, 8],
  "mode": "数字问卦 · 12 / 27",
  "question": "这次换工作是否顺利？"
}
```

响应：

```json
{
  "ok": true,
  "content": "……",
  "latency_ms": 1234,
  "remaining": 4,
  "daily_limit": 5,
  "record_id": 123,
  "archived": true
}
```

- 每次 AI 解卦都会新建一条记录，不覆盖已保存的起卦记录；`cast_id` 仅为旧客户端兼容字段，服务端会忽略。
- `archived` 表示本次回答是否成功写入记录。
- 同一用户串行调用，带最小间隔限制。
- AI Key 未配置时返回 503。

### 6.3 AI 模块边界

- 所有 AI 提交统一进入服务端内部 AI 模块（`core.ai`），由它完成配置校验、提示词渲染、额度、并发控制、大模型调用与用量记录。
- 该模块不注册任何 HTTP 路由、静态页面或模块清单条目，客户端无法直接访问；上面的路径属于天枢模块的 AI 网关。
- 提示词模板只读接口：`GET /api/v1/modules/tianshu/ai/prompt-template`。
- 旧接口 `/api/ai/divination`、`/api/ai/divination/quota`、`/api/prompt-template` 已下线，统一返回 410 `legacy_ai_removed`。

## 7. 天游（游戏）

天游与天枢共用同一套登录态；App 使用 `Authorization: Bearer <access_token>`。
所有游戏判定、金币发放、每日额度与兑换全部在服务端完成，客户端只能提交操作意图。

### 7.1 通用约定

- 路径前缀：`/api/v1/modules/tianyou`
- 所有写接口必须携带 `request_id`：8–64 位，仅允许字母、数字、`_`、`-`；重复提交同一
  `request_id` 不会重复发奖或扣费。
- `request_id` 与操作内容绑定：同一编号用于不同玩法、会话、猜测/翻牌参数或道具时，
  服务端返回 409 `request_id_conflict`，客户端应换用新的 `request_id`。
- 金币为整数；初始金币 100；每日奖励上限 300，每日游玩上限 30（北京时间）。
- 游戏免费参与，金币只兑换虚拟道具；不支持实物、现金、转赠。
- 天游子游戏可在管理端独立启停；关闭后大厅不再返回该玩法，相关 start/action/session
  接口返回 409 `game_disabled`。
- 进行中的对局保留 10 分钟；每个账号最多 3 个进行中对局。
- 已结束/过期对局保留 30 天，操作幂等缓存保留 7 天，过期后自动清理。

### 7.2 大厅

```
GET /api/v1/modules/tianyou/lobby
```

```json
{
  "ok": true,
  "wallet": { "coins": 100, "updated_at": 1795400000000 },
  "daily": {
    "day": "2026-11-23",
    "plays": 1, "plays_limit": 30, "plays_left": 29,
    "reward": 50, "reward_limit": 300, "reward_left": 250
  },
  "games": [
    { "id": "guess", "name": "猜数字", "description": "...", "rules": "...", "reward_hint": "最高 60 金币" },
    { "id": "memory", "name": "记忆翻牌", "description": "...", "rules": "...", "reward_hint": "最高 50 金币" }
  ],
  "active_sessions": [
    { "id": 12, "game_id": "guess", "game_name": "猜数字", "status": "active", "state": {}, "reward": 0, "created_at": 1795400000000, "expires_at": 1795400600000, "finished_at": 0 }
  ],
  "inventory": []
}
```

### 7.3 开始一局

```
POST /api/v1/modules/tianyou/games/{game_id}/start
Content-Type: application/json
```

`game_id`：`guess` 或 `memory`。

```json
{ "request_id": "b3f1c0d2-4a5e-4d8b-9c7a-1234567890ab" }
```

响应：

```json
{
  "ok": true,
  "session": {
    "id": 12, "game_id": "guess", "game_name": "猜数字", "status": "active",
    "state": { "min": 1, "max": 100, "low": 1, "high": 100, "guesses": [], "attempts": 0, "attempts_left": 7, "max_attempts": 7 },
    "reward": 0, "created_at": 1795400000000, "expires_at": 1795400600000, "finished_at": 0
  },
  "wallet": { "coins": 100, "updated_at": 1795400000000 },
  "daily": { "plays": 1, "plays_limit": 30, "plays_left": 29, "reward": 0, "reward_limit": 300, "reward_left": 300, "day": "2026-11-23" }
}
```

### 7.4 提交操作

```
POST /api/v1/modules/tianyou/games/{game_id}/action
Content-Type: application/json
```

猜数字：

```json
{ "session_id": 12, "request_id": "…", "guess": 42 }
```

记忆翻牌：

```json
{ "session_id": 13, "request_id": "…", "index": 5 }
```

响应字段：

- `session.state`：服务端脱敏后的最新状态。
- `result`：本步结果。猜数字含 `guess/hint/attempts/attempts_left`；翻牌含
  `revealed/pair/matched/first/second`。
- `reward`：本局实际发放金币（受每日上限截断后）。
- `reward_capped`：是否因每日上限未发满。
- `wallet` / `daily`：最新余额与每日进度。

猜数字 `hint`：`low`（猜小了）、`high`（猜大了）、`correct`（猜中）。
奖励：1–7 次猜中分别 60/50/45/40/30/20/10；7 次未中为 0。

翻牌奖励：8 次配对完成 50 金币，每多一次尝试减 3，最低 10。

### 7.5 恢复对局

```
GET /api/v1/modules/tianyou/sessions/{session_id}
```

只允许读取当前账号自己的对局；他人对局返回 404 `session_not_found`。

### 7.6 钱包、流水、道具与兑换

```
GET  /api/v1/modules/tianyou/wallet
GET  /api/v1/modules/tianyou/ledger?limit=20&offset=0
GET  /api/v1/modules/tianyou/items
POST /api/v1/modules/tianyou/exchange
```

兑换请求：

```json
{ "item_id": "badge_dice", "request_id": "…" }
```

兑换响应：

```json
{
  "ok": true,
  "item": { "id": "badge_dice", "name": "骰子徽章", "description": "...", "kind": "badge", "price": 60, "owned": true },
  "duplicate": false,
  "wallet": { "coins": 40, "updated_at": 1795400000000 },
  "inventory": []
}
```

### 7.7 天游错误码

| HTTP | code | 场景 |
|---|---|---|
| 400 | `invalid_request` | 参数缺失、类型错误、越界 |
| 400 | `insufficient_coins` | 金币不足 |
| 404 | `game_not_found` | 玩法不存在 |
| 404 | `item_not_found` | 道具不存在或已下架 |
| 404 | `session_not_found` | 对局不存在或不属于当前账号 |
| 409 | `session_finished` | 对局已结束 |
| 409 | `session_expired` | 对局已过期 |
| 409 | `already_owned` | 已经拥有该道具 |
| 409 | `request_id_conflict` | 同一 `request_id` 被用于不同操作或不同道具 |
| 409 | `game_disabled` | 该玩法已被管理员关闭 |
| 429 | `too_many_sessions` | 进行中对局达到上限 |
| 429 | `daily_play_limit` | 今日游玩次数已用完 |
| 429 | `rate_limited` | 操作过于频繁 |

## 8. 偏好设置

```
GET  /api/v1/me/preferences
POST /api/v1/me/preferences
Authorization: Bearer <access_token>
Content-Type: application/json
```

```json
{ "theme": "light", "language": "zh-CN", "notify": "on" }
```

## 9. 错误码与限制

所有 `status >= 400` 的 JSON 响应都带 `code`（服务端按状态码自动补齐，或在业务层指定）。

| HTTP | code | 场景 |
|---|---|---|
| 400 | `bad_request` | 参数错误、未知 mode、数字不合法、确认文本错误 |
| 401 | `unauthorized` | 未登录、Token 失效 |
| 403 | `forbidden` | 封禁、非 HTTPS 的非本机请求、无管理员权限 |
| 404 | `not_found` | 模块、接口或记录不存在 |
| 409 | `conflict` | 用户名已存在 |
| 426 | `app_upgrade_required` | App 版本低于最低要求 |
| 429 | `rate_limited` | 登录、注册、找回、解卦频率限制 |
| 500 | `internal_error` | 服务内部错误 |
| 502 | `upstream_error` | AI 上游调用失败 |
| 503 | `service_unavailable` | 大模型未配置 |

### 当前 App 生命周期说明与剩余限制

1. 网页 Cookie 会话会在服务重启时清空；App Bearer 会话会保留，无需重新登录。
2. 刷新 Token 会保留 `device_id`；设备列表、单设备下线、退出全部设备已提供。
3. 忘记密码使用找回申请：用户提交联系方式，管理员核实后在管理端重置。
4. 原生 App 不需要 CORS；如果使用远程 WebView，需要额外的一次性票据与 Cookie 桥接。
5. 问卦记录已支持 `offset` 分页、单条详情与删除；OpenAPI 描述文件尚未提供。
6. 推送、深链、离线缓存与崩溃上报待补。

## 10. 数据一致性约定

- 服务端 SQLite 是唯一权威数据源。
- H5 与 App 使用同一 `users.db`、`tianshu.db`、`tianyou.db`、`network.db`。
- 同一账号在不同端看到同一份问卦记录、同一 AI 额度与同一偏好。
- `/cast` 与 H5 记录写入共用 `engine` 推导，服务端不接受客户端伪造卦名。
- App 不应在本地数据库保存权威问卦记录；离线缓存只能作为只读副本，恢复网络后以服务端为准。

## 11. 兼容性声明

- H5 已切换到 `/api/v1/modules/tianshu/cast`；旧 `/api/casts` 读取保留，写入已下线（410）。
- 若后续调整 `/cast` 响应，将按契约版本升级，并保留旧字段。
- 天游为纯新增模块，不改变天枢与平台现有接口；客户端未接入时不影响现有功能。
