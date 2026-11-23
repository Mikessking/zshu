import Foundation
import UIKit
import UserNotifications
import Combine

/// APNs 注册与通知展示；令牌上传到 /api/v1/me/push/register。
final class PushManager: NSObject, ObservableObject, UNUserNotificationCenterDelegate {
    static let shared = PushManager()

    @Published private(set) var authorized = false
    @Published private(set) var deviceToken: String?

    private let tokenKey = "push_device_token"
    private let defaults = UserDefaults.standard

    override init() {
        super.init()
        deviceToken = defaults.string(forKey: tokenKey)
    }

    func configure() {
        UNUserNotificationCenter.current().delegate = self
        Task { @MainActor in
            let settings = await UNUserNotificationCenter.current().notificationSettings()
            let status = settings.authorizationStatus
            let granted = status == .authorized || status == .provisional || status == .ephemeral
            self.authorized = granted
            // 已授权但系统令牌可能因重装/重启丢失，主动重新注册以触发 didRegister。
            if granted {
                UIApplication.shared.registerForRemoteNotifications()
            }
        }
    }

    func requestAuthorization() async {
        do {
            let granted = try await UNUserNotificationCenter.current()
                .requestAuthorization(options: [.alert, .badge, .sound])
            await MainActor.run { self.authorized = granted }
            if granted {
                await MainActor.run { UIApplication.shared.registerForRemoteNotifications() }
            }
        } catch {
            await MainActor.run { self.authorized = false }
        }
    }

    func didRegister(_ data: Data) {
        let token = data.map { String(format: "%02x", $0) }.joined()
        deviceToken = token
        // 先持久化；未登录时只保存，登录后由 syncStoredToken 补传。
        defaults.set(token, forKey: tokenKey)
        Task { await syncStoredToken() }
    }

    /// 登录成功或恢复登录后调用；本地有令牌且已登录时才上传。
    @discardableResult
    func syncStoredToken() async -> Bool {
        guard let token = storedToken, KeychainStore.load("access_token") != nil else {
            return false
        }
        let deviceId = await MainActor.run {
            UIDevice.current.identifierForVendor?.uuidString ?? ""
        }
        do {
            try await APIClient.shared.registerPush(token: token, deviceId: deviceId)
            return true
        } catch {
            return false
        }
    }

    /// 退出登录前调用，解除服务端设备绑定；令牌保留在本地，下次登录可重新登记。
    func unregister() async {
        guard let token = storedToken else { return }
        try? await APIClient.shared.unregisterPush(token: token)
    }

    func didFail(_ error: Error) {
        // 用户拒绝授权或网络不可用时静默失败，不阻塞登录与起卦。
    }

    private var storedToken: String? {
        deviceToken ?? defaults.string(forKey: tokenKey)
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .sound, .badge]
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse
    ) async {
        // 通知携带的 deep_link 由服务端放入 userInfo，点击后交给路由处理。
        if let raw = response.notification.request.content.userInfo["deep_link"] as? String,
           let url = URL(string: raw) {
            await MainActor.run {
                _ = DeepLinkRouter.shared.handle(url: url)
            }
        }
    }
}
