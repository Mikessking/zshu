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
    }

    func logout() async {
        await APIClient.shared.logout(all: false)
        clearTokens()
        user = nil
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
