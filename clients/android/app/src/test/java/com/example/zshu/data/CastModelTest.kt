package com.example.zshu.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class CastModelTest {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    /** 与服务端 /cast 实际响应保持一致，防止客户端模型再次漂移。 */
    private val sample = """
        {
          "ok": true,
          "cast": {
            "time": "2026-11-22 17:25:32",
            "mode": "数字问卦 · 137 / 246",
            "question": "e2e_check",
            "vals": [8, 7, 8, 7, 9, 7],
            "ben": {"name": "天水讼", "meaning": "争讼·警惕·求和中正", "bin": "010111", "order_no": 6},
            "upper": {"name": "乾", "bin": "111", "wx": "金"},
            "lower": {"name": "坎", "bin": "010", "wx": "水"},
            "lines": [
              {"index": 0, "position": "初", "name": "初六", "value": 8, "yang": false, "moving": false},
              {"index": 1, "position": "二", "name": "九二", "value": 7, "yang": true, "moving": false},
              {"index": 2, "position": "三", "name": "六三", "value": 8, "yang": false, "moving": false},
              {"index": 3, "position": "四", "name": "九四", "value": 7, "yang": true, "moving": false},
              {"index": 4, "position": "五", "name": "九五", "value": 9, "yang": true, "moving": true},
              {"index": 5, "position": "上", "name": "上九", "value": 7, "yang": true, "moving": false}
            ],
            "moving": [{"index": 4, "position": "五", "name": "九五", "value": 9, "yang": true, "moving": true}],
            "hu": {"name": "风火家人", "meaning": "家庭·内治·和睦", "bin": "101011", "order_no": 37},
            "bian": {"name": "火水未济", "meaning": "未完成·待续·谨慎", "bin": "010101", "order_no": 64},
            "cuo": {"name": "地雷复", "meaning": "回复·复苏·归正", "bin": "100000", "order_no": 24},
            "zong": {"name": "水天需", "meaning": "等待·蓄势·诚信", "bin": "111010", "order_no": 5},
            "tiyong": "体卦 坎（水，正北）；用卦 乾（金，西北）……",
            "lines_text": "少阴、少阳、少阴、少阳、老阳、少阳",
            "moving_text": "九五",
            "detail": "乾上 坎下 · 第 6 卦 · 动爻 九五",
            "record_id": 12
          }
        }
    """.trimIndent()

    @Test
    fun parsesFullCastResponse() {
        val response = json.decodeFromString(CastResponse.serializer(), sample)

        assertEquals("天水讼", response.cast.ben.name)
        assertEquals("2026-11-22 17:25:32", response.cast.time)
        assertEquals("数字问卦 · 137 / 246", response.cast.mode)
        assertEquals("e2e_check", response.cast.question)
        assertEquals(listOf(8, 7, 8, 7, 9, 7), response.cast.vals)
        assertEquals("风火家人", response.cast.hu?.name)
        assertEquals("火水未济", response.cast.bian?.name)
        assertEquals("地雷复", response.cast.cuo?.name)
        assertEquals("水天需", response.cast.zong?.name)
        assertEquals(6, response.cast.lines.size)
        assertEquals("九五", response.cast.movingText)
        assertEquals(12, response.cast.recordId)
        assertEquals(1, response.cast.lines.count { it.moving })
        assertTrue(response.cast.tiyong!!.contains("坎"))
    }

    @Test
    fun randomRequestNeedsNoNumbers() {
        val body = json.encodeToString(
            CastRequest.serializer(),
            CastRequest(mode = "random", question = "")
        )

        assertTrue(body.contains("\"mode\":\"random\""))
        assertTrue(body.contains("\"numbers\":[]"))
    }
}
