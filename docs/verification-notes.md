# 验证附注

- 更新时间：2026-11-23
- 适用版本：本轮 P1/P2 审计修复后的代码
- 说明：本文件记录已完成的验证与**保留未执行**的测试，避免把未执行项误判为通过。

## 1. 已完成验证

- `python -m compileall -q core modules manager tools`：通过。
- `python tools/check_project_index.py`：通过（仅保留 `/api/admin` 与 `/api/admin/network`、`/api/v1/me` 与 `/api/v1/me/push` 两条父子命名空间警告）。
- Android：`gradlew :app:testDebugUnitTest` 通过。
- 本机 HTTP 冒烟：健康检查、登录页、个人中心跳转、管理端 403、天枢页面与 `common.js`、起卦、记录分页/同步/删除、临时账号注销及数据清理、管理员票据拒绝转发请求、公网 HTTP 认证接口 403、413、异步访问统计。
- 针对性验证：长 API Key 往返、刷新令牌 7/30 天、超管用户名注册拦截、推送原子领取/逐设备重试/失效令牌清理、证书私钥仅 runtime/tls、私钥 ACL、证书备份失败中止、管理端重配顺序、模块权限、同步游标、AI 用量。
- 最新启动日志：无 Traceback / ERROR。
- 天游模块：`python tools/selftest_phase1.py` 348/348 通过（含过期对局重复 start、request_id 冲突、幂等缓存与对局清理、子游戏启停与中枢模块控制回归）；H5 大厅、猜数字、记忆翻牌已在本地临时服务完成浏览器冒烟；Android `gradlew :app:testDebugUnitTest` 与 `:app:assembleDebug` 通过。

## 2. 保留未执行：HTTPS / 公网测试

**状态：待执行（本次明确跳过，不得标记为通过）。**

未执行原因：

- 当前部署为 `local` 模式，只监听 `127.0.0.1`。
- 开发用本机为内网机密机，按约定不进行公网连接、公网隧道或真实证书申请。

后续具备公网环境时，按以下清单执行：

1. 在综合管理器切换到公网模式，填写域名、端口与 HTTPS 证书，完成部署。
2. `curl.exe -I https://<域名>`：期望 200/302，响应包含 `Strict-Transport-Security`。
3. `curl.exe -I http://<域名>:<端口>`：期望 308 跳转到 HTTPS。
4. 登录后检查 `Set-Cookie`：`meihua_session` 必须包含 `Secure`、`HttpOnly`、`SameSite=Lax`。
5. 非本机 HTTP 请求 `/api/v1/me/sessions`：期望 403；HTTPS 无 Token：期望 401。
6. 非本机 HTTP 请求 `/admin`：期望 403；本机一次性票据可进入，转发请求不可消费票据。
7. 检查 `/.well-known/apple-app-site-association` 与 `/.well-known/assetlinks.json` 内容与 App 配置一致。
8. 检查证书自动续期、`runtime/tls/key.pem` ACL、证书热加载与旧证书备份。
9. 配置 APNs/FCM relay 后做一次真实推送，确认失效令牌会被删除、消息不会重复投递。

## 3. 其他待验证

- iOS：Windows 无 Swift/Xcode 环境，本轮只做静态契约检查；需在 macOS 上运行
  `python clients/ios/scripts/build_simulator.py` 完成编译验证。
- `TianshuWeb` 计划任务当前未注册，服务为本机直接拉起；需要开机自启时请在综合管理器重新部署。
- 本轮新增 `modules/tianshu/frontend/common.js`，提交/部署时必须一并包含。
- 天游模块（`modules/tianyou`）为纯新增模块：H5 页面、金币账本、猜数字与记忆翻牌已接入；
  Android 契约测试与 Debug 构建已通过，仍需在真机/模拟器完成一局并兑换；
  iOS 仅做静态契约检查，需在 macOS 上编译后再做同样验证。
- 天游数据文件 `modules/tianyou/data/tianyou.db` 首次访问自动创建；部署/备份时需包含该目录。
- 天游对局保留 30 天、操作幂等缓存保留 7 天；清理在每小时首次大厅/开始请求时低频触发。
- 天游子游戏启停状态保存在天游数据库 `game_settings`，不会修改 Git 中的清单文件；
  顶层天游模块启停仍沿用平台清单机制。
- 本地桌面/管理器冒烟时若 `TCL_LIBRARY`/`TK_LIBRARY` 指向不可用的运行时，Tk 会报
  `Can't find a usable init.tcl`；运行自测前清除这两个环境变量即可。
