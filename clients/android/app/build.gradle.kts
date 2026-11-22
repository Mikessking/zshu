plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

fun cfg(name: String, fallback: String): String =
    (project.findProperty(name) as String?)?.takeIf { it.isNotBlank() } ?: fallback

val cacheDays = cfg("ZSHU_CACHE_DAYS", "7").toLong()
val cacheTtlSeconds = cacheDays * 86400L
val cacheMaxBytes = cfg("ZSHU_CACHE_BYTES", "20971520").toLong()

android {
    namespace = "com.example.zshu"
    compileSdk = 35

    defaultConfig {
        applicationId = cfg("ZSHU_ANDROID_APPLICATION_ID", "com.example.zshu")
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        buildConfigField("String", "DEEP_LINK_SCHEME", "\"${cfg("ZSHU_DEEP_LINK_SCHEME", "zshu")}\"")
        buildConfigField("String", "LINK_HOST", "\"${cfg("ZSHU_LINK_HOST", "")}\"")
        buildConfigField("long", "CACHE_TTL_SECONDS", "${cacheTtlSeconds}L")
        buildConfigField("int", "CACHE_MAX_RECORDS", cfg("ZSHU_CACHE_RECORDS", "200"))
        buildConfigField("long", "CACHE_MAX_BYTES", "${cacheMaxBytes}L")

        manifestPlaceholders["deepLinkScheme"] = cfg("ZSHU_DEEP_LINK_SCHEME", "zshu")
        manifestPlaceholders["linkHost"] = cfg("ZSHU_LINK_HOST", "example.com")
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildTypes {
        debug {
            // 本地调试默认走 adb reverse；模拟器可改为 http://10.0.2.2:8787
            buildConfigField(
                "String",
                "API_BASE_URL",
                "\"${cfg("ZSHU_DEBUG_API_BASE_URL", "http://127.0.0.1:8787")}\""
            )
        }
        release {
            buildConfigField(
                "String",
                "API_BASE_URL",
                "\"${cfg("ZSHU_API_BASE_URL", "https://example.com")}\""
            )
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.09.03"))
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation("androidx.activity:activity-ktx:1.9.2")
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.6")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.6")
    implementation("androidx.navigation:navigation-compose:2.8.0")

    implementation("com.squareup.retrofit2:retrofit:2.11.0")
    implementation("com.squareup.retrofit2:converter-kotlinx-serialization:2.11.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    implementation("androidx.security:security-crypto:1.1.0-alpha06")

    implementation(platform("com.google.firebase:firebase-bom:33.4.0"))
    implementation("com.google.firebase:firebase-messaging")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.8.1")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")

    androidTestImplementation(platform("androidx.compose:compose-bom:2024.09.03"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")

    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

// 没有 google-services.json 时仍然可以编译和登录，只是收不到 FCM 推送。
if (file("google-services.json").exists()) {
    apply(plugin = "com.google.gms.google-services")
}
