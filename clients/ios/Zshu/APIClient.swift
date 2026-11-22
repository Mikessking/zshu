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
    private let session = URLSession.shared
    private let decoder = JSONDecoder()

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
        return result
    }

    func me() async throws -> User {
        let data = try await send(path: "/api/auth/me")
        struct Payload: Codable { let ok: Bool; let user: User }
        return try decode(Payload.self, data).user
    }

    func logout(all: Bool) async {
        _ = try? await send(path: "/api/v1/auth/logout", method: "POST", body: ["all": all])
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

    private func send(
        path: String,
        method: String = "GET",
        body: [String: Any]? = nil,
        authorized: Bool = true
    ) async throws -> Data {
        guard let url = URL(string: path, relativeTo: AppConfig.baseURL) else {
            throw APIError.transport("接口地址不正确")
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.timeoutInterval = 15
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue(AppConfig.appVersion, forHTTPHeaderField: "X-App-Version")
        if authorized, let token = accessToken {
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

    private func decode<T: Decodable>(_ type: T.Type, _ data: Data) throws -> T {
        do {
            return try decoder.decode(type, from: data)
        } catch {
            throw APIError.decoding("返回数据无法解析")
        }
    }
}
