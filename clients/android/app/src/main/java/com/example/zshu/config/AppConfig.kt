package com.example.zshu.config

import com.example.zshu.BuildConfig

object AppConfig {
    val baseUrl: String = BuildConfig.API_BASE_URL.trimEnd('/') + "/"
    val deepLinkScheme: String = BuildConfig.DEEP_LINK_SCHEME.lowercase()
    val linkHost: String = BuildConfig.LINK_HOST.lowercase()
    val appVersion: String = BuildConfig.VERSION_NAME

    // 离线缓存（与 iOS 保持一致）：7 天 / 200 条 / 20MB。
    val cacheTtlSeconds: Long = BuildConfig.CACHE_TTL_SECONDS
    val maxCachedRecords: Int = BuildConfig.CACHE_MAX_RECORDS
    val maxCacheBytes: Long = BuildConfig.CACHE_MAX_BYTES

    const val pageSize = 20
    const val syncLimit = 200
}
