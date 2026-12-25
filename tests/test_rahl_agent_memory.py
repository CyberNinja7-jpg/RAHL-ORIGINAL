import tempfile
import unittest
from pathlib import Path

from rahl.agent.memory import RAHLMemory


class TestRAHLMemory(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "test_memory.sqlite3"
        self.memory = RAHLMemory(self.db_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_create_session(self):
        session = self.memory.create_session("Test conversation")
        self.assertIsInstance(session, int)

    def test_save_and_retrieve_messages(self):
        session = self.memory.create_session()
        self.memory.add_message(session, "user", "Hello RAHL")
        self.memory.add_message(session, "assistant", "Hello.")

        history = self.memory.get_history(session)

        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["content"], "Hello RAHL")
        self.assertEqual(history[1]["role"], "assistant")

    def test_long_term_memory(self):
        memory_id = self.memory.remember(
            "RAHL motto: Power Through Knowledge.",
            "project"
        )

        results = self.memory.search_memories("Power Through Knowledge")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], memory_id)

    def test_memory_survives_reopening(self):
        self.memory.remember("Persistent RAHL memory", "test")

        reopened = RAHLMemory(self.db_path)

        self.assertEqual(
            len(reopened.search_memories("Persistent RAHL memory")),
            1
        )

    def test_delete_memory(self):
        memory_id = self.memory.remember("Temporary memory")

        self.assertTrue(self.memory.delete_memory(memory_id))
        self.assertFalse(self.memory.delete_memory(memory_id))

    def test_delete_session(self):
        session = self.memory.create_session()
        self.memory.add_message(session, "user", "Temporary conversation")

        self.assertTrue(self.memory.delete_session(session))
        self.assertEqual(self.memory.get_history(session), [])

    def test_invalid_message_role(self):
        session = self.memory.create_session()

        with self.assertRaises(ValueError):
            self.memory.add_message(session, "invalid", "Test")

    def test_empty_memory_rejected(self):
        with self.assertRaises(ValueError):
            self.memory.remember("   ")


if __name__ == "__main__":
    unittest.main(verbosity=2)
