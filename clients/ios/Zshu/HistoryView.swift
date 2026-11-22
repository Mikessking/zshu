import SwiftUI

struct HistoryView: View {
    @EnvironmentObject private var auth: AuthStore
    @State private var records: [CastRecord] = []
    @State private var offline = false
    @State private var error = ""
    @State private var showError = false
    @State private var loading = false
    @State private var lastSync: Int64 = 0

    private static let formatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "zh_CN")
        formatter.dateFormat = "MM-dd HH:mm"
        return formatter
    }()

    var body: some View {
        NavigationStack {
            List {
                if offline {
                    Label("当前显示离线缓存", systemImage: "wifi.slash")
                        .font(.footnote)
                        .foregroundStyle(.orange)
                }
                if records.isEmpty {
                    Text("还没有问卦记录")
                        .foregroundStyle(.secondary)
                }
                ForEach(records) { record in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(record.hexagram)
                                .font(.headline)
                            Spacer()
                            Text(record.mode)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        if !record.question.isEmpty {
                            Text(record.question)
                                .font(.subheadline)
                        }
                        Text(Self.formatter.string(
                            from: Date(timeIntervalSince1970: Double(record.ts) / 1000)
                        ))
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 2)
                }
            }
            .navigationTitle("问卦记录")
            .refreshable { await sync(force: true) }
            .task { await load() }
            .alert("同步失败", isPresented: $showError) {
                Button("好", role: .cancel) {}
            } message: {
                Text(error)
            }
        }
    }

    private func load() async {
        guard let userId = auth.user?.id else { return }
        let snapshot = await OfflineCache.shared.load(userId: userId)
        records = snapshot.records
        lastSync = snapshot.lastSync
        await sync(force: false)
    }

    private func sync(force: Bool) async {
        guard let userId = auth.user?.id, !loading else { return }
        loading = true
        defer { loading = false }
        var incoming: [CastRecord] = []
        var deleted: [Int] = []
        var cursor = lastSync
        do {
            var hasMore = true
            while hasMore {
                let page = try await APIClient.shared.syncCasts(since: cursor)
                incoming.append(contentsOf: page.casts)
                deleted.append(contentsOf: page.deleted)
                cursor = page.server_time
                hasMore = page.has_more
            }
            let snapshot = await OfflineCache.shared.merge(
                userId: userId,
                casts: incoming,
                deleted: deleted,
                serverTime: cursor
            )
            records = snapshot.records
            lastSync = snapshot.lastSync
            offline = false
        } catch {
            offline = true
            self.error = error.localizedDescription
            if force || records.isEmpty {
                showError = true
            }
        }
    }
}
