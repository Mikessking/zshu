# 天枢 iOS 客户端（SwiftUI）

原生 SwiftUI 工程源码，对接同一套 `/api/v1` 后端，与 H5 共用账号、数据与会话。

## 1. 构建环境

- macOS + Xcode 15 或更高版本
- [XcodeGen](https://github.com/yonaskolb/XcodeGen)：`brew install xcodegen`
- Apple Developer 账号（真机、推送、Universal Links 必需）

```bash
cd clients/ios
xcodegen generate
open Zshu.xcodeproj
```

工程生成后，在 Xcode 的 Signing & Capabilities 中确认：
`Push Notifications`、`Associated Domains`、`Background Modes → Remote notifications`。

拿到正式域名与 Apple 信息后，优先用脚本一次写入，避免手工改多处：

```bash
python clients/ios/scripts/configure.py \
  --domain app.example.com \
  --bundle-id com.yourcompany.zshu \
  --team-id ABCDE12345 \
  --dry-run
```

确认输出无误后去掉 `--dry-run` 执行；脚本会同步更新 Info.plist、entitlements、
project.yml 与 Keychain service 标识。

> 当前开发机是 Windows，无法执行 Xcode 构建；源码按 iOS 16+ / Swift 5.9 编写，
> 首次在 Mac 上打开时如遇到签名或能力缺失，按上面的清单补齐即可。

### 云端 Mac / CI 编译

工程自带一个跨平台脚本，在云端 Mac 上直接做模拟器编译验证：

```bash
python3 clients/ios/scripts/build_simulator.py --dry-run   # 先看将执行的命令
python3 clients/ios/scripts/build_simulator.py
```

它只做 `xcodegen generate` + `xcodebuild` 模拟器编译，不签名、不打包。
云端 Mac 无法访问内网后端，因此只能验证编译；登录、同步、推送需要等后端可达后再联调。

需要 TestFlight 或真机包时，在云端 Mac 上执行归档（证书与 Team ID 需已配置）：

```bash
xcodebuild -project Zshu.xcodeproj -scheme Zshu -configuration Release \
  -destination 'generic/platform=iOS' -archivePath build/Zshu.xcarchive \
  -allowProvisioningUpdates archive
```

## 2. 必须替换的占位值

| 位置 | 占位值 | 改为 |
|---|---|---|
| `Zshu/Info.plist` → `ZshuBaseURL` | `https://example.com` | 你的 HTTPS 域名 |
| `Zshu/Info.plist` → `ZshuUniversalLinkHost` | `example.com` | Universal Links 域名（不带协议） |
| `Zshu/Info.plist` → `CFBundleURLSchemes` | `zshu` | 你的自定义 scheme（保持与服务端一致） |
| `Zshu/Zshu.entitlements` → `applinks:` | `applinks:example.com` | 同上域名 |
| `Zshu/Zshu.entitlements` → `aps-environment` | `development` | 上架时改为 `production` |
| `project.yml` / `KeychainStore.swift` | `com.example.zshu` | 你的 Bundle ID（两处保持一致） |
| 服务端 `ZSHU_IOS_APP_ID` | 未设置 | `TeamID.BundleID`，供 AASA 校验 |

## 3. 已按你的设置写入的数值

| 配置 | 值 | 作用 |
|---|---|---|
| `AppConfig.cacheTTL` | 7 天 | 离线缓存有效期；超过后自动删除本地文件，避免展示过期数据 |
| `AppConfig.maxCachedRecords` | 200 条 | 本地最多保留的问卦记录数，超出按时间倒序丢弃最旧记录 |
| `AppConfig.maxCacheBytes` | 20MB | 单个用户缓存文件上限；写盘前连续剔除最旧记录直到不超限 |
| `AppConfig.pageSize` | 20 条 | 预留的在线分页大小（当前记录页使用增量同步） |
| `AppConfig.syncLimit` | 200 条 | 每次增量同步最多拉取的变更数；服务端上限 500 |

修改位置集中在 `Zshu/AppConfig.swift`，无需改动业务代码。

## 4. 服务端需要配合的设置

| 环境变量 | 作用 |
|---|---|
| `ZSHU_DEEP_LINK_SCHEME` | 自定义 scheme，默认 `zshu`；需与 App 的 URL Types 一致 |
| `ZSHU_UNIVERSAL_LINK_HOST` | Universal Links 域名；未设置时 `/api/v1/app/config` 返回空字符串 |
| `ZSHU_IOS_APP_ID` | AASA 中的 `TeamID.BundleID`；未设置时 `.well-known` 返回空 details |
| `ZSHU_ANDROID_PACKAGE` / `ZSHU_ANDROID_SHA256` | Android App Links 校验；仅 Android 客户端需要 |
| `ZSHU_PUSH_RELAY_URL` | 推送 relay 地址；留空时设备令牌仍可登记，消息只入队不发送 |
| `ZSHU_PUSH_RELAY_SECRET` | 与 relay 共享的 HMAC-SHA256 密钥 |
| `ZSHU_PUSH_INTERVAL` | 后台投递轮询间隔，默认 30 秒 |
| `ZSHU_PUSH_MAX_ATTEMPTS` | 单条消息最大尝试次数，默认 5 |

服务端会公开：

- `GET /api/v1/openapi.json`：完整接口描述
- `GET /.well-known/apple-app-site-association`：Universal Links 校验文件
- `GET /api/v1/app/config`：最低版本、深链、推送可用状态

## 5. 推送 relay 契约

平台标准库无法完成 APNs 的 HTTP/2 + ES256 与 FCM 的 OAuth2/RS256 签名，
因此真实发送交给 relay（可部署在任意支持 HTTPS 的服务器）。平台向 relay 发送：

```http
POST <ZSHU_PUSH_RELAY_URL>
Content-Type: application/json
X-Zshu-Signature: sha256=<hex>

{
  "provider": "apns",
  "token": "<设备令牌>",
  "platform": "ios",
  "device_id": "<设备标识>",
  "title": "标题",
  "body": "内容",
  "data": { "deep_link": "zshu://history" }
}
```

relay 校验 HMAC 后调用 APNs/FCM；失败返回非 2xx，平台会按 `ZSHU_PUSH_MAX_ATTEMPTS` 重试。

## 6. 深链

- 自定义 scheme：`zshu://cast`、`zshu://history`、`zshu://me`
- Universal Links：`https://<你的域名>/m/tianshu/`、`/m/tianshu/history`、`/me`

`DeepLinkRouter` 解析后切换到对应页签；登录页与个人中心复用 `AppRoute.profile`。

## 7. 离线与同步

1. 启动恢复登录后，`HistoryView` 先读本地缓存并立即展示。
2. 再调用 `GET /api/v1/modules/tianshu/casts/sync?since=<lastSync>`。
3. 服务端返回 `casts`（新增/更新）、`deleted`（删除的 ID）、`server_time`（下次游标）。
4. 客户端合并、按 200 条截断、超 20MB 剔除最旧，再原子写盘。
5. 断网时保留缓存并显示“当前显示离线缓存”，恢复网络后下拉刷新。

Token 只存 Keychain；离线缓存不含密码与 Token。
