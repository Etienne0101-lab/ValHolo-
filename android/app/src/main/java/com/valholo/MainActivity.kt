package com.valholo

import android.app.Activity
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.opengl.GLES20
import android.os.Bundle
import android.widget.ScrollView
import android.widget.TextView

/**
 * VALHOLO Android shell: on-device capability report using only public,
 * permission-light APIs. It deliberately does NOT claim V4L2 raw routing,
 * DRM master, or DisplayPort Alt Mode — those require per-device
 * validation (documentation/FEASIBILITY_MATRIX.md). The computational
 * engine is the shared native core (core/native) via JNI; this activity
 * is the diagnostic front door, and the dashboard WebView/Compose UI
 * builds on the same RuntimeBus topics.
 */
class MainActivity : Activity(), SensorEventListener {
    private lateinit var out: TextView
    private val lines = StringBuilder()
    private var imuSamples = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        out = TextView(this).apply { textSize = 14f; setPadding(32, 32, 32, 32) }
        setContentView(ScrollView(this).apply { addView(out) })
        report()
        val sm = getSystemService(SensorManager::class.java)
        sm.getDefaultSensor(Sensor.TYPE_GYROSCOPE)?.let {
            sm.registerListener(this, it, SensorManager.SENSOR_DELAY_FASTEST)
        }
    }

    private fun line(s: String) { lines.appendLine(s); out.text = lines.toString() }

    private fun report() {
        line("VALHOLO — device capability report")
        line("SIMULATION MODE until a validated SLM backend is bound.")
        line("ABI: ${android.os.Build.SUPPORTED_ABIS.joinToString()}")
        line("Device: ${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL}")
        line("Android: ${android.os.Build.VERSION.RELEASE} (API ${android.os.Build.VERSION.SDK_INT})")
        val cm = getSystemService(CameraManager::class.java)
        for (id in cm.cameraIdList) {
            val c = cm.getCameraCharacteristics(id)
            val caps = c.get(CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES)
                ?.toList() ?: emptyList()
            val raw = caps.contains(
                CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_RAW)
            val manual = caps.contains(
                CameraCharacteristics.REQUEST_AVAILABLE_CAPABILITIES_MANUAL_SENSOR)
            line("Camera $id: RAW_SENSOR=$raw MANUAL_SENSOR=$manual " +
                 "facing=${c.get(CameraCharacteristics.LENS_FACING)}")
        }
        val sm = getSystemService(SensorManager::class.java)
        for (type in listOf(Sensor.TYPE_ACCELEROMETER, Sensor.TYPE_GYROSCOPE,
                            Sensor.TYPE_MAGNETIC_FIELD)) {
            val s = sm.getDefaultSensor(type)
            line("Sensor $type: ${s?.name ?: "absent"} " +
                 "maxRate=${s?.let { if (it.minDelay > 0) 1_000_000 / it.minDelay else -1 }}Hz")
        }
        line("Vulkan: query VkPhysicalDevice at native init; FP16 support is")
        line("per-operation, never assumed. Root: not required for this shell;")
        line("privileged hardware access stays behind the isolated root service.")
        line("Laser: shutter closed. Never auto-arms.")
    }

    override fun onSensorChanged(event: SensorEvent) {
        imuSamples++
        if (imuSamples % 200 == 0) {
            line("IMU samples received: $imuSamples " +
                 "(gyro=${event.values.joinToString { "%.3f".format(it) }})")
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
}
