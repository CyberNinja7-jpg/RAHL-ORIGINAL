from contextlib import closing

import sqlite3
import tempfile
import unittest
from pathlib import Path

from rahl.agent.personal_assistant import RAHLPersonalAssistant


class TestRAHLPersonalAssistant(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "personal.sqlite3"
        self.personal = RAHLPersonalAssistant(self.db)

    def tearDown(self):
        self.personal = None
        self.temp.cleanup()

    def test_remember_and_retrieve_profile(self):
        self.personal.remember("profile", "occupation", "Software developer")
        result = self.personal.get("profile", "occupation")
        self.assertEqual(result["value"], "Software developer")

    def test_preferences_are_searchable(self):
        self.personal.remember("preference", "reports", "Show concise reports")
        results = self.personal.search("concise")
        self.assertEqual(len(results), 1)

    def test_updates_preserve_history(self):
        self.personal.remember("profile", "city", "Nairobi")
        self.personal.remember("profile", "city", "Kakamega")

        with closing(sqlite3.connect(self.db)) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM personal_context_history"
            ).fetchone()[0]

        self.assertEqual(count, 1)
        self.assertEqual(
            self.personal.get("profile", "city")["value"],
            "Kakamega"
        )

    def test_forget_deactivates_without_erasing_history(self):
        self.personal.remember("note", "example", "Preserve this history")
        self.assertTrue(self.personal.forget("note", "example"))
        self.assertIsNone(self.personal.get("note", "example"))

        with closing(sqlite3.connect(self.db)) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM personal_context"
            ).fetchone()[0]

        self.assertEqual(count, 1)

    def test_activity_lifecycle(self):
        activity_id = self.personal.add_activity(
            "commitment", "Prepare project proposal",
            priority=1
        )
        self.assertTrue(
            self.personal.update_activity(activity_id, "completed")
        )
        self.assertEqual(self.personal.activities("completed")[0]["title"],
                         "Prepare project proposal")

    def test_invalid_category_rejected(self):
        with self.assertRaises(ValueError):
            self.personal.remember("unknown", "key", "value")

    def test_data_survives_reopening(self):
        self.personal.remember("goal", "project", "Build RAHL")
        self.personal = None
        reopened = RAHLPersonalAssistant(self.db)
        self.assertEqual(
            reopened.get("goal", "project")["value"],
            "Build RAHL"
        )


if __name__ == "__main__":
    unittest.main()
