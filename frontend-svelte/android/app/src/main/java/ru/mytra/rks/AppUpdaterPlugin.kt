package ru.mytra.rks

import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

@CapacitorPlugin(name = "AppUpdater")
class AppUpdaterPlugin : Plugin() {

    @PluginMethod
    fun getVersion(call: PluginCall) {
        try {
            val info = context.packageManager.getPackageInfo(context.packageName, 0)
            val result = JSObject()
            result.put("versionName", info.versionName ?: "")
            @Suppress("DEPRECATION")
            result.put("versionCode", info.versionCode)
            call.resolve(result)
        } catch (e: Exception) {
            call.reject("Не удалось получить версию: ${e.message}")
        }
    }

    @PluginMethod
    fun install(call: PluginCall) {
        val url = call.getString("url")
        if (url.isNullOrBlank()) {
            call.reject("Не передан url")
            return
        }
        val expectedSha = call.getString("sha256")
        Thread {
            try {
                context.cacheDir.listFiles { f -> f.name.startsWith("mytrago-update") }?.forEach { it.delete() }
                val conn = URL(url).openConnection() as HttpURLConnection
                conn.connectTimeout = 15000
                conn.readTimeout = 180000
                conn.instanceFollowRedirects = true
                conn.connect()
                if (conn.responseCode !in 200..299) {
                    call.reject("HTTP ${conn.responseCode}")
                    return@Thread
                }
                val file = File(context.cacheDir, "mytrago-update.apk")
                conn.inputStream.use { input ->
                    file.outputStream().use { output -> input.copyTo(output) }
                }
                if (!expectedSha.isNullOrBlank()) {
                    val sha = MessageDigest.getInstance("SHA-256").digest(file.readBytes())
                        .joinToString("") { "%02x".format(it) }
                    if (!sha.equals(expectedSha, ignoreCase = true)) {
                        call.reject("Контрольная сумма APK не совпала")
                        return@Thread
                    }
                }
                val uri: Uri = FileProvider.getUriForFile(
                    context, "${context.packageName}.fileprovider", file
                )
                val intent = Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(uri, "application/vnd.android.package-archive")
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(intent)
                call.resolve()
            } catch (e: Exception) {
                call.reject("Ошибка загрузки: ${e.message}")
            }
        }.start()
    }
}
