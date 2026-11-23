import Foundation

struct User: Codable, Identifiable, Equatable {
    let id: Int
    let username: String
    let role: String?
    let banned: Bool?
    let ai_daily_limit: Int?
    let created_at: Int?
}

struct LoginResponse: Codable {
    let ok: Bool
    let user: User
    let access_token: String
    let refresh_token: String
    let expires_in: Int?
}

struct CastRecord: Codable, Identifiable, Equatable {
    let id: Int
    let ts: Int64
    let mode: String
    let question: String
    let hexagram: String
    let detail: String
    let vals: String?
    let analysis: String?
    let ai_at: Int64?
    let ai_model: String?
}

struct SyncResponse: Codable {
    let ok: Bool
    let casts: [CastRecord]
    let deleted: [Int]
    let server_time: Int64
    let has_more: Bool
}

/// 服务端起卦返回的本卦摘要：`ben` 内的字段可能随版本增减，全部按可选解析。
struct HexagramSummary: Codable {
    let name: String?
    let meaning: String?
    let bin: String?
    let orderNo: Int?

    enum CodingKeys: String, CodingKey {
        case name
        case meaning
        case bin
        case orderNo = "order_no"
    }
}

struct CastInfo: Codable {
    let ben: HexagramSummary
    let detail: String?
    let tiyong: String?
}

struct CastResponse: Codable {
    let ok: Bool
    let cast: CastInfo
    let record_id: Int?
}

struct APIEnvelope: Codable {
    let ok: Bool?
    let error: String?
    let code: String?
}
