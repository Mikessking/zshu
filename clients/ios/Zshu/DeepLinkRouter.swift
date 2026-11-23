import Foundation
import Combine

enum AppRoute: Equatable {
    case cast
    case history
    case profile
}

/// 统一处理 zshu:// 自定义 scheme 与 Universal Links。
@MainActor
final class DeepLinkRouter: ObservableObject {
    static let shared = DeepLinkRouter()

    @Published var route: AppRoute = .cast

    func handle(url: URL) -> Bool {
        if url.scheme?.lowercased() == AppConfig.deepLinkScheme.lowercased() {
            let key = "/" + (url.host ?? "")
            return route(for: key + url.path)
        }
        let host = AppConfig.universalLinkHost.lowercased()
        if !host.isEmpty, url.host?.lowercased() == host {
            return route(for: url.path)
        }
        return false
    }

    func handle(activity: NSUserActivity) -> Bool {
        guard activity.activityType == NSUserActivityTypeBrowsingWeb,
              let url = activity.webpageURL else {
            return false
        }
        return handle(url: url)
    }

    private func route(for path: String) -> Bool {
        // 自定义 scheme：zshu://history / cast / me / login 会被拼成 /history 等。
        if path.hasPrefix("/history") {
            route = .history
            return true
        }
        if path.hasPrefix("/cast") {
            route = .cast
            return true
        }
        if path.hasPrefix("/m/tianshu/history") {
            route = .history
            return true
        }
        if path.hasPrefix("/m/tianshu") {
            route = .cast
            return true
        }
        if path.hasPrefix("/me") || path.hasPrefix("/login") {
            route = .profile
            return true
        }
        return false
    }
}
