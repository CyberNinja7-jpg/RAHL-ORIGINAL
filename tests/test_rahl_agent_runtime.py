import json
import tempfile
import unittest

from pathlib import Path

from rahl.agent.runtime import RAHLRuntime


class FakeIntelligence:
    def __init__(self, responses, online=True):
        self.responses = list(responses)
        self.online = online
        self.model = "test-model"

    def health(self):
        return self.online

    def chat(self, messages, **kwargs):
        system_text = "\\n".join(
            item.get("content", "").lower()
            for item in messages
            if item.get("role") == "system"
        )

        # Independent verification must not consume planning or action responses.
        if "independent task verification engine" in system_text:
            return json.dumps({
                "valid": True,
                "reason": "The actual registered-tool result satisfies the test task.",
            })

        # Planner prompts mention reporting in their instructions.
        # Route planning requests before the generic reporting check.
        if "autonomous planning engine" in system_text:
            if not self.responses:
                raise RuntimeError("No fake planning response configured.")
            return self.responses.pop(0)

        # Reporting is invoked after all execution tasks are completed.
        if "reporting engine" in system_text:
            return json.dumps({
                "title": "Test report",
                "executive_summary": "The recorded test evidence was analysed.",
                "findings": ["The registered read operation completed."],
                "conclusions": ["The test objective was achieved."],
                "limitations": [],
            })

        if not self.responses:
            raise RuntimeError("No fake response configured.")

        return self.responses.pop(0)


def make_plan():
    return json.dumps({
        "title": "Runtime integration test",
        "summary": "Verify the unified runtime.",
        "tasks": [{
            "id": "task_1",
            "title": "Read test file",
            "description": "Read sample.txt.",
            "depends_on": [],
        }],
    })


class TestRAHLRuntime(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        self.project = self.root / "project"
        self.project.mkdir()

        self.data = self.root / "data"

        (self.project / "sample.txt").write_text(
            "RAHL runtime integration passed.",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def build_runtime(self, responses, online=True):
        self.fake = FakeIntelligence(
            responses,
            online=online,
        )

        self.runtime = RAHLRuntime(
            project_root=self.project,
            data_directory=self.data,
            intelligence=self.fake,
        )

    def test_initializes_all_components(self):
        self.build_runtime([])

        result = self.runtime.health()

        self.assertEqual(result["status"], "online")

        for component in result["components"].values():
            self.assertTrue(component)

        registered = set(result["registered_tools"])
        required_tools = {
            "list_directory",
            "read_file",
            "write_file",
            "delete_file",
            "system_information",
            "web_search",
            "open_web_page",
            "research_web",
        }
        self.assertTrue(required_tools.issubset(registered))

    def test_real_controller_flow_through_runtime(self):
        self.build_runtime([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.runtime.run("Read sample.txt")

        self.assertEqual(result["status"], "completed")

        plan = self.runtime.planner.get_plan(
            result["plan_id"]
        )

        self.assertEqual(
            plan["tasks"][0]["status"],
            "completed",
        )

        self.assertIn(
            "RAHL runtime integration passed",
            plan["tasks"][0]["result"],
        )

    def test_sensitive_action_requires_human_approval(self):
        self.build_runtime([
            json.dumps({
                "title": "Approval test",
                "summary": "Test approval.",
                "tasks": [{
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create approved.txt.",
                    "depends_on": [],
                }],
            }),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "approved.txt",
                    "content": "Approved",
                },
            }),
        ])

        result = self.runtime.run("Create approved.txt")

        self.assertEqual(
            result["status"],
            "awaiting_approval",
        )

        self.assertFalse(
            (self.project / "approved.txt").exists()
        )

        completed = self.runtime.approve_action(
            result["plan_id"],
            "task_1",
        )

        self.assertEqual(
            completed["status"],
            "completed",
        )

        self.assertEqual(
            (self.project / "approved.txt").read_text(
                encoding="utf-8"
            ),
            "Approved",
        )

    def test_rejected_action_never_executes(self):
        self.build_runtime([
            json.dumps({
                "title": "Rejection test",
                "summary": "Test rejection.",
                "tasks": [{
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create rejected.txt.",
                    "depends_on": [],
                }],
            }),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "rejected.txt",
                    "content": "Must not exist",
                },
            }),
        ])

        waiting = self.runtime.run("Create rejected.txt")

        result = self.runtime.reject_action(
            waiting["plan_id"],
            "task_1",
            "Test rejection",
        )

        self.assertEqual(
            result["status"],
            "needs_attention",
        )

        self.assertFalse(
            (self.project / "rejected.txt").exists()
        )

    def test_progress_events_stream_and_persist_in_execution_order(self):
        self.build_runtime([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        observed = []

        result = self.runtime.run(
            "Read sample.txt",
            progress_callback=observed.append,
        )

        self.assertEqual(result["status"], "completed")

        live_types = [
            event["event_type"] for event in observed
        ]

        required = [
            "objective_received",
            "memory_saved",
            "planning_started",
            "plan_validated",
            "plan_created",
            "task_started",
            "action_selection_started",
            "action_selected",
            "tool_execution_started",
            "tool_execution_completed",
            "verification_started",
            "verification_passed",
            "task_completed",
            "reporting_started",
            "reporting_completed",
            "run_completed",
        ]

        position = -1
        for event_type in required:
            self.assertIn(event_type, live_types)
            next_position = live_types.index(event_type)
            self.assertGreater(next_position, position)
            position = next_position

        persisted = self.runtime.get_progress_events(
            result["plan_id"]
        )

        persisted_types = [
            event["event_type"] for event in persisted
        ]

        for event_type in required[3:]:
            self.assertIn(event_type, persisted_types)

        ids = [event["id"] for event in persisted]
        self.assertEqual(ids, sorted(ids))
        self.assertTrue(all(isinstance(item, int) for item in ids))

        later = self.runtime.get_progress_events(
            result["plan_id"],
            after_id=ids[0],
        )

        self.assertTrue(
            all(item["id"] > ids[0] for item in later)
        )

    def test_progress_callback_failure_does_not_interrupt_execution(self):
        self.build_runtime([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        def broken_display(event):
            raise RuntimeError("Display disconnected.")

        result = self.runtime.run(
            "Read sample.txt",
            progress_callback=broken_display,
        )

        self.assertEqual(result["status"], "completed")

        events = self.runtime.get_progress_events(
            result["plan_id"]
        )

        self.assertTrue(
            any(
                item["event_type"] == "task_completed"
                for item in events
            )
        )

        self.assertTrue(
            any(
                item["event_type"] == "run_completed"
                for item in events
            )
        )

    def test_history_is_persistent(self):
        self.build_runtime([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.runtime.run("Read sample.txt")

        run = self.runtime.controller.get_run(
            result["plan_id"]
        )

        history = self.runtime.get_history(
            run["session_id"]
        )

        self.assertGreaterEqual(len(history), 3)

    def test_audit_log_is_exposed(self):
        self.build_runtime([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        self.runtime.run("Read sample.txt")

        audit = self.runtime.get_audit_log()

        self.assertTrue(
            any(
                item["tool_name"] == "read_file"
                and item["status"] == "completed"
                for item in audit
            )
        )

    def test_offline_engine_blocks_execution(self):
        self.build_runtime([], online=False)

        with self.assertRaises(RuntimeError):
            self.runtime.run("Read sample.txt")


if __name__ == "__main__":
    unittest.main()
