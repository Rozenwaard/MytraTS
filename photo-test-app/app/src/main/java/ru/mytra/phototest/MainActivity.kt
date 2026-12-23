package ru.mytra.phototest

import android.Manifest
import android.content.ContentValues
import android.content.pm.PackageManager
import android.graphics.BitmapFactory
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.FocusMeteringAction
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.exifinterface.media.ExifInterface
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.OutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class MainActivity : AppCompatActivity() {

    private lateinit var root: FrameLayout
    private lateinit var labelInput: EditText
    private lateinit var scenarioInput: EditText
    private lateinit var statusText: TextView

    private var overlay: FrameLayout? = null
    private var previewView: PreviewView? = null
    private var camera: Camera? = null
    private var imageCapture: ImageCapture? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var capturing = false
    private var currentMode = "current"
    private var testLabel = ""
    private var testScenario = ""
    private var pendingMode: String? = null
    private val executor = Executors.newSingleThreadExecutor()

    private val cameraPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            pendingMode?.let { mode ->
                pendingMode = null
                currentMode = mode
                showPreview()
            }
        } else {
            pendingMode = null
            statusText.text = "Доступ к камере запрещён"
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        buildUi()
    }

    private fun buildUi() {
        root = FrameLayout(this)
        root.setBackgroundColor(Color.parseColor("#F4F2EE"))
        setContentView(root)

        val scroll = ScrollView(this)
        val content = LinearLayout(this)
        content.orientation = LinearLayout.VERTICAL
        content.setPadding(dp(16), dp(20), dp(16), dp(24))
        scroll.addView(content)

        val title = TextView(this)
        title.text = "Mytra PhotoTest"
        title.textSize = 24f
        title.setTextColor(Color.parseColor("#1F2937"))
        content.addView(title)

        val hint = TextView(this)
        hint.text = "Отдельный полигон: raw JPEG в полном разрешении, без watermark и юбки. " +
            "Сними 2–3 объекта разными сценариями, затем экспортируй ZIP."
        hint.textSize = 14f
        hint.setTextColor(Color.parseColor("#6B7280"))
        val hintLp = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        )
        hintLp.topMargin = dp(8)
        content.addView(hint, hintLp)

        val labelTitle = TextView(this)
        labelTitle.text = "Объект"
        labelTitle.setTextColor(Color.parseColor("#1F2937"))
        val labelTitleLp = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        )
        labelTitleLp.topMargin = dp(16)
        content.addView(labelTitle, labelTitleLp)

        labelInput = EditText(this)
        labelInput.hint = "ПУ-1 табло / акт / щиток"
        labelInput.setTextColor(Color.parseColor("#1F2937"))
        labelInput.setTextSize(16f)
        content.addView(labelInput)

        val scenarioTitle = TextView(this)
        scenarioTitle.text = "Сценарий"
        scenarioTitle.setTextColor(Color.parseColor("#1F2937"))
        val scenarioTitleLp = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        )
        scenarioTitleLp.topMargin = dp(12)
        content.addView(scenarioTitle, scenarioTitleLp)

        scenarioInput = EditText(this)
        scenarioInput.hint = "normal / low_light / glare / far"
        scenarioInput.setTextColor(Color.parseColor("#1F2937"))
        scenarioInput.setTextSize(16f)
        content.addView(scenarioInput)

        val modes = listOf(
            Triple("current", "Текущий: 350 мс + 1 кадр", "#85956e"),
            Triple("af", "AF-wait + 1 кадр", "#4F6D5A"),
            Triple("burst3", "AF-wait + 3 кадра", "#4F6D5A"),
            Triple("burst5", "AF-wait + 5 кадров", "#4F6D5A")
        )
        for ((mode, titleText, color) in modes) {
            val b = Button(this)
            b.text = titleText
            b.textSize = 15f
            b.setTextColor(Color.WHITE)
            b.setBackgroundColor(Color.parseColor(color))
            b.setOnClickListener { startMode(mode) }
            val lp = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(52)
            )
            lp.topMargin = dp(10)
            content.addView(b, lp)
        }

        val export = Button(this)
        export.text = "Экспортировать ZIP"
        export.textSize = 15f
        export.setTextColor(Color.parseColor("#1F2937"))
        export.setBackgroundColor(Color.parseColor("#D9E2F3"))
        export.setOnClickListener { exportZip() }
        val exportLp = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(52)
        )
        exportLp.topMargin = dp(18)
        content.addView(export, exportLp)

        statusText = TextView(this)
        statusText.text = "Готов к съёмке."
        statusText.textSize = 14f
        statusText.setTextColor(Color.parseColor("#374151"))
        val statusLp = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        )
        statusLp.topMargin = dp(14)
        content.addView(statusText, statusLp)

        root.addView(scroll)
    }

    private fun startMode(mode: String) {
        if (capturing) return
        testLabel = labelInput.text.toString().trim()
        testScenario = scenarioInput.text.toString().trim().ifBlank { "normal" }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            pendingMode = mode
            cameraPermission.launch(Manifest.permission.CAMERA)
            return
        }
        currentMode = mode
        showPreview()
    }

    private fun showPreview() {
        val infoText = "${currentMode.uppercase()} · ${testLabel.ifBlank { "object" }} · $testScenario"
        val ov = FrameLayout(this)
        ov.setBackgroundColor(Color.BLACK)
        val pv = PreviewView(this)
        ov.addView(pv, FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        val info = TextView(this)
        info.text = infoText
        info.setTextColor(Color.WHITE)
        info.textSize = 16f
        info.setBackgroundColor(Color.parseColor("#CC000000"))
        info.setPadding(dp(12), dp(10), dp(12), dp(10))
        ov.addView(info, FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP))

        val bar = LinearLayout(this)
        bar.orientation = LinearLayout.HORIZONTAL
        bar.setBackgroundColor(Color.parseColor("#CC000000"))
        bar.setPadding(dp(8), dp(8), dp(8), dp(8))
        val cancel = Button(this)
        cancel.text = "Отмена"
        cancel.setOnClickListener {
            if (!capturing) hidePreview()
        }
        val capture = Button(this)
        capture.text = "Снять"
        capture.setOnClickListener { captureSeries() }
        bar.addView(cancel, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        bar.addView(capture, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        ov.addView(bar, FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM).apply {
            bottomMargin = dp(24)
        })

        root.addView(ov, FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        overlay = ov
        previewView = pv
        startCamera()
    }

    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                val provider = future.get()
                cameraProvider = provider
                val pv = previewView ?: return@addListener
                val preview = Preview.Builder().build().also { it.surfaceProvider = pv.surfaceProvider }
                val capture = ImageCapture.Builder().setTargetRotation(pv.display.rotation).build()
                imageCapture = capture
                provider.unbindAll()
                camera = provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, capture)
            } catch (e: Exception) {
                statusText.text = "Ошибка камеры: ${e.message}"
                hidePreview()
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun captureSeries() {
        if (capturing) return
        capturing = true
        val count = when (currentMode) {
            "burst3" -> 3
            "burst5" -> 5
            else -> 1
        }
        val base = File(getExternalFilesDir(null) ?: filesDir, "photo-tests")
        val stamp = SimpleDateFormat("yyyyMMdd-HHmmss-SSS", Locale.US).format(Date())
        val dir = File(
            base,
            "${stamp}_${safeName(testLabel, "object")}_${safeName(testScenario, "scenario")}_${safeName(currentMode, "mode")}"
        )
        dir.mkdirs()
        val startedAt = System.currentTimeMillis()
        val entries = JSONArray()
        statusText.text = "Фокусировка…"

        if (currentMode == "current") {
            focusCenter()
            Handler(Looper.getMainLooper()).postDelayed({
                captureNext(dir, base, entries, 0, count, startedAt, 350L, false)
            }, 350)
        } else {
            focusAndWait(1500L) { ok, focusMs ->
                captureNext(dir, base, entries, 0, count, startedAt, focusMs, ok)
            }
        }
    }

    private fun captureNext(
        dir: File,
        base: File,
        entries: JSONArray,
        index: Int,
        count: Int,
        startedAt: Long,
        focusMs: Long,
        focusOk: Boolean,
    ) {
        if (index >= count) {
            finishSeries(dir, base, entries, count, startedAt, focusMs, focusOk)
            return
        }
        val capture = imageCapture
        if (capture == null) {
            failSeries("Камера не готова")
            return
        }
        val file = File(dir, "raw_${index + 1}.jpg")
        val output = ImageCapture.OutputFileOptions.Builder(file).build()
        val frameStarted = System.currentTimeMillis()
        capture.takePicture(output, executor, object : ImageCapture.OnImageSavedCallback {
            override fun onImageSaved(results: ImageCapture.OutputFileResults) {
                try {
                    val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    BitmapFactory.decodeFile(file.absolutePath, opts)
                    val orientation = try {
                        ExifInterface(file.absolutePath).getAttributeInt(
                            ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL
                        )
                    } catch (_: Exception) {
                        ExifInterface.ORIENTATION_NORMAL
                    }
                    val entry = JSONObject()
                    entry.put("file", file.name)
                    entry.put("width", opts.outWidth)
                    entry.put("height", opts.outHeight)
                    entry.put("orientation", orientation)
                    entry.put("bytes", file.length())
                    entry.put("ms", System.currentTimeMillis() - frameStarted)
                    entries.put(entry)
                    captureNext(dir, base, entries, index + 1, count, startedAt, focusMs, focusOk)
                } catch (e: Exception) {
                    failSeries("Ошибка обработки кадра: ${e.message}")
                }
            }

            override fun onError(exc: ImageCaptureException) {
                failSeries("Ошибка съёмки: ${exc.message}")
            }
        })
    }

    private fun finishSeries(
        dir: File,
        base: File,
        entries: JSONArray,
        count: Int,
        startedAt: Long,
        focusMs: Long,
        focusOk: Boolean,
    ) {
        try {
            val meta = JSONObject()
            meta.put("device", "${Build.MANUFACTURER} ${Build.MODEL}")
            meta.put("android", Build.VERSION.SDK_INT)
            meta.put("mode", currentMode)
            meta.put("label", testLabel)
            meta.put("scenario", testScenario)
            meta.put("requestedFrames", count)
            meta.put("focusMs", focusMs)
            meta.put("focusSuccessful", if (currentMode == "current") JSONObject.NULL else focusOk)
            meta.put("totalMs", System.currentTimeMillis() - startedAt)
            meta.put("frames", entries)
            File(dir, "meta.json").writeText(meta.toString(2), Charsets.UTF_8)
            val total = System.currentTimeMillis() - startedAt
            val rel = dir.relativeTo(base).path
            capturing = false
            runOnUiThread {
                statusText.text = "Готово: ${entries.length()} кадр(ов), фокус $focusMs мс, всего $total мс.\nПапка: $rel"
                hidePreview()
            }
        } catch (e: Exception) {
            failSeries("Ошибка записи метаданных: ${e.message}")
        }
    }

    private fun failSeries(message: String) {
        capturing = false
        runOnUiThread {
            statusText.text = message
            hidePreview()
        }
    }

    private fun hidePreview() {
        try {
            cameraProvider?.unbindAll()
        } catch (_: Exception) {
        }
        cameraProvider = null
        camera = null
        imageCapture = null
        previewView = null
        val ov = overlay
        if (ov != null) (ov.parent as? ViewGroup)?.removeView(ov)
        overlay = null
        capturing = false
    }

    private fun focusCenter() {
        val cam = camera ?: return
        val pv = previewView ?: return
        if (pv.width <= 0 || pv.height <= 0) return
        val point = pv.meteringPointFactory.createPoint(pv.width / 2f, pv.height / 2f)
        val action = FocusMeteringAction.Builder(
            point,
            FocusMeteringAction.FLAG_AF or FocusMeteringAction.FLAG_AE
        ).setAutoCancelDuration(2, TimeUnit.SECONDS).build()
        cam.cameraControl.startFocusAndMetering(action)
    }

    private fun focusAndWait(timeoutMs: Long, onDone: (Boolean, Long) -> Unit) {
        val cam = camera ?: return onDone(false, 0L)
        val pv = previewView ?: return onDone(false, 0L)
        if (pv.width <= 0 || pv.height <= 0) return onDone(false, 0L)
        val point = pv.meteringPointFactory.createPoint(pv.width / 2f, pv.height / 2f)
        val action = FocusMeteringAction.Builder(
            point,
            FocusMeteringAction.FLAG_AF or FocusMeteringAction.FLAG_AE
        ).setAutoCancelDuration(2, TimeUnit.SECONDS).build()
        val started = System.currentTimeMillis()
        val done = AtomicBoolean(false)
        val finish: (Boolean) -> Unit = { ok ->
            if (done.compareAndSet(false, true)) {
                runOnUiThread { onDone(ok, System.currentTimeMillis() - started) }
            }
        }
        try {
            val future = cam.cameraControl.startFocusAndMetering(action)
            future.addListener({
                val ok = try {
                    future.get().isFocusSuccessful
                } catch (_: Exception) {
                    false
                }
                finish(ok)
            }, ContextCompat.getMainExecutor(this))
        } catch (_: Exception) {
            finish(false)
        }
        Handler(Looper.getMainLooper()).postDelayed({ finish(false) }, timeoutMs)
    }

    private fun exportZip() {
        val base = File(getExternalFilesDir(null) ?: filesDir, "photo-tests")
        if (!base.exists() || base.walkTopDown().none { it.isFile }) {
            statusText.text = "Нет тестовых данных для экспорта"
            return
        }
        statusText.text = "Собираю ZIP…"
        Thread {
            try {
                val stamp = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(Date())
                val name = "mytra-photo-test-$stamp.zip"
                val path: String
                if (Build.VERSION.SDK_INT >= 29) {
                    val values = ContentValues().apply {
                        put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                        put(MediaStore.MediaColumns.MIME_TYPE, "application/zip")
                        put(
                            MediaStore.MediaColumns.RELATIVE_PATH,
                            Environment.DIRECTORY_DOWNLOADS + "/MytraPhotoTest"
                        )
                    }
                    val resolver = contentResolver
                    val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                        ?: throw IllegalStateException("Не удалось создать ZIP в Download")
                    resolver.openOutputStream(uri)?.use { out -> writeZip(base, out) }
                        ?: throw IllegalStateException("Не удалось открыть ZIP")
                    path = "Download/MytraPhotoTest/$name"
                } else {
                    val dir = File(
                        getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: filesDir,
                        "MytraPhotoTest"
                    )
                    dir.mkdirs()
                    val zip = File(dir, name)
                    FileOutputStream(zip).use { out -> writeZip(base, out) }
                    path = zip.absolutePath
                }
                runOnUiThread { statusText.text = "ZIP сохранён: $path" }
            } catch (e: Exception) {
                runOnUiThread { statusText.text = "Ошибка экспорта: ${e.message}" }
            }
        }.start()
    }

    private fun writeZip(root: File, out: OutputStream) {
        ZipOutputStream(out).use { zip ->
            root.walkTopDown().filter { it.isFile }.forEach { file ->
                val entryName = file.relativeTo(root).path.replace('\\', '/')
                zip.putNextEntry(ZipEntry(entryName))
                file.inputStream().use { it.copyTo(zip) }
                zip.closeEntry()
            }
        }
    }

    private fun safeName(value: String, fallback: String): String {
        return value.trim().replace(Regex("[^\\p{L}\\p{N}_-]+"), "_").trim('_').take(40).ifBlank { fallback }
    }

    private fun dp(value: Int): Int = Math.round(value * resources.displayMetrics.density)

    override fun onDestroy() {
        try {
            cameraProvider?.unbindAll()
        } catch (_: Exception) {
        }
        executor.shutdownNow()
        super.onDestroy()
    }
}
