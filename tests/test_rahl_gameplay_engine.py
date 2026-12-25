import threading
import time
import unittest

from rahl.agent.gameplay import (
    GameplayError,
    RAHLGameplayController,
)


class TestGameplayEngine(unittest.TestCase):

    def setUp(self):
        self.observation = {
            "success": True,
            "screen_dimensions": {
                "width": 1600,
                "height": 720,
            },
        }

    def test_parse_json_decision(self):
        result = RAHLGameplayController._parse_decision(
            '{"action":"tap","x":200,"y":300,"confidence":0.95}'
        )
        self.assertEqual(result["action"], "tap")

    def test_parse_fenced_json(self):
        result = RAHLGameplayController._parse_decision(
            '```json\n{"action":"observe"}\n```'
        )
        self.assertEqual(result["action"], "observe")

    def test_valid_tap(self):
        controller = RAHLGameplayController(
            lambda: self.observation,
            lambda obs: {"action": "observe"},
            lambda decision: {"success": True},
        )
        result = controller._validate_decision(
            {
                "action": "tap",
                "x": 800,
                "y": 360,
                "confidence": 0.95,
            },
            self.observation,
        )
        self.assertEqual(result["x"], 800)
        self.assertEqual(result["y"], 360)

    def test_valid_swipe(self):
        controller = RAHLGameplayController(
            lambda: self.observation,
            lambda obs: {"action": "observe"},
            lambda decision: {"success": True},
        )
        result = controller._validate_decision(
            {
                "action": "swipe",
                "x1": 100,
                "y1": 200,
                "x2": 500,
                "y2": 400,
                "duration": 500,
                "confidence": 0.95,
            },
            self.observation,
        )
        self.assertEqual(result["duration"], 500)

    def test_reject_out_of_bounds_coordinates(self):
        controller = RAHLGameplayController(
            lambda: self.observation,
            lambda obs: {"action": "observe"},
            lambda decision: {"success": True},
        )
        with self.assertRaises(GameplayError):
            controller._validate_decision(
                {
                    "action": "tap",
                    "x": 800,
                    "y": 803,
                    "confidence": 0.99,
                },
                self.observation,
            )

    def test_reject_low_confidence(self):
        controller = RAHLGameplayController(
            lambda: self.observation,
            lambda obs: {"action": "observe"},
            lambda decision: {"success": True},
        )
        with self.assertRaises(GameplayError):
            controller._validate_decision(
                {
                    "action": "tap",
                    "x": 800,
                    "y": 360,
                    "confidence": 0.60,
                },
                self.observation,
            )

    def test_reject_unsupported_action(self):
        controller = RAHLGameplayController(
            lambda: self.observation,
            lambda obs: {"action": "observe"},
            lambda decision: {"success": True},
        )
        with self.assertRaises(GameplayError):
            controller._validate_decision(
                {
                    "action": "delete",
                    "confidence": 1.0,
                },
                self.observation,
            )

    def test_reject_invalid_swipe_duration(self):
        controller = RAHLGameplayController(
            lambda: self.observation,
            lambda obs: {"action": "observe"},
            lambda decision: {"success": True},
        )
        with self.assertRaises(GameplayError):
            controller._validate_decision(
                {
                    "action": "swipe",
                    "x1": 100,
                    "y1": 100,
                    "x2": 300,
                    "y2": 300,
                    "duration": 5000,
                    "confidence": 0.95,
                },
                self.observation,
            )

    def test_closed_loop_simulation_and_stop(self):
        action_count = []
        verification_count = []
        third_action = threading.Event()

        def observe():
            return self.observation

        def decide(obs):
            return {
                "action": "tap",
                "x": 400,
                "y": 300,
                "confidence": 0.99,
                "reason": "Simulated gameplay action",
            }

        def act(decision):
            action_count.append(decision)
            if len(action_count) >= 3:
                third_action.set()
            return {"success": True}

        def verify(obs, decision, result):
            verification_count.append(True)
            return True

        controller = RAHLGameplayController(
            observe=observe,
            decide=decide,
            act=act,
            verify=verify,
            interval=0.2,
        )

        started = controller.start()
        self.assertEqual(started["status"], "running")

        self.assertTrue(
            third_action.wait(timeout=5),
            "Controller did not execute three simulated actions.",
        )

        final_status = controller.stop(wait=True)

        self.assertEqual(final_status["status"], "stopped")
        self.assertGreaterEqual(final_status["actions"], 3)
        self.assertGreaterEqual(final_status["iterations"], 3)
        self.assertGreaterEqual(len(verification_count), 3)

    def test_observation_only_decision(self):
        controller = RAHLGameplayController(
            lambda: self.observation,
            lambda obs: {"action": "observe"},
            lambda decision: {"success": True},
        )
        result = controller._validate_decision(
            {"action": "observe"},
            self.observation,
        )
        self.assertEqual(result, {"action": "observe"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
