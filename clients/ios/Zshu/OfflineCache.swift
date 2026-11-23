import Foundation

/// 离线缓存：按用户分文件保存，7 天过期，最多 200 条，总量不超过 20MB。
actor OfflineCache {
    static let shared = OfflineCache()

    struct Snapshot: Codable {
        var savedAt: Date = Date()
        var lastSync: Int64 = 0
        var records: [CastRecord] = []
    }

    func load(userId: Int) -> Snapshot {
        guard let snapshot = read(userId) else { return Snapshot() }
        if Date().timeIntervalSince(snapshot.savedAt) > AppConfig.cacheTTL {
            try? FileManager.default.removeItem(at: fileURL(userId))
            return Snapshot()
        }
        return snapshot
    }

    /// 把服务端变更合并进缓存：先应用删除，再覆盖同 ID，最后按时间倒序截断。
    func merge(
        userId: Int,
        casts: [CastRecord],
        deleted: [Int],
        serverTime: Int64
    ) -> Snapshot {
        var snapshot = load(userId: userId)
        var byId = Dictionary(uniqueKeysWithValues: snapshot.records.map { ($0.id, $0) })
        for id in deleted {
            byId.removeValue(forKey: id)
        }
        for record in casts {
            byId[record.id] = record
        }
        var records = byId.values.sorted { $0.ts > $1.ts }
        if records.count > AppConfig.maxCachedRecords {
            records = Array(records.prefix(AppConfig.maxCachedRecords))
        }
        snapshot.records = records
        snapshot.lastSync = max(snapshot.lastSync, serverTime)
        snapshot.savedAt = Date()
        write(userId, snapshot)
        return snapshot
    }

    func clear(userId: Int) {
        try? FileManager.default.removeItem(at: fileURL(userId))
    }

    private func fileURL(_ userId: Int) -> URL {
        // Application Support 不会被系统在存储紧张时随意清理，且排除 iCloud 备份。
        var base = FileManager.default
            .urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Zshu", isDirectory: true)
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? base.setResourceValues(values)
        return base.appendingPathComponent("records-\(userId).json")
    }

    private func read(_ userId: Int) -> Snapshot? {
        guard let data = try? Data(contentsOf: fileURL(userId)) else { return nil }
        return try? JSONDecoder().decode(Snapshot.self, from: data)
    }

    private func write(_ userId: Int, _ snapshot: Snapshot) {
        let encoder = JSONEncoder()
        guard var data = try? encoder.encode(snapshot) else { return }
        // 超出 20MB 时从最旧的记录开始剔除，避免写盘失败。
        if data.count > AppConfig.maxCacheBytes {
            var trimmed = snapshot
            while !trimmed.records.isEmpty, data.count > AppConfig.maxCacheBytes {
                trimmed.records.removeLast()
                data = (try? encoder.encode(trimmed)) ?? data
            }
        }
        try? data.write(to: fileURL(userId), options: .atomic)
    }
}
