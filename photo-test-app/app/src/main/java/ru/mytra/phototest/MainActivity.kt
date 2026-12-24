package ru.mytra.phototest

import android.Manifest
import android.content.ContentValues
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.drawable.GradientDrawable
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraMetadata
import android.hardware.camera2.CaptureRequest
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.util.Size
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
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
    private var imageAnalysis: ImageAnalysis? = null
    private var cameraInfoView: TextView? = null
    @Volatile private var autoRunning = false
    private var autoTriggered = false
    private var autoDir: File? = null
    private var autoBase: File? = null
    private var autoStartedAt = 0L
    private var autoSamples = JSONArray()
    private var autoStable = 0
    private var autoLastScore = 0.0
    private var autoLastMean = 0.0
    private val postCheckMinScore = 200.0
    private var autoThreshold = 100.0
    private var autoStableNeeded = 2
    private var autoTimeoutMs = 2500L
    private var autoMinWaitMs = 800L
    private var autoModeName = "auto"
    private var autoUseTorch = false
    private var autoCenterFocus = false
    private var autoCenterLock = false
    private var autoPeakFallback = true
    private var autoTorchAeCompensation = 0
    private var autoTorchMeanThreshold = 65.0
    private var autoTorchSettleMs = 350L
    private var autoExposureCapNs = 0L
    private var autoExposureIso = 0
    private var autoDynamicIso = false
    private var autoIsoMin = 100
    private var autoIsoMax = 6400
    private var autoIso = 1600
    private var autoIsoLastAdjustAt = 0L
    private var autoIsoTargetLow = 55.0
    private var autoIsoTargetHigh = 170.0
    private var autoIsoAdjustments = 0
    private var autoIsoSamples = JSONArray()
    private var autoLightingProfile = "normal"
    private var autoLightingChanges = 0
    private var autoEffectiveExposureNs = 0L
    private var autoAnalysisWidth = 0
    private var autoAnalysisHeight = 0
    private var autoMaxScore = 0.0
    private var autoMaxAtMs = 0L
    @Volatile private var autoTorchEnabledAt = 0L
    @Volatile private var autoFallbackActive = false
    private var autoFocusResult = "none"
    private var autoFocusResultAtMs = 0L
    @Volatile private var autoTorchOn = false
    private var motionGateEnabled = false
    private var motionAvailable = false
    private var sensorManager: SensorManager? = null
    private var accelSensor: Sensor? = null
    private var gyroSensor: Sensor? = null
    private val gravity = FloatArray(3)
    private var gravityReady = false
    @Volatile private var motionActive = false
    @Volatile private var lastMotionAt = 0L
    @Volatile private var motionAccel = 0f
    @Volatile private var motionGyro = 0f
    private var motionCheck: CheckBox? = null
    private var motionListenerRegistered = false
    private val motionListener = object : SensorEventListener {
        override fun onSensorChanged(event: SensorEvent) {
            if (event.sensor.type == Sensor.TYPE_ACCELEROMETER) {
                val ax = event.values[0]
                val ay = event.values[1]
                val az = event.values[2]
                if (!gravityReady) {
                    gravity[0] = ax; gravity[1] = ay; gravity[2] = az
                    gravityReady = true
                } else {
                    gravity[0] = 0.8f * gravity[0] + 0.2f * ax
                    gravity[1] = 0.8f * gravity[1] + 0.2f * ay
                    gravity[2] = 0.8f * gravity[2] + 0.2f * az
                }
                val lx = ax - gravity[0]
                val ly = ay - gravity[1]
                val lz = az - gravity[2]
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
                lastMotionAt = System.currentTimeMillis()
            } else if (System.currentTimeMillis() - lastMotionAt > 250) {
                motionActive = false
            }
        }

        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
    }
    private var autoTriggerType = ""
    private var autoTriggerScore = 0.0
    private var autoTriggerAtMs = 0L
    private var autoLastUiAt = 0L
    private var autoTimeoutRunnable: Runnable? = null
    private var autoFallbackRunnable: Runnable? = null
    private var autoFallbackGraceMs = 600L
    private var videoSaving = false
    private var videoSaved = 0
    private val videoTarget = 15
    private var videoDir: File? = null
    private var videoBase: File? = null
    private var videoEntries = JSONArray()
    private var videoStartedAt = 0L
    private var videoFocusMs = 0L
    private var videoFocusOk = false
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
        sensorManager = getSystemService(Context.SENSOR_SERVICE) as? SensorManager
        accelSensor = sensorManager?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
        gyroSensor = sensorManager?.getDefaultSensor(Sensor.TYPE_GYROSCOPE)
        motionAvailable = accelSensor != null || gyroSensor != null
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
        hint.text = "Полигон 2.0: пять микро-вариантов auto_exp25_fast — порог, таймауты, " +
            "центр AF и целевой ISO. Один финальный кадр + post-check."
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

        motionCheck = CheckBox(this).apply {
            text = if (motionAvailable) {
                "Стоп по движению (акселерометр/гироскоп)"
            } else {
                "Датчики движения недоступны"
            }
            isEnabled = motionAvailable
            isChecked = motionAvailable
            setTextColor(Color.parseColor("#1F2937"))
            setOnCheckedChangeListener { _, checked -> motionGateEnabled = checked }
        }
        motionGateEnabled = motionAvailable
        content.addView(motionCheck)

        val modes = listOf(
            Triple("auto_exp25_fast", "AUTO: fast 80 / 400 / 1.8 с", "#85956e"),
            Triple("auto_exp25_fast_t60", "AUTO: fast 60 / 300 / 1.5 с", "#4F6D5A"),
            Triple("auto_exp25_fast_t100", "AUTO: fast 100 / 500 / 2.0 с", "#4F6D5A"),
            Triple("auto_exp25_fast_center", "AUTO: fast 80 — центр AF", "#4F6D5A"),
            Triple("auto_exp25_fast_iso70", "AUTO: fast 80 — ISO target 70/190", "#4F6D5A")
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

        if (isAutoMode(currentMode)) {
            val marker = View(this)
            marker.background = GradientDrawable().apply {
                setColor(Color.TRANSPARENT)
                setStroke(dp(3), Color.parseColor("#E6FFFFFF"))
                cornerRadius = dp(12).toFloat()
            }
            ov.addView(marker, FrameLayout.LayoutParams(dp(190), dp(190), Gravity.CENTER))
        }

        val info = TextView(this)
        info.text = infoText
        info.setTextColor(Color.WHITE)
        info.textSize = 16f
        info.setBackgroundColor(Color.parseColor("#CC000000"))
        info.setPadding(dp(12), dp(10), dp(12), dp(10))
        ov.addView(info, FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP))
        cameraInfoView = info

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
                provider.unbindAll()
                if (isAutoMode(currentMode)) {
                    val capture = ImageCapture.Builder().setTargetRotation(pv.display.rotation).build()
                    val analysis = ImageAnalysis.Builder()
                        .setTargetResolution(Size(1280, 720))
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .setTargetRotation(pv.display.rotation)
                        .build()
                    analysis.setAnalyzer(executor) { proxy -> handleAutoFrame(proxy) }
                    imageCapture = capture
                    imageAnalysis = analysis
                    camera = provider.bindToLifecycle(
                        this, CameraSelector.DEFAULT_BACK_CAMERA, preview, capture, analysis
                    )
                    Handler(Looper.getMainLooper()).postDelayed({ beginAuto() }, 150)
                } else if (currentMode == "video") {
                    val analysis = ImageAnalysis.Builder()
                        .setTargetResolution(Size(1920, 1080))
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .setTargetRotation(pv.display.rotation)
                        .build()
                    analysis.setAnalyzer(executor) { proxy -> handleVideoFrame(proxy) }
                    imageAnalysis = analysis
                    camera = provider.bindToLifecycle(
                        this, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis
                    )
                } else {
                    val capture = ImageCapture.Builder().setTargetRotation(pv.display.rotation).build()
                    imageCapture = capture
                    camera = provider.bindToLifecycle(
                        this, CameraSelector.DEFAULT_BACK_CAMERA, preview, capture
                    )
                }
            } catch (e: Exception) {
                statusText.text = "Ошибка камеры: ${e.message}"
                hidePreview()
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private data class AutoConfig(
        val threshold: Double,
        val stableFrames: Int,
        val timeoutMs: Long,
        val minWaitMs: Long,
        val autoTorch: Boolean = false,
        val centerFocus: Boolean = false,
        val centerLock: Boolean = false,
        val peakFallback: Boolean = true,
        val torchAeCompensation: Int = 0,
        val torchMeanThreshold: Double = 65.0,
        val torchSettleMs: Long = 350L,
        val exposureCapNs: Long = 0L,
        val exposureIso: Int = 0,
        val dynamicIso: Boolean = false,
        val fallbackGraceMs: Long = 600L,
        val isoTargetLow: Double = 55.0,
        val isoTargetHigh: Double = 170.0
    )

    private fun isAutoMode(mode: String): Boolean = mode.startsWith("auto")

    private fun autoConfigFor(mode: String): AutoConfig = when (mode) {
        "auto_exp25_iso" -> AutoConfig(
            100.0, 2, 2500L, 800L,
            exposureCapNs = 25_000_000L,
            exposureIso = 1600,
            dynamicIso = true
        )
        "auto_exp25_fast" -> AutoConfig(
            80.0, 2, 1800L, 400L,
            exposureCapNs = 25_000_000L,
            exposureIso = 1600,
            dynamicIso = true,
            fallbackGraceMs = 400L
        )
        "auto_exp25_fast_t60" -> AutoConfig(
            60.0, 2, 1500L, 300L,
            exposureCapNs = 25_000_000L,
            exposureIso = 1600,
            dynamicIso = true,
            fallbackGraceMs = 300L
        )
        "auto_exp25_fast_t100" -> AutoConfig(
            100.0, 2, 2000L, 500L,
            exposureCapNs = 25_000_000L,
            exposureIso = 1600,
            dynamicIso = true,
            fallbackGraceMs = 400L
        )
        "auto_exp25_fast_center" -> AutoConfig(
            80.0, 2, 1800L, 400L,
            centerFocus = true,
            exposureCapNs = 25_000_000L,
            exposureIso = 1600,
            dynamicIso = true,
            fallbackGraceMs = 400L
        )
        "auto_exp25_fast_iso70" -> AutoConfig(
            80.0, 2, 1800L, 400L,
            exposureCapNs = 25_000_000L,
            exposureIso = 1600,
            dynamicIso = true,
            fallbackGraceMs = 400L,
            isoTargetLow = 70.0,
            isoTargetHigh = 190.0
        )
        "auto_peak150" -> AutoConfig(150.0, 3, 3500L, 1200L)
        "auto_peak100" -> AutoConfig(100.0, 2, 2500L, 800L)
        "auto_peak100_torch" -> AutoConfig(
            100.0, 2, 2500L, 800L,
            autoTorch = true,
            torchAeCompensation = -1,
            torchMeanThreshold = 65.0,
            torchSettleMs = 350L
        )
        else -> AutoConfig(100.0, 2, 2500L, 800L)
    }

    private fun beginAuto() {
        if (!isAutoMode(currentMode)) return
        autoModeName = currentMode
        val cfg = autoConfigFor(autoModeName)
        autoThreshold = cfg.threshold
        autoStableNeeded = cfg.stableFrames
        autoTimeoutMs = cfg.timeoutMs
        autoMinWaitMs = cfg.minWaitMs
        autoUseTorch = cfg.autoTorch
        autoCenterFocus = cfg.centerFocus
        autoCenterLock = cfg.centerLock
        autoPeakFallback = cfg.peakFallback
        autoTorchAeCompensation = cfg.torchAeCompensation
        autoTorchMeanThreshold = cfg.torchMeanThreshold
        autoTorchSettleMs = cfg.torchSettleMs
        autoExposureCapNs = cfg.exposureCapNs
        autoExposureIso = cfg.exposureIso
        autoDynamicIso = cfg.dynamicIso
        autoIsoTargetLow = cfg.isoTargetLow
        autoIsoTargetHigh = cfg.isoTargetHigh
        autoFallbackGraceMs = cfg.fallbackGraceMs
        autoLightingProfile = if (cfg.exposureCapNs > 0L) "normal" else "auto"
        autoLightingChanges = 0
        autoEffectiveExposureNs = cfg.exposureCapNs
        autoIsoLastAdjustAt = 0L
        autoIsoAdjustments = 0
        autoIsoSamples = JSONArray()
        autoIsoMin = 100
        autoIsoMax = 6400
        autoIso = cfg.exposureIso
        if (autoExposureCapNs > 0) {
            try {
                val info = Camera2CameraInfo.from(camera!!.cameraInfo)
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
        }
        autoMaxScore = 0.0
        autoMaxAtMs = 0L
        autoFallbackActive = false
        autoFocusResult = "none"
        autoFocusResultAtMs = 0L
        autoTorchEnabledAt = 0L
        autoAnalysisWidth = 0
        autoAnalysisHeight = 0
        autoRunning = true
        autoTriggered = false
        autoStable = 0
        autoTriggerType = ""
        autoTriggerScore = 0.0
        autoTriggerAtMs = 0L
        autoSamples = JSONArray()
        autoTorchOn = false
        autoLastUiAt = 0L
        autoStartedAt = System.currentTimeMillis()
        motionActive = false
        lastMotionAt = System.currentTimeMillis()
        gravityReady = false
        startMotionSensors()

        val base = File(getExternalFilesDir(null) ?: filesDir, "photo-tests")
        val stamp = SimpleDateFormat("yyyyMMdd-HHmmss-SSS", Locale.US).format(Date())
        val dir = File(
            base,
            "${stamp}_${safeName(testLabel, "object")}_${safeName(testScenario, "scenario")}_${autoModeName}"
        )
        dir.mkdirs()
        autoBase = base
        autoDir = dir
        autoTimeoutRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoFallbackRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoTimeoutRunnable = null
        autoFallbackRunnable = null
        statusText.text = "AUTO: слежу за резкостью…"
        resetCamera2Options()
        if (autoExposureCapNs > 0) {
            enableContinuousAf()
            applyManualExposure(autoExposureCapNs, autoIso)
        } else if (autoCenterLock) {
            focusCenter(lock = true, logResult = true)
        } else if (autoCenterFocus) {
            focusCenter()
        } else {
            enableContinuousAf()
        }
        updateAutoInfo(0.0, 0.0, 0)
        val timeout = Runnable { onAutoSoftTimeout() }
        autoTimeoutRunnable = timeout
        Handler(Looper.getMainLooper()).postDelayed(timeout, autoTimeoutMs)
    }

    private fun onAutoSoftTimeout() {
        if (!autoRunning || capturing) return
        val elapsed = System.currentTimeMillis() - autoStartedAt
        if (autoPeakFallback && autoMaxScore > 0.0 &&
            autoLastScore >= 0.85 * autoMaxScore && elapsed >= autoMinWaitMs
        ) {
            triggerAutoCapture("peak_fallback")
            return
        }
        if (!autoPeakFallback) {
            autoRunning = false
            autoTriggered = true
            autoTriggerType = "timeout"
            autoTriggerScore = autoLastScore
            autoTriggerAtMs = elapsed
            triggerAutoCapture("timeout")
            return
        }
        autoFallbackActive = true
        cameraInfoView?.text = "AUTO · ${autoModeName} · ждём пик…"
        val hard = Runnable {
            if (autoRunning) {
                autoRunning = false
                autoTriggered = true
                autoTriggerType = "timeout"
                autoTriggerScore = autoLastScore
                autoTriggerAtMs = System.currentTimeMillis() - autoStartedAt
                triggerAutoCapture("timeout")
            }
        }
        autoFallbackRunnable = hard
        Handler(Looper.getMainLooper()).postDelayed(hard, autoFallbackGraceMs)
    }

    private fun triggerAutoCapture(type: String) {
        if (capturing) return
        val dir = autoDir ?: return
        if (autoRunning) {
            autoRunning = false
            autoTriggerType = type
            autoTriggerScore = autoLastScore
            autoTriggerAtMs = System.currentTimeMillis() - autoStartedAt
        }
        autoTriggered = true
        capturing = true
        autoTimeoutRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoTimeoutRunnable = null
        autoFallbackRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoFallbackRunnable = null
        autoFallbackActive = false
        cameraInfoView?.text = "AUTO · ${autoModeName} · снимаю…"
        val capture = imageCapture ?: run {
            failSeries("Камера не готова")
            return
        }
        val file = File(dir, "raw_1.jpg")
        val output = ImageCapture.OutputFileOptions.Builder(file).build()
        capture.takePicture(output, executor, object : ImageCapture.OnImageSavedCallback {
            override fun onImageSaved(results: ImageCapture.OutputFileResults) {
                finishAuto(file, dir)
            }

            override fun onError(exc: ImageCaptureException) {
                failSeries("Ошибка автосъёмки: ${exc.message}")
            }
        })
    }

    private fun finishAuto(file: File, dir: File) {
        try {
            val base = autoBase ?: dir.parentFile ?: dir
            val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(file.absolutePath, opts)
            val orientation = try {
                ExifInterface(file.absolutePath).getAttributeInt(
                    ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL
                )
            } catch (_: Exception) {
                ExifInterface.ORIENTATION_NORMAL
            }
            val post = imageFileStats(file)
            val postScore = post?.optDouble("score", 0.0) ?: 0.0
            val postMean = post?.optDouble("mean", 0.0) ?: 0.0
            val postClipHigh = post?.optDouble("clippedHigh", 0.0) ?: 0.0
            val postPass = postScore >= postCheckMinScore &&
                postMean in 15.0..240.0 &&
                postClipHigh < 0.15
            val meta = JSONObject()
            meta.put("device", "${Build.MANUFACTURER} ${Build.MODEL}")
            meta.put("android", Build.VERSION.SDK_INT)
            try {
                meta.put("appVersion", packageManager.getPackageInfo(packageName, 0).versionName)
            } catch (_: Exception) {
                meta.put("appVersion", "unknown")
            }
            meta.put("mode", autoModeName)
            meta.put("label", testLabel)
            meta.put("scenario", testScenario)
            meta.put("requestedFrames", 1)
            meta.put("totalMs", System.currentTimeMillis() - autoStartedAt)
            meta.put("frameCount", 1)
            meta.put("analysisWidth", autoAnalysisWidth)
            meta.put("analysisHeight", autoAnalysisHeight)
            meta.put("width", opts.outWidth)
            meta.put("height", opts.outHeight)
            meta.put("orientation", orientation)
            meta.put("bytes", file.length())
            meta.put("focusStrategy", when {
                autoCenterLock -> "center_lock"
                autoCenterFocus -> "center"
                autoExposureCapNs > 0 -> "continuous_manual_exposure"
                else -> "continuous"
            })
            meta.put("auto", JSONObject().apply {
                put("threshold", autoThreshold)
                put("stableFrames", autoStableNeeded)
                put("timeoutMs", autoTimeoutMs)
                put("minWaitMs", autoMinWaitMs)
                put("peakFallback", autoPeakFallback)
                put("peakFallbackGraceMs", autoFallbackGraceMs)
                put("peakMaxScore", autoMaxScore)
                put("peakMaxAtMs", autoMaxAtMs)
                put("centerLock", autoCenterLock)
                put("focusResult", autoFocusResult)
                put("focusResultAtMs", autoFocusResultAtMs)
                put("analysisWidth", autoAnalysisWidth)
                put("analysisHeight", autoAnalysisHeight)
                put("triggerType", autoTriggerType)
                put("triggerAtMs", autoTriggerAtMs)
                put("triggerScore", autoTriggerScore)
                put("torchRequested", autoUseTorch)
                put("torchEnabled", autoTorchOn)
                put("torchAeCompensation", autoTorchAeCompensation)
                put("torchMeanThreshold", autoTorchMeanThreshold)
                put("torchSettleMs", autoTorchSettleMs)
                put("torchEnabledAtMs", if (autoTorchEnabledAt > 0L) autoTorchEnabledAt - autoStartedAt else 0L)
                put("exposureCapNs", autoExposureCapNs)
                put("exposureIso", autoExposureIso)
                put("dynamicIso", autoDynamicIso)
                put("isoMin", autoIsoMin)
                put("isoMax", autoIsoMax)
                put("isoFinal", autoIso)
                put("isoAdjustments", autoIsoAdjustments)
                put("isoSamples", autoIsoSamples)
                put("lightingProfile", autoLightingProfile)
                put("lightingProfileChanges", autoLightingChanges)
                put("effectiveExposureNs", autoEffectiveExposureNs)
                put("motionGateEnabled", motionGateEnabled)
                put("motionAvailable", motionAvailable)
                put("motionActiveAtTrigger", motionActive)
                put("motionAccelAtTrigger", motionAccel)
                put("motionGyroAtTrigger", motionGyro)
                put("samples", autoSamples)
            })
            meta.put("postcheck", JSONObject().apply {
                put("score", postScore)
                put("meanY", postMean)
                put("clippedHigh", postClipHigh)
                put("minScore", postCheckMinScore)
                put("clipGuard", 0.15)
                put("pass", postPass)
                put("retakeSuggested", !postPass)
                post?.let { put("details", it) }
            })
            post?.let { meta.put("postcheckDetails", it) }
            val frames = JSONArray()
            frames.put(JSONObject().apply {
                put("file", file.name)
                put("width", opts.outWidth)
                put("height", opts.outHeight)
                put("orientation", orientation)
                put("bytes", file.length())
            })
            meta.put("frames", frames)
            File(dir, "meta.json").writeText(meta.toString(2), Charsets.UTF_8)
            val total = System.currentTimeMillis() - autoStartedAt
            val rel = dir.relativeTo(base).path
            capturing = false
            autoRunning = false
            runOnUiThread {
                val verdict = if (postPass) "post-check OK" else "post-check LOW"
                statusText.text = "AUTO готово: ${autoTriggerType}, ${total} мс, score ${postScore.toInt()} — $verdict.\nПапка: $rel"
                hidePreview()
            }
        } catch (e: Exception) {
            failSeries("Ошибка автообработки: ${e.message}")
        }
    }

    private fun handleAutoFrame(proxy: ImageProxy) {
        if (!autoRunning) {
            proxy.close()
            return
        }
        try {
            val startedAt = autoStartedAt
            autoAnalysisWidth = proxy.width
            autoAnalysisHeight = proxy.height
            val (score, mean, clipHigh) = autoRoiStats(proxy)
            autoLastScore = score
            autoLastMean = mean
            val elapsed = System.currentTimeMillis() - startedAt
            if (score > autoMaxScore) {
                autoMaxScore = score
                autoMaxAtMs = elapsed
            }
            if (autoSamples.length() < 400) {
                autoSamples.put(JSONObject().apply {
                    put("atMs", elapsed)
                    put("score", score)
                    put("meanY", mean)
                    put("motionAccel", motionAccel)
                    put("motionGyro", motionGyro)
                    put("moving", motionActive)
                })
            }
            updateLightingProfile(mean, clipHigh, elapsed)
            maybeAdjustIso(mean, elapsed)
            if (autoUseTorch && !autoTorchOn && mean < autoTorchMeanThreshold) {
                enableAutoTorch()
            }
            val motionOk = !motionGateEnabled || (!motionActive && System.currentTimeMillis() - lastMotionAt > 250)
            val waitOk = elapsed >= autoMinWaitMs
            val torchOk = !autoUseTorch || !autoTorchOn ||
                System.currentTimeMillis() - autoTorchEnabledAt >= autoTorchSettleMs
            val clipOk = autoExposureCapNs <= 0L || clipHigh < 0.15
            if (score >= autoThreshold && motionOk && waitOk && torchOk && clipOk) autoStable++ else autoStable = 0
            if (elapsed - autoLastUiAt > 100) {
                autoLastUiAt = elapsed
                runOnUiThread { updateAutoInfo(score, mean, autoStable) }
            }
            if (autoStable >= autoStableNeeded && autoRunning && !autoTriggered) {
                autoRunning = false
                autoTriggered = true
                autoTriggerType = "threshold"
                autoTriggerScore = score
                autoTriggerAtMs = elapsed
                runOnUiThread { triggerAutoCapture("threshold") }
            } else if (autoFallbackActive && autoRunning && !autoTriggered &&
                autoMaxScore > 0.0 && score >= 0.85 * autoMaxScore &&
                motionOk && waitOk && torchOk && clipOk
            ) {
                autoRunning = false
                autoTriggered = true
                autoTriggerType = "peak_fallback"
                autoTriggerScore = score
                autoTriggerAtMs = elapsed
                runOnUiThread { triggerAutoCapture("peak_fallback") }
            }
        } catch (_: Exception) {
            // Не роняем анализ из-за отдельного кадра.
        } finally {
            proxy.close()
        }
    }

    private fun updateAutoInfo(score: Double, mean: Double, stable: Int) {
        val info = cameraInfoView ?: return
        val green = score >= autoThreshold && stable >= autoStableNeeded
        val color = if (green) "#CC2E7D32" else "#CC000000"
        info.setBackgroundColor(Color.parseColor(color))
        info.text = "${autoModeName.uppercase()} · ${testLabel.ifBlank { "object" }} · ${testScenario}\n" +
            "score ${score.toInt()} / ${autoThreshold.toInt()} · Y ${mean.toInt()} · стабильно $stable/$autoStableNeeded"
    }

    private fun enableAutoTorch() {
        if (!autoUseTorch || autoTorchOn) return
        val cam = camera ?: return
        if (!cam.cameraInfo.hasFlashUnit()) return
        autoTorchOn = true
        autoTorchEnabledAt = System.currentTimeMillis()
        runOnUiThread {
            try {
                cam.cameraControl.enableTorch(true)
                applyAeCompensation(autoTorchAeCompensation)
            } catch (_: Exception) {
                autoTorchOn = false
                autoTorchEnabledAt = 0L
            }
        }
    }

    @OptIn(ExperimentalCamera2Interop::class)
    private fun applyAeCompensation(value: Int) {
        val cam = camera ?: return
        try {
            val options = CaptureRequestOptions.Builder()
                .setCaptureRequestOption(
                    CaptureRequest.CONTROL_AF_MODE,
                    CameraMetadata.CONTROL_AF_MODE_CONTINUOUS_PICTURE
                )
                .setCaptureRequestOption(CaptureRequest.CONTROL_AE_EXPOSURE_COMPENSATION, value)
                .build()
            Camera2CameraControl.from(cam.cameraControl).setCaptureRequestOptions(options)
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
            focusCenter()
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

    private fun updateLightingProfile(mean: Double, clipHigh: Double, elapsed: Long) {
        if (autoExposureCapNs <= 0L) return
        val profile = when {
            mean < 55.0 -> "dark"
            mean > 175.0 || clipHigh > 0.10 -> "bright"
            else -> "normal"
        }
        if (profile != autoLightingProfile) {
            autoLightingProfile = profile
            autoLightingChanges++
        }
        val targetExposure = if (profile == "bright") minOf(autoExposureCapNs, 12_500_000L) else autoExposureCapNs
        if (targetExposure != autoEffectiveExposureNs) {
            autoEffectiveExposureNs = targetExposure
            runOnUiThread { applyManualExposure(autoEffectiveExposureNs, autoIso) }
        }
    }

    private fun maybeAdjustIso(mean: Double, elapsed: Long) {
        if (!autoDynamicIso || autoExposureCapNs <= 0L) return
        if (elapsed < 250L || elapsed - autoIsoLastAdjustAt < 250L) return
        autoIsoLastAdjustAt = elapsed
        val next = when {
            mean < autoIsoTargetLow -> (autoIso * 1.5).toInt()
            mean > autoIsoTargetHigh -> (autoIso * 0.7).toInt()
            else -> autoIso
        }.coerceIn(autoIsoMin, autoIsoMax)
        if (next == autoIso) return
        autoIso = next
        autoIsoAdjustments++
        if (autoIsoSamples.length() < 100) {
            autoIsoSamples.put(JSONObject().apply {
                put("atMs", elapsed)
                put("meanY", mean)
                put("iso", next)
            })
        }
        runOnUiThread { applyManualExposure(autoEffectiveExposureNs, autoIso) }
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

    private fun imageFileStats(file: File): JSONObject? {
        val bmp = BitmapFactory.decodeFile(file.absolutePath) ?: return null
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
            var sumSq = 0.0
            var high = 0
            var low = 0
            for (i in pixels.indices) {
                val p = pixels[i]
                val r = (p shr 16) and 0xFF
                val g = (p shr 8) and 0xFF
                val b = p and 0xFF
                val y = 0.299f * r + 0.587f * g + 0.114f * b
                gray[i] = y
                sum += y
                sumSq += y * y
                if (y >= 250f) high++
                if (y <= 5f) low++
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
            val mean = sum / gray.size
            val variance = (sumSq / gray.size - mean * mean).coerceAtLeast(0.0)
            val std = kotlin.math.sqrt(variance)
            return JSONObject().apply {
                put("score", score)
                put("mean", mean)
                put("std", std)
                put("scorePerStd", if (std > 0.0) score / std else 0.0)
                put("scorePerStd2", if (std > 0.0) score / (std * std) else 0.0)
                put("width", w)
                put("height", h)
                put("clippedHigh", high.toDouble() / gray.size)
                put("clippedLow", low.toDouble() / gray.size)
            }
        } finally {
            bmp.recycle()
        }
    }

    private fun captureSeries() {
        if (capturing) return
        if (isAutoMode(currentMode)) {
            triggerAutoCapture("manual")
            return
        }
        if (currentMode == "video") {
            startVideoSeries()
            return
        }
        capturing = true
        val count = when (currentMode) {
            "burst3" -> 3
            "burst5" -> 5
            "wait25" -> 4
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

        if (currentMode == "current" || currentMode == "wait25") {
            val waitMs = if (currentMode == "wait25") 2500L else 350L
            focusCenter()
            Handler(Looper.getMainLooper()).postDelayed({
                captureNext(dir, base, entries, 0, count, startedAt, waitMs, false)
            }, waitMs)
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
                    entry.put("atMs", System.currentTimeMillis() - startedAt)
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
            meta.put("focusSuccessful", if (currentMode == "current" || currentMode == "wait25") JSONObject.NULL else focusOk)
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

    private fun startVideoSeries() {
        capturing = true
        videoSaving = false
        videoSaved = 0
        videoEntries = JSONArray()
        val base = File(getExternalFilesDir(null) ?: filesDir, "photo-tests")
        val stamp = SimpleDateFormat("yyyyMMdd-HHmmss-SSS", Locale.US).format(Date())
        val dir = File(
            base,
            "${stamp}_${safeName(testLabel, "object")}_${safeName(testScenario, "scenario")}_video"
        )
        dir.mkdirs()
        videoBase = base
        videoDir = dir
        videoStartedAt = System.currentTimeMillis()
        statusText.text = "Фокусировка для видео…"
        focusAndWait(1500L) { ok, focusMs ->
            videoFocusOk = ok
            videoFocusMs = focusMs
            videoSaving = true
            statusText.text = "Снимаю 15 кадров видеопотока…"
            Handler(Looper.getMainLooper()).postDelayed({
                if (videoSaving) finishVideoSeries("timeout")
            }, 3500)
        }
    }

    private fun handleVideoFrame(proxy: ImageProxy) {
        if (!videoSaving || videoSaved >= videoTarget) {
            proxy.close()
            return
        }
        try {
            val dir = videoDir ?: return
            val file = File(dir, String.format(Locale.US, "video_%03d.jpg", videoSaved + 1))
            val frameStarted = System.currentTimeMillis()
            val raw = proxy.toBitmap()
            val rotation = proxy.imageInfo.rotationDegrees
            val bitmap: Bitmap = if (rotation != 0) {
                val matrix = Matrix().apply { postRotate(rotation.toFloat()) }
                Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, matrix, true).also {
                    if (it !== raw) raw.recycle()
                }
            } else {
                raw
            }
            FileOutputStream(file).use { bitmap.compress(Bitmap.CompressFormat.JPEG, 92, it) }
            val entry = JSONObject()
            entry.put("file", file.name)
            entry.put("width", bitmap.width)
            entry.put("height", bitmap.height)
            entry.put("rotation", rotation)
            entry.put("bytes", file.length())
            entry.put("ms", System.currentTimeMillis() - frameStarted)
            bitmap.recycle()
            videoEntries.put(entry)
            videoSaved++
            if (videoSaved >= videoTarget) finishVideoSeries("target")
        } catch (e: Exception) {
            finishVideoSeries("error: ${e.message}")
        } finally {
            proxy.close()
        }
    }

    private fun finishVideoSeries(reason: String) {
        if (!videoSaving) return
        videoSaving = false
        val dir = videoDir
        val base = videoBase
        if (dir == null || base == null) {
            failSeries("Нет папки видео")
            return
        }
        try {
            val meta = JSONObject()
            meta.put("device", "${Build.MANUFACTURER} ${Build.MODEL}")
            meta.put("android", Build.VERSION.SDK_INT)
            meta.put("mode", "video")
            meta.put("label", testLabel)
            meta.put("scenario", testScenario)
            meta.put("requestedFrames", videoTarget)
            meta.put("savedFrames", videoSaved)
            meta.put("focusMs", videoFocusMs)
            meta.put("focusSuccessful", videoFocusOk)
            meta.put("totalMs", System.currentTimeMillis() - videoStartedAt)
            meta.put("finishReason", reason)
            meta.put("frames", videoEntries)
            File(dir, "meta.json").writeText(meta.toString(2), Charsets.UTF_8)
            val rel = dir.relativeTo(base).path
            capturing = false
            runOnUiThread {
                statusText.text = "Готово: ${videoSaved}/$videoTarget видеокадров, фокус $videoFocusMs мс.\nПапка: $rel"
                hidePreview()
            }
        } catch (e: Exception) {
            failSeries("Ошибка записи видео-метаданных: ${e.message}")
        }
    }

    private fun failSeries(message: String) {
        capturing = false
        autoRunning = false
        videoSaving = false
        runOnUiThread {
            statusText.text = message
            hidePreview()
        }
    }

    private fun hidePreview() {
        val wasTorch = autoTorchOn
        autoRunning = false
        autoTriggered = false
        autoTorchOn = false
        autoTimeoutRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoTimeoutRunnable = null
        autoFallbackRunnable?.let { Handler(Looper.getMainLooper()).removeCallbacks(it) }
        autoFallbackRunnable = null
        autoFallbackActive = false
        stopMotionSensors()
        try {
            torchOffSafe()
            if (wasTorch) applyAeCompensation(0)
            imageAnalysis?.clearAnalyzer()
            cameraProvider?.unbindAll()
        } catch (_: Exception) {
        }
        cameraProvider = null
        camera = null
        imageCapture = null
        imageAnalysis = null
        cameraInfoView = null
        videoSaving = false
        previewView = null
        val ov = overlay
        if (ov != null) (ov.parent as? ViewGroup)?.removeView(ov)
        overlay = null
        capturing = false
    }

    private fun torchOffSafe() {
        try {
            camera?.cameraControl?.enableTorch(false)
        } catch (_: Exception) {
        }
    }

    private fun focusCenter(lock: Boolean = false, logResult: Boolean = false) {
        val cam = camera ?: return
        val pv = previewView ?: return
        if (pv.width <= 0 || pv.height <= 0) return
        val point = pv.meteringPointFactory.createPoint(pv.width / 2f, pv.height / 2f)
        val builder = FocusMeteringAction.Builder(
            point,
            FocusMeteringAction.FLAG_AF or FocusMeteringAction.FLAG_AE
        )
        if (lock) builder.disableAutoCancel() else builder.setAutoCancelDuration(2, TimeUnit.SECONDS)
        val action = builder.build()
        if (logResult) {
            autoFocusResult = "pending"
            autoFocusResultAtMs = System.currentTimeMillis() - autoStartedAt
        }
        val future = cam.cameraControl.startFocusAndMetering(action)
        if (logResult) {
            future.addListener({
                val ok = try {
                    future.get().isFocusSuccessful
                } catch (_: Exception) {
                    false
                }
                autoFocusResult = if (ok) "success" else "failed"
                autoFocusResultAtMs = System.currentTimeMillis() - autoStartedAt
                if (!ok && autoRunning) enableContinuousAf()
            }, ContextCompat.getMainExecutor(this))
        }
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
