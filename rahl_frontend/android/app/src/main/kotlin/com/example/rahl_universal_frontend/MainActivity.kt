package com.example.rahl_universal_frontend

import android.content.Intent
import android.content.ComponentName
import android.provider.Settings
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private val methodChannel = "com.rahl/hey_rahl"
    private val eventChannel = "com.rahl/hey_rahl_events"

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, methodChannel)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "start" -> {
                        try {
                            val intent = Intent(this, HeyRahlService::class.java)
                                .setAction(HeyRahlService.ACTION_START)
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                                startForegroundService(intent)
                            } else {
                                startService(intent)
                            }
                            result.success(true)
                        } catch (error: Exception) {
                            result.error("START_FAILED", error.message, null)
                        }
                    }
                    "stop" -> {
                        try {
                            val intent = Intent(this, HeyRahlService::class.java)
                                .setAction(HeyRahlService.ACTION_STOP)

                            // The Flutter activity invokes this while foregrounded.
                            // A normal service start delivers ACTION_STOP without
                            // triggering the foreground-service start deadline.
                            startService(intent)
                            result.success(true)
                        } catch (error: Exception) {
                            result.error("STOP_FAILED", error.message, null)
                        }
                    }
                    "pauseListening" -> {
                        try {
                            val intent = Intent(this, HeyRahlService::class.java)
                                .setAction(HeyRahlService.ACTION_PAUSE)
                            startService(intent)
                            result.success(true)
                        } catch (error: Exception) {
                            result.error("PAUSE_FAILED", error.message, null)
                        }
                    }
                    "resumeListening" -> {
                        try {
                            val intent = Intent(this, HeyRahlService::class.java)
                                .setAction(HeyRahlService.ACTION_RESUME)
                            startService(intent)
                            result.success(true)
                        } catch (error: Exception) {
                            result.error("RESUME_FAILED", error.message, null)
                        }
                    }
                    "isSupported" -> result.success(
                        android.speech.SpeechRecognizer.isRecognitionAvailable(this)
                    )
                    else -> result.notImplemented()
                }
            }

        MethodChannel(
            flutterEngine.dartExecutor.binaryMessenger,
            "com.rahl/android_accessibility"
        ).setMethodCallHandler { call, result ->
            try {
                val service = RahlAccessibilityService.instance
                when (call.method) {
                    "isEnabled" -> {
                        val enabled = Settings.Secure.getString(
                            contentResolver,
                            Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES
                        )?.split(":")?.contains(
                            ComponentName(
                                this,
                                RahlAccessibilityService::class.java
                            ).flattenToString()
                        ) == true
                        result.success(
                            mapOf("enabled" to enabled, "connected" to (service != null))
                        )
                    }
                    "openSettings" -> {
                        startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                        result.success(true)
                    }
                    "screen" -> {
                        if (service == null) {
                            result.error("SERVICE_UNAVAILABLE", "Enable RAHL Accessibility in Android Settings first.", null)
                        } else result.success(service.screenSnapshot())
                    }
                    "tapNode" -> {
                        if (service == null) {
                            result.error("SERVICE_UNAVAILABLE", "RAHL Accessibility is not connected.", null)
                        } else {
                            val index = call.argument<Number>("index")?.toInt()
                                ?: throw IllegalArgumentException("Element index is required")
                            result.success(service.tapNode(index))
                        }
                    }
                    "tap" -> {
                        if (service == null) {
                            result.error("SERVICE_UNAVAILABLE", "RAHL Accessibility is not connected.", null)
                        } else {
                            val x = call.argument<Number>("x")?.toFloat()
                                ?: throw IllegalArgumentException("x is required")
                            val y = call.argument<Number>("y")?.toFloat()
                                ?: throw IllegalArgumentException("y is required")
                            result.success(service.tap(x, y))
                        }
                    }
                    "swipe" -> {
                        if (service == null) {
                            result.error("SERVICE_UNAVAILABLE", "RAHL Accessibility is not connected.", null)
                        } else {
                            val x1 = call.argument<Number>("x1")?.toFloat()
                                ?: throw IllegalArgumentException("x1 is required")
                            val y1 = call.argument<Number>("y1")?.toFloat()
                                ?: throw IllegalArgumentException("y1 is required")
                            val x2 = call.argument<Number>("x2")?.toFloat()
                                ?: throw IllegalArgumentException("x2 is required")
                            val y2 = call.argument<Number>("y2")?.toFloat()
                                ?: throw IllegalArgumentException("y2 is required")
                            val duration = call.argument<Number>("duration")?.toLong() ?: 300L
                            result.success(service.swipe(x1, y1, x2, y2, duration))
                        }
                    }
                    "getFocusedText" -> {
                        if (service == null) {
                            result.error("SERVICE_UNAVAILABLE", "RAHL Accessibility is not connected.", null)
                        } else {
                            result.success(service.getFocusedText())
                        }
                    }
                    "typeText" -> {
                        if (service == null) {
                            result.error("SERVICE_UNAVAILABLE", "RAHL Accessibility is not connected.", null)
                        } else {
                            val text = call.argument<String>("text")
                                ?: throw IllegalArgumentException("Text is required")
                            result.success(service.typeText(text))
                        }
                    }
                    "globalAction" -> {
                        if (service == null) {
                            result.error("SERVICE_UNAVAILABLE", "RAHL Accessibility is not connected.", null)
                        } else {
                            val action = call.argument<String>("action")
                                ?: throw IllegalArgumentException("Navigation action is required")
                            result.success(service.globalAction(action))
                        }
                    }
                    else -> result.notImplemented()
                }
            } catch (error: Exception) {
                result.error("ACCESSIBILITY_ACTION_FAILED", error.message, null)
            }
        }

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, eventChannel)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    HeyRahlEvents.attach(events)
                    HeyRahlEvents.emit(
                        "status",
                        "Flutter connected to Hey RAHL service"
                    )
                }

                override fun onCancel(arguments: Any?) {
                    HeyRahlEvents.attach(null)
                }
            })
    }
}

object HeyRahlEvents {
    private const val MAX_PENDING_EVENTS = 50

    private val mainHandler = android.os.Handler(
        android.os.Looper.getMainLooper()
    )

    private val pendingEvents =
        java.util.ArrayDeque<Map<String, String>>()

    @Volatile
    private var sink: EventChannel.EventSink? = null

    fun attach(newSink: EventChannel.EventSink?) {
        mainHandler.post {
            sink = newSink

            if (newSink != null) {
                while (pendingEvents.isNotEmpty()) {
                    val event = pendingEvents.removeFirst()

                    try {
                        newSink.success(event)
                    } catch (_: Exception) {
                        pendingEvents.addFirst(event)
                        sink = null
                        break
                    }
                }
            }
        }
    }

    fun emit(type: String, value: String) {
        val event = mapOf(
            "type" to type,
            "value" to value
        )

        mainHandler.post {
            val currentSink = sink

            if (currentSink == null) {
                if (pendingEvents.size >= MAX_PENDING_EVENTS) {
                    pendingEvents.removeFirst()
                }

                pendingEvents.addLast(event)
                return@post
            }

            try {
                currentSink.success(event)
            } catch (_: Exception) {
                sink = null

                if (pendingEvents.size >= MAX_PENDING_EVENTS) {
                    pendingEvents.removeFirst()
                }

                pendingEvents.addLast(event)
            }
        }
    }
}
