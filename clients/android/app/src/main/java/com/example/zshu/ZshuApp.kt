package com.example.zshu

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import com.example.zshu.data.ApiClient
import com.example.zshu.data.LocalPrefs
import com.example.zshu.data.TokenStore
import com.example.zshu.ui.theme.ThemeStore

class ZshuApp : Application() {
    override fun onCreate() {
        super.onCreate()
        instance = this
        TokenStore.init(this)
        ThemeStore.init(this)
        LocalPrefs.init(this)
        ApiClient.init()
        createNotificationChannel()
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                "zshu_default",
                "天枢通知",
                NotificationManager.IMPORTANCE_DEFAULT
            )
            getSystemService(NotificationManager::class.java)
                .createNotificationChannel(channel)
        }
    }

    companion object {
        lateinit var instance: ZshuApp
            private set
    }
}
