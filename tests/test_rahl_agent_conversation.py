import tempfile
import unittest
from pathlib import Path

from rahl.agent.runtime import RAHLRuntime


class ConversationIntelligence:
    model = "conversation-test-model"

    def __init__(self):
        self.calls = []

    def health(self):
        return True

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        return f"Test response {len(self.calls)}"


class TestRAHLConversationMemory(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.fake = ConversationIntelligence()
        self.runtime = RAHLRuntime(
            project_root=self.project,
            data_directory=self.root / "data",
            intelligence=self.fake,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_chat_persists_user_and_assistant_messages(self):
        result = self.runtime.chat("Hello RAHL")
        history = self.runtime.get_history(result["session_id"])

        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["response"], "Test response 1")
        self.assertEqual([m["role"] for m in history], ["user", "assistant"])
        self.assertTrue(result["memory_preflight"]["completed"])

    def test_explicit_instruction_is_retrieved_before_next_response(self):
        first = self.runtime.chat(
            "Remember this: always explain technical steps clearly."
        )
        second = self.runtime.chat(
            "How should you explain technical steps?",
            session_id=first["session_id"],
        )

        system = self.fake.calls[1][0]["content"].lower()
        self.assertIn("always explain technical steps clearly", system)
        self.assertGreaterEqual(
            second["memory_preflight"]["active_instructions"], 1
        )

    def test_chat_reuses_existing_session(self):
        first = self.runtime.chat("First message")
        second = self.runtime.chat(
            "Second message", session_id=first["session_id"]
        )

        self.assertEqual(first["session_id"], second["session_id"])
        self.assertEqual(
            len(self.runtime.get_history(first["session_id"])), 4
        )

    def test_chat_does_not_run_autonomous_controller(self):
        result = self.runtime.chat("Please explain what RAHL can do.")
        self.assertEqual(result["status"], "answered")
        # Conversational mode must not invoke autonomous planning.
        self.assertEqual(len(self.fake.calls), 1)
        system_prompt = self.fake.calls[0][0]["content"].lower()
        self.assertIn("conversational mode", system_prompt)
        self.assertIn("do not execute tools", system_prompt)

    def test_prompt_contains_natural_conversation_continuity_rules(self):
        self.runtime.chat("Hello RAHL")
        system_prompt = self.fake.calls[0][0]["content"]

        self.assertIn("CONVERSATION CONTINUITY RULES", system_prompt)
        self.assertIn("short follow-ups", system_prompt)
        self.assertIn("current session", system_prompt.lower())

    def test_follow_up_has_previous_conversation_context(self):
        first = self.runtime.chat(
            "We are building the RAHL voice system."
        )

        self.runtime.chat(
            "What should we implement next?",
            session_id=first["session_id"],
        )

        messages = self.fake.calls[1]
        contents = [item["content"] for item in messages]

        self.assertTrue(any(
            "We are building the RAHL voice system." in content
            for content in contents
        ))

        self.assertTrue(any(
            "What should we implement next?" in content
            for content in contents
        ))

    def test_conversation_does_not_authorize_autonomous_actions(self):
        self.runtime.chat(
            "Please remember that I want help with my project."
        )

        all_prompt_content = "\\n".join(
            item.get("content", "")
            for call in self.fake.calls
            for item in call
        ).lower()

        self.assertIn("do not execute tools", all_prompt_content)
        self.assertIn("does not grant permission", all_prompt_content)

    def test_empty_message_is_rejected(self):
        with self.assertRaises(ValueError):
            self.runtime.chat("   ")


if __name__ == "__main__":
    unittest.main()
