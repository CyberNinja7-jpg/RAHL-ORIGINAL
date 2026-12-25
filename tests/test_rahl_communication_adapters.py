import unittest

from rahl.agent.communication_adapters import (
    CommunicationAdapter,
    CommunicationAdapterRegistry,
    AndroidIntentDiscoveryAdapter,
    CommunicationCapabilityMapper,
    create_default_communication_adapter_registry,
)


class CommunicationAdapterRegistryTests(unittest.TestCase):

    def test_default_registry_has_generic_discovery_adapter(self):
        registry = create_default_communication_adapter_registry()

        adapter = registry.get("android.intent_discovery")

        self.assertIsInstance(adapter, AndroidIntentDiscoveryAdapter)
        self.assertEqual(len(registry.list_adapters()), 1)

    def test_discovery_adapter_supports_unknown_packages(self):
        registry = create_default_communication_adapter_registry()

        result = registry.describe_package(
            "com.example.new_communication_app",
            ["text_share"],
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["status"], "discovery_only")
        self.assertEqual(
            result[0]["adapter_id"],
            "android.intent_discovery",
        )

    def test_discovery_adapter_never_claims_sending_or_delivery(self):
        registry = create_default_communication_adapter_registry()

        result = registry.describe_package(
            "com.example.app",
            ["sms_intent", "text_share"],
        )[0]

        self.assertFalse(result["supports_sending"])
        self.assertFalse(result["supports_delivery_verification"])
        self.assertEqual(result["execution_capabilities"], [])
        self.assertFalse(
            registry.has_sending_adapter(
                "com.example.app",
                ["sms_intent"],
            )
        )

    def test_discovery_adapter_is_never_executable_sender(self):
        class FakeDiscoverySender(CommunicationAdapter):
            adapter_id = "fake.discovery_sender"
            adapter_type = "discovery"
            supports_sending = True

            def supports_package(self, package, capabilities):
                return True

            def send(self, **kwargs):
                raise AssertionError("Discovery adapter must never send")

            def verify_submission(self, **kwargs):
                return {}

        registry = CommunicationAdapterRegistry()
        adapter = FakeDiscoverySender()
        registry.register(adapter)

        self.assertIsNone(
            registry.get_sending_adapter("com.example.app", ["sms_intent"])
        )
        self.assertFalse(
            registry.has_sending_adapter("com.example.app", ["sms_intent"])
        )

    def test_sender_without_send_method_is_rejected(self):
        class IncompleteSender(CommunicationAdapter):
            adapter_id = "incomplete.no_send"
            supports_sending = True

            def supports_package(self, package, capabilities):
                return True

            def verify_submission(self, **kwargs):
                return {}

        registry = CommunicationAdapterRegistry()
        registry.register(IncompleteSender())

        self.assertIsNone(
            registry.get_sending_adapter("com.example.app", ["sms_intent"])
        )

    def test_sender_without_verification_method_is_rejected(self):
        class IncompleteSender(CommunicationAdapter):
            adapter_id = "incomplete.no_verify"
            supports_sending = True

            def supports_package(self, package, capabilities):
                return True

            def send(self, **kwargs):
                return {}

        registry = CommunicationAdapterRegistry()
        registry.register(IncompleteSender())

        self.assertIsNone(
            registry.get_sending_adapter("com.example.app", ["sms_intent"])
        )

    def test_sender_for_another_package_is_rejected(self):
        class PackageSender(CommunicationAdapter):
            adapter_id = "sender.other_package"
            supports_sending = True

            def supports_package(self, package, capabilities):
                return package == "com.example.allowed"

            def send(self, **kwargs):
                return {}

            def verify_submission(self, **kwargs):
                return {}

        registry = CommunicationAdapterRegistry()
        registry.register(PackageSender())

        self.assertIsNone(
            registry.get_sending_adapter("com.example.other", ["sms_intent"])
        )

    def test_complete_compatible_sender_is_returned(self):
        class ValidSender(CommunicationAdapter):
            adapter_id = "sender.valid"
            supports_sending = True

            def supports_package(self, package, capabilities):
                return (
                    package == "com.example.sms"
                    and "sms_intent" in capabilities
                )

            def send(self, **kwargs):
                return {}

            def verify_submission(self, **kwargs):
                return {}

        registry = CommunicationAdapterRegistry()
        adapter = ValidSender()
        registry.register(adapter)

        self.assertIs(
            registry.get_sending_adapter(
                "com.example.sms", ["sms_intent"]
            ),
            adapter,
        )
        self.assertTrue(
            registry.has_sending_adapter(
                "com.example.sms", ["sms_intent"]
            )
        )


    def test_empty_capabilities_do_not_match_discovery_adapter(self):
        registry = create_default_communication_adapter_registry()

        self.assertEqual(
            registry.describe_package("com.example.app", []),
            [],
        )

    def test_duplicate_adapter_registration_is_rejected(self):
        registry = CommunicationAdapterRegistry()
        adapter = AndroidIntentDiscoveryAdapter()

        registry.register(adapter)

        with self.assertRaises(ValueError):
            registry.register(AndroidIntentDiscoveryAdapter())

    def test_invalid_adapter_contract_is_rejected(self):
        registry = CommunicationAdapterRegistry()

        class InvalidAdapter:
            adapter_id = "invalid"

        with self.assertRaises(TypeError):
            registry.register(InvalidAdapter())

    def test_adapter_listing_is_deterministic(self):
        registry = CommunicationAdapterRegistry()

        class TestAdapter(CommunicationAdapter):
            adapter_id = "test.adapter"

        registry.register(TestAdapter())
        registry.register(AndroidIntentDiscoveryAdapter())

        ids = [
            item["adapter_id"]
            for item in registry.list_adapters()
        ]

        self.assertEqual(ids, sorted(ids))


class CommunicationCapabilityMapperTests(unittest.TestCase):

    def test_mapper_maps_all_discovery_channels(self):
        records = CommunicationCapabilityMapper.map_capabilities([
            "text_share",
            "sms_intent",
            "mms_intent",
            "email_intent",
        ])

        self.assertEqual(len(records), 4)

        channels = {item["channel"] for item in records}
        self.assertEqual(
            channels,
            {"text_sharing", "sms", "mms", "email"},
        )

        for item in records:
            self.assertEqual(item["status"], "discovered")
            self.assertEqual(item["confidence"], "intent_handler")

    def test_mapper_never_claims_sending_or_delivery(self):
        records = CommunicationCapabilityMapper.map_capabilities([
            "text_share",
            "sms_intent",
            "mms_intent",
            "email_intent",
        ])

        for item in records:
            self.assertFalse(item["supports_sending"])
            self.assertFalse(item["supports_delivery_verification"])
            self.assertEqual(item["recipient_resolution"], "not_verified")
            self.assertEqual(item["message_preparation"], "not_verified")
            self.assertEqual(item["submission"], "not_verified")
            self.assertEqual(item["delivery"], "not_verified")
            self.assertEqual(item["read_status"], "not_verified")

    def test_unknown_capability_never_becomes_executable(self):
        records = CommunicationCapabilityMapper.map_capabilities([
            "unknown_communication_mechanism",
        ])

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["status"], "not_verified")
        self.assertEqual(records[0]["confidence"], "unknown")
        self.assertFalse(records[0]["supports_sending"])
        self.assertFalse(
            records[0]["supports_delivery_verification"]
        )

    def test_application_without_capabilities_is_unsupported(self):
        result = CommunicationCapabilityMapper.map_application(
            "com.example.empty",
            [],
        )

        self.assertEqual(result["discovery_status"], "unsupported")
        self.assertEqual(result["capabilities"], [])
        self.assertFalse(result["sending_supported"])
        self.assertFalse(result["delivery_verification_supported"])
        self.assertEqual(
            result["recipient_resolution"],
            "not_verified",
        )


if __name__ == "__main__":
    unittest.main()


class AndroidCommunicationDiscoveryIntegrationTests(unittest.TestCase):

    def setUp(self):
        import tempfile
        from pathlib import Path
        from rahl.agent.android_tools import AndroidAutomation

        self.temp = tempfile.TemporaryDirectory()
        adb = Path(self.temp.name) / "adb.exe"
        adb.write_text("fake adb")
        self.android = AndroidAutomation(str(adb))

    def tearDown(self):
        self.temp.cleanup()

    def test_discovery_exposes_registry_and_adapter_status(self):
        from unittest.mock import patch

        with patch.object(
            self.android, "_device", return_value="DEVICE123"
        ), patch.object(
            self.android, "_shell",
            return_value=(
                "package:com.example.unknown\n"
                "package:com.android.messaging\n"
            ),
        ), patch.object(
            self.android, "_query_intent_handlers",
            side_effect=lambda action, data_uri=None,
                mime_type=None, serial=None: (
                    ["com.example.unknown"]
                    if action == "android.intent.action.SEND"
                    else (
                        ["com.android.messaging"]
                        if data_uri == "smsto:" else []
                    )
                ),
        ), patch.object(
            self.android, "foreground_application",
            return_value={"package": "com.example.unknown"},
        ):
            result = self.android.communication_capabilities()

        self.assertEqual(result["application_count"], 2)
        self.assertEqual(
            result["adapter_registry"]["adapter_count"], 1
        )

        for app in result["applications"]:
            self.assertEqual(app["communication_status"], "discovery_only")
            self.assertFalse(app["sending_adapter_available"])
            self.assertEqual(len(app["adapters"]), 1)
            self.assertEqual(
                app["adapters"][0]["adapter_id"],
                "android.intent_discovery",
            )
            self.assertFalse(app["adapters"][0]["supports_sending"])

    def test_communication_apps_exposes_registry(self):
        from unittest.mock import patch

        with patch.object(
            self.android,
            "communication_capabilities",
            return_value={
                "success": True,
                "device": "DEVICE123",
                "discovery_method": "android_intent_resolution",
                "application_count": 0,
                "applications": [],
                "adapter_registry": {
                    "adapter_count": 1,
                    "adapters": [],
                },
                "foreground_application": None,
                "capability_limitations": {},
            },
        ):
            result = self.android.communication_apps()

        self.assertEqual(result["adapter_registry"]["adapter_count"], 1)

    def test_android_automation_owns_one_registry(self):
        from rahl.agent.communication_adapters import (
            CommunicationAdapterRegistry,
        )

        self.assertIsInstance(
            self.android.communication_adapter_registry,
            CommunicationAdapterRegistry,
        )
        self.assertIs(
            self.android.communication_adapter_registry,
            self.android.communication_adapter_registry,
        )
