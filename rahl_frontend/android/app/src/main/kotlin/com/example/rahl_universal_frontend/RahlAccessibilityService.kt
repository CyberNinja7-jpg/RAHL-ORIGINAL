package com.example.rahl_universal_frontend

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.graphics.Rect
import android.os.Bundle
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import java.util.ArrayDeque

class RahlAccessibilityService : AccessibilityService() {

    companion object {
        @Volatile
        var instance: RahlAccessibilityService? = null
            private set
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        HeyRahlEvents.emit("accessibility", "connected")
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        event ?: return
        if (event.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            HeyRahlEvents.emit(
                "foreground_app",
                event.packageName?.toString() ?: "unknown"
            )
        }
    }

    override fun onInterrupt() {
        HeyRahlEvents.emit("accessibility", "interrupted")
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        HeyRahlEvents.emit("accessibility", "disconnected")
        super.onDestroy()
    }

    fun screenSnapshot(): Map<String, Any> {
        val root = rootInActiveWindow
            ?: return mapOf("success" to false, "error" to "No accessible active window")

        val elements = mutableListOf<Map<String, Any?>>()
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)

        while (queue.isNotEmpty() && elements.size < 300) {
            val node = queue.removeFirst()
            val bounds = Rect()
            node.getBoundsInScreen(bounds)

            val text = node.text?.toString().orEmpty()
            val description = node.contentDescription?.toString().orEmpty()
            val resourceId = node.viewIdResourceName.orEmpty()

            if (text.isNotBlank() || description.isNotBlank() ||
                resourceId.isNotBlank() || node.isClickable || node.isEditable) {
                elements.add(
                    mapOf(
                        "index" to elements.size,
                        "text" to text,
                        "description" to description,
                        "resource_id" to resourceId,
                        "class" to node.className?.toString().orEmpty(),
                        "clickable" to node.isClickable,
                        "editable" to node.isEditable,
                        "scrollable" to node.isScrollable,
                        "enabled" to node.isEnabled,
                        "bounds" to mapOf(
                            "left" to bounds.left,
                            "top" to bounds.top,
                            "right" to bounds.right,
                            "bottom" to bounds.bottom
                        )
                    )
                )
            }

            for (i in 0 until node.childCount) {
                node.getChild(i)?.let(queue::addLast)
            }
        }

        return mapOf(
            "success" to true,
            "package" to root.packageName?.toString().orEmpty(),
            "class" to root.className?.toString().orEmpty(),
            "elements" to elements
        )
    }

    fun tapNode(index: Int): Boolean {
        require(index in 0 until 300) { "Invalid element index" }
        val root = rootInActiveWindow ?: return false
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        queue.add(root)
        var current = 0

        while (queue.isNotEmpty()) {
            val node = queue.removeFirst()
            val bounds = Rect()
            node.getBoundsInScreen(bounds)
            val relevant = node.text?.isNotBlank() == true ||
                node.contentDescription?.isNotBlank() == true ||
                !node.viewIdResourceName.isNullOrBlank() ||
                node.isClickable || node.isEditable

            if (relevant) {
                if (current == index) {
                    var target: AccessibilityNodeInfo? = node
                    while (target != null) {
                        if (target.isClickable && target.isEnabled) {
                            return target.performAction(
                                AccessibilityNodeInfo.ACTION_CLICK
                            )
                        }
                        target = target.parent
                    }
                    return tap(bounds.exactCenterX(), bounds.exactCenterY())
                }
                current++
            }

            for (i in 0 until node.childCount) {
                node.getChild(i)?.let(queue::addLast)
            }
        }
        return false
    }

    fun tap(x: Float, y: Float): Boolean {
        require(x.isFinite() && y.isFinite() && x >= 0 && y >= 0) {
            "Invalid tap coordinates"
        }
        val path = Path().apply { moveTo(x, y) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 80))
            .build()
        return dispatchGesture(gesture, null, null)
    }

    fun swipe(x1: Float, y1: Float, x2: Float, y2: Float, duration: Long): Boolean {
        require(listOf(x1, y1, x2, y2).all { it.isFinite() && it >= 0 })
        require(duration in 50L..10000L) { "Swipe duration must be 50–10000 ms" }
        val path = Path().apply {
            moveTo(x1, y1)
            lineTo(x2, y2)
        }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, duration))
            .build()
        return dispatchGesture(gesture, null, null)
    }

    fun getFocusedText(): Map<String, Any> {
        val root = rootInActiveWindow
            ?: return mapOf("success" to false, "reason" to "No accessible active window")
        val queue = ArrayDeque<AccessibilityNodeInfo>()
        val matches = mutableListOf<AccessibilityNodeInfo>()
        queue.add(root)
        while (queue.isNotEmpty()) {
            val node = queue.removeFirst()
            if (node.isFocused && node.isEditable && node.isEnabled) matches.add(node)
            for (i in 0 until node.childCount) node.getChild(i)?.let(queue::addLast)
        }
        if (matches.size != 1) return mapOf("success" to false, "reason" to "No unique focused text field")
        val target = matches.single()
        if (target.isPassword) return mapOf("success" to false, "reason" to "Password fields are not supported")
        return mapOf("success" to true, "text" to target.text?.toString().orEmpty(),
            "package" to target.packageName?.toString().orEmpty())
    }

    fun typeText(text: String): Map<String, Any> {
        require(text.isNotEmpty() && text.length <= 4000) {
            "Text must contain 1–4000 characters"
        }

        fun focusedEditableNodes(
            root: AccessibilityNodeInfo
        ): List<AccessibilityNodeInfo> {
            val matches = mutableListOf<AccessibilityNodeInfo>()
            val queue = ArrayDeque<AccessibilityNodeInfo>()
            queue.add(root)

            while (queue.isNotEmpty()) {
                val node = queue.removeFirst()

                if (node.isFocused && node.isEditable && node.isEnabled) {
                    matches.add(node)
                }

                for (i in 0 until node.childCount) {
                    node.getChild(i)?.let(queue::addLast)
                }
            }
            return matches
        }

        val root = rootInActiveWindow
            ?: return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "No accessible active window"
            )

        val candidates = focusedEditableNodes(root)

        if (candidates.isEmpty()) {
            return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "No focused, enabled editable field"
            )
        }

        if (candidates.size != 1) {
            return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "Multiple focused editable fields; refusing ambiguous input"
            )
        }

        val target = candidates.single()

        if (target.isPassword) {
            return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "Password fields are not supported"
            )
        }

        val packageName = target.packageName?.toString().orEmpty()

        val args = Bundle().apply {
            putCharSequence(
                AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                text
            )
        }

        val accepted = target.performAction(
            AccessibilityNodeInfo.ACTION_SET_TEXT,
            args
        )

        if (!accepted) {
            return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "Android rejected the text input action",
                "package" to packageName,
                "method" to "ACTION_SET_TEXT"
            )
        }

        // Read a fresh accessibility tree. Never trust the original node
        // or ACTION_SET_TEXT's acceptance as proof of successful typing.
        val updatedRoot = rootInActiveWindow
            ?: return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "Input was accepted but the screen could not be re-read",
                "package" to packageName,
                "method" to "ACTION_SET_TEXT"
            )

        val updatedCandidates = focusedEditableNodes(updatedRoot)

        if (updatedCandidates.size != 1) {
            return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "Could not uniquely identify the input field after typing",
                "package" to packageName,
                "method" to "ACTION_SET_TEXT"
            )
        }

        val updatedTarget = updatedCandidates.single()

        if (updatedTarget.isPassword) {
            return mapOf(
                "success" to false,
                "verified" to false,
                "reason" to "The focused field became a password field",
                "package" to packageName,
                "method" to "ACTION_SET_TEXT"
            )
        }

        updatedTarget.refresh()
        val verified = updatedTarget.text?.toString() == text

        return mapOf(
            "success" to verified,
            "verified" to verified,
            "reason" to if (verified) {
                "Exact text match verified"
            } else {
                "Android accepted the action but the resulting text did not match"
            },
            "characters" to text.length,
            "package" to packageName,
            "method" to "ACTION_SET_TEXT"
        )
    }

    fun globalAction(action: String): Boolean {
        val id = when (action.uppercase()) {
            "BACK" -> GLOBAL_ACTION_BACK
            "HOME" -> GLOBAL_ACTION_HOME
            "RECENTS" -> GLOBAL_ACTION_RECENTS
            "NOTIFICATIONS" -> GLOBAL_ACTION_NOTIFICATIONS
            "QUICK_SETTINGS" -> GLOBAL_ACTION_QUICK_SETTINGS
            else -> throw IllegalArgumentException("Unsupported navigation action")
        }
        return performGlobalAction(id)
    }
}
