package ru.mytra.rks

import android.Manifest
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.view.Gravity
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.ViewGroup
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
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
import com.getcapacitor.JSObject
import com.getcapacitor.PermissionState
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.getcapacitor.annotation.Permission
import java.io.ByteArrayOutputStream
import java.io.File
import java.text.SimpleDateFormat
import java.util.concurrent.TimeUnit
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

// Нативный снимок из видеопотока CameraX: превью → стоп-кадр → ресайз 1600px →
// «юбка» (оранжевая полоса, белый текст) → JPEG + EXIF GPS.
@CapacitorPlugin(
    name = "CameraStream",
    permissions = [Permission(strings = [Manifest.permission.CAMERA], alias = "camera")]
)
class CameraStreamPlugin : Plugin() {

    private var overlay: FrameLayout? = null
    private var previewView: PreviewView? = null
    private var camera: Camera? = null
    private var imageCapture: ImageCapture? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var zoomLabel: TextView? = null
    private var zoomPlus: Button? = null
    private var zoomMinus: Button? = null
    private var torchButton: Button? = null
    private var torchOn = false
    private var scaleDetector: ScaleGestureDetector? = null
    private var confirmView: FrameLayout? = null
    private var currentZoom = 1f
    private var pendingCall: PluginCall? = null
    private var capturing = false
    // BV6300: фокус доезжает позже 350 мс; после 2.4 с снимаем 3 кадра и
    // выбираем самый резкий. Если резкость низкая — предлагаем переснять.
    private val captureWaitMs = 2400L
    private val captureFrames = 3
    private val retakeSharpnessThreshold = 80.0
    private var skirtText = ""
    private var topText = ""
    private var bottomText = ""
    private var lat = 0.0
    private var lng = 0.0
    private val executor = Executors.newSingleThreadExecutor()

    @PluginMethod
    fun prewarm(call: PluginCall) {
        val act = activity
        if (act == null) {
            call.reject("Нет activity")
            return
        }
        ProcessCameraProvider.getInstance(act)
        call.resolve()
    }

    @PluginMethod
    fun start(call: PluginCall) {
        if (pendingCall != null) {
            call.reject("Камера уже открыта")
            return
        }
        pendingCall = call
        skirtText = call.getString("skirtText") ?: ""
        topText = call.getString("topText") ?: ""
        bottomText = call.getString("bottomText") ?: ""
        lat = call.getDouble("lat") ?: 0.0
        lng = call.getDouble("lng") ?: 0.0
        if (getPermissionState("camera") != PermissionState.GRANTED) {
            requestPermissionForAlias("camera", call, "cameraPermissionCallback")
            return
        }
        showPreview()
    }

    @PluginMethod
    fun cameraPermissionCallback(call: PluginCall) {
        if (getPermissionState("camera") == PermissionState.GRANTED) {
            showPreview()
        } else {
            pendingCall?.reject("Доступ к камере запрещён")
            pendingCall = null
        }
        call.resolve()
    }

    @PluginMethod
    fun stop(call: PluginCall) {
        hidePreview()
        pendingCall?.resolve(JSObject().put("cancelled", true))
        pendingCall = null
        call.resolve()
    }

    private fun showPreview() {
        val act = activity
        if (act == null) {
            pendingCall?.reject("Нет activity")
            pendingCall = null
            return
        }
        act.runOnUiThread {
            val root = act.window.decorView.findViewById<ViewGroup>(android.R.id.content)
            val ov = FrameLayout(act)
            ov.setBackgroundColor(Color.BLACK)

            val pv = PreviewView(act)
            ov.addView(pv, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

            val focusRing = android.view.View(act)
            focusRing.background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.TRANSPARENT)
                setStroke(dp(2), Color.argb(230, 255, 255, 255))
            }
            val ringSize = dp(78)
            ov.addView(focusRing, FrameLayout.LayoutParams(
                ringSize, ringSize, Gravity.CENTER))

            val btnBar = LinearLayout(act)
            btnBar.orientation = LinearLayout.HORIZONTAL
            btnBar.setBackgroundColor(Color.parseColor("#CC000000"))
            btnBar.setPadding(dp(8), dp(8), dp(8), dp(8))
            val cancel = Button(act)
            cancel.text = "Отмена"
            cancel.setOnClickListener {
                hidePreview()
                pendingCall?.resolve(JSObject().put("cancelled", true))
                pendingCall = null
            }
            val capture = Button(act)
            capture.text = "Снять"
            capture.setOnClickListener { capturePhoto() }
            btnBar.addView(cancel, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            btnBar.addView(capture, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            ov.addView(btnBar, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM).apply {
                bottomMargin = navBarBottomMargin(act)
            })

            val zoomBar = LinearLayout(act)
            zoomBar.orientation = LinearLayout.VERTICAL
            zoomBar.gravity = Gravity.CENTER
            zoomBar.setBackgroundColor(Color.parseColor("#99000000"))
            zoomBar.setPadding(dp(6), dp(6), dp(6), dp(6))
            val zLabel = TextView(act)
            zLabel.text = "1.0×"
            zLabel.setTextColor(Color.WHITE)
            zLabel.textSize = 16f
            zLabel.gravity = Gravity.CENTER
            val zPlus = Button(act)
            zPlus.text = "+"
            zPlus.gravity = Gravity.CENTER
            zPlus.includeFontPadding = false
            zPlus.setPadding(0, 0, 0, 0)
            zPlus.minWidth = 0
            zPlus.minHeight = 0
            zPlus.textSize = 22f
            zPlus.setTextColor(Color.parseColor("#F47B20"))
            zPlus.typeface = Typeface.DEFAULT_BOLD
            zPlus.setOnClickListener { zoomBy(1.5f) }
            val zMinus = Button(act)
            zMinus.text = "−"
            zMinus.gravity = Gravity.CENTER
            zMinus.includeFontPadding = false
            zMinus.setPadding(0, 0, 0, 0)
            zMinus.minWidth = 0
            zMinus.minHeight = 0
            zMinus.textSize = 22f
            zMinus.setTextColor(Color.parseColor("#F47B20"))
            zMinus.typeface = Typeface.DEFAULT_BOLD
            zMinus.setOnClickListener { zoomBy(1f / 1.5f) }
            zoomBar.addView(zLabel)
            zoomBar.addView(zPlus, LinearLayout.LayoutParams(dp(56), dp(44)))
            zoomBar.addView(zMinus, LinearLayout.LayoutParams(dp(56), dp(44)))
            val torch = Button(act)
            torch.text = ""
            torch.setOnClickListener { toggleTorch(torch) }
            setTorchIcon(torch, false)
            zoomBar.addView(torch, LinearLayout.LayoutParams(dp(56), dp(44)))
            ov.addView(zoomBar, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.END or Gravity.CENTER_VERTICAL).apply { rightMargin = dp(10) })
            zoomLabel = zLabel
            zoomPlus = zPlus
            zoomMinus = zMinus
            torchButton = torch

            scaleDetector = ScaleGestureDetector(act, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
                override fun onScale(detector: ScaleGestureDetector): Boolean {
                    zoomBy(detector.scaleFactor)
                    return true
                }
            })
            pv.setOnTouchListener { _, event: MotionEvent ->
                scaleDetector?.onTouchEvent(event)
                true
            }

            root.addView(ov, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            overlay = ov
            previewView = pv
            startCamera()
        }
    }

    private fun startCamera() {
        val act = activity ?: return
        val future = ProcessCameraProvider.getInstance(act)
        future.addListener({
            try {
                val provider = future.get()
                cameraProvider = provider
                val pv = previewView ?: return@addListener
                val preview = Preview.Builder().build().also { it.surfaceProvider = pv.surfaceProvider }
                val capture = ImageCapture.Builder().setTargetRotation(pv.display.rotation).build()
                imageCapture = capture
                provider.unbindAll()
                camera = provider.bindToLifecycle(act, CameraSelector.DEFAULT_BACK_CAMERA, preview, capture)
                currentZoom = 1f
                applyZoomUi(1f)
            } catch (e: Exception) {
                hidePreview()
                pendingCall?.reject("Ошибка камеры: ${e.message}")
                pendingCall = null
            }
        }, ContextCompat.getMainExecutor(act))
    }

    private fun zoomBy(factor: Float) {
        val cam = camera ?: return
        val state = cam.cameraInfo.zoomState.value ?: return
        val target = (currentZoom * factor).coerceIn(state.minZoomRatio, state.maxZoomRatio)
        if (target == currentZoom) return
        currentZoom = target
        cam.cameraControl.setZoomRatio(target)
        applyZoomUi(target)
    }

    private fun applyZoomUi(value: Float) {
        currentZoom = value
        val state = camera?.cameraInfo?.zoomState?.value
        zoomLabel?.text = String.format(Locale.US, "%.1f×", value)
        zoomPlus?.isEnabled = state == null || value < state.maxZoomRatio - 0.01f
        zoomMinus?.isEnabled = state == null || value > state.minZoomRatio + 0.01f
    }

    private fun showConfirmation(dataUrl: String, lowQuality: Boolean = false) {
        val act = activity ?: return
        act.runOnUiThread {
            val ov = overlay ?: return@runOnUiThread
            val confirm = FrameLayout(act)
            confirm.setBackgroundColor(Color.BLACK)

            val image = ImageView(act)
            image.scaleType = ImageView.ScaleType.CENTER_CROP
            try {
                val bytes = Base64.decode(dataUrl.substringAfter(','), Base64.DEFAULT)
                image.setImageBitmap(BitmapFactory.decodeByteArray(bytes, 0, bytes.size))
            } catch (_: Exception) {
            }
            confirm.addView(image, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

            if (lowQuality) {
                val warning = TextView(act)
                warning.text = "Снимок получился нерезким. Лучше переснять."
                warning.setTextColor(Color.WHITE)
                warning.textSize = 16f
                warning.gravity = Gravity.CENTER
                warning.setBackgroundColor(Color.parseColor("#CCB45309"))
                warning.setPadding(dp(12), dp(10), dp(12), dp(10))
                confirm.addView(warning, FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP).apply {
                    topMargin = dp(32)
                })
            }

            val bar = LinearLayout(act)
            bar.orientation = LinearLayout.HORIZONTAL
            bar.setBackgroundColor(Color.parseColor("#CC000000"))
            bar.setPadding(dp(8), dp(8), dp(8), dp(8))
            val retake = Button(act)
            retake.text = "Переснять"
            retake.setOnClickListener {
                ov.removeView(confirmView)
                confirmView = null
                capturing = false
            }
            val use = Button(act)
            use.text = "Использовать"
            use.setOnClickListener {
                val res = JSObject().put("dataUrl", dataUrl)
                capturing = false
                resolveAfterHide(res)
            }
            bar.addView(retake, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            bar.addView(use, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            confirm.addView(bar, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM).apply {
                bottomMargin = navBarBottomMargin(act)
            })
            ov.addView(confirm, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            confirmView = confirm
        }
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

    private fun setTorchIcon(btn: Button, on: Boolean) {
        val id = if (on) R.drawable.ic_zap_filled else R.drawable.ic_zap
        val d = ContextCompat.getDrawable(context, id)
        if (d != null) {
            d.setTint(Color.parseColor("#F47B20"))
            btn.setCompoundDrawablesWithIntrinsicBounds(null, d, null, null)
        }
    }

    private fun toggleTorch(btn: Button) {
        val cam = camera ?: return
        val hasFlash = try {
            cam.cameraInfo.hasFlashUnit()
        } catch (e: Exception) {
            false
        }
        if (!hasFlash) return
        torchOn = !torchOn
        setTorchIcon(btn, torchOn)
        try {
            cam.cameraControl.enableTorch(torchOn)
        } catch (e: Exception) {
            torchOn = false
            setTorchIcon(btn, false)
            btn.setBackgroundColor(Color.TRANSPARENT)
        }
    }

    private fun capturePhoto() {
        if (capturing) return
        capturing = true
        val capture = imageCapture ?: run { capturing = false; return }
        focusCenter()
        Handler(Looper.getMainLooper()).postDelayed({
            captureFrames(capture, mutableListOf(), 0)
        }, captureWaitMs)
    }

    private fun captureFrames(capture: ImageCapture, files: MutableList<File>, index: Int) {
        if (index >= captureFrames) {
            processCapturedFrames(files)
            return
        }
        val file = File.createTempFile("mytra_capture_${index}_", ".jpg", context.cacheDir)
        val output = ImageCapture.OutputFileOptions.Builder(file).build()
        capture.takePicture(output, executor, object : ImageCapture.OnImageSavedCallback {
            override fun onImageSaved(results: ImageCapture.OutputFileResults) {
                files.add(file)
                captureFrames(capture, files, index + 1)
            }

            override fun onError(exc: ImageCaptureException) {
                file.delete()
                if (files.isEmpty()) {
                    capturing = false
                    rejectAfterHide("Ошибка съёмки: ${exc.message}")
                } else {
                    processCapturedFrames(files)
                }
            }
        })
    }

    private fun processCapturedFrames(files: List<File>) {
        try {
            if (files.isEmpty()) throw IllegalStateException("Нет снятых кадров")
            val scored = files.map { file -> file to sharpnessScore(file) }
            val best = scored.maxByOrNull { it.second }
                ?: throw IllegalStateException("Не удалось выбрать кадр")
            val lowQuality = best.second < retakeSharpnessThreshold
            val bmp = BitmapFactory.decodeFile(best.first.absolutePath)
                ?: throw IllegalStateException("Не удалось декодировать снимок")
            val resized = resizeTo2560(bmp)
            val withBars = addBars(resized)
            val dataUrl = encodeImage(withBars)
            resized.recycle()
            withBars.recycle()

            val res = JSObject().put("dataUrl", dataUrl)
            capturing = false
            if (currentZoom > 1.05f || lowQuality) {
                showConfirmation(dataUrl, lowQuality)
            } else {
                resolveAfterHide(res)
            }
        } catch (e: Exception) {
            capturing = false
            rejectAfterHide("Ошибка обработки: ${e.message}")
        } finally {
            files.forEach { it.delete() }
        }
    }

    // Оценка резкости по уменьшенной копии: дисперсия лапласиана в центре кадра.
    private fun sharpnessScore(file: File): Double {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        var sample = 1
        val maxDim = maxOf(bounds.outWidth, bounds.outHeight)
        while (maxDim / sample > 800) sample *= 2
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sample
            inMutable = false
        }
        val bmp = BitmapFactory.decodeFile(file.absolutePath, opts) ?: return 0.0
        val w = bmp.width
        val h = bmp.height
        if (w < 3 || h < 3) {
            bmp.recycle()
            return 0.0
        }
        val pixels = IntArray(w * h)
        bmp.getPixels(pixels, 0, w, 0, 0, w, h)
        bmp.recycle()
        val gray = FloatArray(w * h)
        for (i in pixels.indices) {
            val p = pixels[i]
            gray[i] = 0.299f * ((p shr 16) and 0xFF) +
                0.587f * ((p shr 8) and 0xFF) +
                0.114f * (p and 0xFF)
        }
        val x0 = (w * 0.15f).toInt()
        val x1 = (w * 0.85f).toInt()
        val y0 = (h * 0.15f).toInt()
        val y1 = (h * 0.85f).toInt()
        var sum = 0.0
        var sumSq = 0.0
        var n = 0
        for (y in (y0 + 1) until (y1 - 1)) {
            val row = y * w
            for (x in (x0 + 1) until (x1 - 1)) {
                val i = row + x
                val lap = 4f * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - w] - gray[i + w]
                sum += lap
                sumSq += lap * lap
                n++
            }
        }
        if (n == 0) return 0.0
        return (sumSq / n - (sum / n) * (sum / n)).coerceAtLeast(0.0)
    }

    private fun resolveAfterHide(res: JSObject) {
        val call = pendingCall
        pendingCall = null
        hidePreview()
        Handler(Looper.getMainLooper()).postDelayed({ call?.resolve(res) }, 180)
    }

    private fun rejectAfterHide(message: String) {
        val call = pendingCall
        pendingCall = null
        hidePreview()
        Handler(Looper.getMainLooper()).postDelayed({ call?.reject(message) }, 180)
    }

    private fun hidePreview() {
        val act = activity ?: return
        act.runOnUiThread {
            try {
                if (torchOn) camera?.cameraControl?.enableTorch(false)
            } catch (_: Exception) {
            }
            torchOn = false
            try {
                cameraProvider?.unbindAll()
            } catch (_: Exception) {
            }
            cameraProvider = null
            camera = null
            imageCapture = null
            previewView = null
            zoomLabel = null
            zoomPlus = null
            zoomMinus = null
            torchButton = null
            scaleDetector = null
            confirmView = null
            currentZoom = 1f
            val ov = overlay
            if (ov != null) (ov.parent as? ViewGroup)?.removeView(ov)
            overlay = null
        }
    }

    private fun resizeTo2560(src: Bitmap): Bitmap {
        val longSide = maxOf(src.width, src.height)
        if (longSide <= 2560) return src
        val scale = 2560f / longSide
        val nw = Math.round(src.width * scale)
        val nh = Math.round(src.height * scale)
        val resized = Bitmap.createScaledBitmap(src, nw, nh, true)
        if (resized !== src) src.recycle()
        return resized
    }

    private fun addBars(src: Bitmap): Bitmap {
        val density = context.resources.displayMetrics.density
        val barH = Math.round(38f * density)
        val out = Bitmap.createBitmap(src.width, src.height + barH * 2, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(out)
        val bg = Paint().apply { color = Color.parseColor("#F47B20") }
        canvas.drawRect(0f, 0f, out.width.toFloat(), barH.toFloat(), bg)
        canvas.drawBitmap(src, 0f, barH.toFloat(), null)
        canvas.drawRect(0f, (src.height + barH).toFloat(), out.width.toFloat(), out.height.toFloat(), bg)

        val textPaint = Paint().apply {
            color = Color.WHITE
            textSize = 18f * density
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
            isAntiAlias = true
        }
        val top = topText.ifBlank { skirtText }
        val bottom = bottomText.ifBlank { skirtText }
        drawFitted(canvas, top, textPaint, 10f * density, 0f, barH.toFloat(), density)
        drawFitted(canvas, bottom, textPaint, 10f * density, (src.height + barH).toFloat(), barH.toFloat(), density)
        try {
            val logo = ContextCompat.getDrawable(context, R.drawable.splash_icon)
            if (logo != null) {
                val size = (out.width * 0.60f).toInt()
                val left = (out.width - size) / 2
                val topY = (out.height - size) / 2
                logo.setBounds(left, topY, left + size, topY + size)
                // alpha 69/255 для логотипа и подписей MYTRA.
                logo.alpha = 69
                logo.draw(canvas)
                val tp = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
                    color = Color.WHITE
                    alpha = 69
                    textAlign = android.graphics.Paint.Align.CENTER
                    typeface = android.graphics.Typeface.create(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD)
                    textSize = size * 0.25f * 2f / 3f * 0.9f
                }
                val labels = listOf(
                    Triple(out.width * 3 / 16, out.height * 3 / 16, "MYTRA"),
                    Triple(out.width * 13 / 16, out.height * 3 / 16, "MYTRA"),
                    Triple(out.width * 3 / 16, out.height * 13 / 16, "MYTRA"),
                    Triple(out.width * 13 / 16, out.height * 13 / 16, "MYTRA")
                )
                for ((lx, ly, label) in labels) canvas.drawText(label, lx.toFloat(), ly + tp.textSize / 3f, tp)
            }
        } catch (_: Exception) {
        }
        return out
    }

    private fun drawFitted(canvas: Canvas, text: String, paint: Paint, x: Float, barTop: Float, barH: Float, density: Float) {
        if (text.isBlank()) return
        val maxWidth = canvas.width - x * 2
        var size = paint.textSize
        while (paint.measureText(text) > maxWidth && size > 8f * density) {
            size -= 0.5f * density
            paint.textSize = size
        }
        val baseline = barTop + barH / 2f - (paint.ascent() + paint.descent()) / 2f
        canvas.drawText(text, x, baseline, paint)
    }

    private fun encodeImage(bitmap: Bitmap): String {
        // JPEG — самое быстрое кодирование; сервер при приёмке перекодирует в AVIF.
        val mime = "image/jpeg"
        val ext = ".jpg"
        val bos = ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.JPEG, 88, bos)
        val data = bos.toByteArray()

        if (lat != 0.0 || lng != 0.0) {
            try {
                val tmp = File.createTempFile("mytra", ext, context.cacheDir)
                tmp.writeBytes(data)
                val exif = ExifInterface(tmp.absolutePath)
                exif.setLatLong(lat, lng)
                exif.saveAttributes()
                val finalBytes = tmp.readBytes()
                tmp.delete()
                return "data:$mime;base64," + Base64.encodeToString(finalBytes, Base64.NO_WRAP)
            } catch (_: Exception) {
            }
        }
        return "data:$mime;base64," + Base64.encodeToString(data, Base64.NO_WRAP)
    }

    private fun dp(value: Int): Int = Math.round(value * context.resources.displayMetrics.density)

    // Высота системной навигационной панели + запас, чтобы нижние кнопки камеры
    // не пересекались с системными кнопками (на части моделей экран идёт edge-to-edge).
    private fun navBarBottomMargin(act: android.app.Activity): Int {
        val id = act.resources.getIdentifier("navigation_bar_height", "dimen", "android")
        val navH = try {
            if (id > 0) act.resources.getDimensionPixelSize(id) else 0
        } catch (e: Exception) {
            0
        }
        return (if (navH > 0) navH else dp(24)) + dp(10)
    }
}
