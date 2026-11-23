# 天枢 · 项目指南（活索引）

> 本文件是项目结构、路由、数据归属与扩展流程的唯一权威索引。
> 任何目录、路由、模块或 Provider 变化都必须同步更新本文件，并运行
> `python tools/check_project_index.py`。

## 1. 术语表

| 术语 | 含义 |
|---|---|
| 登录界面 | `/`、`/login`，未登录用户唯一可见的入口；登录后 302 到 `/me` |
| 个人中心 | `/me`，普通用户登录后的默认页面 |
| 管理端 | `/admin`，仅管理员可进入的管理壳 |
| 核心子系统 | core/ 下不可卸载的能力：认证、会话、模块注册、门户、个人中心、管理端、公网与网关 |
| 业务模块 | modules/ 下可启用、禁用、卸载的功能，如天枢、天游 |
| Provider | 公网/网关子系统下对 TLS、证书续期、ESA 的包装 |
| 综合管理器 | 服务器本机的 Tkinter 客户端，唯一允许修改公网/网络配置的入口 |
| 模块清单 | `module.json`，声明模块 id、入口、API 前缀、权限、数据与后台视图 |

## 2. 系统定位与整体架构

Windows 本地自托管平台：Python 3 标准库 + SQLite + 原生 HTML/CSS/JS + Tkinter，
零第三方依赖、无构建步骤。平台已取消 Nginx 与内置反向代理（Nginx 目录已移入
`_backup/removed-nginx-20261120/`），公网入口固定为
Python 服务直接监听，监听端口以 `core/network/data/network.db` 的 `public.port`
为唯一来源（默认 8787，可在管理器改为任意端口，重启服务后生效）。

```
浏览器 / App
   │  HTTP(S)
   ▼
core/http_server.py(监听 network.db public.port，默认 8787)
                     │
     ┌───────────────┼────────────────┬──────────────────┐
     ▼               ▼                ▼                  ▼
 core/portal    core/personal    core/admin         modules/<id>
 core/auth      core/users       core/network       (天枢/天游…)
 core/sessions  core/settings    ├─ public_access
 core/logging   core/modules     ├─ gateway
                                ├─ providers/{tls,cert_renew,esa}
                                ├─ firewall / dns_tls / store
                                └─ admin/*.html（只读）
综合管理器 manager/ ── 直接 import core/network、core/runtime、core/deploy
```

## 3. 目录树与职责

```
D:\zshu\
  run.py                    平台统一启动入口
  server.py                 兼容启动器（实现位于 core/http_server.py）
  manager_gui.py            兼容启动器（实现位于 manager/app.py）
  superadmin.py             超管凭证初始化/重置 CLI
  delete_superadmin.py      超管凭证彻底删除 CLI
  auth.py / admin_vault.py  兼容 shim（指向 core/auth、core/users、core/sessions）
  tls_cert.py / cert_renew.py / esa_cache.py
                            兼容 shim（指向 core/network/providers/*）
  process_control.py / tray_icon.py / monitor.py / service_entry.py / deploy.py
                            兼容 shim（指向 core/runtime、core/deploy）
  PROJECT_GUIDE.md          本文件
  .gitignore               排除数据、证书、密钥与构建产物
  更新并重启.bat            服务器双击拉取代码并重启服务
  docs/app-api.md           App（iOS/Android）API 契约、错误码与一致性约定
  docs/verification-notes.md 验证附注（HTTPS/公网测试保留与执行清单）
  core/
    config.py               路径、端口、常量的唯一来源
    appconfig.py            App 配置、最低版本与升级策略
    dbutil.py               SQLite 连接工具（with 退出即关闭文件句柄）
    bootstrap.py            平台初始化（建目录、迁移、建表、数据注册表）
    http_server.py          HTTP/HTTPS 服务、路由、Cookie、静态页面、启动
    auth/                   AuthError、登录编排、超管凭证库
    users/                  用户表、口令、配额、封禁、偏好
    sessions/               会话表（Cookie / App Token / 刷新令牌）
    modules/registry.py     模块清单扫描、静态路径、旧 API 归属、data_registry
    settings/               平台键值、大模型配置、问卦提示词
    logging/                journal.db 日志读写
    sdk/llm.py              大模型 HTTP 传输（仅内部 AI 模块调用）
    ai/                     内部 AI 模块：统一提交、额度、提示词、用量（无任何对外路由）
    portal/                 登录界面（独立 login.html）、合规页面与登录/注册 API
      legal/                隐私政策、服务条款、帮助与支持（可独立部署）
    personal/               个人中心页面与账号 API
    admin/                  管理端页面、管理 API、统一只读查询
    network/                公网与网关核心子系统（见第 8 节）
    notify/push.py          推送设备登记、离线队列与 relay 投递
    openapi.py              OpenAPI 3.1 描述（/api/v1/openapi.json）
    runtime/                process_control / tray / monitor / service_entry
    deploy/deploy.py        一键部署
  modules/
    tianshu/                天枢模块（可卸载）
      module.json backend.py engine.py cast.py store.py
      frontend/index.html history.html common.js
      data/tianshu.db
    tianyou/                天游模块（可卸载）
      module.json backend.py store.py economy.py
      games/                子游戏模块：guess/、memory/（各自 module.json + logic.py）
      frontend/index.html guess.html memory.html items.html ledger.html
      data/tianyou.db
    _template/              新模块模板（复制后修改 module.json）
  manager/
    app.py                  窗口、托盘生命周期、后台检测、八页签装配与超管登录门禁
    services.py             管理器公共常量、检测与网络客户端
    modules/                功能模块（每个功能一个文件，供页签调用）
      admin_account.py      首次强制设置超管密码 + 启动/打开管理端时的密码校验
      admin_console.py      生成一次性票据并在本机浏览器打开网页管理端
      server_control.py     服务启动/停止/重启/状态快照
      local_deploy.py       本地部署（仅本机监听，不开放公网）
      public_deploy.py      公网部署（校验公网信息、端口、协议与证书）
      deploy_choice.py      「一键启动」后的本地/公网部署选择对话框
      module_registry.py    模块管理清单（管理器模块 + 业务模块）
    tabs/                   八个页签独立文件（含「模块管理」）
  clients/android/          Android 客户端（Kotlin + Jetpack Compose，当前优先）
  clients/ios/              原生 SwiftUI iOS 客户端工程（保留，暂缓开发）
    scripts/configure.py    一键写入域名、Bundle ID、Team ID 与深链 scheme
    scripts/build_simulator.py 云端 Mac 模拟器编译与 dry-run
  data/                     users.db / admins.db / logs.db / journal.db / ai.db
  tools/check_project_index.py 索引与结构校验脚本
  tools/push_relay.py       推送 relay：APNs + FCM，HMAC 校验后转发
  tools/push_relay_requirements.txt relay 可选依赖
  runtime/                  运行配置、证书、lego、日志
  140证书/                   原始证书包（只读，不修改）
  _backup/                  迁移前备份（可删除，不参与运行）
```

说明：

- 根目录不再提供 `一键启动.bat`；唯一一键入口是 `综合管理器.bat` → `manager_gui.py`。
- 「一键启动 / 部署」按钮先弹出本地/公网部署选择，再进入对应独立模块。
- 首次运行综合管理器必须先设置超管密码，否则不能进入任何页签。
- 网页管理端取消账号密码直接登录；只能由本机管理器生成一次性票据进入。

禁止事项：

- 核心不得 import 模块内部实现；只能通过 `core/modules/registry.py`、SDK 或 API。
- 模块不得读写 `data/users.db`、`data/logs.db`、`superadmin.vault`、`superadmin.key`。
- 不得在网页后台增加公网/网关/证书/ESA 的保存或应用接口。
- 不得在 `manager/tabs/*` 中复制 TLS/证书/ESA 逻辑，只能调用 core/network。

## 4. 路由表

| 路由 | 说明 | 权限 |
|---|---|---|
| `/` | 登录界面；未登录唯一可见页面，已登录 302 到 `/me` | 公开 |
| `/login` | 登录界面别名，与 `/` 行为一致 | 公开 |
| `/me` | 个人中心；未登录 302 到 `/` | 普通用户 |
| `/privacy` | 隐私政策（公开） | 公开 |
| `/terms` | 服务条款（公开） | 公开 |
| `/support` | 帮助与支持（公开） | 公开 |
| `/legal/legal.css` | 合规页面样式 | 公开 |
| `/.well-known/apple-app-site-association` | iOS Universal Links 校验文件 | 公开 |
| `/.well-known/assetlinks.json` | Android App Links 校验文件 | 公开 |
| `/api/v1/openapi.json` | OpenAPI 3.1 接口描述 | 公开 |
| `/admin` | 管理端壳；仅本机综合管理器一次性票据可进入，无票据或普通用户一律 403 | 服务器本机票据 |
| `/admin/network/public` | 公网访问只读 | 管理员 |
| `/admin/network/gateway` | 网关总览只读 | 管理员 |
| `/admin/network/tls` | TLS 证书状态只读 | 管理员 |
| `/admin/network/cert` | 证书续期状态只读 | 管理员 |
| `/admin/network/esa` | ESA 状态只读 | 管理员 |
| `/admin/network/firewall` | 防火墙规则计划（dry-run） | 管理员 |
| `/admin/network/dns` | DNS/TLS 检查 | 管理员 |
| `/m/tianshu/` | 天枢入口；未登录 302 到 `/` | 登录用户 |
| `/m/tianshu/history` | 我的问卦记录；未登录 302 到 `/` | 登录用户 |
| `/m/tianyou/` | 天游大厅；未登录 302 到 `/` | 登录用户 |
| `/m/tianyou/guess.html`、`memory.html`、`items.html`、`ledger.html` | 猜数字、记忆翻牌、道具兑换与金币流水页面 | 登录用户 |
| `/m/<module_id>/...` | 模块前端静态文件；`permissions` 含 `user` 时未登录 302 到 `/` | 按模块清单 |
| `POST /api/v1/modules/tianshu/cast` | 服务端起卦：`random` / `coin` / `number`，可选 `save=true` 写入记录 | 登录用户 |
| `GET /api/v1/modules/tianshu/casts` | 问卦记录分页：`limit` / `offset` / `has_more` | 登录用户 |
| `GET/DELETE /api/v1/modules/tianshu/casts/<id>` | 单条记录详情与删除 | 登录用户 |
| `GET /api/v1/modules/tianshu/ai/divination/quota` | AI 额度；由天枢网关转发到内部 AI 模块 | 登录用户 |
| `POST /api/v1/modules/tianshu/ai/divination` | AI 解卦统一入口；内部 AI 模块完成调用后返回 | 登录用户 |
| `GET /api/v1/modules/tianshu/ai/prompt-template` | 只读提示词模板 | 登录用户 |
| `GET /api/v1/modules/tianyou/status` | 天游只读状态；管理员额外返回钱包、今日对局、奖励与账本规模 | 登录用户 / 管理员 |
| `GET /api/v1/modules/tianyou/lobby` | 天游大厅：钱包、每日进度、玩法、进行中对局与已拥有道具 | 登录用户 |
| `POST /api/v1/modules/tianyou/games/<game_id>/start` | 开始一局（`request_id` 幂等；玩法 `guess` / `memory`） | 登录用户 |
| `POST /api/v1/modules/tianyou/games/<game_id>/action` | 提交操作：猜数字 `guess`、翻牌 `index`；服务端判定与发奖 | 登录用户 |
| `GET /api/v1/modules/tianyou/sessions/<id>` | 恢复本人进行中的对局 | 登录用户 |
| `GET /api/v1/modules/tianyou/wallet` / `ledger` / `items` | 钱包、金币流水与虚拟道具目录 | 登录用户 |
| `POST /api/v1/modules/tianyou/exchange` | 兑换虚拟道具（`request_id` 幂等，仅扣金币） | 登录用户 |
| `GET /api/admin/module-control` | 大模块与子游戏启停状态 | 超管 |
| `POST /api/admin/module-control` | 启停大模块，或启停天游子游戏 | 超管 |
| `GET /api/v1/app/config` | App 配置、最低版本、隐私/条款/支持地址 | 公开 |
| `POST /api/v1/auth/password` | App 改密；返回新的 access/refresh Token | 登录用户 |
| `GET /api/v1/me/sessions` | 当前账号有效登录设备（标记 current） | 登录用户 |
| `POST /api/v1/me/sessions/revoke` | 下线指定设备或批量下线；`keep_current` 控制是否保留当前设备 | 登录用户 |
| `POST /api/v1/auth/recovery` | 提交账号找回申请（公开、限流、不暴露账号是否存在） | 公开 |
| `POST /api/v1/me/delete` | 永久注销账号并清理模块数据 | 登录用户 |
| `/center`、`/center.html` | 302 到 `/me` | — |
| `/index.html` | 302 到 `/login` | — |
| `/admin.html` | 302 到 `/admin` | — |
| `/api/v1/...` | 平台与模块标准 API | 见下 |
| `/api/...` | 旧地址兼容；AI 旧地址已下线（410 `legacy_ai_removed`） | 原规则不变 |

认证相关：

| API | 说明 |
|---|---|
| `POST /api/auth/register` | 普通用户注册 |
| `POST /api/auth/login` | 普通用户登录（写 HttpOnly Cookie） |
| `POST /api/admin/auth/login` | 已禁用（403）：管理端取消网页直接登录 |
| `POST /api/admin/auth/enter` | 已禁用（403）：不再支持用户会话换管理员会话 |
| `POST /api/admin/auth/logout` | 退出管理端独立会话 |
| `GET /api/auth/me` | 当前普通用户 |
| `POST /api/auth/password` | 修改密码 |
| `POST /api/auth/logout` | 退出 |
| `POST /api/v1/auth/login` | 双认证登录；`client=app` 返回 access/refresh Token |
| `POST /api/v1/auth/refresh` | 刷新 App Token；保留原 `client` 与 `device_id` |
| `POST /api/v1/auth/logout` | 退出（Cookie / Token）；`{"all": true}` 退出全部普通会话 |
| `POST /api/v1/auth/password` | App 改密，返回新的 access/refresh Token |
| `POST /api/v1/auth/recovery` | 提交账号找回申请，进入管理员待处理队列 |
| `GET /api/v1/app/config` | App 最低版本、升级、隐私/条款/支持地址 |
| `GET /api/v1/modules` | 按客户端返回启用模块 |
| `GET /api/v1/modules/<id>/...` | 模块标准 API |
| `GET /api/v1/me/preferences` / `POST` | 个人偏好 |
| `GET /api/v1/me/sessions` | 设备列表（App Token 与网页会话，标记当前） |
| `POST /api/v1/me/sessions/revoke` | 单设备下线 / 其他设备全部下线 / 全部退出 |
| `GET /api/v1/me/push` | 推送设备列表（令牌脱敏） |
| `POST/DELETE /api/v1/me/push/register` | 登记或注销 APNs / FCM 设备令牌 |
| `GET /api/v1/modules/tianshu/casts/sync` | 离线增量同步：`since` 游标、删除墓碑、`server_time` |
| `GET /api/admin/push/status` | 管理端查看推送配置与队列状态 |
| `POST /api/admin/push/test` | 管理端发送一条测试推送（relay 未配置时只入队） |
| `POST /api/v1/me/delete` | 永久注销账号，清理账号、会话、偏好与模块数据 |
| `GET /api/v1/admin/query` | 管理端统一只读查询 |
| `GET /api/admin/recovery` | 管理端查看账号找回申请（`status=pending` 默认） |
| `POST /api/admin/recovery/resolve` | 处理找回申请：`reset` 重置密码并返回临时密码，`reject` 拒绝 |

## 5. 认证流程

- H5：Cookie（HttpOnly、SameSite=Lax、HTTPS 时 Secure），CSRF 主要由 SameSite
  与仅接受 JSON 主体约束；登录限流、注册限流、封禁保持不变。服务启动时清空
  网页 Cookie 会话，App 的 Bearer 会话保留。
- App：`POST /api/v1/auth/login` 携带 `client=app` 与 `device_id`，返回
  `access_token` / `refresh_token`；后续请求使用 `Authorization: Bearer <token>`；
  刷新令牌轮换后旧记录立即失效。
- App 改密：`POST /api/v1/auth/password` 会清空该用户旧会话，并返回新的
  access/refresh Token；网页改密仍使用 `/api/auth/password` 并写入 Cookie。
- 设备管理：`GET /api/v1/me/sessions` 返回该账号有效会话并标记当前会话；
  `POST /api/v1/me/sessions/revoke` 支持单设备下线与批量下线，登录退出
  `{"all": true}` 会清空该用户全部普通会话（不影响管理端）。
- 账号找回：`POST /api/v1/auth/recovery` 只登记联系方式，不直接重置密码；
  管理员通过 `GET /api/admin/recovery` 查看、`POST /api/admin/recovery/resolve`
  核实后重置或拒绝，公开响应不暴露账号是否存在。
- App 版本：客户端携带 `X-App-Version`，低于 `core/appconfig.py` 的最低版本时
  `/api/v1/**` 返回 426；`/api/v1/app/config` 不受拦截，便于旧客户端升级。
- 账号注销：`POST /api/v1/me/delete` 要求当前密码与 `DELETE` 确认，先调用各模块
  可选钩子 `purge_user_data(user_id)` 清理模块数据，再删除账号、会话与偏好。
- 超管与普通用户完全分离：超管凭据在 `superadmin.vault`，只保存用户名、
  随机盐与 PBKDF2-SHA256 单向哈希，不保存明文或可逆密文，也不绑定本机；
  旧版 `superadmin.key` 仅用于读取/迁移历史凭证。超管会话与一次性票据在
  `data/admins.db`；普通用户与会话在 `data/users.db`。用户库不再保存任何
  管理员占位账号。
- 超管首次使用必须在综合管理器设置密码；未设置或校验失败不能进入管理器。
- 网页管理端取消账号密码直接登录，也取消与用户端通用的登录：
  - 管理端页面只有本机管理器生成的一次性票据可进入；
  - 票据仅允许 `127.0.0.1` / `::1` 且无 `X-Forwarded-For` 时消费，TTL 120 秒、一次性；
  - 消费成功后写入独立的管理端 Cookie `meihua_admin_session`（12 小时）；
  - 普通用户访问 `/admin` 返回 403，不跳转、不提供任何超管入口。
- 会话表字段：`scope`、`client`（web/app）、`device_id`、`refresh_hash`、`refresh_expires_at`
  （访问令牌 7 天；App 刷新令牌 30 天，过期会话按各自期限清理）。

## 6. 数据归属

| 数据 | 位置 | 访问方 |
|---|---|---|
| 用户、角色、偏好 | data/users.db | core/users |
| 用户会话 | data/users.db | core/sessions |
| 超管会话、一次性票据 | data/admins.db | core/auth/admin_sessions |
| 超管凭据 | superadmin.vault（PBKDF2 单向哈希）；superadmin.key 仅旧版兼容 | core/auth/vault |
| data_registry | data/users.db | core/modules |
| 平台设置、访问统计 | data/logs.db | core/settings、core/admin |
| 平台日志 | data/journal.db | core/logging |
| 天枢问卦 | modules/tianshu/data/tianshu.db | 仅 modules/tianshu（管理端只读查询走注册视图） |
| 天游对局、金币账本、道具与库存 | modules/tianyou/data/tianyou.db | 仅 modules/tianyou（管理端只读查询走注册视图） |
| AI 调用与额度 | data/ai.db | 仅 core.ai（无对外路由；天枢网关只转发结果） |
| 公网、ESA、审计 | core/network/data/network.db | core/network |
| 证书文件 | runtime/tls | core/network/providers/tls |
| 证书解析缓存 | runtime/cert_sources | core/network/providers/tls |
| 原始证书包 | 140证书 | 原始压缩包只读；自动续期只更新 letsencrypt.pem（证书链），私钥仅写 runtime/tls/key.pem；导入同名文件自动改名，不覆盖原件；手动删除当前证书时同源文件会移动到 runtime/tls/archive 备份 |

迁移规则：旧位置数据库只在目标不存在时复制；旧 `settings.network` /
`settings.esa_cache` 只在首次读取时迁移到 network.db，
之后旧键只读、不双写。

## 7. 模块 manifest 规范

```json
{
  "id": "tianshu",
  "name": "天枢",
  "version": "1.0.0",
  "description": "模块说明",
  "entry": "/m/tianshu/",
  "api_prefix": "/api/v1/modules/tianshu",
  "legacy_api": ["/api/casts"],
  "permissions": ["user"],
  "clients": {
    "web": {"entry": "/m/tianshu/", "enabled": true},
    "app": {"entry": "/m/tianshu/", "enabled": true}
  },
  "data": {"db": "data/tianshu.db", "db_env": "MEIHUA_RECORD_DB", "schema_version": 1, "views": ["records"]},
  "admin_views": [{"id": "...", "slug": "...", "name": "...", "index": "一", "title": "...", "sub": "..."}],
  "min_app_version": "0.1.0"
}
```

约束：`id` 必须等于目录名（`_template` 除外）；清单损坏、目录缺失或模块 API
异常都只影响该模块，核心 `/`、`/me`、`/admin` 必须正常工作。
`data.db_env` 可选，仅用于自动化测试用环境变量覆盖模块数据库路径；生产环境
仍以 `data.db` 相对路径为准。
`status=disabled/deleted/reserved` 或 `clients.web.enabled=false` 的模块不会
进入运行清单，`/m/<id>/` 与模块 API 同时返回 404；`permissions` 用于
`/api/v1/modules` 的按角色过滤，游客预览时以 `locked=true` 标记需登录模块。

App API 契约见 `docs/app-api.md`。`/api/v1/modules/tianshu/cast` 是服务端起卦入口，
H5 已切换到该接口；旧 `/api/casts` 读取保留，`POST` 写入已下线并返回 410。
两者共用 `engine.build_values()`，保证记录与卦象推导一致。

模块可选实现账号注销钩子：

```python
def purge_user_data(user_id: int) -> dict:
    """删除本模块属于该用户的数据，返回统计。"""
```

核心在账号注销时通过 `module_registry.purge_user_data()` 调用该钩子，不直接读写
模块数据库；未实现钩子的模块会被标记为 skipped。钩子失败不会阻塞账号注销，
失败模块会写入平台日志并在注销响应中返回 `cleanup_failures`，供后续处理。

## 8. 公网与网关子系统

| 文件 | 职责 |
|---|---|
| public_access.py | 公网配置读取/校验/保存、local/public 模式、公网 URL、监听判定、证书状态 |
| gateway.py | GatewayProvider 接口与注册表、入口判定、Provider 状态聚合 |
| providers/tls.py | 证书扫描、候选、导入、自签名、指纹、到期、域名匹配；不返回私钥 |
| providers/cert_renew.py | lego、DNS-01/HTTP-01、DPAPI、计划任务、续期日志 |
| providers/esa.py | ESA PurgeCaches、配额、站点 ID；AccessKey 复用证书模块 |
| firewall.py | 当前服务端口放行计划，默认 dry-run，审计 |
| dns_tls.py | DNS、公网 IP、端口连通、证书到期、连通测试 |
| store.py | network.db 读写与旧配置一次性迁移、审计 |
| admin/*.html | 七个只读管理视图（public/gateway/tls/cert/esa/firewall/dns） |

规则：GatewayProvider 统一实现 `status/validate/apply/reload/rollback`；TLS、证书续期与
ESA 作为网络 Provider 由管理器调用。网关不拼接任意 shell 命令；证书私钥与
AccessKey 永不出现在网页响应或日志中。

## 9. 本机综合管理器

- `manager_gui.py` 是兼容启动器，加载 `manager/app.py`。
- 启动顺序：`ensure_admin_login()` → 主窗口；未通过直接退出，不加载任何页签。
  - 首次运行：强制设置超管用户名与密码；
  - 已有账户：弹出登录框列出超管账户，选择账户并输入密码；
  - 旧版凭证无法读取：提示并允许重建，旧文件自动备份为 `.legacy-*`。
- 保留八个页签与全部能力：总览、运行模式、部署与账户、网络与公网、证书、
  本地环境、日志、模块管理。
- 功能实现放在 `manager/modules/`，每个功能一个文件；页签只做界面装配与调用。
- 「一键启动 / 部署」必须先在对话框中选择本地部署或公网部署：
  - 本地部署：校验端口与必需文件，仅启动本机服务，不开放公网；
  - 公网部署：校验公网地址、端口、协议与证书，保存配置后部署并注册任务。
- 关闭窗口固定 `hide_to_tray()`，不结束进程；只有托盘右键“彻底退出”
  才调用 `process_control.terminate_all()` 结束进程树与两个计划任务。
- 管理器直接 import core；网页后台不提供任何网络配置写入接口。
- 网络/证书/ESA/防火墙逻辑来自 `core/network`，页签文件禁止复制实现。
- 顶部「打开管理端」先复核超管密码，再生成一次性票据交给本机浏览器。

## 10. 功能定位表

| 功能 | 路由 | 代码文件 | API | 数据 | 管理视图 | 可卸载 |
|---|---|---|---|---|---|---|
| 登录界面 | `/`、`/login` | core/portal/* | `/api/auth/*` | data/users.db | — | 否 |
| 个人中心 | `/me` | core/personal/* | `/api/auth/me`、`/api/v1/me/*` | data/users.db | — | 否 |
| 合规页面 | `/privacy`、`/terms`、`/support` | core/portal/legal/* | — | — | — | 否 |
| 管理端 | `/admin` | core/admin/* | `/api/admin/*`、`/api/v1/admin/query` | data/* | 管理端 | 否 |
| 公网/网关 | `/admin/network/*` | core/network/* | `/api/admin/network*` | network.db | 7 个只读视图 | 否 |
| 本机管理器 | — | manager/*、manager_gui.py | 本地直调 core | network.db、data/admins.db | 8 个页签 | 否 |
| 天枢 | `/m/tianshu/` | modules/tianshu/* | `/api/casts`（GET 读取，POST 已下线）、`/api/ai/*` 与 `/api/prompt-template`（已下线 410）、`/api/v1/modules/tianshu/cast`、`/api/admin/records`、`/api/v1/modules/tianshu/*`（含 AI 网关） | tianshu.db | 5 个天枢视图 | 是 |
| 天游 | `/m/tianyou/` | modules/tianyou/*（含 games/<id>/ 子游戏模块） | `/api/v1/modules/tianyou/*`（大厅、对局、钱包、流水、道具、兑换） | tianyou.db | 1 个天游视图 + 中枢模块控制 | 是 |
| 新模块模板 | — | modules/_template/* | — | 模块自建 | 模块清单 | 是（模板保留） |

## 11. 新增/删除/重命名模块与目录

新增：

1. 复制 `modules/_template` 为 `modules/<id>`，修改 `module.json` 的 id/name。
2. 在 PROJECT_GUIDE 的 project-index 增加 entry（route、path、api_prefix、
   data_path、admin_views、removable、status）。
3. 更新目录树、路由表、数据归属表、功能定位表。
4. 运行 `python tools/check_project_index.py`。

删除：先禁用并备份数据 → 删除路由/API/导航/静态入口 → 删除目录与数据 →
删除 entry 及引用 → 搜索残留 import/硬编码路径 → 运行校验脚本。

重命名/移动：更新 entry 的 path/route/api_prefix/data_path/admin_views →
更新所有引用 → 运行校验脚本。

## 12. 新增 Provider 流程

1. 在 `core/network/providers/` 新建实现文件，只包装一种外部能力。
2. 在 `core/network/gateway.py` 定义适配类并 `register()`。
3. 若需要配置，键写入 `network.db`（经 store.py），禁止自行打开 logs.db。
4. 若需要管理视图，在 `core/network/admin/` 增加只读页面，并在
   `core/network/manifest.json` 注册。
5. 在 PROJECT_GUIDE 增加 entry，运行校验脚本。

## 13. 通用查询规则

`GET /api/v1/admin/query?module=<m>&view=<v>&page=1&page_size=20&order=desc&fields=...&from=...&to=...`

- 仅管理员；只读；分页；只允许注册视图与白名单字段。
- 禁止原始 SQL、任意表名、任意列名；未知视图/字段/过滤器直接 400。
- 每次查询写入平台日志；敏感字段（密码、Key、私钥、验证码）不进入视图。
- 模块视图来自 `core/admin/query.py` 的 `VIEWS` / `MODULE_VIEWS`。

## 14. 编码约定、测试与回滚

- 每个文件顶部写职责；公共函数写 docstring；注释中文、变量与函数名英文。
- 路径统一来自 `core/config.py`，禁止硬编码绝对路径。
- 单文件职责单一；新增子系统必须有测试。
- 测试命令：
  - `python -m compileall -q .`（排除第三方目录）
  - `python tools/check_project_index.py`
  - `python tools/selftest_phase1.py`（临时库、临时端口，不碰真实数据）
- 回滚：停止服务 → 还原 `_backup/phase1-<时间戳>/` 中的数据库、runtime 配置
  与旧 .py/.html → 删除新增目录 → 重新启动。

## 15. 敏感资产清单

| 资产 | 位置 | 规则 |
|---|---|---|
| 超管凭证库 | superadmin.vault（仅用户名、盐与单向哈希） | 不输出、不记录、不复制 |
| 旧版本机密钥 | superadmin.key / *.legacy-* | 仅迁移兼容，可安全删除 |
| 证书私钥 | runtime/tls/key.pem | 接口不返回 |
| 证书解析缓存 | runtime/cert_sources | 不对外暴露 |
| 原始证书包 | 140证书/ | 原始压缩包只读；自动续期只更新 letsencrypt.pem（证书链），私钥仅保留 runtime/tls/key.pem；导入同名文件自动改名，不覆盖原件；删除当前证书时同源文件备份后移动 |
| 续期配置 | runtime/cert_renew.json | AccessKey 使用 DPAPI，不显示 |
| lego | runtime/tools/lego.exe | 不修改；不自动下载，缺失时手动放置 |
| 用户密码副本 | data/users.db.password_enc | 仅 Windows DPAPI 本机可逆；网页管理端永不返回；见 core/users/store.py 文件头备注 |

## 16. 变更审查与质量保底

每次结构、数据、路由或公网能力变更，按以下顺序执行，全部通过才算完成：

1. `python -m compileall -q core modules manager tools`：语法与导入基线。
2. `python tools/check_project_index.py`：索引、路由、视图、Provider 文件一致。
3. `python tools/selftest_phase1.py`：临时数据库 + 临时端口回归，不碰真实数据。
4. 真实数据 HTTPS 冒烟（可选，本机）：`python server.py` 后检查 `/`、`/me`、
   `/admin`、`/m/tianshu/`、`/api/health`。
5. Node `--check` 检查内联脚本；涉及页面交互时补浏览器验证。

保底规则：

- 修改数据库或迁移数据前，先复制到 `_backup/phase1-<时间戳>/`。
- 网络配置只写 `network.db`；旧 `settings.network/esa_cache` 只读回退。
- 任何失败都能回滚：数据库与 runtime 配置有 `_backup`；模块卸载前整目录
  备份到 `_backup/modules-uninstalled/`。
- 敏感字段（API Key、AccessKey、私钥、超管凭证、密码明文）不得进入网页响应、
  日志或审计记录；新增接口必须走统一查询或专用只读接口。
- 模块禁用/删除必须同时影响清单、`/m/<id>/` 与模块 API，不能只隐藏卡片。

## project-index

```json
{
  "version": 1,
  "updated_at": "2026-11-22",
  "entries": [
    {"id": "core.portal", "name": "登录界面", "type": "core", "route": "/", "path": "core/portal", "api_prefix": "/api/auth", "data_path": "data/users.db", "admin_views": [], "removable": false, "status": "active", "description": "独立登录界面（/ 与 /login）、注册与登录 API"},
    {"id": "core.portal.legal", "name": "合规页面", "type": "core", "route": "/privacy", "path": "core/portal/legal", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "隐私政策、服务条款、帮助与支持"},
    {"id": "core.appconfig", "name": "App 配置", "type": "core", "route": "/api/v1/app/config", "path": "core/appconfig.py", "api_prefix": "/api/v1/app", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "App 最低版本、升级地址、深链、推送状态与合规入口"},
    {"id": "core.openapi", "name": "OpenAPI 描述", "type": "core", "route": "/api/v1/openapi.json", "path": "core/openapi.py", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "OpenAPI 3.1：v1 全量路径、参数与错误响应"},
    {"id": "core.notify", "name": "推送通知", "type": "core", "route": "", "path": "core/notify", "api_prefix": "/api/v1/me/push", "data_path": "data/users.db", "admin_views": [], "removable": false, "status": "active", "description": "APNs/FCM 设备令牌登记、离线队列与 relay 投递"},
    {"id": "core.personal", "name": "个人中心", "type": "core", "route": "/me", "path": "core/personal", "api_prefix": "/api/v1/me", "data_path": "data/users.db", "admin_views": [], "removable": false, "status": "active", "description": "账号、改密、偏好、注销与已启用模块"},
    {"id": "core.admin", "name": "管理端", "type": "core", "route": "/admin", "path": "core/admin", "api_prefix": "/api/admin", "data_path": "data/admins.db", "admin_views": ["overview", "deploy"], "removable": false, "status": "active", "description": "管理壳与只读网络视图，仅限本机票据进入"},
    {"id": "core.network", "name": "公网与网关", "type": "core-subsystem", "route": "/admin/network/*", "path": "core/network", "api_prefix": "/api/admin/network", "data_path": "core/network/data/network.db", "admin_views": ["public", "gateway", "tls", "cert", "esa", "firewall", "dns"], "removable": false, "status": "active", "description": "公网配置、网关与 Provider 聚合"},
    {"id": "core.network.public", "name": "公网配置", "type": "provider", "route": "", "path": "core/network/public_access.py", "api_prefix": "", "data_path": "core/network/data/network.db", "admin_views": ["public"], "removable": false, "status": "active", "description": "公网配置读取/校验/保存与监听判定；端口写入 config.PORT"},
    {"id": "core.network.gateway", "name": "网关注册表", "type": "provider", "route": "", "path": "core/network/gateway.py", "api_prefix": "", "data_path": "", "admin_views": ["gateway"], "removable": false, "status": "active", "description": "GatewayProvider 接口与 Provider 状态聚合，入口固定 Python 直连"},
    {"id": "core.network.tls", "name": "TLS Provider", "type": "provider", "route": "", "path": "core/network/providers/tls.py", "api_prefix": "", "data_path": "runtime/tls", "admin_views": ["tls"], "removable": false, "status": "active", "description": "证书扫描、导入、自签名与热更新"},
    {"id": "core.network.cert_renew", "name": "证书续期 Provider", "type": "provider", "route": "", "path": "core/network/providers/cert_renew.py", "api_prefix": "", "data_path": "runtime/cert_renew.json", "admin_views": ["cert"], "removable": false, "status": "active", "description": "lego + DNS-01/HTTP-01"},
    {"id": "core.network.esa", "name": "ESA Provider", "type": "provider", "route": "", "path": "core/network/providers/esa.py", "api_prefix": "", "data_path": "core/network/data/network.db", "admin_views": ["esa"], "removable": false, "status": "active", "description": "ESA PurgeCaches 与配额"},
    {"id": "core.network.firewall", "name": "防火墙", "type": "provider", "route": "", "path": "core/network/firewall.py", "api_prefix": "", "data_path": "core/network/data/network.db", "admin_views": ["firewall"], "removable": false, "status": "active", "description": "端口放行计划，默认 dry-run"},
    {"id": "core.network.dns", "name": "DNS/TLS 检查", "type": "provider", "route": "", "path": "core/network/dns_tls.py", "api_prefix": "", "data_path": "", "admin_views": ["dns"], "removable": false, "status": "active", "description": "DNS、公网 IP、端口与证书检查"},
    {"id": "core.runtime.process", "name": "进程控制", "type": "core", "route": "", "path": "core/runtime/process_control.py", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "结束项目进程树与两个计划任务，并清理旧 Nginx 残留"},
    {"id": "core.runtime.tray", "name": "托盘", "type": "core", "route": "", "path": "core/runtime/tray.py", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "托盘图标与彻底退出菜单"},
    {"id": "core.runtime.monitor", "name": "服务监控台", "type": "core", "route": "", "path": "core/runtime/monitor.py", "api_prefix": "", "data_path": "data/logs.db", "admin_views": [], "removable": false, "status": "active", "description": "独立监控台"},
    {"id": "core.runtime.service_entry", "name": "服务入口", "type": "core", "route": "", "path": "core/runtime/service_entry.py", "api_prefix": "", "data_path": "runtime/service_config.json", "admin_views": [], "removable": false, "status": "active", "description": "计划任务启动与日志轮转"},
    {"id": "core.deploy", "name": "一键部署", "type": "core", "route": "", "path": "core/deploy/deploy.py", "api_prefix": "", "data_path": "runtime/service_config.json", "admin_views": [], "removable": false, "status": "active", "description": "环境检查、账户、公网、计划任务"},
    {"id": "manager.client", "name": "综合管理器", "type": "client", "route": "", "path": "manager", "api_prefix": "", "data_path": "core/network/data/network.db", "admin_views": ["overview", "mode", "deploy", "network", "cert", "env", "logs", "modules"], "removable": false, "status": "active", "description": "服务器本机可信客户端，八页签，功能拆分在 manager/modules"},
    {"id": "manager.admin_account", "name": "超管账户门禁", "type": "client", "route": "", "path": "manager/modules/admin_account.py", "api_prefix": "", "data_path": "superadmin.vault", "admin_views": [], "removable": false, "status": "active", "description": "首次设置，或列出已有超管账户并校验密码"},
    {"id": "manager.admin_console", "name": "管理端入口", "type": "client", "route": "", "path": "manager/modules/admin_console.py", "api_prefix": "", "data_path": "data/admins.db", "admin_views": [], "removable": false, "status": "active", "description": "校验密码后生成一次性票据打开网页管理端"},
    {"id": "manager.server_control", "name": "服务控制", "type": "client", "route": "", "path": "manager/modules/server_control.py", "api_prefix": "", "data_path": "runtime", "admin_views": [], "removable": false, "status": "active", "description": "服务启动/停止/重启/状态快照"},
    {"id": "manager.local_deploy", "name": "本地部署", "type": "client", "route": "", "path": "manager/modules/local_deploy.py", "api_prefix": "", "data_path": "core/network/data/network.db", "admin_views": [], "removable": false, "status": "active", "description": "仅本机监听的本地部署与校验"},
    {"id": "manager.public_deploy", "name": "公网部署", "type": "client", "route": "", "path": "manager/modules/public_deploy.py", "api_prefix": "", "data_path": "core/network/data/network.db", "admin_views": [], "removable": false, "status": "active", "description": "公网信息校验、证书准备、部署与任务注册"},
    {"id": "manager.deploy_choice", "name": "部署方式选择", "type": "client", "route": "", "path": "manager/modules/deploy_choice.py", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "一键启动后选择本地或公网部署"},
    {"id": "manager.module_registry", "name": "模块管理清单", "type": "client", "route": "", "path": "manager/modules/module_registry.py", "api_prefix": "", "data_path": "data/users.db", "admin_views": [], "removable": false, "status": "active", "description": "管理器模块与业务模块清单聚合"},
    {"id": "core.auth.admin_sessions", "name": "超管会话", "type": "core", "route": "", "path": "core/auth/admin_sessions.py", "api_prefix": "", "data_path": "data/admins.db", "admin_views": [], "removable": false, "status": "active", "description": "超管会话与一次性票据，独立于用户库"},
    {"id": "data.admins", "name": "超管会话库", "type": "data", "route": "", "path": "data/admins.db", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "超管会话与一次性票据"},
    {"id": "core.ai", "name": "内部 AI 模块", "type": "core", "route": "", "path": "core/ai", "api_prefix": "", "data_path": "data/ai.db", "admin_views": [], "removable": false, "status": "active", "description": "统一 AI 提交、额度、提示词与用量；无任何对外路由，仅业务模块内部调用"},
    {"id": "modules.tianshu", "name": "天枢", "type": "module", "route": "/m/tianshu/", "path": "modules/tianshu", "api_prefix": "/api/v1/modules/tianshu", "data_path": "modules/tianshu/data/tianshu.db", "admin_views": ["tianshu-overview", "tianshu-logs", "tianshu-llm", "tianshu-network", "tianshu-users"], "removable": true, "status": "active", "description": "起卦、/cast、问卦历史；AI 解卦委托内部 core.ai 模块"},
    {"id": "modules.tianyou", "name": "天游", "type": "module", "route": "/m/tianyou/", "path": "modules/tianyou", "api_prefix": "/api/v1/modules/tianyou", "data_path": "modules/tianyou/data/tianyou.db", "admin_views": ["tianyou-overview"], "removable": true, "status": "active", "description": "游戏大厅、猜数字、记忆翻牌、金币与虚拟道具兑换"},
    {"id": "modules.template", "name": "模块模板", "type": "module", "route": "", "path": "modules/_template", "api_prefix": "/api/v1/modules/demo", "data_path": "modules/_template/data", "admin_views": ["demo-overview"], "removable": true, "status": "reserved", "description": "新模块模板，不参与运行时扫描"},
    {"id": "docs.app_api", "name": "App API 契约", "type": "docs", "route": "", "path": "docs/app-api.md", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "iOS/Android 客户端认证、起卦、记录、推送、深链与错误码契约"},
    {"id": "clients.android", "name": "Android 客户端", "type": "client", "route": "", "path": "clients/android", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "Kotlin + Compose：登录、起卦、离线缓存、FCM 与深链"},
    {"id": "clients.ios", "name": "iOS 客户端（保留）", "type": "client", "route": "", "path": "clients/ios", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "SwiftUI 工程保留，暂缓开发；共用同一 API 契约"},
    {"id": "clients.ios.configure", "name": "iOS 配置脚本", "type": "client", "route": "", "path": "clients/ios/scripts/configure.py", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "一键写入域名、Bundle ID、Team ID 与深链 scheme"},
    {"id": "tools.push_relay", "name": "推送 relay", "type": "tool", "route": "", "path": "tools/push_relay.py", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "APNs + FCM 转发服务，HMAC 校验与干跑模式"},
    {"id": "ops.update", "name": "一键更新", "type": "tool", "route": "", "path": "更新并重启.bat", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "服务器双击执行 git pull 并重启 TianshuWeb"},
    {"id": "data.users", "name": "用户库", "type": "data", "route": "", "path": "data/users.db", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "用户、用户会话、偏好、data_registry"},
    {"id": "data.logs", "name": "平台库", "type": "data", "route": "", "path": "data/logs.db", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "设置与访问统计"},
    {"id": "data.journal", "name": "日志库", "type": "data", "route": "", "path": "data/journal.db", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "平台运行日志"},
    {"id": "core.network.data", "name": "网关配置库", "type": "data", "route": "", "path": "core/network/data", "api_prefix": "", "data_path": "core/network/data/network.db", "admin_views": [], "removable": false, "status": "active", "description": "公网、ESA 与审计"},
    {"id": "asset.nginx", "name": "Nginx 程序（已移除）", "type": "asset", "route": "", "path": "nginx", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "deleted", "description": "平台已取消 Nginx，目录已移入 _backup 备份"},
    {"id": "asset.cert_source", "name": "原始证书包", "type": "asset", "route": "", "path": "140证书", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "只读证书压缩包"},
    {"id": "asset.runtime_tls", "name": "TLS 运行目录", "type": "asset", "route": "", "path": "runtime/tls", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "cert.pem / key.pem / cert.json"},
    {"id": "asset.runtime_cert_sources", "name": "证书解析缓存", "type": "asset", "route": "", "path": "runtime/cert_sources", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "从证书包解析出的文件"},
    {"id": "asset.lego", "name": "lego", "type": "tool", "route": "", "path": "runtime/tools/lego.exe", "api_prefix": "", "data_path": "", "admin_views": [], "removable": false, "status": "active", "description": "证书续期工具"}
  ]
}
```
