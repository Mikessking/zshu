import Foundation

enum APIError: LocalizedError {
    case http(status: Int, code: String?, message: String)
    case transport(String)
    case decoding(String)

    var errorDescription: String? {
        switch self {
        case .http(_, _, let message): return message
        case .transport(let message): return message
        case .decoding(let message): return message
        }
    }

    var code: String? {
        if case .http(_, let code, _) = self { return code }
        return nil
    }
}

/// 与 H5 共用同一个后端；App 使用 Bearer Token，不依赖 Cookie。
actor APIClient {
    static let shared = APIClient()

    private var accessToken: String?
    private var refreshToken: String?
    /// 单飞：并发请求同时遇到 401 时只发起一次刷新。
    private var refreshTask: Task<LoginResponse, Error>?
    private let session = URLSession.shared
    private let decoder = JSONDecoder()

    private let accessKey = "access_token"
    private let refreshKey = "refresh_token"

    func setTokens(access: String?, refresh: String?) {
        accessToken = access
        refreshToken = refresh
    }

    func login(username: String, password: String, deviceId: String) async throws -> LoginResponse {
        let data = try await send(
            path: "/api/v1/auth/login",
            method: "POST",
            body: [
                "username": username,
                "password": password,
                "client": "app",
                "device_id": deviceId,
            ],
            authorized: false
        )
        let result = try decode(LoginResponse.self, data)
        setTokens(access: result.access_token, refresh: result.refresh_token)
        return result
    }

    func refresh(using token: String) async throws -> LoginResponse {
        let data = try await send(
            path: "/api/v1/auth/refresh",
            method: "POST",
            body: ["refresh_token": token],
            authorized: false
        )
        let result = try decode(LoginResponse.self, data)
        setTokens(access: result.access_token, refresh: result.refresh_token)
        // 自动刷新由 APIClient 内部完成，需同步落盘，启动恢复时才能拿到轮换后的令牌。
        KeychainStore.save(result.access_token, for: accessKey)
        KeychainStore.save(result.refresh_token, for: refreshKey)
        return result
    }

    func me() async throws -> User {
        let data = try await send(path: "/api/auth/me")
        struct Payload: Codable { let ok: Bool; let user: User }
        return try decode(Payload.self, data).user
    }

    /// 退出登录；服务端失败时抛错，由调用方决定是否保留本地登录态。
    func logout(all: Bool) async throws {
        _ = try await send(path: "/api/v1/auth/logout", method: "POST", body: ["all": all])
        setTokens(access: nil, refresh: nil)
    }

    func syncCasts(since: Int64, limit: Int = AppConfig.syncLimit) async throws -> SyncResponse {
        let data = try await send(
            path: "/api/v1/modules/tianshu/casts/sync?since=\(since)&limit=\(limit)"
        )
        return try decode(SyncResponse.self, data)
    }

    func cast(numbers: [Int], question: String) async throws -> CastResponse {
        let data = try await send(
            path: "/api/v1/modules/tianshu/cast",
            method: "POST",
            body: [
                "mode": "number",
                "numbers": numbers,
                "question": question,
                "save": true,
            ]
        )
        return try decode(CastResponse.self, data)
    }

    func registerPush(token: String, deviceId: String) async throws {
        _ = try await send(
            path: "/api/v1/me/push/register",
            method: "POST",
            body: [
                "token": token,
                "platform": "ios",
                "device_id": deviceId,
                "app_version": AppConfig.appVersion,
            ]
        )
    }

    func unregisterPush(token: String) async throws {
        _ = try await send(
            path: "/api/v1/me/push/register",
            method: "DELETE",
            body: ["token": token]
        )
    }

    func tianyouLobby() async throws -> TianyouLobby {
        let data = try await send(path: "/api/v1/modules/tianyou/lobby")
        return try decode(TianyouLobby.self, data)
    }

    func tianyouStart(gameId: String, requestId: String) async throws -> TianyouStartResponse {
        let data = try await send(
            path: "/api/v1/modules/tianyou/games/\(gameId)/start",
            method: "POST",
            body: ["request_id": requestId]
        )
        return try decode(TianyouStartResponse.self, data)
    }

    func tianyouAction(
        gameId: String,
        sessionId: Int,
        requestId: String,
        guess: Int? = nil,
        index: Int? = nil
    ) async throws -> TianyouActionResponse {
        var body: [String: Any] = [
            "session_id": sessionId,
            "request_id": requestId,
        ]
        if let guess { body["guess"] = guess }
        if let index { body["index"] = index }
        let data = try await send(
            path: "/api/v1/modules/tianyou/games/\(gameId)/action",
            method: "POST",
            body: body
        )
        return try decode(TianyouActionResponse.self, data)
    }

    func tianyouSession(id: Int) async throws -> TianyouSessionResponse {
        let data = try await send(path: "/api/v1/modules/tianyou/sessions/\(id)")
        return try decode(TianyouSessionResponse.self, data)
    }

    func tianyouItems() async throws -> TianyouItemsResponse {
        let data = try await send(path: "/api/v1/modules/tianyou/items")
        return try decode(TianyouItemsResponse.self, data)
    }

    func tianyouExchange(itemId: String, requestId: String) async throws -> TianyouExchangeResponse {
        let data = try await send(
            path: "/api/v1/modules/tianyou/exchange",
            method: "POST",
            body: ["item_id": itemId, "request_id": requestId]
        )
        return try decode(TianyouExchangeResponse.self, data)
    }

    func tianyouLedger(limit: Int = 20, offset: Int = 0) async throws -> TianyouLedgerResponse {
        let data = try await send(
            path: "/api/v1/modules/tianyou/ledger?limit=\(limit)&offset=\(offset)"
        )
        return try decode(TianyouLedgerResponse.self, data)
    }

    private func send(
        path: String,
        method: String = "GET",
        body: [String: Any]? = nil,
        authorized: Bool = true
    ) async throws -> Data {
        let usedToken = authorized ? accessToken : nil
        do {
            return try await perform(
                path: path,
                method: method,
                body: body,
                authorized: authorized,
                token: usedToken
            )
        } catch let error as APIError {
            guard authorized,
                  case .http(let status, _, _) = error,
                  status == 401 else {
                throw error
            }
            // 若别的并发请求已经刷新过令牌，直接用新令牌重试，避免旧刷新令牌被二次轮换。
            if accessToken == usedToken {
                _ = try await refreshOnce()
            }
            return try await perform(
                path: path,
                method: method,
                body: body,
                authorized: true,
                token: accessToken
            )
        }
    }

    /// 单飞刷新：多个 401 共用同一个刷新任务；登录/刷新请求本身不走这里，避免递归。
    private func refreshOnce() async throws -> LoginResponse {
        if let task = refreshTask {
            // 多个调用方共享同一次刷新；失败时统一转成 unauthorized。
            do {
                return try await task.value
            } catch {
                clearTokens()
                throw APIError.http(status: 401, code: "unauthorized", message: "登录已过期，请重新登录")
            }
        }
        guard let token = refreshToken else {
            clearTokens()
            throw APIError.http(status: 401, code: "unauthorized", message: "登录已过期，请重新登录")
        }
        let task = Task { try await self.refresh(using: token) }
        refreshTask = task
        do {
            let result = try await task.value
            refreshTask = nil
            return result
        } catch {
            refreshTask = nil
            clearTokens()
            throw APIError.http(status: 401, code: "unauthorized", message: "登录已过期，请重新登录")
        }
    }

    private func perform(
        path: String,
        method: String,
        body: [String: Any]?,
        authorized: Bool,
        token: String?
    ) async throws -> Data {
        guard let url = URL(string: path, relativeTo: AppConfig.baseURL) else {
            throw APIError.transport("接口地址不正确")
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.timeoutInterval = 15
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue(AppConfig.appVersion, forHTTPHeaderField: "X-App-Version")
        if authorized, let token {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        if let body {
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json; charset=utf-8", forHTTPHeaderField: "Content-Type")
        }
        do {
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else {
                throw APIError.transport("网络响应异常")
            }
            if (200..<300).contains(http.statusCode) {
                return data
            }
            let envelope = try? decoder.decode(APIEnvelope.self, from: data)
            throw APIError.http(
                status: http.statusCode,
                code: envelope?.code,
                message: envelope?.error ?? "请求失败（\(http.statusCode)）"
            )
        } catch let error as APIError {
            throw error
        } catch {
            throw APIError.transport(error.localizedDescription)
        }
    }

    private func clearTokens() {
        accessToken = nil
        refreshToken = nil
        KeychainStore.delete(accessKey)
        KeychainStore.delete(refreshKey)
    }

    private func decode<T: Decodable>(_ type: T.Type, _ data: Data) throws -> T {
        do {
            return try decoder.decode(type, from: data)
        } catch {
            throw APIError.decoding("返回数据无法解析")
        }
    }
}
