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

struct TianyouWallet: Codable {
    let coins: Int
    let updated_at: Int64?
}

struct TianyouDaily: Codable {
    let day: String
    let plays: Int
    let plays_limit: Int
    let plays_left: Int
    let reward: Int
    let reward_limit: Int
    let reward_left: Int
}

struct TianyouGame: Codable, Identifiable, Hashable {
    let id: String
    let name: String
    let description: String
    let rules: String
    let reward_hint: String
}

struct TianyouState: Codable {
    let min: Int?
    let max: Int?
    let low: Int?
    let high: Int?
    let guesses: [Int]?
    let attempts: Int?
    let attempts_left: Int?
    let max_attempts: Int?
    let rows: Int?
    let columns: Int?
    let total: Int?
    let matched: [Int]?
    let first: Int?
    let cells: Int?

    var lowValue: Int { low ?? 1 }
    var highValue: Int { high ?? 100 }
    var guessesValue: [Int] { guesses ?? [] }
    var attemptsValue: Int { attempts ?? 0 }
    var attemptsLeftValue: Int { attempts_left ?? max(0, (max_attempts ?? 7) - attemptsValue) }
    var matchedValue: [Int] { matched ?? [] }
    var cellsValue: Int { cells ?? 16 }
    var totalValue: Int { total ?? 8 }
}

struct TianyouSession: Codable, Identifiable {
    let id: Int
    let game_id: String
    let game_name: String
    let status: String
    let state: TianyouState
    let reward: Int
    let created_at: Int64?
    let expires_at: Int64?
    let finished_at: Int64?
}

struct TianyouLobby: Codable {
    let ok: Bool
    let wallet: TianyouWallet
    let daily: TianyouDaily
    let games: [TianyouGame]
    let active_sessions: [TianyouSession]
    let inventory: [TianyouItem]
}

struct TianyouStartResponse: Codable {
    let ok: Bool
    let session: TianyouSession
    let wallet: TianyouWallet
    let daily: TianyouDaily
}

struct TianyouRevealedCard: Codable {
    let index: Int
    let value: String
}

struct TianyouActionResult: Codable {
    let guess: Int?
    let hint: String?
    let attempts: Int?
    let attempts_left: Int?
    let revealed: [TianyouRevealedCard]?
    let pair: Bool?
    let matched: [Int]?
    let first: Int?
    let second: Int?

    var revealedValue: [TianyouRevealedCard] { revealed ?? [] }
}

struct TianyouActionResponse: Codable {
    let ok: Bool
    let session: TianyouSession
    let result: TianyouActionResult
    let reward: Int
    let reward_capped: Bool
    let wallet: TianyouWallet
    let daily: TianyouDaily
}

struct TianyouSessionResponse: Codable {
    let ok: Bool
    let session: TianyouSession
    let wallet: TianyouWallet
    let daily: TianyouDaily
}

struct TianyouItem: Codable, Identifiable {
    let id: String
    let name: String
    let description: String
    let kind: String
    let price: Int
    let owned: Bool
    let acquired_at: Int64?
}

struct TianyouItemsResponse: Codable {
    let ok: Bool
    let items: [TianyouItem]
    let wallet: TianyouWallet
    let inventory: [TianyouItem]
}

struct TianyouExchangeResponse: Codable {
    let ok: Bool
    let item: TianyouItem
    let duplicate: Bool?
    let wallet: TianyouWallet
    let inventory: [TianyouItem]
}

struct TianyouLedgerEntry: Codable, Identifiable {
    let id: Int
    let ts: Int64
    let kind: String
    let amount: Int
    let balance_after: Int
    let ref_type: String?
    let ref_id: String?
    let note: String
}

struct TianyouLedgerResponse: Codable {
    let ok: Bool
    let entries: [TianyouLedgerEntry]
    let total: Int
    let limit: Int
    let offset: Int
    let has_more: Bool
}

struct TianyouRoute: Hashable, Identifiable {
    let id: Int
    let gameId: String
}
