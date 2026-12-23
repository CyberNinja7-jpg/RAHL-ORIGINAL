"""Controlled Android device automation for RAHL."""

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

from pathlib import Path
from urllib.parse import quote


DEFAULT_ADB = (
    r"C:\Users\LENAH GESARE\Downloads"
    r"\platform-tools-latest-windows\platform-tools\adb.exe"
)


class AndroidAutomation:
    """ADB-backed Android automation with explicit device validation."""

    def __init__(self, adb_path=None):
        configured = (
            adb_path
            or os.environ.get("RAHL_ADB_PATH")
            or DEFAULT_ADB
        )

        resolved = shutil.which(str(configured))

        if resolved:
            self.adb = resolved
        elif Path(configured).is_file():
            self.adb = str(Path(configured).resolve())
        else:
            raise FileNotFoundError(
                "ADB executable not found. Configure RAHL_ADB_PATH."
            )

    def _run(self, arguments, serial=None, timeout=30):
        command = [self.adb]

        if serial:
            command.extend(["-s", serial])

        command.extend(str(item) for item in arguments)

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )

        if result.returncode != 0:
            raise RuntimeError(
                result.stderr.strip()
                or result.stdout.strip()
                or "ADB command failed."
            )

        return result.stdout.strip()

    def devices(self):
        output = self._run(["devices", "-l"])

        found = []

        for line in output.splitlines()[1:]:
            parts = line.split()

            if len(parts) >= 2:
                found.append({
                    "serial": parts[0],
                    "state": parts[1],
                    "details": " ".join(parts[2:]),
                })

        return found

    def _device(self, serial=None):
        devices = self.devices()

        authorized = [
            item for item in devices
            if item["state"] == "device"
        ]

        if serial:
            selected = [
                item for item in authorized
                if item["serial"] == serial
            ]

            if not selected:
                raise RuntimeError(
                    "Requested Android device is not authorized."
                )

            return serial

        if len(authorized) != 1:
            raise RuntimeError(
                "Exactly one authorized Android device is required. "
                "Found: {}".format(len(authorized))
            )

        return authorized[0]["serial"]

    def _shell(self, arguments, serial=None, timeout=30):
        selected = self._device(serial)

        return self._run(
            ["shell"] + list(arguments),
            serial=selected,
            timeout=timeout,
        )

    def information(self, serial=None):
        selected = self._device(serial)

        properties = {}

        for key in (
            "ro.product.manufacturer",
            "ro.product.model",
            "ro.build.version.release",
            "ro.build.version.sdk",
            "ro.product.device",
        ):
            properties[key] = self._shell(
                ["getprop", key],
                selected,
            )

        return {
            "serial": selected,
            "manufacturer": properties["ro.product.manufacturer"],
            "model": properties["ro.product.model"],
            "android_version": properties["ro.build.version.release"],
            "api_level": properties["ro.build.version.sdk"],
            "device": properties["ro.product.device"],
        }

    def applications(self, serial=None):
        output = self._shell(
            ["pm", "list", "packages", "-3"],
            serial,
        )

        return sorted(
            line.replace("package:", "").strip()
            for line in output.splitlines()
            if line.startswith("package:")
        )

    def foreground_application(self, serial=None):
        """Identify the currently resumed Android application."""
        output = self._shell(
            ["dumpsys", "activity", "activities"],
            serial,
            timeout=30,
        )

        patterns = (
            r"mResumedActivity:.*?\s([A-Za-z][A-Za-z0-9_.]+)/(?:[A-Za-z0-9_.$]+)",
            r"topResumedActivity=ActivityRecord\{[^}]*?\s([A-Za-z][A-Za-z0-9_.]+)/",
            r"ResumedActivity:\s*ActivityRecord\{[^}]*?\s([A-Za-z][A-Za-z0-9_.]+)/",
        )

        import re

        for pattern in patterns:
            match = re.search(pattern, output)
            if match:
                return {
                    "package": match.group(1),
                    "identified": True,
                }

        return {
            "package": None,
            "identified": False,
            "message": "Foreground application could not be identified.",
        }

    def application_catalog(self, serial=None):
        """Return installed applications and the foreground application."""
        selected = self._device(serial)
        packages = self.applications(selected)
        foreground = self.foreground_application(selected)

        return {
            "success": True,
            "device": selected,
            "application_count": len(packages),
            "applications": [
                {"package": package}
                for package in packages
            ],
            "foreground_application": foreground,
        }

    @staticmethod
    def _validate_package(package):
        if not isinstance(package, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+",
            package,
        ):
            raise ValueError("Invalid Android package name.")

    def screenshot(self, output_path, serial=None):
        """Capture the actual Android display as a PNG image."""
        selected = self._device(serial)

        result = subprocess.run(
            [self.adb, "-s", selected, "exec-out", "screencap", "-p"],
            capture_output=True,
            timeout=60,
            shell=False,
        )

        if result.returncode != 0:
            raise RuntimeError(
                result.stderr.decode("utf-8", errors="replace").strip()
                or "Android screenshot capture failed."
            )

        image_data = result.stdout

        if not image_data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("ADB did not return a valid PNG screenshot.")

        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(image_data)

        return {
            "success": True,
            "device": selected,
            "screenshot_path": str(destination.resolve()),
            "size_bytes": len(image_data),
            "format": "PNG",
        }

    def launch(self, package=None, serial=None, *, package_name=None):
        if package is None:
            package = package_name
        elif package_name is not None:
            raise TypeError("Provide either package or package_name, not both.")

        self._validate_package(package)
        selected = self._device(serial)

        output = self._shell(
            [
                "monkey",
                "-p",
                package,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            ],
            selected,
        )

        return {
            "success": True,
            "package": package,
            "device": selected,
            "output": output[-1000:],
        }

    def screen(self, serial=None):
        selected = self._device(serial)

        remote = "/sdcard/rahl_window.xml"

        self._shell(
            ["uiautomator", "dump", remote],
            selected,
            timeout=60,
        )

        xml_data = self._shell(
            ["cat", remote],
            selected,
            timeout=30,
        )

        try:
            root = ET.fromstring(xml_data)
        except ET.ParseError as exc:
            raise RuntimeError(
                "Could not parse Android screen hierarchy."
            ) from exc

        nodes = []

        for node in root.iter("node"):
            item = {
                "text": node.attrib.get("text", ""),
                "description": node.attrib.get("content-desc", ""),
                "resource_id": node.attrib.get("resource-id", ""),
                "class": node.attrib.get("class", ""),
                "clickable": node.attrib.get("clickable", "false") == "true",
                "bounds": node.attrib.get("bounds", ""),
            }

            if any(item.values()):
                nodes.append(item)

        return {
            "device": selected,
            "node_count": len(nodes),
            "nodes": nodes[:300],
        }

    @staticmethod
    def _validate_coordinate(value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Coordinates must be integers.")

        if not 0 <= value <= 20000:
            raise ValueError("Coordinate outside permitted range.")

    def tap(self, x, y, serial=None):
        self._validate_coordinate(x)
        self._validate_coordinate(y)

        selected = self._device(serial)

        self._shell(
            ["input", "tap", str(x), str(y)],
            selected,
        )

        return {
            "success": True,
            "action": "tap",
            "x": x,
            "y": y,
            "device": selected,
        }

    def swipe(
        self,
        x1,
        y1,
        x2,
        y2,
        duration=400,
        serial=None,
    ):
        for value in (x1, y1, x2, y2):
            self._validate_coordinate(value)

        if (
            isinstance(duration, bool)
            or not isinstance(duration, int)
            or not 50 <= duration <= 10000
        ):
            raise ValueError("Swipe duration must be 50–10000 ms.")

        selected = self._device(serial)

        self._shell(
            [
                "input", "swipe",
                str(x1), str(y1),
                str(x2), str(y2),
                str(duration),
            ],
            selected,
        )

        return {
            "success": True,
            "action": "swipe",
            "device": selected,
        }

    def type_text(self, text, serial=None):
        if not isinstance(text, str) or not text:
            raise ValueError("Text is required.")

        if len(text) > 4000:
            raise ValueError("Text exceeds 4000 characters.")

        if any(ord(char) < 32 and char not in "\n\t" for char in text):
            raise ValueError("Unsupported control character.")

        selected = self._device(serial)

        # ADB input text uses %s for spaces.
        encoded = quote(text, safe="@._-+,:/")

        encoded = encoded.replace("%20", "%s")

        self._shell(
            ["input", "text", encoded],
            selected,
        )

        return {
            "success": True,
            "characters": len(text),
            "device": selected,
        }

    def press_key(self, key, serial=None):
        allowed = {
            "ENTER": "66",
            "BACK": "4",
            "HOME": "3",
            "TAB": "61",
            "ESC": "111",
            "SPACE": "62",
            "DELETE": "67",
        }

        if not isinstance(key, str) or key.upper() not in allowed:
            raise ValueError("Unsupported Android key.")

        selected = self._device(serial)

        self._shell(
            ["input", "keyevent", allowed[key.upper()]],
            selected,
        )

        return {
            "success": True,
            "key": key.upper(),
            "device": selected,
        }

    def install_apk(self, apk_path, serial=None):
        path = Path(apk_path).expanduser().resolve()

        if not path.is_file() or path.suffix.lower() != ".apk":
            raise ValueError("A valid existing APK file is required.")

        if path.stat().st_size > 2 * 1024 * 1024 * 1024:
            raise ValueError("APK exceeds the 2 GB limit.")

        selected = self._device(serial)

        output = self._run(
            ["install", "-r", str(path)],
            serial=selected,
            timeout=300,
        )

        return {
            "success": "Success" in output,
            "device": selected,
            "apk": path.name,
            "output": output,
        }

    def prepare_sms(self, number, message, serial=None):
        if not isinstance(number, str) or not re.fullmatch(
            r"\+?[0-9]{5,20}",
            number,
        ):
            raise ValueError("Invalid phone number.")

        if not isinstance(message, str) or not message.strip():
            raise ValueError("SMS message cannot be empty.")

        if len(message) > 4000:
            raise ValueError("SMS message is too long.")

        selected = self._device(serial)

        self._shell(
            [
                "am", "start",
                "-a", "android.intent.action.SENDTO",
                "-d", "smsto:" + number,
                "--es", "sms_body", message,
            ],
            selected,
        )

        return {
            "success": True,
            "device": selected,
            "number": number,
            "message_prepared": True,
            "message_sent": False,
        }

    def prepare_whatsapp(self, message, serial=None):
        if not isinstance(message, str) or not message.strip():
            raise ValueError("WhatsApp message cannot be empty.")

        if len(message) > 4000:
            raise ValueError("Message is too long.")

        selected = self._device(serial)

        output = self._shell(
            [
                "am", "start",
                "-a", "android.intent.action.SEND",
                "-t", "text/plain",
                "-p", "com.whatsapp",
                "--es", "android.intent.extra.TEXT",
                message,
            ],
            selected,
        )

        return {
            "success": True,
            "device": selected,
            "message_prepared": True,
            "message_sent": False,
            "output": output,
        }

    def open_dialer(self, number, serial=None):
        if not isinstance(number, str) or not re.fullmatch(
            r"\+?[0-9]{5,20}",
            number,
        ):
            raise ValueError("Invalid phone number.")

        selected = self._device(serial)

        self._shell(
            [
                "am", "start",
                "-a", "android.intent.action.DIAL",
                "-d", "tel:" + number,
            ],
            selected,
        )

        return {
            "success": True,
            "device": selected,
            "number": number,
            "call_placed": False,
        }

    def open_contacts(self, serial=None):
        selected = self._device(serial)

        output = self._shell(
            [
                "am", "start",
                "-a", "android.intent.action.VIEW",
                "-d", "content://contacts/people",
            ],
            selected,
        )

        return {
            "success": True,
            "device": selected,
            "output": output,
        }


def register_android_tools(registry, project_root=None, intelligence=None):
    """Register Android operations with RAHL's existing security model."""

    android = AndroidAutomation()

    def add(name, description, handler, permission="read"):
        registry.register(
            name,
            description,
            handler,
            permission=permission,
        )

    add(
        "android_list_devices",
        "List Android devices connected through authorized ADB debugging.",
        android.devices,
    )

    add(
        "android_device_information",
        "Read Android device model, manufacturer, version and API level.",
        android.information,
    )

    add(
        "android_list_apps",
        "List third-party applications installed on the Android device.",
        android.applications,
    )

    add(
        "android_app_catalog",
        "Discover installed applications and identify the foreground app.",
        android.application_catalog,
        "read",
    )

    add(
        "android_read_screen",
        "Inspect visible Android screen elements and their coordinates.",
        android.screen,
    )

    # Stage 8.7: Gemini-powered, read-only Android visual inspection.
    if intelligence is not None:
        def visual_inspection(
            prompt="Describe the displayed application, visible text, "
                   "buttons, icons, navigation and important screen content.",
            serial=None,
        ):
            output_directory = (
                Path(project_root or Path.cwd())
                / "data"
                / "android_screenshots"
            )

            output_path = (
                output_directory
                / f"android_screen_{__import__('time').time_ns()}.png"
            )

            capture = android.screenshot(
                output_path=str(output_path),
                serial=serial,
            )

            accessibility = android.screen(serial=serial)

            analysis = intelligence.analyze_image(
                str(output_path),
                prompt=prompt,
                temperature=0.2,
                max_tokens=1000,
            )

            return {
                "success": True,
                "device": capture["device"],
                "screenshot": capture,
                "visual_provider": getattr(
                    intelligence,
                    "last_provider",
                    "unknown",
                ),
                "visual_analysis": analysis,
                "accessibility": accessibility,
            }

        add(
            "android_visual_inspection",
            "Capture the Android screen and analyze its actual visual "
            "contents using the active intelligence provider. "
            "Strictly read-only.",
            visual_inspection,
            "read",
        )

        def understand_screen(
            serial=None,
        ):
            """Understand an Android application as an interactive UI."""
            import struct

            output_directory = (
                Path(project_root or Path.cwd())
                / "data"
                / "android_screenshots"
            )

            output_path = (
                output_directory
                / f"android_understanding_{__import__('time').time_ns()}.png"
            )

            capture = android.screenshot(
                output_path=str(output_path),
                serial=serial,
            )

            accessibility = android.screen(serial=serial)
            foreground = android.foreground_application(serial=serial)

            image_data = output_path.read_bytes()

            if len(image_data) < 24:
                raise RuntimeError("Screenshot is too small to inspect.")

            width, height = struct.unpack(">II", image_data[16:24])

            prompt = """
You are RAHL's universal Android application interface analyst.

Analyse the supplied REAL Android screenshot.

Return a structured, factual interface analysis using these headings:

APPLICATION:
Identify the visible application and package only when evidence supports it.

SCREEN:
Describe the current page, screen, dialog, or activity.

VISIBLE_TEXT:
List important text that is actually readable.

INTERACTIVE_ELEMENTS:
For each visible button, icon, menu, tab, input field, or control,
provide:
- label or concise visual description
- element type
- approximate centre coordinates (x, y) in screenshot pixels
- whether it appears interactive
- confidence from 0.0 to 1.0

INPUT_FIELDS:
Identify visible text-entry fields and their apparent purpose.

NAVIGATION:
Describe visible navigation options and the current selected section.

SCREEN_STATE:
Describe dialogs, loading indicators, warnings, overlays, and other
conditions that may affect interaction.

UNCERTAINTIES:
List anything obscured, unreadable, ambiguous, or not identifiable.

SAFETY:
Do not claim that an action has been performed.
Do not infer hidden controls or invent labels.
Do not recommend a destructive, financial, privacy-sensitive,
or communication action without explicit user authorization.
Do not treat visual identification as permission to interact.

COORDINATE RULES:
Coordinates must be relative to the original screenshot's top-left
corner. The screenshot dimensions will be supplied separately.
If an element cannot be located reliably, report coordinates as unknown.
Never fabricate precise coordinates.
"""

            analysis = intelligence.analyze_image(
                str(output_path),
                prompt=(
                    prompt
                    + f"\nSCREENSHOT_WIDTH: {width}"
                    + f"\nSCREENSHOT_HEIGHT: {height}"
                ),
                temperature=0.1,
                max_tokens=1800,
            )

            return {
                "success": True,
                "device": capture["device"],
                "screenshot": capture,
                "screen_dimensions": {
                    "width": width,
                    "height": height,
                },
                "foreground_application": foreground,
                "visual_provider": getattr(
                    intelligence,
                    "last_provider",
                    "unknown",
                ),
                "screen_understanding": analysis,
                "accessibility": accessibility,
                "interaction_executed": False,
            }

        add(
            "android_understand_screen",
            "Understand the current Android application interface using "
            "Gemini vision, screenshot dimensions and accessibility data. "
            "Read-only; does not interact with the device.",
            understand_screen,
            "read",
        )

    add(
        "android_launch_app",
        "Launch an installed Android application by package name.",
        android.launch,
        "system",
    )

    add(
        "android_tap",
        "Tap a coordinate on the Android screen.",
        android.tap,
        "write",
    )

    add(
        "android_swipe",
        "Perform an Android screen swipe or scrolling gesture.",
        android.swipe,
        "write",
    )

    add(
        "android_type_text",
        "Type text into the currently focused Android input field.",
        android.type_text,
        "write",
    )

    add(
        "android_press_key",
        "Press a supported Android navigation or keyboard key.",
        android.press_key,
        "write",
    )

    add(
        "android_install_apk",
        "Install or update an APK on the connected Android device.",
        android.install_apk,
        "system",
    )

    add(
        "android_prepare_sms",
        "Open an SMS composer with a prepared recipient and message; never send automatically.",
        android.prepare_sms,
        "write",
    )

    add(
        "android_prepare_whatsapp",
        "Open WhatsApp with a prepared message; never send automatically.",
        android.prepare_whatsapp,
        "write",
    )

    add(
        "android_open_dialer",
        "Open the phone dialer with a number; never place a call automatically.",
        android.open_dialer,
        "write",
    )

    add(
        "android_open_contacts",
        "Open the Android contacts application.",
        android.open_contacts,
        "write",
    )

    return android
