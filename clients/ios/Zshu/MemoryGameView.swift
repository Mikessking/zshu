import SwiftUI

struct MemoryGameView: View {
    let sessionId: Int

    @State private var session: TianyouSession?
    @State private var loading = true
    @State private var busy = false
    @State private var error = ""
    @State private var values: [Int: String] = [:]
    @State private var reward = 0
    @State private var rewardCapped = false
    @State private var walletCoins = 0

    private let columns = Array(
        repeating: GridItem(.flexible(), spacing: 8),
        count: 4
    )

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                if loading && session == nil {
                    ProgressView("正在加载对局…")
                        .frame(maxWidth: .infinity)
                        .padding(.top, 40)
                }
                if let session {
                    HStack(spacing: 10) {
                        stat("已配对", "\(session.state.matchedValue.count / 2) / \(session.state.totalValue)")
                        stat("配对尝试", "\(session.state.attemptsValue) 次")
                        stat("金币", "\(walletCoins)")
                    }

                    LazyVGrid(columns: columns, spacing: 8) {
                        ForEach(0..<session.state.cellsValue, id: \.self) { index in
                            let matched = session.state.matchedValue.contains(index)
                            let isFirst = session.state.first == index
                            let value = values[index]
                            let revealed = value != nil || matched || isFirst
                            Button {
                                Task { await flip(session, index) }
                            } label: {
                                Text(value ?? (matched ? "已" : (isFirst ? "?" : "")))
                                    .font(.title2.bold())
                                    .foregroundStyle(revealed ? Color.primary : Color.secondary)
                                    .frame(maxWidth: .infinity, minHeight: 58)
                                    .background(
                                        RoundedRectangle(cornerRadius: 10)
                                            .fill(revealed ? Color.orange.opacity(0.24) : Color.secondary.opacity(0.12))
                                    )
                            }
                            .buttonStyle(.plain)
                            .disabled(
                                session.status != "active" || busy || matched || value != nil || isFirst
                            )
                        }
                    }

                    if session.status != "active" {
                        VStack(alignment: .leading, spacing: 8) {
                            Text(session.status == "won" ? "全部配对完成" : "本局结束")
                                .font(.headline)
                            Text("共用了 \(session.state.attemptsValue) 次配对尝试。")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                            Text("+\(reward) 金币")
                                .font(.title3.bold())
                                .foregroundStyle(.orange)
                            if rewardCapped {
                                Text("今日金币奖励已达上限，本局未再发放金币。")
                                    .font(.footnote)
                                    .foregroundStyle(.red)
                            }
                            Button("再来一局") {
                                Task { await startNew() }
                            }
                            .buttonStyle(.borderedProminent)
                            .disabled(busy)
                        }
                        .padding(.top, 4)
                    }
                }
                if !error.isEmpty {
                    Text(error)
                        .foregroundStyle(.red)
                        .font(.footnote)
                }
            }
            .padding(16)
        }
        .navigationTitle("记忆翻牌")
        .task { await load() }
    }

    private func stat(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
                .font(.caption2)
                .foregroundStyle(.secondary)
            Text(value)
                .font(.subheadline.bold())
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Color.secondary.opacity(0.1))
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private func load() async {
        loading = true
        error = ""
        defer { loading = false }
        do {
            let result = try await APIClient.shared.tianyouSession(id: sessionId)
            session = result.session
            reward = result.session.reward
            walletCoins = result.wallet.coins
            values = [:]
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func flip(_ current: TianyouSession, _ index: Int) async {
        if busy || current.status != "active" { return }
        busy = true
        error = ""
        do {
            let result = try await APIClient.shared.tianyouAction(
                gameId: "memory",
                sessionId: current.id,
                requestId: UUID().uuidString,
                index: index
            )
            let revealed = result.result.revealedValue
            for card in revealed {
                values[card.index] = card.value
            }
            session = result.session
            reward = result.reward
            rewardCapped = result.reward_capped
            walletCoins = result.wallet.coins
            if result.result.pair == false && revealed.count == 2 {
                Task { @MainActor in
                    try? await Task.sleep(nanoseconds: 850_000_000)
                    let matched = Set(session?.state.matchedValue ?? [])
                    for card in revealed where !matched.contains(card.index) {
                        values.removeValue(forKey: card.index)
                    }
                    busy = false
                }
            } else {
                busy = false
            }
        } catch {
            busy = false
            self.error = error.localizedDescription
        }
    }

    private func startNew() async {
        busy = true
        error = ""
        defer { busy = false }
        do {
            let result = try await APIClient.shared.tianyouStart(
                gameId: "memory",
                requestId: UUID().uuidString
            )
            session = result.session
            reward = 0
            rewardCapped = false
            walletCoins = result.wallet.coins
            values = [:]
        } catch {
            self.error = error.localizedDescription
        }
    }
}
