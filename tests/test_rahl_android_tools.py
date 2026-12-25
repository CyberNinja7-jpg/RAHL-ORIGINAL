import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch, MagicMock

from rahl.agent.android_tools import (
    AndroidAutomation,
    register_android_tools,
)

from rahl.agent.registry import ToolRegistry


class AndroidAutomationTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.adb_file = Path(self.temp.name) / "adb.exe"
        self.adb_file.write_text("fake adb")
        self.android = AndroidAutomation(str(self.adb_file))

    def tearDown(self):
        self.temp.cleanup()

    @patch("rahl.agent.android_tools.subprocess.run")
    def test_device_discovery(self, mocked):
        mocked.return_value = MagicMock(
            returncode=0,
            stdout=(
                "List of devices attached\n"
                "DEVICE123 device product:test model:test\n"
            ),
            stderr="",
        )

        devices = self.android.devices()

        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0]["serial"], "DEVICE123")

    @patch.object(AndroidAutomation, "devices")
    def test_requires_authorized_device(self, mocked):
        mocked.return_value = []

        with self.assertRaises(RuntimeError):
            self.android._device()

    def test_invalid_package_rejected(self):
        with self.assertRaises(ValueError):
            self.android.launch("../invalid")

    def test_invalid_coordinate_rejected(self):
        with self.assertRaises(ValueError):
            self.android.tap(-1, 100)

    def test_invalid_swipe_duration_rejected(self):
        with self.assertRaises(ValueError):
            self.android.swipe(1, 2, 3, 4, duration=10)

    def test_invalid_key_rejected(self):
        with self.assertRaises(ValueError):
            self.android.press_key("POWER")

    def test_invalid_apk_rejected(self):
        with self.assertRaises(ValueError):
            self.android.install_apk("missing.exe")

    def test_invalid_phone_rejected(self):
        with self.assertRaises(ValueError):
            self.android.open_dialer("not-a-number")

    def test_empty_sms_rejected(self):
        with self.assertRaises(ValueError):
            self.android.prepare_sms("0712345678", "")

    def test_empty_whatsapp_message_rejected(self):
        with self.assertRaises(ValueError):
            self.android.prepare_whatsapp("")

    def test_text_limit_enforced(self):
        with self.assertRaises(ValueError):
            self.android.type_text("x" * 4001)

    def test_screen_parser_preserves_accessibility_metadata(self):
        import xml.etree.ElementTree as ET

        xml_data = (
            '<hierarchy><node text="Message" '
            'content-desc="" resource-id="app:id/message" '
            'class="android.widget.EditText" clickable="true" '
            'editable="true" focusable="true" focused="true" '
            'enabled="true" password="false" '
            'bounds="[1,2][101,52]" /></hierarchy>'
        )

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "_shell", side_effect=["", xml_data]
        ):
            result = self.android.screen()

        node = result["nodes"][0]
        self.assertTrue(node["editable"])
        self.assertTrue(node["focusable"])
        self.assertTrue(node["focused"])
        self.assertTrue(node["enabled"])
        self.assertFalse(node["password"])

    def test_communication_ui_inspector_is_read_only(self):
        nodes = [
            {
                "text": "",
                "description": "Recipient",
                "resource_id": "app:id/recipient",
                "class": "android.widget.EditText",
                "clickable": True,
                "editable": True,
                "focused": True,
                "enabled": True,
                "bounds": "[1,2][101,52]",
            },
            {
                "text": "",
                "description": "Message",
                "resource_id": "app:id/message",
                "class": "android.widget.EditText",
                "clickable": True,
                "editable": True,
                "focused": False,
                "enabled": True,
                "bounds": "[1,60][101,110]",
            },
            {
                "text": "Send",
                "description": "",
                "resource_id": "app:id/send",
                "class": "android.widget.Button",
                "clickable": True,
                "editable": False,
                "enabled": True,
                "bounds": "[110,60][180,110]",
            },
        ]

        with patch.object(
            self.android,
            "foreground_application",
            return_value={"package": "example.messaging"},
        ), patch.object(
            self.android,
            "screen",
            return_value={"device": "DEVICE123", "nodes": nodes},
        ), patch.object(
            self.android, "_shell"
        ) as shell_mock, patch.object(
            self.android, "tap"
        ) as tap_mock, patch.object(
            self.android, "type_text"
        ) as type_mock:

            result = self.android.inspect_communication_ui()

        self.assertTrue(result["read_only"])
        self.assertEqual(result["foreground_package"], "example.messaging")
        self.assertEqual(result["editable_field_count"], 2)
        self.assertEqual(result["possible_send_control_count"], 1)
        self.assertTrue(result["send_control_unambiguous"])
        self.assertTrue(
            result["editable_fields"][0]["recipient_candidate"]
        )
        self.assertTrue(
            result["editable_fields"][1]["message_candidate"]
        )

        shell_mock.assert_not_called()
        tap_mock.assert_not_called()
        type_mock.assert_not_called()

    def test_communication_ui_inspector_reports_ambiguous_send_controls(self):
        nodes = [
            {
                "text": "Send",
                "description": "",
                "resource_id": "app:id/send_one",
                "class": "android.widget.Button",
                "clickable": True,
                "enabled": True,
                "bounds": "[1,2][50,40]",
            },
            {
                "text": "",
                "description": "Send message",
                "resource_id": "app:id/send_two",
                "class": "android.widget.ImageButton",
                "clickable": True,
                "enabled": True,
                "bounds": "[60,2][110,40]",
            },
        ]

        with patch.object(
            self.android,
            "foreground_application",
            return_value={"package": "example.messaging"},
        ), patch.object(
            self.android,
            "screen",
            return_value={"device": "DEVICE123", "nodes": nodes},
        ):
            result = self.android.inspect_communication_ui()

        self.assertEqual(result["possible_send_control_count"], 2)
        self.assertFalse(result["send_control_unambiguous"])

    def test_find_element_exact_text(self):
        node = {
            "text": "Continue",
            "description": "",
            "resource_id": "app:id/continue",
            "clickable": True,
            "bounds": "[10,20][110,60]",
        }

        with patch.object(self.android, "screen", return_value={
            "device": "DEVICE123",
            "nodes": [node],
        }):
            result = self.android.find_element("text", "continue")

        self.assertTrue(result["found"])
        self.assertEqual(result["center"], {"x": 60, "y": 40})

    def test_find_element_rejects_ambiguous_match(self):
        node = {
            "text": "Continue",
            "description": "",
            "resource_id": "",
            "clickable": True,
            "bounds": "[10,20][110,60]",
        }

        with patch.object(self.android, "screen", return_value={
            "device": "DEVICE123",
            "nodes": [node, dict(node)],
        }):
            result = self.android.find_element("text", "Continue")

        self.assertFalse(result["found"])
        self.assertTrue(result["ambiguous"])

    def test_find_element_rejects_invalid_selector(self):
        with self.assertRaises(ValueError):
            self.android.find_element("xpath", "//button")

    def test_element_bounds_reject_invalid_rectangle(self):
        with self.assertRaises(ValueError):
            self.android._element_bounds("[20,20][10,10]")

    def test_tap_element_re_resolves_and_inspects_after_tap(self):
        node = {
            "text": "Continue",
            "description": "",
            "resource_id": "app:id/continue",
            "class": "android.widget.Button",
            "clickable": True,
            "bounds": "[10,20][110,60]",
        }

        snapshots = [
            {"device": "DEVICE123", "nodes": [node]},
            {"device": "DEVICE123", "nodes": [node]},
            {"device": "DEVICE123", "nodes": [node]},
            {"device": "DEVICE123", "nodes": [dict(node, text="Done")]},
        ]

        with patch.object(
            self.android, "screen", side_effect=snapshots
        ) as screen_mock, patch.object(
            self.android, "tap", return_value={"success": True}
        ) as tap_mock:
            result = self.android.tap_element("text", "Continue")

        tap_mock.assert_called_once_with(60, 40, serial="DEVICE123")
        self.assertEqual(screen_mock.call_count, 4)
        self.assertTrue(result["verification"]["screen_changed"])
        self.assertFalse(result["verification"]["outcome_confirmed"])

    def test_tap_element_rejects_non_clickable_target(self):
        node = {
            "text": "Label",
            "description": "",
            "resource_id": "",
            "clickable": False,
            "bounds": "[10,20][110,60]",
        }

        with patch.object(self.android, "screen", return_value={
            "device": "DEVICE123",
            "nodes": [node],
        }):
            with self.assertRaises(ValueError):
                self.android.tap_element("text", "Label")

    def test_contact_search_resolves_one_contact_and_one_number(self):
        output = "Row: 0 display_name=Mom, number=+254700111222, contact_id=7"
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts("Mom")
        self.assertTrue(result["verified"])
        self.assertEqual(result["phone_number"], "+254700111222")

    def test_contact_search_rejects_ambiguous_names(self):
        output = (
            "Row: 0 display_name=Mom, number=+254700111222, contact_id=7\n"
            "Row: 1 display_name=Mom Work, number=+254700333444, contact_id=8"
        )
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts("Mo")
        self.assertFalse(result["verified"])
        self.assertEqual(result["match_count"], 2)
        self.assertIsNone(result["phone_number"])

    def test_contact_search_rejects_multiple_numbers(self):
        output = (
            "Row: 0 display_name=Mom, number=+254700111222, contact_id=7\n"
            "Row: 1 display_name=Mom, number=+254700333444, contact_id=7"
        )
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts("Mom")
        self.assertFalse(result["verified"])
        self.assertTrue(result["requires_number_choice"])

    def test_contact_search_rejects_empty_query(self):
        with self.assertRaises(ValueError):
            self.android.search_contacts(" ")


    def test_email_contact_search_resolves_one_address(self):
        output = (
            "Row: 0 display_name=Mom, "
            "data1=mom@example.com, contact_id=7"
        )
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts("Mom", method="email")

        self.assertTrue(result["verified"])
        self.assertEqual(result["email_address"], "mom@example.com")
        self.assertEqual(result["recipient"]["address_type"], "email")

    def test_email_contact_search_rejects_ambiguous_contacts(self):
        output = (
            "Row: 0 display_name=Mom, data1=mom@example.com, contact_id=7\n"
            "Row: 1 display_name=Mom Work, "
            "data1=work@example.com, contact_id=8"
        )
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts("Mo", method="email")

        self.assertFalse(result["verified"])
        self.assertEqual(result["match_count"], 2)
        self.assertIsNone(result["email_address"])

    def test_email_contact_search_requires_choice_for_multiple_addresses(self):
        output = (
            "Row: 0 display_name=Mom, data1=mom@example.com, contact_id=7\n"
            "Row: 1 display_name=Mom, data1=mother@example.com, contact_id=7"
        )
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts("Mom", method="email")

        self.assertFalse(result["verified"])
        self.assertTrue(result["requires_address_choice"])
        self.assertIsNone(result["email_address"])

    def test_email_contact_search_matches_explicit_email_address(self):
        output = (
            "Row: 0 display_name=Mom, data1=mom@example.com, contact_id=7\n"
            "Row: 1 display_name=Mom, data1=mother@example.com, contact_id=7"
        )
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts(
                "mother@example.com", method="email"
            )

        self.assertTrue(result["verified"])
        self.assertEqual(result["email_address"], "mother@example.com")

    def test_email_contact_search_handles_contact_without_email(self):
        output = (
            "Row: 0 display_name=Mom, data1=, contact_id=7"
        )
        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", return_value=output):
            result = self.android.search_contacts("Mom", method="email")

        self.assertTrue(result["success"])
        self.assertFalse(result["verified"])
        self.assertFalse(result["recipient_resolved"])
        self.assertIsNone(result["email_address"])

    def test_any_contact_search_rejects_phone_email_ambiguity(self):
        phone_output = (
            "Row: 0 display_name=Mom, number=+254700111222, contact_id=7"
        )
        email_output = (
            "Row: 0 display_name=Mom, "
            "data1=mom@example.com, contact_id=7"
        )

        def shell(args, *positional, **kwargs):
            if any("data/emails" in str(arg) for arg in args):
                return email_output
            return phone_output

        with patch.object(self.android, "_device", return_value="DEVICE123"), \
             patch.object(self.android, "_shell", side_effect=shell):
            result = self.android.search_contacts("Mom", method="any")

        self.assertTrue(result["success"])
        self.assertFalse(result["verified"])
        self.assertTrue(result["requires_address_choice"])
        self.assertIsNone(result["recipient"])
        self.assertIsNone(result["phone_number"])
        self.assertIsNone(result["email_address"])

    def test_contact_search_rejects_unsupported_method(self):
        with self.assertRaises(ValueError):
            self.android.search_contacts("Mom", method="whatsapp")

    def test_registry_registration_and_approval(self):
        registry = ToolRegistry()

        with patch(
            "rahl.agent.android_tools.AndroidAutomation",
            return_value=self.android,
        ):
            register_android_tools(registry)

        names = registry.names()

        self.assertIn("android_list_devices", names)
        self.assertIn("android_search_contacts", names)
        self.assertIn("android_read_screen", names)
        self.assertIn("android_install_apk", names)
        self.assertIn("android_prepare_sms", names)
        self.assertIn("android_prepare_communication", names)
        self.assertIn("android_inspect_sms_composer", names)
        self.assertIn("android_find_element", names)
        self.assertIn("android_tap_element", names)

        self.assertFalse(
            registry.get("android_read_screen").requires_approval
        )

        self.assertFalse(
            registry.get("android_find_element").requires_approval
        )

        self.assertFalse(
            registry.get("android_search_contacts").requires_approval
        )

        for name in (
            "android_launch_app",
            "android_tap_element",
            "android_tap",
            "android_install_apk",
            "android_prepare_sms",
            "android_open_dialer",
        ):
            self.assertTrue(
                registry.get(name).requires_approval,
                name,
            )


    def test_sms_inspection_requires_exact_visible_recipient_and_message(self):
        nodes = [
            {"text": "0712345678", "description": ""},
            {"text": "Meet me at the office.", "description": ""},
        ]
        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "foreground_application",
            return_value={
                "package": "com.google.android.apps.messaging",
                "identified": True,
            },
        ), patch.object(
            self.android, "screen",
            return_value={"device": "DEVICE123", "nodes": nodes},
        ):
            result = self.android.inspect_sms_composer(
                "0712345678", "Meet me at the office."
            )

        self.assertTrue(result["verified"])
        self.assertTrue(result["recipient_verified"])
        self.assertTrue(result["message_verified"])
        self.assertFalse(result["message_sent"])

    def test_sms_inspection_fails_for_wrong_foreground_app(self):
        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "foreground_application",
            return_value={
                "package": "com.whatsapp",
                "identified": True,
            },
        ), patch.object(self.android, "screen") as screen_mock:
            result = self.android.inspect_sms_composer(
                "0712345678", "Hello"
            )

        self.assertFalse(result["verified"])
        self.assertFalse(result["message_sent"])
        screen_mock.assert_not_called()

    def test_sms_inspection_fails_when_recipient_is_not_visible(self):
        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "foreground_application",
            return_value={
                "package": "com.google.android.apps.messaging",
                "identified": True,
            },
        ), patch.object(
            self.android, "screen",
            return_value={
                "device": "DEVICE123",
                "nodes": [{"text": "Hello", "description": ""}],
            },
        ):
            result = self.android.inspect_sms_composer(
                "0712345678", "Hello"
            )

        self.assertFalse(result["verified"])
        self.assertFalse(result["recipient_verified"])
        self.assertTrue(result["message_verified"])
        self.assertFalse(result["message_sent"])

    def test_sms_inspection_fails_when_message_is_not_exact(self):
        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "foreground_application",
            return_value={
                "package": "com.google.android.apps.messaging",
                "identified": True,
            },
        ), patch.object(
            self.android, "screen",
            return_value={
                "device": "DEVICE123",
                "nodes": [
                    {"text": "0712345678", "description": ""},
                    {"text": "Hello there", "description": ""},
                ],
            },
        ):
            result = self.android.inspect_sms_composer(
                "0712345678", "Hello"
            )

        self.assertFalse(result["verified"])
        self.assertTrue(result["recipient_verified"])
        self.assertFalse(result["message_verified"])

    def test_sms_inspection_rejects_unidentified_foreground(self):
        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "foreground_application",
            return_value={"package": None, "identified": False},
        ):
            result = self.android.inspect_sms_composer(
                "0712345678", "Hello"
            )

        self.assertFalse(result["verified"])
        self.assertFalse(result["message_sent"])

    def test_communication_package_classification(self):
        self.assertEqual(
            self.android._classify_communication_package(
                "com.whatsapp"
            ),
            {"name": "WhatsApp", "category": "messaging"},
        )
        self.assertEqual(
            self.android._classify_communication_package(
                "com.google.android.gm"
            ),
            {"name": "Gmail", "category": "email"},
        )
        self.assertIsNone(
            self.android._classify_communication_package(
                "com.example.unknown"
            )
        )

    def test_communication_discovery_includes_system_apps(self):
        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "_shell",
            return_value=(
                "package:com.whatsapp\n"
                "package:com.android.messaging\n"
                "package:com.example.other\n"
            ),
        ), patch.object(
            self.android, "_query_intent_handlers",
            side_effect=lambda action, data_uri=None, mime_type=None, serial=None: {
                "android.intent.action.SEND": [
                    "com.whatsapp", "com.example.other"
                ],
                "android.intent.action.SENDTO": (
                    ["com.android.messaging"]
                    if data_uri == "smsto:" else []
                ),
            }.get(action, []),
        ), patch.object(
            self.android, "foreground_application",
            return_value={"package": "com.whatsapp", "identified": True},
        ):
            result = self.android.communication_apps()

        self.assertEqual(result["application_count"], 3)
        packages = [app["package"] for app in result["applications"]]
        self.assertIn("com.whatsapp", packages)
        self.assertIn("com.android.messaging", packages)
        self.assertIn("com.example.other", packages)

    def test_communication_ui_inspector_registered_read_only(self):
        registry = ToolRegistry()

        with patch(
            "rahl.agent.android_tools.AndroidAutomation",
            return_value=self.android,
        ):
            register_android_tools(registry)

        definition = registry.get("android_inspect_communication_ui")

        self.assertIsNotNone(definition)
        self.assertEqual(definition.permission, "read")
        self.assertFalse(definition.requires_approval)
        self.assertIs(
            definition.handler.__self__,
            self.android,
        )

    def test_communication_tool_registered_read_only(self):
        registry = ToolRegistry()
        with patch(
            "rahl.agent.android_tools.AndroidAutomation",
            return_value=self.android,
        ):
            register_android_tools(registry)

        inspector = registry.get("android_inspect_sms_composer")
        self.assertIsNotNone(inspector)
        self.assertFalse(inspector.requires_approval)
        definition = registry.get("android_communication_apps")
        self.assertIsNotNone(definition)
        self.assertFalse(definition.requires_approval)


    def test_prepare_communication_sms(self):
        discovery = {
            "device": "DEVICE123",
            "applications": [{
                "package": "com.example.sms",
                "discovered_capabilities": ["sms_intent"],
            }],
        }

        with patch.object(
            self.android, "communication_capabilities",
            return_value=discovery,
        ), patch.object(
            self.android, "_shell", return_value="composer opened"
        ) as shell:
            result = self.android.prepare_communication(
                "com.example.sms", "+254712345678",
                "Hello Mom", "sms",
            )

        self.assertTrue(result["message_prepared"])
        self.assertFalse(result["message_sent"])
        self.assertFalse(result["delivery_verified"])
        self.assertIn("smsto:+254712345678", shell.call_args[0][0])

    def test_prepare_communication_email(self):
        discovery = {
            "device": "DEVICE123",
            "applications": [{
                "package": "com.example.mail",
                "discovered_capabilities": ["email_intent"],
            }],
        }

        with patch.object(
            self.android, "communication_capabilities",
            return_value=discovery,
        ), patch.object(
            self.android, "_shell", return_value="composer opened"
        ) as shell:
            result = self.android.prepare_communication(
                "com.example.mail", "mom@example.com",
                "Hello Mom", "email",
            )

        self.assertTrue(result["message_prepared"])
        self.assertFalse(result["message_sent"])
        self.assertIn(
            "mailto:mom@example.com", shell.call_args[0][0]
        )

    def test_prepare_communication_rejects_unsupported_app(self):
        with patch.object(
            self.android, "communication_capabilities",
            return_value={
                "device": "DEVICE123",
                "applications": [],
            },
        ), patch.object(self.android, "_shell") as shell:
            with self.assertRaises(ValueError):
                self.android.prepare_communication(
                    "com.example.unknown",
                    "+254712345678", "Hello", "sms",
                )

        shell.assert_not_called()

    def test_prepare_communication_rejects_invalid_inputs(self):
        cases = [
            ("not-a-number", "Hello", "sms"),
            ("", "Hello", "sms"),
            ("mom@example.com", "", "email"),
            ("mom@example.com", "Hello", "unknown"),
        ]

        for recipient, message, method in cases:
            with self.subTest(method=method, recipient=recipient):
                with self.assertRaises(ValueError):
                    self.android.prepare_communication(
                        "com.example.app", recipient, message, method
                    )

    def test_prepare_communication_requires_agent_approval(self):
        registry = ToolRegistry()

        with patch(
            "rahl.agent.android_tools.AndroidAutomation",
            return_value=self.android,
        ):
            register_android_tools(registry)

        definition = registry.get("android_prepare_communication")
        self.assertIsNotNone(definition)
        self.assertTrue(definition.requires_approval)


    def test_prepare_communication_sms(self):
        discovery = {
            "device": "DEVICE123",
            "applications": [{
                "package": "com.example.sms",
                "discovered_capabilities": ["sms_intent"],
            }],
        }

        with patch.object(
            self.android, "communication_capabilities",
            return_value=discovery,
        ), patch.object(
            self.android, "_shell", return_value="composer opened"
        ) as shell:
            result = self.android.prepare_communication(
                "com.example.sms", "+254712345678",
                "Hello Mom", "sms",
            )

        self.assertTrue(result["message_prepared"])
        self.assertFalse(result["message_sent"])
        self.assertFalse(result["delivery_verified"])
        self.assertIn("smsto:+254712345678", shell.call_args[0][0])

    def test_prepare_communication_email(self):
        discovery = {
            "device": "DEVICE123",
            "applications": [{
                "package": "com.example.mail",
                "discovered_capabilities": ["email_intent"],
            }],
        }

        with patch.object(
            self.android, "communication_capabilities",
            return_value=discovery,
        ), patch.object(
            self.android, "_shell", return_value="composer opened"
        ) as shell:
            result = self.android.prepare_communication(
                "com.example.mail", "mom@example.com",
                "Hello Mom", "email",
            )

        self.assertTrue(result["message_prepared"])
        self.assertFalse(result["message_sent"])
        self.assertIn(
            "mailto:mom@example.com", shell.call_args[0][0]
        )

    def test_prepare_communication_rejects_unsupported_app(self):
        with patch.object(
            self.android, "communication_capabilities",
            return_value={
                "device": "DEVICE123",
                "applications": [],
            },
        ), patch.object(self.android, "_shell") as shell:
            with self.assertRaises(ValueError):
                self.android.prepare_communication(
                    "com.example.unknown",
                    "+254712345678", "Hello", "sms",
                )

        shell.assert_not_called()

    def test_prepare_communication_rejects_invalid_inputs(self):
        cases = [
            ("not-a-number", "Hello", "sms"),
            ("", "Hello", "sms"),
            ("mom@example.com", "", "email"),
            ("mom@example.com", "Hello", "unknown"),
        ]

        for recipient, message, method in cases:
            with self.subTest(method=method, recipient=recipient):
                with self.assertRaises(ValueError):
                    self.android.prepare_communication(
                        "com.example.app", recipient, message, method
                    )

    def test_prepare_communication_requires_agent_approval(self):
        registry = ToolRegistry()

        with patch(
            "rahl.agent.android_tools.AndroidAutomation",
            return_value=self.android,
        ):
            register_android_tools(registry)

        definition = registry.get("android_prepare_communication")
        self.assertIsNotNone(definition)
        self.assertTrue(definition.requires_approval)


    def test_send_tool_registration_requires_approval(self):
        registry = ToolRegistry()

        with patch(
            "rahl.agent.android_tools.AndroidAutomation",
            return_value=self.android,
        ):
            register_android_tools(registry)

        definition = registry.get("android_send_communication")
        self.assertIsNotNone(definition)
        self.assertEqual(definition.permission, "write")
        self.assertTrue(definition.requires_approval)

    def test_send_communication_rejects_invalid_recipient(self):
        with self.assertRaises(ValueError):
            self.android.send_communication(
                "com.example.sms", "not-a-number", "Hello"
            )

    def test_send_communication_confirms_outgoing_message(self):
        with patch.object(
            self.android,
            "_device",
            side_effect=AssertionError("Device interaction must not occur"),
        ) as device:
            with self.assertRaisesRegex(
                RuntimeError, "no trusted executable sender adapter"
            ):
                self.android.send_communication(
                    "com.example.sms",
                    "+254712345678",
                    "Hello from RAHL",
                    method="sms",
                )

        device.assert_not_called()

    def test_send_communication_fails_closed_without_outgoing_evidence(self):
        with patch.object(
            self.android,
            "_device",
            side_effect=AssertionError("Device interaction must not occur"),
        ) as device:
            with self.assertRaisesRegex(
                RuntimeError, "no trusted executable sender adapter"
            ):
                self.android.send_communication(
                    "com.example.sms",
                    "+254712345678",
                    "Hello from RAHL",
                    method="sms",
                )

        device.assert_not_called()

    def test_send_communication_does_not_tap_without_valid_composer(self):
        package = "com.example.sms"

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "foreground_application",
            return_value={"package": package, "identified": True},
        ), patch.object(
            self.android, "screen",
            return_value={
                "nodes": [
                    {"text": "Different recipient", "description": ""},
                    {
                        "text": "Different message",
                        "class": "android.widget.EditText",
                    },
                    {
                        "text": "Send",
                        "clickable": True,
                        "class": "android.widget.Button",
                    },
                ]
            },
        ), patch.object(
            self.android, "tap_element"
        ) as tap:
            with self.assertRaises(RuntimeError):
                self.android.send_communication(
                    package, "+254712345678", "Hello from RAHL"
                )

        tap.assert_not_called()


    def test_send_communication_rejects_invalid_email_recipient(self):
        with self.assertRaises(ValueError):
            self.android.send_communication(
                "com.example.email",
                "not-an-email",
                "Hello",
                method="email",
            )

    def test_send_communication_confirms_outgoing_email(self):
        with patch.object(
            self.android,
            "_device",
            side_effect=AssertionError("Device interaction must not occur"),
        ) as device:
            with self.assertRaisesRegex(
                RuntimeError, "no trusted executable sender adapter"
            ):
                self.android.send_communication(
                    "com.example.email",
                    "recipient@example.com",
                    "Hello from RAHL email",
                    method="email",
                )

        device.assert_not_called()

    def test_send_communication_email_fails_closed_without_outgoing_evidence(self):
        with patch.object(
            self.android,
            "_device",
            side_effect=AssertionError("Device interaction must not occur"),
        ) as device:
            with self.assertRaisesRegex(
                RuntimeError, "no trusted executable sender adapter"
            ):
                self.android.send_communication(
                    "com.example.email",
                    "recipient@example.com",
                    "Hello from RAHL email",
                    method="email",
                )

        device.assert_not_called()

    def test_send_communication_email_does_not_send_to_wrong_recipient(self):
        package = "com.example.email"

        composer = [
            {"text": "other@example.com", "description": ""},
            {
                "text": "Hello from RAHL",
                "description": "",
                "class": "android.widget.EditText",
            },
            {
                "text": "Send",
                "description": "",
                "class": "android.widget.Button",
                "clickable": True,
            },
        ]

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "foreground_application",
            return_value={"package": package, "identified": True},
        ), patch.object(
            self.android, "screen",
            return_value={"nodes": composer},
        ), patch.object(
            self.android, "tap_element"
        ) as tap:
            with self.assertRaises(RuntimeError):
                self.android.send_communication(
                    package,
                    "recipient@example.com",
                    "Hello from RAHL",
                    method="email",
                )

        tap.assert_not_called()


    def _install_test_sender(
        self, evidence_override=None, send_result=None, send_error=None
    ):
        calls = {
            "send": [],
            "verify": [],
        }

        class FakeSender:
            adapter_id = "tests.fake_sender"
            adapter_type = "application"
            supports_sending = True
            supports_delivery_verification = False

            def supports_package(self, package, capabilities):
                return (
                    package == "com.example.sms"
                    and "sms_intent" in capabilities
                )

            def describe(self, package, capabilities):
                return {
                    "adapter_id": self.adapter_id,
                    "adapter_type": self.adapter_type,
                    "package": package,
                }

            def send(self, **kwargs):
                calls["send"].append(kwargs)
                if send_error is not None:
                    raise send_error
                return send_result or {
                    "send_attempted": True,
                    "baseline_id": "baseline-test-1",
                }

            def verify_submission(self, **kwargs):
                calls["verify"].append(kwargs)
                if callable(evidence_override):
                    return evidence_override(kwargs)
                if evidence_override is not None:
                    return evidence_override
                return {
                    "type": "recipient_bound_outgoing_record",
                    "version": 1,
                    "source": "app_adapter",
                    "package": kwargs["package"],
                    "method": kwargs["method"],
                    "recipient": kwargs["recipient"],
                    "message_sha256": kwargs["message_sha256"],
                    "direction": "outgoing",
                    "same_record": True,
                    "observed_after_send": True,
                    "baseline_record_absent": True,
                    "record_id": "outgoing-record-test-1",
                }

        self.android.communication_adapter_registry.register(FakeSender())
        return calls

    def test_sender_execution_confirms_exact_outgoing_record(self):
        import hashlib

        package = "com.example.sms"
        recipient = "+254712345678"
        message = "Hello from RAHL"

        calls = self._install_test_sender()

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ) as device:
            result = self.android.send_communication(
                package, recipient, message, method="sms"
            )

        expected_hash = hashlib.sha256(message.encode("utf-8")).hexdigest()

        self.assertTrue(result["success"])
        self.assertTrue(result["message_sent"])
        self.assertTrue(result["send_confirmed"])
        self.assertEqual(
            result["status"], "send_confirmed_delivery_unverified"
        )
        self.assertFalse(result["delivery_verified"])
        self.assertFalse(result["read_confirmed"])
        self.assertEqual(result["message_sha256"], expected_hash)

        self.assertEqual(len(calls["send"]), 1)
        self.assertEqual(len(calls["verify"]), 1)
        self.assertEqual(calls["send"][0]["recipient"], recipient)
        self.assertEqual(calls["send"][0]["message"], message)
        self.assertEqual(
            calls["verify"][0]["message_sha256"], expected_hash
        )
        self.assertEqual(
            calls["verify"][0]["baseline_id"], "baseline-test-1"
        )
        device.assert_called_once_with(None)

    def test_sender_execution_rejects_wrong_recipient_evidence(self):
        calls = self._install_test_sender(
            evidence_override={
                "type": "recipient_bound_outgoing_record",
                "version": 1,
                "source": "app_adapter",
                "package": "com.example.sms",
                "method": "sms",
                "recipient": "+254700000000",
                "message_sha256": "incorrect-hash",
                "direction": "outgoing",
                "same_record": True,
                "observed_after_send": True,
                "baseline_record_absent": True,
                "record_id": "wrong-record",
            }
        )

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ):
            result = self.android.send_communication(
                "com.example.sms",
                "+254712345678",
                "Hello from RAHL",
                method="sms",
            )

        self.assertFalse(result["success"])
        self.assertFalse(result["message_sent"])
        self.assertFalse(result["send_confirmed"])
        self.assertEqual(result["status"], "submission_unverified")
        self.assertTrue(result["possible_duplicate_risk"])
        self.assertEqual(len(calls["send"]), 1)
        self.assertEqual(len(calls["verify"]), 1)

    def test_sender_execution_rejects_missing_baseline_without_verification(self):
        calls = self._install_test_sender(
            send_result={"send_attempted": True}
        )

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ):
            result = self.android.send_communication(
                "com.example.sms",
                "+254712345678",
                "Hello from RAHL",
                method="sms",
            )

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "submission_unverified")
        self.assertTrue(result["possible_duplicate_risk"])
        self.assertEqual(len(calls["send"]), 1)
        self.assertEqual(len(calls["verify"]), 0)

    def test_sender_execution_does_not_retry_uncertain_send(self):
        calls = self._install_test_sender(
            send_error=RuntimeError("Simulated uncertain submission")
        )

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ):
            result = self.android.send_communication(
                "com.example.sms",
                "+254712345678",
                "Hello from RAHL",
                method="sms",
            )

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "submission_unverified")
        self.assertTrue(result["possible_duplicate_risk"])
        self.assertEqual(len(calls["send"]), 1)
        self.assertEqual(len(calls["verify"]), 0)

    def test_sender_execution_rejects_verification_exception_without_retry(self):
        calls = self._install_test_sender(
            evidence_override=lambda kwargs: (
                (_ for _ in ()).throw(RuntimeError("Verification unavailable"))
            )
        )

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ):
            result = self.android.send_communication(
                "com.example.sms",
                "+254712345678",
                "Hello from RAHL",
                method="sms",
            )

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "submission_unverified")
        self.assertTrue(result["possible_duplicate_risk"])
        self.assertEqual(len(calls["send"]), 1)
        self.assertEqual(len(calls["verify"]), 1)


if __name__ == "__main__":
    unittest.main()
