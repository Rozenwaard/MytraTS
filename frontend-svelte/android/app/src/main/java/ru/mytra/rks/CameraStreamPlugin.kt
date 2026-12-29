package ru.mytra.rks

import android.Manifest
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraMetadata
import android.hardware.camera2.CaptureRequest
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.util.Size
import android.view.Gravity
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.ViewGroup
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.camera.camera2.interop.Camera2CameraControl
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.camera2.interop.CaptureRequestOptions
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.FocusMeteringAction
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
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
    private var shutterButton: Button? = null
    private var torchOn = false
    private var scaleDetector: ScaleGestureDetector? = null
    private var confirmView: FrameLayout? = null
    private var backCallback: OnBackPressedCallback? = null
    private var currentZoom = 1f
    private var pendingCall: PluginCall? = null
    private var capturing = false
    private var skirtText = ""
    private var topText = ""
    private var bottomText = ""
    private var lat = 0.0
    private var lng = 0.0
    private val executor = Executors.newSingleThreadExecutor()

    // Автоспуск 1.9-fast: 25 мс + авто-ISO, ROI-лапласиан, peak-fallback и post-check.
    private val autoThreshold = 80.0
    private val autoStableFrames = 2
    private val autoMinWaitMs = 400L
    private val autoTimeoutMs = 1800L
    private val autoFallbackGraceMs = 400L
    private val autoExposureNs = 25_000_000L
    private val autoPostcheckMin = 200.0
    private val autoClipGuard = 0.15
    private var imageAnalysis: ImageAnalysis? = null
    @Volatile private var autoRunning = false
    private var autoTriggered = false
    private var autoStartedAt = 0L
    private var autoLastScore = 0.0
    private var autoMaxScore = 0.0
    private var autoStable = 0
    @Volatile private var autoFallbackActive = false
    private var autoTimeoutRunnable: Runnable? = null
    private var autoFallbackRunnable: Runnable? = null
    private var autoIsoMin = 100
    private var autoIsoMax = 6400
    private var autoIso = 1600
    private var autoIsoLastAdjustAt = 0L
    private var autoEffectiveExposureNs = autoExposureNs
    private var autoLightingProfile = "normal"
    private var autoProfileChanges = 0
    private var sensorManager: SensorManager? = null
    private var accelSensor: Sensor? = null
    private var gyroSensor: Sensor? = null
    private var motionListenerRegistered = false
    private var motionAvailable = false
    private val motionGravity = FloatArray(3)
    private var motionGravityReady = false
    @Volatile private var motionActive = false
    @Volatile private var motionLastAt = 0L
    @Volatile private var motionAccel = 0f
    @Volatile private var motionGyro = 0f
    private val motionListener = object : SensorEventListener {
        override fun onSensorChanged(event: SensorEvent) {
            if (event.sensor.type == Sensor.TYPE_ACCELEROMETER) {
                val ax = event.values[0]
                val ay = event.values[1]
                val az = event.values[2]
                if (!motionGravityReady) {
                    motionGravity[0] = ax; motionGravity[1] = ay; motionGravity[2] = az
                    motionGravityReady = true
                } else {
                    motionGravity[0] = 0.8f * motionGravity[0] + 0.2f * ax
                    motionGravity[1] = 0.8f * motionGravity[1] + 0.2f * ay
                    motionGravity[2] = 0.8f * motionGravity[2] + 0.2f * az
                }
                val lx = ax - motionGravity[0]
                val ly = ay - motionGravity[1]
                val lz = az - motionGravity[2]
                motionAccel = kotlin.math.sqrt(lx * lx + ly * ly + lz * lz)
            } else if (event.sensor.type == Sensor.TYPE_GYROSCOPE) {
                val gx = event.values[0]
                val gy = event.values[1]
                val gz = event.values[2]
                motionGyro = kotlin.math.sqrt(gx * gx + gy * gy + gz * gz)
            }
            val moving = motionAccel > 1.5f || motionGyro > 0.25f
            if (moving) {
                motionActive = true
                motionLastAt = System.currentTimeMillis()
            } else if (System.currentTimeMillis() - motionLastAt > 250) {
                motionActive = false
            }
        }

        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
    }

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
            val shutter = Button(act)
            shutter.text = "Снять"
            shutter.isEnabled = false
            shutter.setOnClickListener {
                if (capturing || autoRunning) return@setOnClickListener
                shutter.isEnabled = false
                startAutoShutter()
                if (!autoRunning) shutter.isEnabled = true
            }
            btnBar.addView(shutter, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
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
            shutterButton = shutter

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
            val component = act as? ComponentActivity
            if (component != null) {
                val callback = object : OnBackPressedCallback(true) {
                    override fun handleOnBackPressed() {
                        hidePreview()
                        pendingCall?.resolve(JSObject().put("cancelled", true))
                        pendingCall = null
                    }
                }
                component.onBackPressedDispatcher.addCallback(component, callback)
                backCallback = callback
            }
            overlay = ov
            previewView = pv
            initMotionSensors()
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
                val analysis = ImageAnalysis.Builder()
                    .setTargetResolution(Size(1280, 720))
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .setTargetRotation(pv.display.rotation)
                    .build()
                analysis.setAnalyzer(executor) { proxy -> handleAutoFrame(proxy) }
                imageCapture = capture
                imageAnalysis = analysis
                provider.unbindAll()
                camera = provider.bindToLifecycle(
                    act, CameraSelector.DEFAULT_BACK_CAMERA, preview, capture, analysis
                )
                currentZoom = 1f
                applyZoomUi(1f)
                enableContinuousAf()
                shutterButton?.isEnabled = true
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
                warning.text = "Снимок получился нерезким или пересвеченным. Лучше переснять."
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
                startAutoShutter()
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

    private fun initMotionSensors() {
        sensorManager = context.getSystemService(android.content.Context.SENSOR_SERVICE) as? SensorManager
        accelSensor = sensorManager?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
        gyroSensor = sensorManager?.getDefaultSensor(Sensor.TYPE_GYROSCOPE)
        motionAvailable = accelSensor != null || gyroSensor != null
    }

    private fun startMotionSensors() {
        if (!motionAvailable || motionListenerRegistered) return
        val sm = sensorManager ?: return
        try {
            accelSensor?.let { sm.registerListener(motionListener, it, SensorManager.SENSOR_DELAY_GAME) }
            gyroSensor?.let { sm.registerListener(motionListener, it, SensorManager.SENSOR_DELAY_GAME) }
            motionListenerRegistered = accelSensor != null || gyroSensor != null
        } catch (_: Exception) {
            motionListenerRegistered = false
        }
    }

    private fun stopMotionSensors() {
        if (!motionListenerRegistered) return
        try {
            sensorManager?.unregisterListener(motionListener)
        } catch (_: Exception) {
        }
        motionListenerRegistered = false
    }

    private fun startAutoShutter() {
        if (autoRunning || capturing) return
        val cam = camera ?: return
        autoRunning = true
        autoTriggered = false
        autoStartedAt = System.currentTimeMillis()
        autoLastScore = 0.0
        autoMaxScore = 0.0
        autoStable = 0
        autoFallbackActive = false
        autoFallbackRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoTimeoutRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoFallbackRunnable = null
        autoTimeoutRunnable = null
        autoEffectiveExposureNs = autoExposureNs
        autoLightingProfile = "normal"
        autoProfileChanges = 0
        autoIso = 1600
        autoIsoMin = 100
        autoIsoMax = 6400
        try {
            val info = Camera2CameraInfo.from(cam.cameraInfo)
            val range = info.getCameraCharacteristic(
                CameraCharacteristics.SENSOR_INFO_SENSITIVITY_RANGE
            )
            if (range != null) {
                autoIsoMin = range.lower
                autoIsoMax = range.upper
            }
        } catch (_: Exception) {
        }
        autoIso = autoIso.coerceIn(autoIsoMin, autoIsoMax)
        autoIsoLastAdjustAt = 0L
        motionActive = false
        motionLastAt = System.currentTimeMillis()
        motionGravityReady = false
        startMotionSensors()

        resetCamera2Options()
        enableContinuousAf()
        applyManualExposure(autoEffectiveExposureNs, autoIso)

        val timeout = Runnable { onAutoSoftTimeout() }
        autoTimeoutRunnable = timeout
        Handler(Looper.getMainLooper()).postDelayed(timeout, autoTimeoutMs)
    }

    private fun onAutoSoftTimeout() {
        if (!autoRunning || capturing) return
        val elapsed = System.currentTimeMillis() - autoStartedAt
        if (autoMaxScore > 0.0 && autoLastScore >= 0.85 * autoMaxScore && elapsed >= autoMinWaitMs) {
            triggerAutoCapture()
            return
        }
        autoFallbackActive = true
        val hard = Runnable {
            if (autoRunning) triggerAutoCapture()
        }
        autoFallbackRunnable = hard
        Handler(Looper.getMainLooper()).postDelayed(hard, autoFallbackGraceMs)
    }

    private fun triggerAutoCapture() {
        if (capturing) return
        val capture = imageCapture ?: return
        autoRunning = false
        autoTriggered = true
        capturing = true
        autoTimeoutRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoTimeoutRunnable = null
        autoFallbackRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoFallbackRunnable = null
        autoFallbackActive = false
        stopMotionSensors()
        val file = File.createTempFile("mytra_auto_", ".jpg", context.cacheDir)
        val output = ImageCapture.OutputFileOptions.Builder(file).build()
        capture.takePicture(output, executor, object : ImageCapture.OnImageSavedCallback {
            override fun onImageSaved(results: ImageCapture.OutputFileResults) {
                processCapturedFrame(file)
            }

            override fun onError(exc: ImageCaptureException) {
                file.delete()
                capturing = false
                rejectAfterHide("Ошибка съёмки: ${exc.message}")
            }
        })
    }

    private fun processCapturedFrame(file: File) {
        try {
            val stats = imageStats(file)
            val lowQuality = stats.first < autoPostcheckMin ||
                stats.second < 15.0 || stats.second > 240.0 ||
                stats.third >= autoClipGuard
            val bmp = BitmapFactory.decodeFile(file.absolutePath)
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
            file.delete()
        }
    }

    private fun handleAutoFrame(proxy: ImageProxy) {
        if (!autoRunning) {
            proxy.close()
            return
        }
        try {
            val elapsed = System.currentTimeMillis() - autoStartedAt
            val stats = autoRoiStats(proxy)
            val score = stats.first
            val mean = stats.second
            val clipHigh = stats.third
            autoLastScore = score
            if (score > autoMaxScore) autoMaxScore = score
            updateLightingProfile(mean, clipHigh)
            maybeAdjustIso(mean, elapsed)
            val motionOk = !motionAvailable ||
                (!motionActive && System.currentTimeMillis() - motionLastAt > 250L)
            val waitOk = elapsed >= autoMinWaitMs
            val clipOk = clipHigh < autoClipGuard
            if (score >= autoThreshold && motionOk && waitOk && clipOk) autoStable++ else autoStable = 0
            if (autoStable >= autoStableFrames && autoRunning && !autoTriggered) {
                Handler(Looper.getMainLooper()).post { triggerAutoCapture() }
            } else if (autoFallbackActive && autoRunning && !autoTriggered &&
                autoMaxScore > 0.0 && score >= 0.85 * autoMaxScore &&
                motionOk && waitOk && clipOk
            ) {
                Handler(Looper.getMainLooper()).post { triggerAutoCapture() }
            }
        } catch (_: Exception) {
        } finally {
            proxy.close()
        }
    }

    private fun updateLightingProfile(mean: Double, clipHigh: Double) {
        val profile = when {
            mean < 55.0 -> "dark"
            mean > 175.0 || clipHigh > 0.10 -> "bright"
            else -> "normal"
        }
        if (profile != autoLightingProfile) {
            autoLightingProfile = profile
            autoProfileChanges++
        }
        val targetExposure = if (profile == "bright") 12_500_000L else autoExposureNs
        if (targetExposure != autoEffectiveExposureNs) {
            autoEffectiveExposureNs = targetExposure
            Handler(Looper.getMainLooper()).post {
                if (autoRunning) applyManualExposure(autoEffectiveExposureNs, autoIso)
            }
        }
    }

    private fun maybeAdjustIso(mean: Double, elapsed: Long) {
        if (elapsed < 250L || elapsed - autoIsoLastAdjustAt < 250L) return
        autoIsoLastAdjustAt = elapsed
        val next = when {
            mean < 55.0 -> (autoIso * 1.5).toInt()
            mean > 170.0 -> (autoIso * 0.7).toInt()
            else -> autoIso
        }.coerceIn(autoIsoMin, autoIsoMax)
        if (next == autoIso) return
        autoIso = next
        Handler(Looper.getMainLooper()).post {
            if (autoRunning) applyManualExposure(autoEffectiveExposureNs, autoIso)
        }
    }

    @OptIn(ExperimentalCamera2Interop::class)
    private fun resetCamera2Options() {
        val cam = camera ?: return
        try {
            Camera2CameraControl.from(cam.cameraControl).clearCaptureRequestOptions()
        } catch (_: Exception) {
        }
    }

    @OptIn(ExperimentalCamera2Interop::class)
    private fun enableContinuousAf() {
        val cam = camera ?: return
        try {
            val options = CaptureRequestOptions.Builder()
                .setCaptureRequestOption(
                    CaptureRequest.CONTROL_AF_MODE,
                    CameraMetadata.CONTROL_AF_MODE_CONTINUOUS_PICTURE
                )
                .build()
            Camera2CameraControl.from(cam.cameraControl).setCaptureRequestOptions(options)
        } catch (_: Exception) {
        }
    }

    @OptIn(ExperimentalCamera2Interop::class)
    private fun applyManualExposure(exposureNs: Long, iso: Int) {
        val cam = camera ?: return
        if (exposureNs <= 0L || iso <= 0) return
        try {
            val options = CaptureRequestOptions.Builder()
                .setCaptureRequestOption(
                    CaptureRequest.CONTROL_AF_MODE,
                    CameraMetadata.CONTROL_AF_MODE_CONTINUOUS_PICTURE
                )
                .setCaptureRequestOption(
                    CaptureRequest.CONTROL_AE_MODE,
                    CameraMetadata.CONTROL_AE_MODE_OFF
                )
                .setCaptureRequestOption(CaptureRequest.SENSOR_EXPOSURE_TIME, exposureNs)
                .setCaptureRequestOption(CaptureRequest.SENSOR_SENSITIVITY, iso)
                .build()
            Camera2CameraControl.from(cam.cameraControl).setCaptureRequestOptions(options)
        } catch (_: Exception) {
        }
    }

    private fun autoRoiStats(proxy: ImageProxy): Triple<Double, Double, Double> {
        val plane = proxy.planes[0]
        val buffer = plane.buffer
        val w = proxy.width
        val h = proxy.height
        val roi = minOf(300, w, h)
        val x0 = (w - roi) / 2
        val y0 = (h - roi) / 2
        val gray = FloatArray(roi * roi)
        var sum = 0.0
        var high = 0
        var idx = 0
        for (y in y0 until y0 + roi) {
            val row = y * plane.rowStride
            for (x in x0 until x0 + roi) {
                val value = (buffer.get(row + x * plane.pixelStride).toInt() and 0xFF).toFloat()
                gray[idx++] = value
                sum += value
                if (value >= 245f) high++
            }
        }
        val mean = sum / (roi * roi)
        var lapSum = 0.0
        var lapSq = 0.0
        var n = 0
        for (y in 1 until roi - 1) {
            val row = y * roi
            for (x in 1 until roi - 1) {
                val i = row + x
                val lap = 4f * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - roi] - gray[i + roi]
                lapSum += lap
                lapSq += lap * lap
                n++
            }
        }
        val score = if (n > 0) (lapSq / n - (lapSum / n) * (lapSum / n)).coerceAtLeast(0.0) else 0.0
        return Triple(score, mean, high.toDouble() / gray.size)
    }

    private fun imageStats(file: File): Triple<Double, Double, Double> {
        val bmp = BitmapFactory.decodeFile(file.absolutePath)
            ?: return Triple(0.0, 0.0, 1.0)
        try {
            val w = bmp.width
            val h = bmp.height
            val roi = minOf(300, w, h)
            val x0 = (w - roi) / 2
            val y0 = (h - roi) / 2
            val pixels = IntArray(roi * roi)
            bmp.getPixels(pixels, 0, roi, x0, y0, roi, roi)
            val gray = FloatArray(roi * roi)
            var sum = 0.0
            var high = 0
            for (i in pixels.indices) {
                val p = pixels[i]
                val y = 0.299f * ((p shr 16) and 0xFF) +
                    0.587f * ((p shr 8) and 0xFF) +
                    0.114f * (p and 0xFF)
                gray[i] = y
                sum += y
                if (y >= 250f) high++
            }
            var lapSum = 0.0
            var lapSq = 0.0
            var n = 0
            for (yy in 1 until roi - 1) {
                for (xx in 1 until roi - 1) {
                    val i = yy * roi + xx
                    val lap = 4f * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - roi] - gray[i + roi]
                    lapSum += lap
                    lapSq += lap * lap
                    n++
                }
            }
            val score = if (n > 0) (lapSq / n - (lapSum / n) * (lapSum / n)).coerceAtLeast(0.0) else 0.0
            return Triple(score, sum / gray.size, high.toDouble() / gray.size)
        } finally {
            bmp.recycle()
        }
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
            backCallback?.remove()
            backCallback = null
            autoRunning = false
            autoTriggered = false
            autoFallbackActive = false
            autoTimeoutRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
            autoFallbackRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
            autoTimeoutRunnable = null
            autoFallbackRunnable = null
            stopMotionSensors()
            try {
                if (torchOn) camera?.cameraControl?.enableTorch(false)
            } catch (_: Exception) {
            }
            torchOn = false
            try {
                imageAnalysis?.clearAnalyzer()
                cameraProvider?.unbindAll()
            } catch (_: Exception) {
            }
            imageAnalysis = null
            cameraProvider = null
            camera = null
            imageCapture = null
            previewView = null
            zoomLabel = null
            zoomPlus = null
            zoomMinus = null
            torchButton = null
            shutterButton = null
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
