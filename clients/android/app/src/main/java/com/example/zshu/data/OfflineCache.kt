package com.example.zshu.data

import android.content.Context
import com.example.zshu.config.AppConfig
import kotlinx.serialization.Serializable
import java.io.File
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

private fun defaultCacheDir(context: Context): File =
    File(context.applicationContext.filesDir, "offline")

/** 按用户分文件保存，7 天过期、最多 200 条、总量不超过 20MB。 */
class OfflineCache private constructor(private val dir: File) {
    @Serializable
    data class Stored(
        val savedAt: Long = 0,
        val lastSync: Long = 0,
        val records: List<CastRecord> = emptyList()
    )

    constructor(context: Context) : this(defaultCacheDir(context))

    init {
        dir.mkdirs()
    }

    private val json = ApiClient.json

    fun load(userId: Int): Stored = synchronized(lockFor(userId)) {
        val file = file(userId)
        if (!file.exists()) return@synchronized Stored()
        val stored = runCatching {
            json.decodeFromString(Stored.serializer(), file.readText())
        }.getOrNull() ?: return@synchronized Stored()
        if (System.currentTimeMillis() - stored.savedAt > AppConfig.cacheTtlSeconds * 1000) {
            file.delete()
            return@synchronized Stored()
        }
        stored
    }

    fun merge(
        userId: Int,
        casts: List<CastRecord>,
        deleted: List<Int>,
        serverTime: Long
    ): Stored = synchronized(lockFor(userId)) {
        // load 与 writeAtomic 使用同一把可重入锁，避免读改写被其他实例穿插。
        val current = load(userId)
        val byId = LinkedHashMap<Int, CastRecord>()
        current.records.forEach { byId[it.id] = it }
        deleted.forEach { byId.remove(it) }
        casts.forEach { byId[it.id] = it }

        var records = byId.values
            .sortedByDescending { it.ts }
            .take(AppConfig.maxCachedRecords)
        var stored = Stored(
            savedAt = System.currentTimeMillis(),
            lastSync = maxOf(current.lastSync, serverTime),
            records = records
        )
        var text = json.encodeToString(Stored.serializer(), stored)
        while (text.toByteArray(Charsets.UTF_8).size > AppConfig.maxCacheBytes && records.isNotEmpty()) {
            records = records.dropLast(1)
            stored = stored.copy(records = records)
            text = json.encodeToString(Stored.serializer(), stored)
        }
        writeAtomic(userId, file(userId), text)
        stored
    }

    fun clear(userId: Int) {
        synchronized(lockFor(userId)) {
            file(userId).delete()
        }
    }

    /** 单条记录更新（如 AI 回答写回）并保持同步游标不变。 */
    fun update(userId: Int, record: CastRecord): Stored = synchronized(lockFor(userId)) {
        val current = load(userId)
        merge(userId, listOf(record), emptyList(), current.lastSync)
    }

    /** 删除单条记录并立即落盘；返回合并后的缓存。 */
    fun remove(userId: Int, recordId: Int): Stored = synchronized(lockFor(userId)) {
        val current = load(userId)
        val stored = current.copy(
            savedAt = System.currentTimeMillis(),
            records = current.records.filterNot { it.id == recordId }
        )
        writeAtomic(userId, file(userId), json.encodeToString(Stored.serializer(), stored))
        stored
    }

    private fun file(userId: Int) = File(dir, "records-$userId.json")

    private fun writeAtomic(userId: Int, target: File, text: String) =
        synchronized(lockFor(userId)) {
            val parent = target.parentFile
            parent?.mkdirs()
            // 临时文件必须唯一，避免多个实例同时写同一个 .tmp 互相覆盖。
            val temp = File(parent, target.name + ".tmp-" + UUID.randomUUID())
            try {
                temp.writeText(text)
                // 同一目录内原子替换：写入失败时旧缓存仍然可用，不会出现文件丢失。
                try {
                    Files.move(
                        temp.toPath(),
                        target.toPath(),
                        StandardCopyOption.REPLACE_EXISTING,
                        StandardCopyOption.ATOMIC_MOVE
                    )
                } catch (error: AtomicMoveNotSupportedException) {
                    Files.move(
                        temp.toPath(),
                        target.toPath(),
                        StandardCopyOption.REPLACE_EXISTING
                    )
                }
            } finally {
                // move 成功后临时文件已不存在；失败时清理，避免残留。
                if (temp.exists()) temp.delete()
            }
        }

    companion object {
        /** 不同 ViewModel/Repository 会各自创建 OfflineCache，锁必须跨实例共享。 */
        private val userLocks = ConcurrentHashMap<Int, Any>()

        private fun lockFor(userId: Int): Any = userLocks.computeIfAbsent(userId) { Any() }

        /** 测试用：允许指定缓存目录，避免依赖 Android Context。 */
        fun forDirectory(directory: File): OfflineCache = OfflineCache(directory)
    }
}
