# 天枢 Android 客户端（Kotlin + Jetpack Compose）

与 H5、iOS 共用同一套 `/api/v1` 后端、账号与数据；当前优先开发 Android，
iOS 工程保留在 `clients/ios`，接口契约不变。

## 1. 环境

- Android Studio Ladybug 或更新版本
- JDK 17
- Android SDK 35（compileSdk / targetSdk 35，minSdk 26）

在 Android Studio 中直接打开 `clients/android`，等待 Gradle 同步完成即可。
仓库已带 Gradle Wrapper（8.9），首次构建会自动下载 Gradle：

```powershell
cd clients/android
.\gradlew.bat :app:assembleDebug
```

macOS / Linux：

```bash
cd clients/android
chmod +x gradlew
./gradlew :app:assembleDebug
```

> 当前开发机是 Windows 内网机密机，没有 JDK/Android SDK，因此工程未在本机编译；
> 请在允许联网的开发机或云端构建环境执行首次构建。

## 2. 必填配置

全部在 `clients/android/gradle.properties`：

| 配置 | 当前值 | 说明 |
|---|---|---|
| `ZSHU_API_BASE_URL` | `https://www.tansx.xyz` | 手机能访问的 HTTPS 后端地址；不能填 `127.0.0.1` |
| `ZSHU_ANDROID_APPLICATION_ID` | `com.example.zshu` | Android 包名；需与服务端 `ZSHU_ANDROID_PACKAGE` 一致 |
| `ZSHU_DEEP_LINK_SCHEME` | `zshu` | 自定义深链 scheme |
| `ZSHU_LINK_HOST` | `www.tansx.xyz` | App Links 域名，需与服务端 `ZSHU_UNIVERSAL_LINK_HOST` 一致 |
| `ZSHU_CACHE_DAYS` | `7` | 离线缓存有效期（天） |
| `ZSHU_CACHE_RECORDS` | `200` | 本地最多保留记录数 |
| `ZSHU_CACHE_BYTES` | `20971520` | 缓存文件上限（20MB） |

修改后重新同步 Gradle。`AppConfig.kt` 会从 `BuildConfig` 读取这些值。

## 3. Firebase / FCM 推送

1. Firebase 控制台 → 项目设置 → 添加 Android 应用，包名填 `ZSHU_ANDROID_APPLICATION_ID`。
2. 下载 `google-services.json`，放到 `clients/android/app/google-services.json`。
3. 工程检测到该文件后会自动应用 Google Services 插件；没有它也能编译和登录，
   只是不会注册 FCM 令牌。

服务端 relay 需要 Firebase 服务账号 JSON（项目设置 → 服务账号 → 生成新的私钥），
配置为 `FCM_SERVICE_ACCOUNT`。这两份 JSON 都不要提交到 Git。

## 4. App Links 校验

服务端需要设置：

```env
ZSHU_ANDROID_PACKAGE=com.example.zshu
ZSHU_ANDROID_SHA256=AA:BB:...:FF
```

指纹获取（调试包）：

```bash
keytool -list -v -keystore ~/.android/debug.keystore \
  -alias androiddebugkey -storepass android -keypass android
```

发布包用正式 keystore 的 SHA-256；多个指纹用逗号分隔。服务端会通过
`/.well-known/assetlinks.json` 公开校验文件。

## 5. 深链

- `zshu://cast`、`zshu://history`、`zshu://me`
- `https://www.tansx.xyz/m/tianshu/`
- `https://www.tansx.xyz/m/tianshu/history`
- `https://www.tansx.xyz/me`

`DeepLinkBus` 解析后切换到对应页签；推送点击也会携带 `deep_link` 跳转。

## 6. 离线缓存

1. 登录后先读 `filesDir/offline/records-<userId>.json` 并立即展示。
2. 调用 `/api/v1/modules/tianshu/casts/sync?since=<lastSync>`。
3. 合并 `casts`、应用 `deleted`、保存 `server_time` 为下次游标。
4. 超过 200 条或 20MB 时按时间倒序剔除最旧记录；7 天后整份缓存自动失效。

Token 保存在 `EncryptedSharedPreferences`，不进入离线缓存文件。

## 7. 登录会话

- Access Token 过期时，任意接口遇到 401 会自动用 Refresh Token 换新并重试一次。
- 多个请求同时 401 时只刷新一次，其余请求等待后直接重试。
- Refresh Token 也失效时清空本地令牌并回到登录页。
- 临时断网不会清空令牌，恢复网络后可继续重试。
- 登录和刷新接口本身不会触发二次刷新，避免循环。
