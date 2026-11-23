package com.example.zshu.push

import android.Manifest
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.example.zshu.MainActivity
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import java.util.UUID

class ZshuMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        PushHelper.onNewToken(this, token)
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val title = message.notification?.title ?: message.data["title"] ?: "天枢"
        val body = message.notification?.body ?: message.data["body"] ?: ""
        val deepLink = message.data["deep_link"]

        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            if (!deepLink.isNullOrBlank()) data = Uri.parse(deepLink)
        }
        // 每条通知使用独立 id，并同时作为 PendingIntent requestCode，避免点旧通知跳到最新深链。
        val notificationId = notificationId(message.messageId)
        val pendingIntent = PendingIntent.getActivity(
            this,
            notificationId,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notification = NotificationCompat.Builder(this, "zshu_default")
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(body)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
            .build()

        val allowed = Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.POST_NOTIFICATIONS
        ) == PackageManager.PERMISSION_GRANTED
        if (allowed) {
            NotificationManagerCompat.from(this).notify(notificationId, notification)
        }
    }

    private fun notificationId(messageId: String?): Int {
        val raw = messageId?.hashCode() ?: UUID.randomUUID().hashCode()
        val id = raw and Int.MAX_VALUE
        return if (id == 0) 1 else id
    }
}
