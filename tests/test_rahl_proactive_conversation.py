import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from rahl.agent.proactive import RAHLProactiveConversation


class TestRAHLProactiveConversation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = RAHLProactiveConversation(
            Path(self.temp.name) / "proactive.sqlite3"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_defaults_are_balanced_and_quiet_hours_enabled(self):
        settings = self.engine.get_settings()
        self.assertEqual(settings["mode"], "balanced")
        self.assertTrue(settings["quiet_hours_enabled"])
        self.assertFalse(settings["interruptions_enabled"])

    def test_settings_persist_across_instances(self):
        self.engine.update_settings({
            "mode": "proactive",
            "cooldown_minutes": 45,
        })
        second = RAHLProactiveConversation(
            Path(self.temp.name) / "proactive.sqlite3"
        )
        self.assertEqual(second.get_settings()["mode"], "proactive")
        self.assertEqual(second.get_settings()["cooldown_minutes"], 45)

    def test_reactive_mode_rejects_opportunities(self):
        self.engine.update_settings({"mode": "reactive"})
        result = self.engine.evaluate(
            "Useful update", "A useful update is available.",
            importance=5, urgency=5,
            now=datetime(2026, 12, 24, 12, tzinfo=timezone.utc),
        )
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "reactive_mode")

    def test_active_conversation_blocks_interruptions(self):
        self.engine.update_settings({
            "mode": "proactive",
            "quiet_hours_enabled": False,
            "minimum_score": 1,
        })
        result = self.engine.evaluate(
            "Important update", "Please review this.",
            importance=5, urgency=5, active_conversation=True,
            now=datetime(2026, 12, 24, 12, tzinfo=timezone.utc),
        )
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "active_conversation")

    def test_quiet_hours_block_opportunities(self):
        self.engine.update_settings({
            "mode": "proactive",
            "quiet_hours_enabled": True,
            "quiet_start": "22:00",
            "quiet_end": "07:00",
            "timezone": "UTC",
            "minimum_score": 1,
        })
        result = self.engine.evaluate(
            "Night update", "A late update.",
            importance=5, urgency=5,
            now=datetime(2026, 12, 24, 23, tzinfo=timezone.utc),
        )
        self.assertFalse(result["accepted"])
        self.assertEqual(result["reason"], "quiet_hours")

    def test_balanced_mode_accepts_high_value_opportunity(self):
        self.engine.update_settings({
            "quiet_hours_enabled": False,
            "minimum_score": 50,
        })
        result = self.engine.evaluate(
            "Project milestone", "Your project milestone is ready.",
            importance=5, urgency=5,
            now=datetime(2026, 12, 24, 12, tzinfo=timezone.utc),
        )
        self.assertTrue(result["accepted"])
        self.assertEqual(result["opportunity"]["status"], "pending")

    def test_duplicate_opportunity_is_suppressed(self):
        self.engine.update_settings({
            "quiet_hours_enabled": False,
            "minimum_score": 1,
        })
        now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
        first = self.engine.evaluate(
            "Project milestone", "First message.",
            importance=5, urgency=5, now=now,
        )
        second = self.engine.evaluate(
            "  PROJECT   MILESTONE ", "Second message.",
            importance=5, urgency=5,
            now=now.replace(minute=1),
        )
        self.assertTrue(first["accepted"])
        self.assertFalse(second["accepted"])
        self.assertEqual(second["reason"], "duplicate")

    def test_cooldown_suppresses_different_opportunity(self):
        self.engine.update_settings({
            "quiet_hours_enabled": False,
            "minimum_score": 1,
            "cooldown_minutes": 60,
        })
        now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
        first = self.engine.evaluate(
            "First topic", "First message.",
            importance=5, urgency=5, now=now,
        )
        second = self.engine.evaluate(
            "Second topic", "Second message.",
            importance=5, urgency=5,
            now=now.replace(minute=10),
        )
        self.assertTrue(first["accepted"])
        self.assertFalse(second["accepted"])
        self.assertEqual(second["reason"], "cooldown")

    def test_invalid_settings_are_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.update_settings({"mode": "unrestricted"})
        with self.assertRaises(ValueError):
            self.engine.update_settings({"cooldown_minutes": 0})

    def test_pending_suggestion_can_be_dismissed(self):
        self.engine.update_settings({
            "quiet_hours_enabled": False,
            "minimum_score": 1,
        })
        result = self.engine.evaluate(
            "Review", "Review this item.",
            importance=5, urgency=5,
            now=datetime(2026, 12, 24, 12, tzinfo=timezone.utc),
        )
        opportunity_id = result["opportunity"]["id"]
        self.assertTrue(
            self.engine.update_opportunity_status(
                opportunity_id, "dismissed"
            )
        )
        self.assertEqual(self.engine.list_opportunities(), [])


if __name__ == "__main__":
    unittest.main()
