import Foundation
import UIKit
import UserNotifications
import Combine

/// APNs 注册与通知展示；令牌上传到 /api/v1/me/push/register。
final class PushManager: NSObject, ObservableObject, UNUserNotificationCenterDelegate {
    static let shared = PushManager()

    @Published private(set) var authorized = false
    @Published private(set) var deviceToken: String?

    func configure() {
        UNUserNotificationCenter.current().delegate = self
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
        let deviceId = UIDevice.current.identifierForVendor?.uuidString ?? ""
        Task {
            try? await APIClient.shared.registerPush(token: token, deviceId: deviceId)
        }
    }

    func didFail(_ error: Error) {
        // 用户拒绝授权或网络不可用时静默失败，不阻塞登录与起卦。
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
