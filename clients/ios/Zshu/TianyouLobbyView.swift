import SwiftUI

struct TianyouLobbyView: View {
    @State private var lobby: TianyouLobby?
    @State private var loading = true
    @State private var error = ""
    @State private var busyGame = ""
    @State private var startedRoute: TianyouRoute?
    @State private var showGame = false

    var body: some View {
        NavigationStack {
            List {
                if loading && lobby == nil {
                    ProgressView("正在加载天游…")
                }
                if let lobby {
                    Section("钱包") {
                        LabeledContent("金币", value: "\(lobby.wallet.coins)")
                        ProgressView(
                            value: Double(lobby.daily.plays),
                            total: Double(max(1, lobby.daily.plays_limit))
                        ) {
                            Text("今日游玩 \(lobby.daily.plays) / \(lobby.daily.plays_limit)")
                                .font(.footnote)
                        }
                        ProgressView(
                            value: Double(lobby.daily.reward),
                            total: Double(max(1, lobby.daily.reward_limit))
                        ) {
                            Text("今日金币 \(lobby.daily.reward) / \(lobby.daily.reward_limit)")
                                .font(.footnote)
                        }
                        LabeledContent("已拥有道具", value: "\(lobby.inventory.count) 件")
                    }

                    Section("玩法") {
                        if lobby.games.isEmpty {
                            Text("暂无可玩玩法，请联系管理员开启。")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                        ForEach(lobby.games) { game in
                            let active = lobby.active_sessions.first {
                                $0.game_id == game.id && $0.status == "active"
                            }
                            VStack(alignment: .leading, spacing: 7) {
                                HStack {
                                    Text(game.name)
                                        .font(.headline)
                                    Spacer()
                                    Text(game.reward_hint)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                                Text(game.description)
                                    .font(.subheadline)
                                Text(game.rules)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                HStack(spacing: 10) {
                                    if let active {
                                        NavigationLink("继续对局") {
                                            gameView(gameId: game.id, sessionId: active.id)
                                        }
                                        .buttonStyle(.borderedProminent)
                                    }
                                    Button(
                                        busyGame == game.id
                                            ? "正在开始…"
                                            : (lobby.daily.plays_left <= 0
                                                ? "今日次数已用完"
                                                : (active == nil ? "开始游戏" : "新开一局"))
                                    ) {
                                        Task { await startGame(game.id) }
                                    }
                                    .buttonStyle(.bordered)
                                    .disabled(!busyGame.isEmpty || lobby.daily.plays_left <= 0)
                                }
                            }
                            .padding(.vertical, 3)
                        }
                    }

                    Section("我的") {
                        NavigationLink("道具兑换") { TianyouItemsView() }
                        NavigationLink("金币流水") { TianyouLedgerView() }
                    }

                    Section {
                        Text("游戏免费参与，金币只用于兑换称号、头像框、徽章等虚拟道具。")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                if !error.isEmpty {
                    Section {
                        Text(error)
                            .foregroundStyle(.red)
                    }
                }
            }
            .navigationTitle("天游")
            .refreshable { await load() }
            .onAppear { Task { await load() } }
            .navigationDestination(isPresented: $showGame) {
                if let route = startedRoute {
                    gameView(gameId: route.gameId, sessionId: route.id)
                }
            }
        }
    }

    @ViewBuilder
    private func gameView(gameId: String, sessionId: Int) -> some View {
        if gameId == "memory" {
            MemoryGameView(sessionId: sessionId)
        } else {
            GuessGameView(sessionId: sessionId)
        }
    }

    private func load() async {
        loading = true
        error = ""
        defer { loading = false }
        do {
            lobby = try await APIClient.shared.tianyouLobby()
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func startGame(_ gameId: String) async {
        busyGame = gameId
        error = ""
        defer { busyGame = "" }
        do {
            let result = try await APIClient.shared.tianyouStart(
                gameId: gameId,
                requestId: UUID().uuidString
            )
            startedRoute = TianyouRoute(id: result.session.id, gameId: gameId)
            showGame = true
        } catch {
            self.error = error.localizedDescription
        }
    }
}
