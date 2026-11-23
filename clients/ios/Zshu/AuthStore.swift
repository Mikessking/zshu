import Foundation
import Combine

@MainActor
final class AuthStore: ObservableObject {
    @Published private(set) var user: User?
    @Published private(set) var restoring = true
    @Published var errorMessage: String?

    private let accessKey = "access_token"
    private let refreshKey = "refresh_token"
    private var started = false

    /// 启动时恢复登录：先验证 access，再尝试刷新，失败才回到登录页。
    func restoreIfNeeded() async {
        guard !started else { return }
        started = true
        defer { restoring = false }
        guard let access = KeychainStore.load(accessKey),
              let refresh = KeychainStore.load(refreshKey) else {
            return
        }
        await APIClient.shared.setTokens(access: access, refresh: refresh)
        do {
            user = try await APIClient.shared.me()
        } catch let error as APIError where error.code == "unauthorized" {
            do {
                let renewed = try await APIClient.shared.refresh(using: refresh)
                persist(renewed)
                user = renewed.user
            } catch {
                clearTokens()
            }
        } catch {
            // 断网时保留 Token 与本地缓存，界面仍可离线浏览。
            errorMessage = error.localizedDescription
        }
    }

    func login(username: String, password: String, deviceId: String) async throws {
        let result = try await APIClient.shared.login(
            username: username,
            password: password,
            deviceId: deviceId
        )
        persist(result)
        user = result.user
        errorMessage = nil
        // 登录前已拿到的 APNs 令牌在此时补传。
        await PushManager.shared.syncStoredToken()
    }

    /// 退出登录：先解绑推送，再让服务端作废会话；失败时保留登录态并提示。
    func logout() async {
        await PushManager.shared.unregister()
        do {
            try await APIClient.shared.logout(all: false)
        } catch let error as APIError where error.code == "unauthorized" {
            // 会话已在服务端失效，直接清理本地，避免停留在“已登录但无令牌”的状态。
            await finishLogout()
            return
        } catch {
            errorMessage = "退出登录失败：\(error.localizedDescription)"
            return
        }
        await finishLogout()
    }

    private func finishLogout() async {
        let userId = user?.id
        clearTokens()
        user = nil
        errorMessage = nil
        // 推送令牌保留在本地，下次登录后由 syncStoredToken 重新登记。
        if let userId {
            await OfflineCache.shared.clear(userId: userId)
        }
    }

    private func persist(_ result: LoginResponse) {
        KeychainStore.save(result.access_token, for: accessKey)
        KeychainStore.save(result.refresh_token, for: refreshKey)
    }

    private func clearTokens() {
        KeychainStore.delete(accessKey)
        KeychainStore.delete(refreshKey)
        Task { await APIClient.shared.setTokens(access: nil, refresh: nil) }
    }
}
