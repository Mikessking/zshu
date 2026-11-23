import SwiftUI

struct GuessGameView: View {
    let sessionId: Int

    @State private var session: TianyouSession?
    @State private var loading = true
    @State private var busy = false
    @State private var error = ""
    @State private var guessText = ""
    @State private var hint = ""
    @State private var reward = 0
    @State private var rewardCapped = false

    var body: some View {
        Form {
            if loading && session == nil {
                ProgressView("正在加载对局…")
            }
            if let session {
                Section("进度") {
                    LabeledContent("剩余次数", value: "\(session.state.attemptsLeftValue) 次")
                    LabeledContent(
                        "可能范围",
                        value: session.state.lowValue <= session.state.highValue
                            ? "\(session.state.lowValue) – \(session.state.highValue)"
                            : "—"
                    )
                    LabeledContent("已猜次数", value: "\(session.state.attemptsValue) 次")
                }

                if session.status == "active" {
                    Section("猜测") {
                        TextField("输入 1–100", text: $guessText)
                            .keyboardType(.numberPad)
                        if !hint.isEmpty {
                            Text(hintText(hint))
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                        Button(busy ? "提交中…" : "提交猜测") {
                            Task { await submit(session) }
                        }
                        .disabled(busy || Int(guessText) == nil)
                    }
                    if !session.state.guessesValue.isEmpty {
                        Section("猜测记录") {
                            ForEach(
                                Array(session.state.guessesValue.enumerated()),
                                id: \.offset
                            ) { index, guess in
                                LabeledContent("第 \(index + 1) 次", value: "\(guess)")
                            }
                        }
                    }
                } else {
                    Section("结果") {
                        Text(session.status == "won" ? "你猜中了秘密数字。" : "7 次机会已经用完。")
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
                        .disabled(busy)
                    }
                }
            }
            if !error.isEmpty {
                Section {
                    Text(error).foregroundStyle(.red)
                }
            }
        }
        .navigationTitle("猜数字")
        .task { await load() }
    }

    private func hintText(_ value: String) -> String {
        switch value {
        case "low": return "上一次猜小了，再大一点"
        case "high": return "上一次猜大了，再小一点"
        case "correct": return "猜中了"
        default: return ""
        }
    }

    private func load() async {
        loading = true
        error = ""
        defer { loading = false }
        do {
            let result = try await APIClient.shared.tianyouSession(id: sessionId)
            session = result.session
            reward = result.session.reward
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func submit(_ current: TianyouSession) async {
        guard let guess = Int(guessText), (1...100).contains(guess) else {
            error = "请输入 1–100 之间的整数"
            return
        }
        busy = true
        error = ""
        defer { busy = false }
        do {
            let result = try await APIClient.shared.tianyouAction(
                gameId: "guess",
                sessionId: current.id,
                requestId: UUID().uuidString,
                guess: guess
            )
            session = result.session
            reward = result.reward
            rewardCapped = result.reward_capped
            hint = result.result.hint ?? ""
            guessText = ""
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func startNew() async {
        busy = true
        error = ""
        defer { busy = false }
        do {
            let result = try await APIClient.shared.tianyouStart(
                gameId: "guess",
                requestId: UUID().uuidString
            )
            session = result.session
            reward = 0
            rewardCapped = false
            hint = ""
            guessText = ""
        } catch {
            self.error = error.localizedDescription
        }
    }
}
