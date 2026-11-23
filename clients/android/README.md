# 天枢 Android 客户端（Kotlin + Jetpack Compose）

与 H5、iOS 共用同一套 `/api/v1` 后端、账号与数据；当前优先开发 Android，
iOS 工程保留在 `clients/ios`，接口契约不变。

## 1. 环境

- Android Studio（本机已装 2026.2.2.10）
- JDK 17（本机 `C:\Program Files\Microsoft\jdk-17.0.21.102-hotspot`，已写入 `JAVA_HOME`）
- Android SDK 35（本机 `D:\Android\Sdk`：Platform-Tools、Platform 35、Build-Tools 35.0.0 / 34.0.0、Emulator）
- 本机 `local.properties` 已写 `sdk.dir=D:\Android\Sdk`，该文件不进 Git

在 Android Studio 中直接打开 `clients/android`，等待 Gradle 同步完成即可。
首次打开时把 Gradle JDK 指向 17（Settings → Build, Execution, Deployment →
Build Tools → Gradle → Gradle JDK），不要用 Android Studio 自带的 JBR 25：
Gradle 8.9 不支持以 Java 25 运行。
仓库已带 Gradle Wrapper（8.9），首次构建会自动下载 Gradle。
`settings.gradle.kts` 把阿里云镜像放在官方源之前，镜像缺包时会自动回落到
`google()` / `mavenCentral()`，其他网络环境同样可用：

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

> 本机已完成首次构建：`app/build/outputs/apk/debug/app-debug.apk`，并通过 32 个单元测试。

## 2. 必填配置

全部在 `clients/android/gradle.properties`：

| 配置 | 当前值 | 说明 |
|---|---|---|
| `ZSHU_API_BASE_URL` | `https://www.tansx.xyz` | Release 使用的 HTTPS 后端地址 |
| `ZSHU_DEBUG_API_BASE_URL` | `http://127.0.0.1:8787` | Debug 默认地址，配合 `adb reverse`；模拟器可改 `http://10.0.2.2:8787` |
| `ZSHU_ANDROID_APPLICATION_ID` | `xyz.tansx.zshu` | 正式 applicationId；需与服务端 `ZSHU_ANDROID_PACKAGE` 一致 |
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

通知权限只在用户点击“开启推送”时申请，不在 App 启动时弹窗；拒绝后会提示，
并提供“去系统设置”入口。

## 4. App Links 校验

服务端需要设置：

```env
ZSHU_ANDROID_PACKAGE=xyz.tansx.zshu
ZSHU_ANDROID_SHA256=AA:BB:...:FF
```

指纹获取（调试包）：

```bash
keytool -list -v -keystore ~/.android/debug.keystore \
  -alias androiddebugkey -storepass android -keypass android
```

发布包用正式 keystore 的 SHA-256；多个指纹用逗号分隔。服务端会通过
`/.well-known/assetlinks.json` 公开校验文件。

真机连接后检查验证状态：

```bash
adb shell pm get-app-links xyz.tansx.zshu
adb shell pm verify-app-links --re-verify xyz.tansx.zshu
```

App Links 必须通过公网 HTTPS 才能被 Android 真正验证；本地 debug 只能测试
`zshu://` 自定义 scheme。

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

## 8. 推送令牌与退出

- 未登录时收到 FCM 令牌只保存在本地，不请求服务端。
- 登录成功或恢复登录后，自动把本地令牌上传到 `/api/v1/me/push/register`。
- 退出登录前先调用注销接口解绑当前设备，再清理 Token。
- 退出时同时删除该用户的离线缓存文件，换账号不会看到上一个账号的记录。
- FCM 令牌轮换时先更新本地，已登录则立即同步服务端。

## 9. 离线模式与错误提示

- 登录或恢复登录成功时缓存用户基本信息；断网启动时显示“离线模式”，仍可进入个人中心和历史缓存。
- 顶部离线提示提供“重试”，恢复网络后重新校验会话；会话确实失效才回登录页。
- 426 提示升级；403 提示权限或封禁；429 提示操作频繁；网络错误提示检查网络。
- 受服务端配置的更新地址存在时，426 会显示“去升级”按钮。

## 10. 本地调试（无需公网）

1. 在本机启动后端，确认 `http://127.0.0.1:8787/api/health` 正常。
2. 连接手机或模拟器后执行：

```bash
adb reverse tcp:8787 tcp:8787
```

3. Debug 包默认使用 `ZSHU_DEBUG_API_BASE_URL=http://127.0.0.1:8787`。
4. Debug 的 `network_security_config` 只允许 `127.0.0.1`、`localhost`、`10.0.2.2`
   明文访问；Release 仍强制 HTTPS，不受影响。
5. 模拟器不执行 `adb reverse` 时，把 `ZSHU_DEBUG_API_BASE_URL` 改成
   `http://10.0.2.2:8787`。
6. 本地只能测试 `zshu://` 深链；`https://` App Links 需要公网域名和校验文件。

## 11. 单元测试

```powershell
cd clients/android
.\gradlew.bat testDebugUnitTest
```

当前覆盖：

- `SessionRefresherTest`：并发 401 只刷新一次、已刷新跳过、刷新令牌缺失、刷新令牌被拒、断网保留令牌；
- `OfflineCacheTest`：删除墓碑、去重排序、200 条上限、7 天过期、按用户清理、AI 回答写回；
- `UiErrorTest`：426/403/429/网络错误/登录失败/注册冲突/会话过期的提示映射；
- `CastModelTest`：按服务端真实响应校验本卦/互卦/变卦/错卦/综卦、六爻、时间/起卦方式/`vals` 与 `record_id` 解析；
- `AccountModelsTest`：设备列表、偏好、单条记录与 App 配置解析；
- `ValidationTest`：用户名规则、密码规则、爻名、`vals` 解析与相对链接拼接；
- `ApiContractTest`：MockWebServer 校验注册、记录详情/删除、设备、偏好、配置与 AI 额度/解卦的路径、方法与请求体。

Compose 仪器测试（需连接模拟器或真机）：

```powershell
.\gradlew.bat connectedDebugAndroidTest
```

- `LoginScreenTest`：登录页渲染，以及“忘记密码？”进入账号找回页。

## 12. 账号与记录功能

- 记录页点击任意一条进入详情：卦名、时间、问题、六爻（由 `vals` 还原）、动爻与 AI 解卦文本。
- 起卦结果下方提供“AI 解卦”：显示每日剩余额度与冷却提示，生成中/失败状态可见；回答会自动写入服务端记录并同步本地缓存，同一卦不会重复扣额度。
- 详情页可删除单条记录，服务端删除成功后会同步清理本机离线缓存。
- 我的页提供：修改密码、登录设备、偏好设置、关于、注销账号、退出登录。
- 修改密码成功后服务端会作废旧会话，App 自动保存响应的新 Token，当前设备不掉线。
- 登录设备页可单独下线某台设备或“退出其他设备”，当前设备始终保留。
- 偏好设置支持主题（跟随系统/浅色/深色）、默认起卦方式与通知偏好；主题本地立即生效，服务端 `/me/preferences` 作为跨设备副本。
- 登录页提供“忘记密码？”与“没有账号？注册”入口；注册页校验用户名、密码一致性与条款勾选，注册成功后自动登录。
- 注销账号需输入当前密码与 `DELETE` 确认，成功后清空 Token、离线缓存和用户缓存并回到登录页。
- 关于页展示客户端版本、服务端最新版本与隐私政策/条款/支持链接。

## 13. 服务端依赖与遗留项

以下能力仍需服务端配置或运营材料才能完整启用；其中 AI 解卦客户端已实现，只差服务端 API Key。

| 项 | 依赖 | 接口 / 配置 |
|---|---|---|
| AI 解卦 | 服务端配置大模型 API Key | 客户端已完成：`GET /api/v1/modules/tianshu/ai/divination/quota`、`POST /api/v1/modules/tianshu/ai/divination`；未配置时返回 503 |
| App Links 校验 | 公网 HTTPS + 签名指纹 | 服务端 `ZSHU_ANDROID_PACKAGE`、`ZSHU_ANDROID_SHA256`；`/.well-known/assetlinks.json` |
| FCM 推送实测 | `google-services.json` + 服务端 FCM 服务账号 | 客户端 `clients/android/app/google-services.json`；服务端 `FCM_SERVICE_ACCOUNT` |
| Release 打包 | 正式 keystore | 签名配置已接入并构建通过；applicationId 已设为 `xyz.tansx.zshu`；本地 keystore 在 `clients/android/keystore/`，必须备份；需同步服务端 App Links / FCM |
| 应用图标 | 设计稿 | 已加入占位自适应图标（`res/mipmap-anydpi-v26`），可替换为正式素材 |

## 14. Release 签名与构建

签名参数从 `clients/android/keystore.properties` 读取，也可用同名环境变量或 `-P` 参数覆盖：

```properties
ZSHU_RELEASE_STORE_FILE=keystore/zshu-release.jks
ZSHU_RELEASE_STORE_PASSWORD=******
ZSHU_RELEASE_KEY_ALIAS=zshu
ZSHU_RELEASE_KEY_PASSWORD=******
```

首次配置可复制 `keystore.properties.example`。该文件与 `keystore/` 目录已加入 `.gitignore`，不会提交到仓库。

本机已生成一套 Release 密钥并完成签名构建：

```powershell
cd clients/android
.\gradlew.bat assembleRelease bundleRelease
```

产物：

- `app/build/outputs/apk/release/app-release.apk`
- `app/build/outputs/bundle/release/app-release.aab`

**请立即备份 `clients/android/keystore/zshu-release.jks` 与 `keystore.properties`。** 正式发布后一旦丢失密钥，将无法再向应用商店更新同一应用。

当前签名证书 SHA-256：

```text
1F:18:61:07:34:BD:4E:AB:50:61:0E:0D:3C:49:7E:40:91:CF:BE:F5:59:4A:99:03:63:2D:ED:5C:A5:9C:09:51
```

将上面的指纹与包名 `xyz.tansx.zshu` 写入服务端 `ZSHU_ANDROID_SHA256`、`ZSHU_ANDROID_PACKAGE` 后，App Links 才能在正式包上通过校验。Firebase 的 `google-services.json` 也需要使用同一个包名。
