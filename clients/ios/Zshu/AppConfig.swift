import Foundation

/// 客户端集中配置。服务端地址与深链参数也写在 Info.plist，方便按环境切换。
enum AppConfig {
    private static let info = Bundle.main.infoDictionary ?? [:]

    static var baseURL: URL {
        let raw = (info["ZshuBaseURL"] as? String) ?? "https://example.com"
        return URL(string: raw) ?? URL(string: "https://example.com")!
    }

    static var deepLinkScheme: String {
        (info["ZshuDeepLinkScheme"] as? String) ?? "zshu"
    }

    static var universalLinkHost: String {
        (info["ZshuUniversalLinkHost"] as? String) ?? ""
    }

    static var appVersion: String {
        (info["CFBundleShortVersionString"] as? String) ?? "0.1.0"
    }

    // 离线缓存策略（已确认）：7 天过期、最多 200 条、总量不超过 20MB。
    static let cacheTTL: TimeInterval = 7 * 24 * 60 * 60
    static let maxCachedRecords = 200
    static let maxCacheBytes = 20 * 1024 * 1024

    /// 在线分页每页条数；服务端上限 100。
    static let pageSize = 20
    /// 增量同步每次最多拉取的变更数；服务端上限 500。
    static let syncLimit = 200
}
