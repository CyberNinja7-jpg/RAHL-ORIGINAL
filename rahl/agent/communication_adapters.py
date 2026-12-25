"""App-agnostic communication adapter contracts and registry.

Intent discovery is deliberately separate from actual message sending.
An Android intent handler is not evidence of a verified sending adapter.
"""


class CommunicationAdapter:
    """Base contract for application-specific communication adapters."""

    adapter_id = None
    adapter_type = "application"
    supports_sending = False
    supports_delivery_verification = False

    def supports_package(self, package, capabilities):
        return False

    def describe(self, package, capabilities):
        return {
            "adapter_id": self.adapter_id,
            "adapter_type": self.adapter_type,
            "package": package,
            "discovered_capabilities": sorted(set(capabilities)),
            "supports_sending": bool(self.supports_sending),
            "supports_delivery_verification": bool(
                self.supports_delivery_verification
            ),
        }


class AndroidIntentDiscoveryAdapter(CommunicationAdapter):
    """Describes generic Android intent support without claiming send access."""

    adapter_id = "android.intent_discovery"
    adapter_type = "discovery"
    supports_sending = False
    supports_delivery_verification = False

    def supports_package(self, package, capabilities):
        return bool(package and capabilities)

    def describe(self, package, capabilities):
        result = super().describe(package, capabilities)
        result.update({
            "status": "discovery_only",
            "execution_capabilities": [],
            "limitations": [
                "Intent resolution does not prove recipient resolution.",
                "Intent resolution does not prove message submission.",
                "Intent resolution does not prove delivery or read status.",
            ],
        })
        return result


class CommunicationCapabilityMapper:
    """Maps Android intent discovery to conservative capability records."""

    CAPABILITIES = {
        "text_share": {
            "mechanism": "android.intent.action.SEND",
            "channel": "text_sharing",
            "status": "discovered",
            "confidence": "intent_handler",
            "description": "App can receive a generic text-sharing intent.",
        },
        "sms_intent": {
            "mechanism": "android.intent.action.SENDTO",
            "channel": "sms",
            "status": "discovered",
            "confidence": "intent_handler",
            "description": "App resolves an SMS-addressed intent.",
        },
        "mms_intent": {
            "mechanism": "android.intent.action.SENDTO",
            "channel": "mms",
            "status": "discovered",
            "confidence": "intent_handler",
            "description": "App resolves an MMS-addressed intent.",
        },
        "email_intent": {
            "mechanism": "android.intent.action.SENDTO",
            "channel": "email",
            "status": "discovered",
            "confidence": "intent_handler",
            "description": "App resolves an email-addressed intent.",
        },
    }

    @classmethod
    def map_capabilities(cls, discovered):
        """Return structured records without inferring execution support."""
        records = []

        for capability in sorted(set(discovered or [])):
            definition = cls.CAPABILITIES.get(capability)

            if definition is None:
                records.append({
                    "capability": capability,
                    "status": "not_verified",
                    "confidence": "unknown",
                    "supports_sending": False,
                    "supports_delivery_verification": False,
                })
                continue

            records.append({
                "capability": capability,
                **definition,
                "supports_sending": False,
                "supports_delivery_verification": False,
                "recipient_resolution": "not_verified",
                "message_preparation": "not_verified",
                "submission": "not_verified",
                "delivery": "not_verified",
                "read_status": "not_verified",
            })

        return records

    @classmethod
    def map_application(cls, package, discovered):
        records = cls.map_capabilities(discovered)

        return {
            "package": package,
            "capabilities": records,
            "discovery_status": (
                "discovered" if records else "unsupported"
            ),
            "sending_supported": False,
            "delivery_verification_supported": False,
            "recipient_resolution": "not_verified",
        }


class CommunicationAdapterRegistry:
    """Deterministic registry for communication discovery and app adapters."""

    def __init__(self):
        self._adapters = {}

    def register(self, adapter):
        adapter_id = getattr(adapter, "adapter_id", None)

        if not isinstance(adapter_id, str) or not adapter_id.strip():
            raise ValueError("Adapter must define a non-empty adapter_id.")

        if adapter_id in self._adapters:
            raise ValueError(
                f"Communication adapter already registered: {adapter_id}"
            )

        if not callable(getattr(adapter, "supports_package", None)):
            raise TypeError("Adapter must implement supports_package().")

        if not callable(getattr(adapter, "describe", None)):
            raise TypeError("Adapter must implement describe().")

        self._adapters[adapter_id] = adapter
        return adapter

    def get(self, adapter_id):
        return self._adapters.get(adapter_id)

    def list_adapters(self):
        return [
            {
                "adapter_id": adapter.adapter_id,
                "adapter_type": adapter.adapter_type,
                "supports_sending": bool(adapter.supports_sending),
                "supports_delivery_verification": bool(
                    adapter.supports_delivery_verification
                ),
            }
            for adapter in sorted(
                self._adapters.values(),
                key=lambda item: item.adapter_id,
            )
        ]

    def describe_package(self, package, capabilities):
        matches = []

        for adapter in sorted(
            self._adapters.values(),
            key=lambda item: item.adapter_id,
        ):
            if adapter.supports_package(package, capabilities):
                matches.append(
                    adapter.describe(package, capabilities)
                )

        return matches

    def get_sending_adapter(self, package, capabilities):
        """Return only a compatible, executable, non-discovery sender."""
        for adapter in sorted(
            self._adapters.values(),
            key=lambda item: item.adapter_id,
        ):
            if getattr(adapter, "adapter_type", None) == "discovery":
                continue
            if getattr(adapter, "supports_sending", False) is not True:
                continue
            if not callable(getattr(adapter, "send", None)):
                continue
            if not callable(getattr(adapter, "verify_submission", None)):
                continue
            if adapter.supports_package(package, capabilities):
                return adapter
        return None

    def has_sending_adapter(self, package, capabilities):
        return self.get_sending_adapter(package, capabilities) is not None


def create_default_communication_adapter_registry():
    """Create the default registry without hardcoded app-package allowlists."""
    registry = CommunicationAdapterRegistry()
    registry.register(AndroidIntentDiscoveryAdapter())
    return registry
