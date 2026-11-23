import SwiftUI

struct TianyouLedgerView: View {
    @State private var entries: [TianyouLedgerEntry] = []
    @State private var total = 0
    @State private var hasMore = false
    @State private var loading = false
    @State private var error = ""

    private static let formatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "zh_CN")
        formatter.dateFormat = "MM-dd HH:mm"
        return formatter
    }()

    var body: some View {
        List {
            Section("汇总") {
                LabeledContent("记录总数", value: "\(total) 条")
                LabeledContent(
                    "当前余额",
                    value: "\(entries.first?.balance_after ?? 0)"
                )
                Text("每一笔金币变动都由服务端记录，按时间倒序排列。")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Section("流水") {
                if entries.isEmpty && !loading {
                    Text("暂无金币记录，先去玩一局吧。")
                        .foregroundStyle(.secondary)
                }
                ForEach(entries) { entry in
                    HStack(alignment: .top) {
                        VStack(alignment: .leading, spacing: 3) {
                            Text(kindText(entry.kind))
                                .font(.subheadline)
                            Text(
                                Self.formatter.string(
                                    from: Date(timeIntervalSince1970: Double(entry.ts) / 1000)
                                ) + (entry.note.isEmpty ? "" : " · \(entry.note)")
                            )
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 3) {
                            Text((entry.amount > 0 ? "+" : "") + "\(entry.amount)")
                                .font(.subheadline.bold())
                                .foregroundStyle(entry.amount >= 0 ? Color.green : Color.red)
                            Text("余额 \(entry.balance_after)")
                                .font(.caption2)
                                .foregroundStyle(.secondary)
                        }
                    }
                    .padding(.vertical, 2)
                }
                if hasMore {
                    Button(loading ? "加载中…" : "加载更多") {
                        Task { await load(reset: false) }
                    }
                    .disabled(loading)
                }
            }
            if !error.isEmpty {
                Section {
                    Text(error).foregroundStyle(.red)
                }
            }
        }
        .navigationTitle("金币流水")
        .task { await load(reset: true) }
    }

    private func kindText(_ kind: String) -> String {
        switch kind {
        case "welcome": return "初次见面"
        case "game_reward": return "游戏奖励"
        case "exchange": return "道具兑换"
        default: return kind
        }
    }

    private func load(reset: Bool) async {
        loading = true
        error = ""
        do {
            let offset = reset ? 0 : entries.count
            let result = try await APIClient.shared.tianyouLedger(limit: 20, offset: offset)
            entries = reset ? result.entries : entries + result.entries
            total = result.total
            hasMore = result.has_more
        } catch {
            self.error = error.localizedDescription
        }
        loading = false
    }
}
