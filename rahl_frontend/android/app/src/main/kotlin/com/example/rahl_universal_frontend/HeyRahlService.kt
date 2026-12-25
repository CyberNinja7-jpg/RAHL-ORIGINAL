package com.example.rahl_universal_frontend

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.content.pm.ServiceInfo

class HeyRahlService : Service(), RecognitionListener {

    companion object {
        const val ACTION_START = "com.rahl.heyrahl.START"
        const val ACTION_STOP = "com.rahl.heyrahl.STOP"
        const val ACTION_PAUSE = "com.rahl.heyrahl.PAUSE"
        const val ACTION_RESUME = "com.rahl.heyrahl.RESUME"

        private const val CHANNEL_ID = "rahl_wake_word"
        private const val NOTIFICATION_ID = 7301
        private const val MAX_RETRY_DELAY = 8000L
    }

    private enum class ListeningMode {
        WAKE_WORD,
        COMMAND
    }

    private val handler = Handler(Looper.getMainLooper())

    private var recognizer: SpeechRecognizer? = null
    private var mode = ListeningMode.WAKE_WORD

    private var serviceRunning = false
    private var listeningPaused = false
    private var restarting = false
    private var recognitionInProgress = false
    private var consecutiveErrors = 0

    private var wakeLock: PowerManager.WakeLock? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(
        intent: Intent?,
        flags: Int,
        startId: Int
    ): Int {

        when (intent?.action) {
            ACTION_STOP -> {
                stopSelf()
                return START_NOT_STICKY
            }

            ACTION_PAUSE -> {
                if (serviceRunning) {
                    listeningPaused = true
                    restarting = false
                    handler.removeCallbacksAndMessages(null)

                    try {
                        recognizer?.cancel()
                    } catch (_: Exception) {
                    }

                    recognitionInProgress = false
                    HeyRahlEvents.emit("status", "Hey RAHL paused while RAHL speaks")
                }
                return START_NOT_STICKY
            }

            ACTION_RESUME -> {
                if (serviceRunning && listeningPaused) {
                    listeningPaused = false
                    HeyRahlEvents.emit("status", "Listening for Hey RAHL")
                    scheduleRecognition(350)
                }
                return START_NOT_STICKY
            }
        }

        // Repeated start requests must not create competing recognizers.
        if (serviceRunning) {
            return START_STICKY
        }

        try {
            val notification = buildNotification()

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(
                    NOTIFICATION_ID,
                    notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
                )
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }

            serviceRunning = true

            acquireWakeLock()

            if (!SpeechRecognizer.isRecognitionAvailable(this)) {
                HeyRahlEvents.emit(
                    "error",
                    "Android speech recognition is unavailable"
                )
                stopSelf()
                return START_NOT_STICKY
            }

            createRecognizer()

            mode = ListeningMode.WAKE_WORD
            consecutiveErrors = 0

            HeyRahlEvents.emit(
                "status",
                "Listening for Hey RAHL"
            )

            scheduleRecognition(400)

            return START_STICKY

        } catch (error: Exception) {
            HeyRahlEvents.emit(
                "error",
                "Could not start microphone service: ${error.message}"
            )

            stopSelf()
            return START_NOT_STICKY
        }
    }

    private fun acquireWakeLock() {
        if (wakeLock?.isHeld == true) return

        val power = getSystemService(POWER_SERVICE) as PowerManager

        wakeLock = power.newWakeLock(
            PowerManager.PARTIAL_WAKE_LOCK,
            "RAHL:HeyRahlRecognition"
        ).apply {
            acquire()
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "RAHL wake-word listening",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description =
                    "Visible notification while RAHL listens for its wake phrase"
            }

            getSystemService(NotificationManager::class.java)
                .createNotificationChannel(channel)
        }
    }

    private fun buildNotification(): Notification {
        val openApp = packageManager.getLaunchIntentForPackage(packageName)

        val pendingIntent = openApp?.let {
            PendingIntent.getActivity(
                this,
                0,
                it,
                PendingIntent.FLAG_UPDATE_CURRENT or
                    PendingIntent.FLAG_IMMUTABLE
            )
        }

        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("RAHL is listening")
                .setContentText("Say Hey RAHL to give a voice command")
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setOngoing(true)
                .setContentIntent(pendingIntent)
                .build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
                .setContentTitle("RAHL is listening")
                .setContentText("Say Hey RAHL to give a voice command")
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setOngoing(true)
                .setContentIntent(pendingIntent)
                .build()
        }
    }

    private fun createRecognizer() {
        recognizer?.let {
            try {
                it.cancel()
                it.destroy()
            } catch (_: Exception) {
            }
        }

        recognitionInProgress = false

        recognizer = SpeechRecognizer.createSpeechRecognizer(this).also {
            it.setRecognitionListener(this)
        }
    }

    private fun scheduleRecognition(delay: Long = 500L) {
        if (!serviceRunning || listeningPaused || restarting) return

        restarting = true

        handler.postDelayed({
            restarting = false

            if (!serviceRunning || listeningPaused || recognizer == null) {
                return@postDelayed
            }

            try {
                val speechIntent =
                    Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                        putExtra(
                            RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                            RecognizerIntent.LANGUAGE_MODEL_FREE_FORM
                        )
                        putExtra(
                            RecognizerIntent.EXTRA_LANGUAGE,
                            "en-US"
                        )
                        putExtra(
                            RecognizerIntent.EXTRA_MAX_RESULTS,
                            3
                        )
                        putExtra(
                            RecognizerIntent.EXTRA_PARTIAL_RESULTS,
                            false
                        )
                        putExtra(
                            RecognizerIntent.EXTRA_PREFER_OFFLINE,
                            false
                        )
                    }

                recognizer?.startListening(speechIntent)
                recognitionInProgress = true

            } catch (error: Exception) {
                recognitionInProgress = false

                consecutiveErrors++

                HeyRahlEvents.emit(
                    "error",
                    "Recognition restart failed: ${error.message}"
                )

                val retryDelay = (
                    1000L * (1L shl consecutiveErrors.coerceAtMost(3))
                ).coerceAtMost(MAX_RETRY_DELAY)

                scheduleRecognition(retryDelay)
            }

        }, delay)
    }

    override fun onReadyForSpeech(params: android.os.Bundle?) {
        recognitionInProgress = true

        val message =
            if (mode == ListeningMode.WAKE_WORD) {
                "Listening for Hey RAHL"
            } else {
                "RAHL heard the wake word. Speak your command."
            }

        HeyRahlEvents.emit("status", message)
    }

    override fun onResults(results: android.os.Bundle?) {
        recognitionInProgress = false

        if (!serviceRunning || listeningPaused) return

        consecutiveErrors = 0

        val matches = results?.getStringArrayList(
            SpeechRecognizer.RESULTS_RECOGNITION
        )

        val heard = matches?.firstOrNull()?.trim().orEmpty()

        val normalized = heard.lowercase()
            .replace(Regex("[^a-z0-9 ]"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()

        if (
            normalized.contains("stop rahl") ||
            normalized == "stop roll"
        ) {
            HeyRahlEvents.emit(
                "stopped",
                "Stop RAHL command recognized"
            )
            stopSelf()
            return
        }

        if (mode == ListeningMode.WAKE_WORD) {
            if (
                normalized.contains("hey rahl") ||
                normalized.contains("hey roll")
            ) {
                mode = ListeningMode.COMMAND

                HeyRahlEvents.emit(
                    "wake",
                    "Wake phrase detected"
                )

                HeyRahlEvents.emit(
                    "status",
                    "Wake word detected. Listening for your command."
                )
            }

        } else if (heard.isNotBlank()) {

            HeyRahlEvents.emit("command", heard)

            mode = ListeningMode.WAKE_WORD

            HeyRahlEvents.emit(
                "status",
                "Command received. Listening for Hey RAHL"
            )

        } else {

            mode = ListeningMode.WAKE_WORD

            HeyRahlEvents.emit(
                "status",
                "No command detected. Listening for Hey RAHL"
            )
        }

        scheduleRecognition(400)
    }

    override fun onError(error: Int) {
        recognitionInProgress = false

        // Cancelling recognition during TTS can trigger ERROR_CLIENT.
        // A paused service must not restart recognition from that callback.
        if (!serviceRunning || listeningPaused) return

        consecutiveErrors++

        val recoverable = when (error) {
            SpeechRecognizer.ERROR_NO_MATCH,
            SpeechRecognizer.ERROR_SPEECH_TIMEOUT,
            SpeechRecognizer.ERROR_RECOGNIZER_BUSY,
            SpeechRecognizer.ERROR_NETWORK,
            SpeechRecognizer.ERROR_NETWORK_TIMEOUT,
            SpeechRecognizer.ERROR_SERVER,
            SpeechRecognizer.ERROR_AUDIO,
            SpeechRecognizer.ERROR_CLIENT -> true

            else -> false
        }

        if (!recoverable) {
            HeyRahlEvents.emit(
                "error",
                "Speech recognition error code: $error"
            )
        }

        // Busy/client/audio errors can leave the recognizer unusable.
        if (
            error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY ||
            error == SpeechRecognizer.ERROR_CLIENT ||
            error == SpeechRecognizer.ERROR_AUDIO
        ) {
            try {
                createRecognizer()
            } catch (recoveryError: Exception) {
                HeyRahlEvents.emit(
                    "error",
                    "Recognizer recovery failed: ${recoveryError.message}"
                )
            }
        }

        val exponent = consecutiveErrors.coerceAtMost(3)

        val delay = (
            700L * (1L shl exponent)
        ).coerceAtMost(MAX_RETRY_DELAY)

        scheduleRecognition(delay)
    }

    override fun onBeginningOfSpeech() {}

    override fun onRmsChanged(rmsdB: Float) {}

    override fun onBufferReceived(buffer: ByteArray?) {}

    override fun onEndOfSpeech() {}

    override fun onPartialResults(partialResults: android.os.Bundle?) {}

    override fun onEvent(
        eventType: Int,
        params: android.os.Bundle?
    ) {}

    override fun onDestroy() {
        serviceRunning = false
        listeningPaused = false
        restarting = false
        recognitionInProgress = false

        handler.removeCallbacksAndMessages(null)

        recognizer?.let {
            try {
                it.cancel()
                it.destroy()
            } catch (_: Exception) {
            }
        }

        recognizer = null

        wakeLock?.let {
            if (it.isHeld) {
                it.release()
            }
        }

        wakeLock = null

        HeyRahlEvents.emit(
            "stopped",
            "Hey RAHL listening stopped"
        )

        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
