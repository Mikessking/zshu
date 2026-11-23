import SwiftUI
import Combine

struct MainView: View {
    @EnvironmentObject private var router: DeepLinkRouter
    @State private var selection = 0

    var body: some View {
        TabView(selection: $selection) {
            CastView()
                .tabItem { Label("问卦", systemImage: "sparkles") }
                .tag(0)
            HistoryView()
                .tabItem { Label("记录", systemImage: "clock") }
                .tag(1)
            ProfileView()
                .tabItem { Label("我的", systemImage: "person") }
                .tag(2)
            TianyouLobbyView()
                .tabItem { Label("天游", systemImage: "gamecontroller") }
                .tag(3)
        }
        .onReceive(router.$route) { route in
            switch route {
            case .cast: selection = 0
            case .history: selection = 1
            case .profile: selection = 2
            }
        }
    }
}
