"""Controlled Android device automation for RAHL."""

import os
import hashlib
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

from pathlib import Path
from urllib.parse import quote

from rahl.agent.communication_adapters import (
    CommunicationCapabilityMapper,
    create_default_communication_adapter_registry,
)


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

        # One shared registry belongs to this Android automation instance.
        self.communication_adapter_registry = (
            create_default_communication_adapter_registry()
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
    def _classify_communication_package(package):
        """Classify known Android communication applications."""
        classifications = {
            "com.whatsapp": ("WhatsApp", "messaging"),
            "com.whatsapp.w4b": ("WhatsApp Business", "messaging"),
            "org.telegram.messenger": ("Telegram", "messaging"),
            "com.facebook.orca": ("Messenger", "messaging"),
            "com.instagram.android": ("Instagram", "messaging"),
            "com.google.android.gm": ("Gmail", "email"),
            "com.microsoft.office.outlook": ("Outlook", "email"),
            "com.android.messaging": ("Android Messages", "sms"),
            "com.google.android.apps.messaging": ("Google Messages", "sms"),
            "com.samsung.android.messaging": ("Samsung Messages", "sms"),
            "org.thoughtcrime.securesms": ("Signal", "messaging"),
            "com.viber.voip": ("Viber", "messaging"),
            "jp.naver.line.android": ("LINE", "messaging"),
            "com.discord": ("Discord", "messaging"),
            "com.skype.raider": ("Skype", "messaging"),
            "com.tencent.mm": ("WeChat", "messaging"),
            "com.snapchat.android": ("Snapchat", "messaging"),
            "com.google.android.apps.inbox": ("Inbox", "email"),
        }
        match = classifications.get(package)
        if match is None:
            return None
        return {"name": match[0], "category": match[1]}

    def _query_intent_handlers(
        self, action, data_uri=None, mime_type=None, serial=None
    ):
        """Read-only discovery of Android activities resolving an intent."""
        arguments = [
            "cmd", "package", "query-activities", "--brief",
            "-a", action,
        ]

        if data_uri:
            arguments.extend(["-d", data_uri])

        if mime_type:
            arguments.extend(["-t", mime_type])

        output = self._shell(arguments, serial)
        packages = set()

        for line in output.splitlines():
            value = line.strip()
            match = re.match(
                r"^([A-Za-z0-9_.$]+)/(?:[A-Za-z0-9_.$]+)$",
                value,
            )
            if match:
                packages.add(match.group(1))

        return sorted(packages)

    def communication_capabilities(self, serial=None):
        """Discover installed apps through generic Android communication intents.

        Intent resolution proves only that an app handles an intent. It does
        not prove recipient resolution, sending or message delivery.
        """
        selected = self._device(serial)

        probes = {
            "text_share": self._query_intent_handlers(
                "android.intent.action.SEND",
                mime_type="text/plain",
                serial=selected,
            ),
            "sms_intent": self._query_intent_handlers(
                "android.intent.action.SENDTO",
                data_uri="smsto:",
                serial=selected,
            ),
            "mms_intent": self._query_intent_handlers(
                "android.intent.action.SENDTO",
                data_uri="mmsto:",
                serial=selected,
            ),
            "email_intent": self._query_intent_handlers(
                "android.intent.action.SENDTO",
                data_uri="mailto:",
                serial=selected,
            ),
        }

        installed = {
            line.replace("package:", "").strip()
            for line in self._shell(
                ["pm", "list", "packages"], selected
            ).splitlines()
            if line.startswith("package:")
        }

        applications = {}
        for capability, handlers in probes.items():
            for package in handlers:
                if package not in installed:
                    continue

                classification = self._classify_communication_package(
                    package
                ) or {}

                item = applications.setdefault(package, {
                    "package": package,
                    "name": classification.get("name", package),
                    "category": classification.get("category", "communication"),
                    "discovered_capabilities": [],
                })
                item["discovered_capabilities"].append(capability)

        # Resolve every discovered app through the shared adapter registry.
        # Generic Android intent discovery is not a sending implementation.
        for item in applications.values():
            adapter_descriptions = (
                self.communication_adapter_registry.describe_package(
                    item["package"],
                    item["discovered_capabilities"],
                )
            )

            item["adapters"] = adapter_descriptions
            item["capability_map"] = (
                CommunicationCapabilityMapper.map_application(
                    item["package"],
                    item["discovered_capabilities"],
                )
            )
            item["sending_adapter_available"] = (
                self.communication_adapter_registry.has_sending_adapter(
                    item["package"],
                    item["discovered_capabilities"],
                )
            )
            item["communication_status"] = (
                "adapter_available"
                if item["sending_adapter_available"]
                else "discovery_only"
            )

        foreground = self.foreground_application(selected)

        return {
            "success": True,
            "device": selected,
            "discovery_method": "android_intent_resolution",
            "application_count": len(applications),
            "applications": sorted(
                applications.values(),
                key=lambda item: item["package"],
            ),
            "intent_handler_counts": {
                key: len(value) for key, value in probes.items()
            },
            "adapter_registry": {
                "adapter_count": len(
                    self.communication_adapter_registry.list_adapters()
                ),
                "adapters": (
                    self.communication_adapter_registry.list_adapters()
                ),
            },
            "capability_limitations": {
                "discovery": "intent_handler_only",
                "recipient_resolution": "not_verified",
                "message_preparation": "not_verified",
                "sending": "not_verified",
                "submission": "not_verified",
                "delivery": "not_verified",
                "read_status": "not_verified",
            },
            "foreground_application": foreground,
        }

    def communication_apps(self, serial=None):
        """Discover installed communication apps without package allowlists."""
        result = self.communication_capabilities(serial)

        return {
            "success": result["success"],
            "device": result["device"],
            "discovery_method": result["discovery_method"],
            "application_count": result["application_count"],
            "applications": result["applications"],
            "adapter_registry": result["adapter_registry"],
            "foreground_application": result["foreground_application"],
            "capability_limitations": result["capability_limitations"],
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
                "editable": node.attrib.get("editable", "false") == "true",
                "focusable": node.attrib.get("focusable", "false") == "true",
                "focused": node.attrib.get("focused", "false") == "true",
                "enabled": node.attrib.get("enabled", "true") == "true",
                "scrollable": node.attrib.get("scrollable", "false") == "true",
                "selected": node.attrib.get("selected", "false") == "true",
                "checkable": node.attrib.get("checkable", "false") == "true",
                "checked": node.attrib.get("checked", "false") == "true",
                "password": node.attrib.get("password", "false") == "true",
                "long_clickable": node.attrib.get("long-clickable", "false") == "true",
                "bounds": node.attrib.get("bounds", ""),
            }

            if any(item.values()):
                nodes.append(item)

        return {
            "device": selected,
            "node_count": len(nodes),
            "nodes": nodes[:300],
        }


    def inspect_communication_ui(self, serial=None):
        """
        Read-only inspection of the foreground app's communication UI.

        Candidate fields and controls are heuristics, not proof of semantics.
        """
        foreground = self.foreground_application(serial=serial)
        snapshot = self.screen(serial=serial)

        foreground_package = (
            foreground.get("package")
            if isinstance(foreground, dict)
            else None
        )

        editable_fields = []
        possible_send_controls = []

        def resource_tokens(value):
            # Preserve camel-case boundaries before splitting resource IDs.
            value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(value or ""))
            return {
                token.casefold()
                for token in re.split(r"[^A-Za-z0-9]+", value)
                if token
            }

        send_labels = {
            "send", "send message", "send sms", "send email"
        }

        for index, node in enumerate(snapshot.get("nodes", [])):
            if not isinstance(node, dict):
                continue

            class_name = str(node.get("class", "")).casefold()
            resource_id = str(node.get("resource_id", ""))
            tokens = resource_tokens(resource_id)

            is_editable = (
                node.get("editable") is True
                or "edittext" in class_name
            )

            if is_editable:
                editable_fields.append({
                    "index": index,
                    "text": node.get("text", ""),
                    "description": node.get("description", ""),
                    "resource_id": resource_id,
                    "class": node.get("class", ""),
                    "focused": node.get("focused", False),
                    "enabled": node.get("enabled", True),
                    "bounds": node.get("bounds", ""),
                    "recipient_candidate": bool(
                        tokens & {"recipient", "to", "contact", "address"}
                    ),
                    "message_candidate": bool(
                        tokens & {"message", "body", "compose", "text"}
                    ),
                })

            labels = {
                str(node.get("text", "")).strip().casefold(),
                str(node.get("description", "")).strip().casefold(),
            }
            recognized_label = bool((labels - {""}) & send_labels)
            recognized_resource = "send" in tokens

            if (
                node.get("clickable") is True
                and node.get("enabled", True) is True
                and (recognized_label or recognized_resource)
            ):
                try:
                    self._element_bounds(node.get("bounds"))
                    bounds_valid = True
                except (TypeError, ValueError):
                    bounds_valid = False

                if bounds_valid:
                    possible_send_controls.append({
                        "index": index,
                        "text": node.get("text", ""),
                        "description": node.get("description", ""),
                        "resource_id": resource_id,
                        "class": node.get("class", ""),
                        "enabled": node.get("enabled", True),
                        "clickable": node.get("clickable", False),
                        "bounds": node.get("bounds", ""),
                        "bounds_valid": True,
                    })

        return {
            "success": True,
            "read_only": True,
            "device": snapshot.get("device"),
            "foreground_application": foreground,
            "foreground_package": foreground_package,
            "editable_field_count": len(editable_fields),
            "editable_fields": editable_fields,
            "possible_send_control_count": len(possible_send_controls),
            "possible_send_controls": possible_send_controls,
            "send_control_unambiguous": len(possible_send_controls) == 1,
            "limitations": [
                "Editable fields are not automatically verified as recipient or message fields.",
                "A possible Send control is not proof that sending is safe.",
                "Only enabled controls with valid bounds are reported.",
                "No interaction or message transmission was performed.",
                "Application-specific recipient and submission verification is still required.",
            ],
        }

    @staticmethod
    def _element_bounds(bounds):
        """Parse Android bounds into a validated rectangle."""
        match = re.fullmatch(
            r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]",
            str(bounds or "").strip(),
        )
        if not match:
            raise ValueError("Invalid or missing Android element bounds.")

        left, top, right, bottom = map(int, match.groups())
        if right <= left or bottom <= top:
            raise ValueError("Android element bounds are not a valid rectangle.")
        return left, top, right, bottom

    @staticmethod
    def _validate_element_selector(selector, value):
        if selector not in {"text", "description", "resource_id"}:
            raise ValueError(
                "Selector must be text, description, or resource_id."
            )
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Element selector value must be non-empty text.")
        if len(value) > 500:
            raise ValueError("Element selector value is too long.")

    def find_element(self, selector, value, serial=None):
        """Find an Android UI element using an exact accessibility match."""
        self._validate_element_selector(selector, value)
        snapshot = self.screen(serial=serial)
        expected = value.strip().casefold()

        matches = [
            node for node in snapshot["nodes"]
            if str(node.get(selector, "")).strip().casefold() == expected
        ]

        if not matches:
            return {
                "success": False,
                "found": False,
                "selector": selector,
                "value": value,
                "match_count": 0,
                "device": snapshot["device"],
            }

        if len(matches) != 1:
            return {
                "success": False,
                "found": False,
                "ambiguous": True,
                "selector": selector,
                "value": value,
                "match_count": len(matches),
                "device": snapshot["device"],
            }

        element = matches[0]
        result = {
            "success": True,
            "found": True,
            "selector": selector,
            "value": value,
            "match_count": 1,
            "device": snapshot["device"],
            "element": element,
        }

        try:
            left, top, right, bottom = self._element_bounds(
                element.get("bounds")
            )
            result["center"] = {
                "x": (left + right) // 2,
                "y": (top + bottom) // 2,
            }
        except ValueError:
            result["center"] = None
            result["bounds_valid"] = False

        return result


    def tap_element(self, selector, value, serial=None):
        """Resolve and safely tap one unique, enabled Android element."""
        resolved = self.find_element(selector, value, serial=serial)

        if not resolved["found"]:
            reason = (
                "Element match is ambiguous."
                if resolved.get("ambiguous")
                else "Element was not found."
            )
            raise ValueError(reason)

        element = resolved["element"]

        if element.get("clickable") is not True:
            raise ValueError("The matched Android element is not clickable.")

        if element.get("enabled", True) is not True:
            raise ValueError("The matched Android element is disabled.")

        center = resolved.get("center")
        if not center:
            raise ValueError("The matched Android element has no safe bounds.")

        # Re-resolve immediately before tapping. This protects against a
        # changed or disabled control between the initial lookup and action.
        latest = self.find_element(selector, value, serial=resolved["device"])
        if not latest.get("found"):
            raise ValueError("Element changed or became ambiguous before tap.")

        latest_element = latest["element"]
        if latest_element.get("clickable") is not True:
            raise ValueError("The Android element is no longer clickable.")
        if latest_element.get("enabled", True) is not True:
            raise ValueError("The Android element is no longer enabled.")

        latest_center = latest.get("center")
        if not latest_center or latest_center != center:
            raise ValueError("Element bounds changed before tap; action aborted.")

        before = self.screen(serial=resolved["device"])
        tap_result = self.tap(
            latest_center["x"],
            latest_center["y"],
            serial=resolved["device"],
        )
        after = self.screen(serial=resolved["device"])

        return {
            "success": True,
            "action": "tap_element",
            "selector": selector,
            "value": value,
            "device": resolved["device"],
            "element": latest_element,
            "coordinates": latest_center,
            "tap": tap_result,
            "verification": {
                "screen_inspected_after_action": True,
                "screen_changed": (
                    before.get("nodes", []) != after.get("nodes", [])
                ),
                "outcome_confirmed": False,
                "note": (
                    "The screen was re-inspected. A screen change is evidence "
                    "of UI activity, not proof that the intended workflow completed."
                ),
            },
            "interaction_executed": True,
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

    def prepare_communication(
        self, package, recipient, message, method, serial=None
    ):
        """Prepare a recipient-addressed message without transmitting it."""
        self._validate_package(package)

        if method not in ("sms", "email"):
            raise ValueError("Supported methods are sms and email.")

        if not isinstance(message, str) or not message.strip():
            raise ValueError("Message cannot be empty.")

        if len(message) > 4000:
            raise ValueError("Message is too long.")

        if not isinstance(recipient, str):
            raise ValueError("Invalid recipient.")

        recipient = recipient.strip()

        if method == "sms":
            if not re.fullmatch(r"\+?[0-9]{5,20}", recipient):
                raise ValueError("Invalid phone number.")
            capability = "sms_intent"
            uri = "smsto:" + recipient
            extra = "sms_body"
        else:
            if not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+", recipient
            ):
                raise ValueError("Invalid email address.")
            capability = "email_intent"
            uri = "mailto:" + quote(recipient, safe="@.+-_")
            extra = "android.intent.extra.TEXT"

        discovery = self.communication_capabilities(serial=serial)
        supported = any(
            app.get("package") == package
            and capability in app.get("discovered_capabilities", [])
            for app in discovery.get("applications", [])
        )

        if not supported:
            raise ValueError(
                "Selected app is not a discovered handler for this method."
            )

        selected = discovery["device"]

        output = self._shell(
            [
                "am", "start",
                "-a", "android.intent.action.SENDTO",
                "-d", uri,
                "-p", package,
                "--es", extra, message,
            ],
            selected,
        )

        return {
            "success": True,
            "device": selected,
            "package": package,
            "method": method,
            "recipient": recipient,
            "message_prepared": True,
            "message_sent": False,
            "delivery_verified": False,
            "output": output,
        }


    def send_communication(
        self, package, recipient, message, method="sms", serial=None
    ):
        """Execute one approved adapter send and verify its outgoing record."""
        self._validate_package(package)

        if method not in ("sms", "email"):
            raise ValueError("Supported communication methods are SMS and email.")

        if not isinstance(recipient, str):
            raise ValueError("Invalid communication recipient.")

        recipient = recipient.strip()

        if method == "sms":
            if not re.fullmatch(r"\+?[0-9]{5,20}", recipient):
                raise ValueError("Invalid SMS recipient.")
            required_capability = "sms_intent"
        else:
            if not re.fullmatch(
                r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
                r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
                recipient,
            ):
                raise ValueError("Invalid email recipient.")
            required_capability = "email_intent"

        if not isinstance(message, str) or not message.strip():
            raise ValueError("Message cannot be empty.")
        if len(message) > 4000:
            raise ValueError("Message is too long.")

        sender = self.communication_adapter_registry.get_sending_adapter(
            package, [required_capability]
        )
        if sender is None:
            raise RuntimeError(
                "Sending refused before device interaction: no trusted "
                "executable sender adapter supports this app and channel. "
                "Discovery and generic accessibility do not authorize sending."
            )

        selected = self._device(serial)
        message_hash = hashlib.sha256(message.encode("utf-8")).hexdigest()

        result_base = {
            "device": selected,
            "package": package,
            "method": method,
            "recipient": recipient,
            "message": message,
            "message_sha256": message_hash,
            "delivery_verified": False,
            "read_confirmed": False,
        }

        # The adapter owns the app-specific baseline capture and one send
        # attempt. RAHL never retries an uncertain operation.
        try:
            send_result = sender.send(
                package=package,
                method=method,
                recipient=recipient,
                message=message,
                serial=selected,
            )
        except Exception as exc:
            return {
                **result_base,
                "success": False,
                "status": "submission_unverified",
                "message_sent": False,
                "send_confirmed": False,
                "possible_duplicate_risk": True,
                "evidence": {
                    "type": "insufficient_submission_evidence",
                    "reason": (
                        "The adapter send operation raised an exception. "
                        "Its submission state is uncertain; do not retry. "
                        f"Error: {type(exc).__name__}"
                    ),
                },
            }

        if (
            not isinstance(send_result, dict)
            or send_result.get("send_attempted") is not True
            or not isinstance(send_result.get("baseline_id"), str)
            or not send_result["baseline_id"].strip()
        ):
            return {
                **result_base,
                "success": False,
                "status": "submission_unverified",
                "message_sent": False,
                "send_confirmed": False,
                "possible_duplicate_risk": True,
                "evidence": {
                    "type": "insufficient_submission_evidence",
                    "reason": (
                        "The adapter did not provide a confirmed single "
                        "send attempt and a pre-send baseline identifier. "
                        "Do not retry."
                    ),
                },
            }

        try:
            evidence = sender.verify_submission(
                package=package,
                method=method,
                recipient=recipient,
                message=message,
                message_sha256=message_hash,
                serial=selected,
                baseline_id=send_result["baseline_id"],
                send_result=send_result,
            )
        except Exception as exc:
            evidence = {
                "type": "insufficient_submission_evidence",
                "reason": (
                    "Submission verification raised an exception: "
                    f"{type(exc).__name__}. Do not retry."
                ),
            }

        valid_evidence = (
            isinstance(evidence, dict)
            and evidence.get("type") == "recipient_bound_outgoing_record"
            and evidence.get("version") == 1
            and evidence.get("source") == "app_adapter"
            and evidence.get("package") == package
            and evidence.get("method") == method
            and evidence.get("recipient") == recipient
            and evidence.get("message_sha256") == message_hash
            and evidence.get("direction") == "outgoing"
            and evidence.get("same_record") is True
            and evidence.get("observed_after_send") is True
            and evidence.get("baseline_record_absent") is True
            and isinstance(evidence.get("record_id"), str)
            and bool(evidence["record_id"].strip())
        )

        if not valid_evidence:
            return {
                **result_base,
                "success": False,
                "status": "submission_unverified",
                "message_sent": False,
                "send_confirmed": False,
                "possible_duplicate_risk": True,
                "evidence": (
                    evidence if isinstance(evidence, dict) else {
                        "type": "insufficient_submission_evidence",
                        "reason": "The adapter returned invalid evidence.",
                    }
                ),
            }

        return {
            **result_base,
            "success": True,
            "status": "send_confirmed_delivery_unverified",
            "message_sent": True,
            "send_confirmed": True,
            "delivery_verified": False,
            "read_confirmed": False,
            "possible_duplicate_risk": False,
            "evidence": evidence,
        }

    def inspect_sms_composer(self, number, message, serial=None):
        """Read-only verification of the active SMS composer.

        This method never taps Send and never transmits a message.
        It fails closed unless the foreground application, exact
        recipient number and exact message are visible.
        """
        if not isinstance(number, str) or not re.fullmatch(
            r"\+?[0-9]{5,20}", number
        ):
            raise ValueError("Invalid phone number.")

        if not isinstance(message, str) or not message.strip():
            raise ValueError("SMS message cannot be empty.")

        if len(message) > 4000:
            raise ValueError("SMS message is too long.")

        selected = self._device(serial)
        foreground = self.foreground_application(selected)

        allowed_packages = {
            "com.google.android.apps.messaging",
            "com.samsung.android.messaging",
            "com.android.messaging",
        }

        package = foreground.get("package") if isinstance(
            foreground, dict
        ) else None

        if (
            not isinstance(foreground, dict)
            or not foreground.get("identified")
            or package not in allowed_packages
        ):
            return {
                "success": False,
                "verified": False,
                "device": selected,
                "foreground_application": foreground,
                "reason": "The active application is not a positively "
                          "identified supported SMS application.",
                "message_sent": False,
            }

        snapshot = self.screen(serial=selected)
        nodes = snapshot.get("nodes", [])

        if not isinstance(nodes, list):
            nodes = []

        visible_text = [
            " ".join(
                str(node.get(field, "") or "")
                for field in ("text", "description")
            ).strip()
            for node in nodes
            if isinstance(node, dict)
        ]

        expected_number = re.sub(r"\D", "", number)
        recipient_verified = any(
            expected_number
            and expected_number in re.sub(r"\D", "", value)
            for value in visible_text
        )

        message_verified = any(
            value == message
            for value in visible_text
        )

        return {
            "success": recipient_verified and message_verified,
            "verified": recipient_verified and message_verified,
            "device": selected,
            "application": package,
            "recipient": number,
            "recipient_verified": recipient_verified,
            "message": message,
            "message_verified": message_verified,
            "message_prepared": recipient_verified and message_verified,
            "message_sent": False,
            "interaction_executed": False,
            "reason": (
                "Exact recipient and message are visible."
                if recipient_verified and message_verified
                else "Recipient or exact message could not be verified. "
                     "No sending is permitted."
            ),
        }

    def search_contacts(self, query, serial=None, method="sms"):
        """Resolve a contact address without silently selecting ambiguities.

        method="sms" preserves the original phone-search behaviour.
        method="email" searches email addresses.
        method="any" searches both address types.
        """
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Contact search query cannot be empty.")

        query = query.strip()
        if len(query) > 100 or any(ord(ch) < 32 for ch in query):
            raise ValueError("Invalid contact search query.")

        if method not in ("sms", "email", "any"):
            raise ValueError("Contact method must be sms, email, or any.")

        selected = self._device(serial)
        rows = []

        queries = []
        if method in ("sms", "any"):
            queries.append((
                "phone",
                "content://com.android.contacts/phones",
                "display_name:number:contact_id",
                "number",
            ))

        if method in ("email", "any"):
            queries.append((
                "email",
                "content://com.android.contacts/data/emails",
                "display_name:data1:contact_id",
                "data1",
            ))

        for address_type, uri, projection, address_field in queries:
            output = self._shell(
                [
                    "content", "query",
                    "--uri", uri,
                    "--projection", projection,
                ],
                selected,
                timeout=30,
            )

            for line in output.splitlines():
                if not re.search(r"\bRow:\s*\d+", line):
                    continue

                name_match = re.search(
                    r"display_name=(.*?)(?=,\s*(?:number|data1|contact_id)=|$)",
                    line,
                )
                address_match = re.search(
                    rf"(?:^|,\s*){address_field}=(.*?)(?=,\s*contact_id=|$)",
                    line,
                )
                id_match = re.search(
                    r"(?:^|,\s*)contact_id=([^,]*)",
                    line,
                )

                name = name_match.group(1).strip() if name_match else ""
                address = (
                    address_match.group(1).strip()
                    if address_match else ""
                )
                contact_id = id_match.group(1).strip() if id_match else ""

                if name:
                    rows.append({
                        "display_name": name,
                        "contact_id": contact_id,
                        "address_type": address_type,
                        "address": address,
                    })

        needle = query.casefold()

        def row_exact(row):
            return (
                row["display_name"].casefold() == needle
                or row["address"].casefold() == needle
            )

        exact = [row for row in rows if row_exact(row)]
        candidates = exact or [
            row for row in rows
            if needle in row["display_name"].casefold()
            or needle in row["address"].casefold()
        ]

        grouped = {}
        for row in candidates:
            key = row["contact_id"] or row["display_name"].casefold()
            item = grouped.setdefault(key, {
                "display_name": row["display_name"],
                "contact_id": row["contact_id"],
                "phone_numbers": [],
                "email_addresses": [],
            })

            field = (
                "phone_numbers"
                if row["address_type"] == "phone"
                else "email_addresses"
            )
            address = row["address"]

            if address and address not in item[field]:
                item[field].append(address)

        matches = list(grouped.values())

        if method == "email":
            address_field = "email_addresses"
            address_type = "email"
        elif method == "sms":
            address_field = "phone_numbers"
            address_type = "phone"
        else:
            address_field = None
            address_type = None

        def available_addresses(contact):
            if address_field:
                return contact[address_field]
            return (
                contact["phone_numbers"]
                + contact["email_addresses"]
            )

        unique_contact = len(matches) == 1
        selected_addresses = (
            available_addresses(matches[0])
            if unique_contact else []
        )
        unique_address = unique_contact and len(selected_addresses) == 1

        resolved_address = (
            selected_addresses[0] if unique_address else None
        )

        if method == "any" and unique_address:
            address_type = (
                "email"
                if resolved_address in matches[0]["email_addresses"]
                else "phone"
            )

        return {
            "success": unique_contact,
            "verified": unique_address,
            "device": selected,
            "query": query,
            "method": method,
            "match_count": len(matches),
            "matches": matches,
            "recipient_resolved": unique_address,
            "recipient": (
                {
                    "display_name": matches[0]["display_name"],
                    "contact_id": matches[0]["contact_id"],
                    "method": method,
                    "address": resolved_address,
                    "address_type": address_type,
                }
                if unique_address else None
            ),
            "phone_number": (
                resolved_address
                if unique_address and address_type == "phone"
                else None
            ),
            "email_address": (
                resolved_address
                if unique_address and address_type == "email"
                else None
            ),
            "requires_number_choice": (
                unique_contact
                and method == "sms"
                and len(selected_addresses) > 1
            ),
            "requires_address_choice": (
                unique_contact and len(selected_addresses) > 1
            ),
            "reason": (
                "One contact and one recipient address found."
                if unique_address else
                "No matching contact found."
                if not matches else
                "Multiple contacts match; recipient selection is ambiguous."
                if not unique_contact else
                "Contact has multiple addresses; an explicit choice is required."
                if len(selected_addresses) > 1 else
                "The matching contact has no address for the requested method."
            ),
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

    def tap_element_tool(
        selector=None, value=None, description=None,
        text=None, resource_id=None, serial=None
    ):
        supplied = [
            ("description", description),
            ("text", text),
            ("resource_id", resource_id),
        ]
        selected = [(key, item) for key, item in supplied if item is not None]

        if selector is not None or value is not None:
            if selected or selector is None or value is None:
                raise ValueError("Provide either selector/value or one named selector.")
            return android.tap_element(selector, value, serial=serial)

        if len(selected) != 1:
            raise ValueError("Provide exactly one of description, text, or resource_id.")

        selected_name, selected_value = selected[0]
        return android.tap_element(selected_name, selected_value, serial=serial)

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
        "android_search_contacts",
        "Search Android contacts by name, phone number or email address. Supports SMS, email and combined lookup; read-only and rejects ambiguous recipients.",
        android.search_contacts,
        "read",
    )

    add(
        "android_communication_apps",
        "Discover installed communication applications, including system apps.",
        android.communication_apps,
        "read",
    )

    add(
        "android_communication_capabilities",
        "Dynamically discover Android communication intent handlers. "
        "Reports discovered handlers only; does not send messages.",
        android.communication_capabilities,
        "read",
    )

    add(
        "android_inspect_communication_ui",
        "Inspect the foreground Android application's communication UI. "
        "Read-only: identifies editable fields and possible Send controls "
        "without interacting with the application.",
        android.inspect_communication_ui,
        "read",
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

    def read_screen_tool(serial=None, device=None):
        if serial is not None and device is not None and serial != device:
            raise ValueError("Conflicting serial and device arguments.")
        selected_device = serial if serial is not None else device
        return android.screen(serial=selected_device)

    add(
        "android_read_screen",
        "Inspect visible Android screen elements and their coordinates.",
        read_screen_tool,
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

    def find_element_tool(
        selector=None,
        value=None,
        text=None,
        description=None,
        resource_id=None,
        serial=None,
        device=None,
    ):
        """Normalize planner arguments for the Android element finder."""
        if serial is not None and device is not None and serial != device:
            raise ValueError("Conflicting serial and device arguments.")

        selected_device = serial if serial is not None else device

        supplied = [
            ("text", text),
            ("description", description),
            ("resource_id", resource_id),
        ]
        supplied = [(key, item) for key, item in supplied if item is not None]

        if selector is not None or value is not None:
            if selector is None or value is None or supplied:
                raise ValueError("Provide selector/value or one named selector.")
        else:
            if len(supplied) != 1:
                raise ValueError(
                    "Provide exactly one of text, description, or resource_id."
                )
            selector, value = supplied[0]

        return android.find_element(
            selector=selector,
            value=value,
            serial=selected_device,
        )

    add(
        "android_find_element",
        "Find exactly one visible Android UI element by exact text, "
        "accessibility description, or resource ID. Read-only.",
        find_element_tool,
        "read",
    )

    add(
        "android_tap_element",
        "Tap a uniquely matched clickable Android UI element by exact "
        "text, accessibility description, or resource ID. Re-inspects "
        "the screen after tapping. Requires human approval.",
        tap_element_tool,
        "write",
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
        "android_prepare_communication",
        "Prepare a recipient-addressed SMS or email using a dynamically "
        "discovered compatible app. Never sends automatically.",
        android.prepare_communication,
        "write",
    )

    add(
        "android_prepare_sms",
        "Open an SMS composer with a prepared recipient and message; never send automatically.",
        android.prepare_sms,
        "write",
    )

    add(
        "android_send_communication",
        "Perform an explicitly approved SMS or email Send interaction. "
        "Requires exact recipient and composer validation. Reports submission "
        "as unverified unless recipient-bound outgoing-record evidence exists; "
        "never infers sending from visible message text.",
        android.send_communication,
        "write",
    )

    add(
        "android_inspect_sms_composer",
        "Read-only verification of the active SMS application, exact "
        "recipient and exact message. Never sends.",
        android.inspect_sms_composer,
        "read",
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
