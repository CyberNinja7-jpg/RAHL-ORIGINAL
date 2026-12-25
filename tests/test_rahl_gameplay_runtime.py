import unittest

from rahl.agent.gameplay_runtime import RAHLGameSession
from rahl.agent.gameplay import GameplayError


PACKAGE = "net.apex_designs.pb3"


class FakePermissions:
    def __init__(self):
        self.approved = []
        self.revoked = []

    def approve(self, tool_name, arguments):
        token = "SIMULATED-" + tool_name
        self.approved.append((tool_name, arguments, token))
        return token

    def revoke(self, token):
        self.revoked.append(token)
        return True


class FakeAndroid:
    def __init__(self, foreground=None):
        self.foreground = foreground or {
            "identified": True,
            "package": PACKAGE,
        }

    def foreground_application(self, serial=None):
        return self.foreground


class FakeExecutor:
    def __init__(self):
        self.calls = []

    def execute(self, tool_name, arguments=None, approval_token=None):
        self.calls.append({
            "tool": tool_name,
            "arguments": arguments,
            "approval_token": approval_token,
        })

        if tool_name == "android_understand_screen":
            return {
                "status": "completed",
                "result": {
                    "success": True,
                    "device": "SIMULATED",
                    "screen_dimensions": {
                        "width": 1600,
                        "height": 720,
                    },
                    "screen_understanding": "Simulated football match.",
                    "accessibility": [],
                },
            }

        return {
            "status": "completed",
            "result": {
                "success": True,
                "action": "simulated",
            },
        }


class FakeIntelligence:
    def __init__(self):
        self.messages = []

    def chat(self, messages, temperature=0.4, max_tokens=512):
        self.messages.append(messages)
        return (
            '{"action":"tap","x":400,"y":300,'
            '"confidence":0.99,"reason":"Simulated test"}'
        )


class FakeRuntime:
    def __init__(self, foreground=None):
        self.android = FakeAndroid(foreground)
        self.permissions = FakePermissions()
        self.executor = FakeExecutor()
        self.intelligence = FakeIntelligence()


class TestGameplayRuntime(unittest.TestCase):

    def setUp(self):
        self.runtime = FakeRuntime()
        self.session = RAHLGameSession(
            self.runtime,
            target_package=PACKAGE,
            serial="SIMULATED",
        )

    def test_correct_game_package_is_allowed(self):
        result = self.session._verify_foreground()
        self.assertEqual(result, PACKAGE)

    def test_wrong_foreground_package_is_blocked(self):
        self.runtime.android.foreground = {
            "identified": True,
            "package": "com.whatsapp",
        }

        with self.assertRaises(GameplayError):
            self.session._verify_foreground()

    def test_unknown_foreground_is_blocked(self):
        self.runtime.android.foreground = {
            "identified": False,
            "package": None,
        }

        with self.assertRaises(GameplayError):
            self.session._verify_foreground()

    def test_observation_uses_read_only_executor(self):
        result = self.session._observe()

        self.assertTrue(result["success"])
        self.assertEqual(
            self.runtime.executor.calls[0]["tool"],
            "android_understand_screen",
        )
        self.assertEqual(
            self.runtime.permissions.approved,
            [],
        )

    def test_gemini_decision_is_requested(self):
        observation = {
            "screen_dimensions": {
                "width": 1600,
                "height": 720,
            },
            "screen_understanding": "Football match. Teammate open.",
            "accessibility": [],
        }

        answer = self.session._decide(observation)

        self.assertIn('"action":"tap"', answer)
        self.assertEqual(len(self.runtime.intelligence.messages), 1)

        prompt = self.runtime.intelligence.messages[0][0]["content"]
        self.assertIn("Football", prompt)

    def test_tap_uses_protected_executor(self):
        decision = {
            "action": "tap",
            "x": 400,
            "y": 300,
        }

        result = self.session._act(decision)

        self.assertTrue(result["success"])

        self.assertEqual(
            self.runtime.executor.calls[-1]["tool"],
            "android_tap",
        )

        self.assertEqual(
            self.runtime.permissions.approved[0][0],
            "android_tap",
        )

        self.assertEqual(
            self.runtime.permissions.revoked,
            ["SIMULATED-android_tap"],
        )

    def test_swipe_uses_protected_executor(self):
        decision = {
            "action": "swipe",
            "x1": 100,
            "y1": 200,
            "x2": 300,
            "y2": 400,
            "duration": 500,
        }

        self.session._act(decision)

        self.assertEqual(
            self.runtime.executor.calls[-1]["tool"],
            "android_swipe",
        )

        self.assertEqual(
            self.runtime.permissions.revoked,
            ["SIMULATED-android_swipe"],
        )

    def test_wrong_game_blocks_action_before_approval(self):
        self.runtime.android.foreground = {
            "identified": True,
            "package": "com.whatsapp",
        }

        with self.assertRaises(GameplayError):
            self.session._act({
                "action": "tap",
                "x": 100,
                "y": 100,
            })

        self.assertEqual(self.runtime.permissions.approved, [])
        self.assertEqual(self.runtime.executor.calls, [])

    def test_session_status_available(self):
        result = self.session.status()
        self.assertEqual(result["status"], "idle")


if __name__ == "__main__":
    unittest.main(verbosity=2)
