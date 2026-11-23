package com.example.zshu.data

import kotlinx.serialization.encodeToString
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class OfflineCacheTest {
    @get:Rule
    val temp = TemporaryFolder()

    private fun record(id: Int) = CastRecord(
        id = id,
        ts = id.toLong(),
        mode = "数字问卦",
        question = "问题 $id",
        hexagram = "乾为天",
        detail = "测试"
    )

    @Test
    fun mergeAppliesDeletionAndKeepsNewestFirst() {
        val cache = OfflineCache.forDirectory(temp.newFolder("cache"))
        cache.merge(1, listOf(record(1), record(2), record(3)), emptyList(), 100L)

        val result = cache.merge(1, listOf(record(4)), listOf(2), 200L)

        assertEquals(listOf(4, 3, 1), result.records.map { it.id })
        assertEquals(200L, result.lastSync)
    }

    @Test
    fun mergeKeepsAtMostTwoHundredRecords() {
        val cache = OfflineCache.forDirectory(temp.newFolder("cache"))
        val result = cache.merge(1, (1..210).map { record(it) }, emptyList(), 1L)

        assertEquals(200, result.records.size)
        assertEquals(210, result.records.first().id)
        assertEquals(11, result.records.last().id)
    }

    @Test
    fun expiredCacheIsRemoved() {
        val dir = temp.newFolder("cache")
        val cache = OfflineCache.forDirectory(dir)
        val stale = OfflineCache.Stored(
            savedAt = System.currentTimeMillis() - 8L * 24 * 3600 * 1000,
            lastSync = 10L,
            records = listOf(record(1))
        )
        File(dir, "records-1.json").writeText(
            ApiClient.json.encodeToString(OfflineCache.Stored.serializer(), stale)
        )

        val loaded = cache.load(1)

        assertTrue(loaded.records.isEmpty())
        assertFalse(File(dir, "records-1.json").exists())
    }

    @Test
    fun updateKeepsCursorAndWritesAnalysis() {
        val cache = OfflineCache.forDirectory(temp.newFolder("cache"))
        cache.merge(1, listOf(record(1), record(2)), emptyList(), 100L)

        cache.update(1, record(2).copy(analysis = "AI 回答", aiAt = 123L))

        val loaded = cache.load(1)
        assertEquals("AI 回答", loaded.records.first { it.id == 2 }.analysis)
        assertEquals(100L, loaded.lastSync)
    }

    @Test
    fun clearRemovesOnlyTargetUser() {
        val dir = temp.newFolder("cache")
        val cache = OfflineCache.forDirectory(dir)
        cache.merge(1, listOf(record(1)), emptyList(), 1L)
        cache.merge(2, listOf(record(2)), emptyList(), 1L)

        cache.clear(1)

        assertTrue(cache.load(1).records.isEmpty())
        assertEquals(1, cache.load(2).records.size)
    }
}
