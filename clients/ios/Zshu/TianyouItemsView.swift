import SwiftUI

struct TianyouItemsView: View {
    @State private var items: [TianyouItem] = []
    @State private var coins = 0
    @State private var ownedCount = 0
    @State private var busyItem = ""
    @State private var error = ""
    @State private var loading = true

    var body: some View {
        List {
            if loading && items.isEmpty {
                ProgressView("正在加载道具…")
            }
            Section("我的金币") {
                LabeledContent("当前金币", value: "\(coins)")
                LabeledContent("已拥有道具", value: "\(ownedCount) 件")
                Text("金币只能兑换称号、头像框、徽章等虚拟道具，不支持实物、现金或转赠。")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Section("可兑换") {
                ForEach(items) { item in
                    VStack(alignment: .leading, spacing: 7) {
                        HStack {
                            Text(item.name)
                                .font(.headline)
                            Spacer()
                            Text(kindText(item.kind))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        Text(item.description)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        HStack {
                            Text("\(item.price) 金币")
                                .font(.subheadline.bold())
                                .foregroundStyle(.orange)
                            Spacer()
                            if item.owned {
                                Text("已拥有")
                                    .font(.caption)
                                    .foregroundStyle(.green)
                            } else {
                                Button(busyItem == item.id ? "兑换中…" : (coins >= item.price ? "兑换" : "金币不足")) {
                                    Task { await exchange(item) }
                                }
                                .buttonStyle(.bordered)
                                .disabled(!busyItem.isEmpty || coins < item.price)
                            }
                        }
                    }
                    .padding(.vertical, 2)
                }
            }
            if !error.isEmpty {
                Section {
                    Text(error).foregroundStyle(.red)
                }
            }
        }
        .navigationTitle("道具兑换")
        .task { await load() }
    }

    private func kindText(_ kind: String) -> String {
        switch kind {
        case "title": return "称号"
        case "frame": return "头像框"
        case "badge": return "徽章"
        default: return "道具"
        }
    }

    private func load() async {
        loading = true
        error = ""
        defer { loading = false }
        do {
            let result = try await APIClient.shared.tianyouItems()
            items = result.items
            coins = result.wallet.coins
            ownedCount = result.inventory.count
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func exchange(_ item: TianyouItem) async {
        busyItem = item.id
        error = ""
        defer { busyItem = "" }
        do {
            let result = try await APIClient.shared.tianyouExchange(
                itemId: item.id,
                requestId: UUID().uuidString
            )
            coins = result.wallet.coins
            ownedCount = result.inventory.count
            items = items.map { current in
                current.id == result.item.id ? result.item : current
            }
        } catch {
            self.error = error.localizedDescription
        }
    }
}
