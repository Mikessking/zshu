package com.example.zshu.data

import android.content.Context
import com.example.zshu.config.AppConfig
import kotlinx.serialization.Serializable
import java.io.File
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption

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

    fun load(userId: Int): Stored {
        val file = file(userId)
        if (!file.exists()) return Stored()
        val stored = runCatching {
            json.decodeFromString(Stored.serializer(), file.readText())
        }.getOrNull() ?: return Stored()
        if (System.currentTimeMillis() - stored.savedAt > AppConfig.cacheTtlSeconds * 1000) {
            file.delete()
            return Stored()
        }
        return stored
    }

    fun merge(
        userId: Int,
        casts: List<CastRecord>,
        deleted: List<Int>,
        serverTime: Long
    ): Stored {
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
        writeAtomic(file(userId), text)
        return stored
    }

    fun clear(userId: Int) {
        file(userId).delete()
    }

    /** 单条记录更新（如 AI 回答写回）并保持同步游标不变。 */
    fun update(userId: Int, record: CastRecord): Stored {
        val current = load(userId)
        return merge(userId, listOf(record), emptyList(), current.lastSync)
    }

    /** 删除单条记录并立即落盘；返回合并后的缓存。 */
    fun remove(userId: Int, recordId: Int): Stored {
        val current = load(userId)
        val stored = current.copy(
            savedAt = System.currentTimeMillis(),
            records = current.records.filterNot { it.id == recordId }
        )
        writeAtomic(file(userId), json.encodeToString(Stored.serializer(), stored))
        return stored
    }

    private fun file(userId: Int) = File(dir, "records-$userId.json")

    private fun writeAtomic(target: File, text: String) {
        val temp = File(target.parentFile, target.name + ".tmp")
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
    }

    companion object {
        /** 测试用：允许指定缓存目录，避免依赖 Android Context。 */
        fun forDirectory(directory: File): OfflineCache = OfflineCache(directory)
    }
}
