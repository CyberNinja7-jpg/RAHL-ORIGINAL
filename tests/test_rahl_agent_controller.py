import json
import tempfile
import unittest

from pathlib import Path

from rahl.agent.controller import RAHLController, ControllerError
from rahl.agent.memory import RAHLMemory
from rahl.agent.planner import RAHLPlanner
from rahl.agent.registry import ToolRegistry
from rahl.agent.security import RAHLPermissions
from rahl.agent.executor import RAHLToolExecutor
from rahl.agent.builtin_tools import register_builtin_tools


import hashlib
def make_plan(tasks=None):
    return json.dumps({
        "title": "Controller test",
        "summary": "Test autonomous orchestration.",
        "tasks": tasks or [
            {
                "id": "task_1",
                "title": "Read sample",
                "description": "Read sample.txt from the project.",
                "depends_on": [],
            }
        ],
    })


class FakeIntelligence:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)

        system_text = " ".join(
            item.get("content", "").lower()
            for item in messages
            if item.get("role") == "system"
        )

        if "independent task verification engine" in system_text:
            return getattr(
                self,
                "verification_response",
                json.dumps({
                    "valid": True,
                    "reason": "The registered tool result satisfies the test task.",
                }),
            )

        # Planner prompts mention the reporting engine in their rules.
        # Route planning requests to the queued plan response first.
        if "autonomous planning engine" in system_text:
            if not self.responses:
                raise RuntimeError("No fake planner response configured.")
            return self.responses.pop(0)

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


class TestRAHLController(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        self.project = self.root / "project"
        self.project.mkdir()

        (self.project / "sample.txt").write_text(
            "RAHL controller test",
            encoding="utf-8",
        )

        self.memory = RAHLMemory(self.root / "memory.sqlite3")
        self.registry = ToolRegistry()
        self.permissions = RAHLPermissions()

        register_builtin_tools(self.registry, self.project)

        self.executor = RAHLToolExecutor(
            self.registry,
            self.permissions,
            self.root / "audit.sqlite3",
        )

        self.intelligence = None
        self.planner = None
        self.controller = None

    def tearDown(self):
        self.temp.cleanup()

    def build_controller(self, responses):
        self.intelligence = FakeIntelligence(responses)

        self.planner = RAHLPlanner(
            self.intelligence,
            self.root / "plans.sqlite3",
        )

        self.controller = RAHLController(
            self.intelligence,
            self.memory,
            self.planner,
            self.registry,
            self.permissions,
            self.executor,
            self.root / "controller.sqlite3",
        )

    def test_read_tool_executes_and_completes_plan(self):
        self.build_controller([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.controller.run("Read sample.txt")

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["completed_tasks"], 1)

        plan = self.planner.get_plan(result["plan_id"])

        self.assertEqual(plan["tasks"][0]["status"], "completed")
        self.assertIn(
            "RAHL controller test",
            plan["tasks"][0]["result"],
        )

    def test_verification_timeout_preserves_result_and_resume_does_not_reexecute(self):
        self.build_controller([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        original_execute = self.executor.execute
        executions = []

        def counted_execute(*args, **kwargs):
            executions.append((args, kwargs))
            return original_execute(*args, **kwargs)

        self.executor.execute = counted_execute

        original_verify = self.controller._verify_result
        verification_calls = []

        def timeout_once(*args, **kwargs):
            verification_calls.append(True)
            if len(verification_calls) == 1:
                raise TimeoutError("Simulated verification timeout.")
            return original_verify(*args, **kwargs)

        self.controller._verify_result = timeout_once

        first = self.controller.run("Read sample.txt")

        self.assertEqual(first["status"], "needs_attention")
        self.assertEqual(len(executions), 1)

        saved = self.planner.get_plan(first["plan_id"])
        task = saved["tasks"][0]

        self.assertEqual(task["status"], "verification_pending")
        self.assertIn("RAHL controller test", task["result"])
        self.assertEqual(task["execution"]["tool"], "read_file")
        self.assertEqual(
            task["execution"]["arguments"],
            {"path": "sample.txt"},
        )

        resumed = self.controller.resume(first["plan_id"])

        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(len(executions), 1)
        self.assertEqual(len(verification_calls), 2)

        final_task = self.planner.get_plan(
            first["plan_id"]
        )["tasks"][0]

        self.assertEqual(final_task["status"], "completed")
        self.assertIn("RAHL controller test", final_task["result"])

    def test_approved_verification_timeout_preserves_result_and_resume_does_not_reexecute(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create new.txt with approved content.",
                    "depends_on": [],
                }
            ]),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "new.txt",
                    "content": "Approved recovery content",
                },
            }),
        ])

        waiting = self.controller.run("Create new.txt")

        self.assertEqual(waiting["status"], "awaiting_approval")
        self.assertFalse((self.project / "new.txt").exists())

        original_execute = self.executor.execute
        executions = []

        def counted_execute(*args, **kwargs):
            executions.append((args, kwargs))
            return original_execute(*args, **kwargs)

        self.executor.execute = counted_execute

        original_verify = self.controller._verify_result
        verification_calls = []

        def timeout_once(*args, **kwargs):
            verification_calls.append(True)
            if len(verification_calls) == 1:
                raise TimeoutError("Simulated approved verification timeout.")
            return original_verify(*args, **kwargs)

        self.controller._verify_result = timeout_once

        first = self.controller.approve_action(
            waiting["plan_id"],
            "task_1",
        )

        self.assertEqual(first["status"], "needs_attention")
        self.assertEqual(len(executions), 1)
        self.assertEqual(
            (self.project / "new.txt").read_text(encoding="utf-8"),
            "Approved recovery content",
        )
        self.assertEqual(
            self.controller.get_pending_actions(waiting["plan_id"]),
            [],
        )

        saved = self.planner.get_plan(waiting["plan_id"])
        task = saved["tasks"][0]

        self.assertEqual(task["status"], "verification_pending")
        saved_result = json.loads(task["result"])
        self.assertEqual(saved_result["path"], "new.txt")
        self.assertEqual(saved_result["bytes_written"], 25)
        self.assertEqual(task["execution"]["tool"], "write_file")
        self.assertTrue(task["execution"]["human_approved"])

        resumed = self.controller.resume(waiting["plan_id"])

        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(len(executions), 1)
        self.assertEqual(len(verification_calls), 2)

        final_task = self.planner.get_plan(
            waiting["plan_id"]
        )["tasks"][0]

        self.assertEqual(final_task["status"], "completed")
        self.assertEqual(
            (self.project / "new.txt").read_text(encoding="utf-8"),
            "Approved recovery content",
        )

    def test_irrelevant_tool_result_is_not_marked_completed(self):
        self.build_controller([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "list_directory",
                "arguments": {"path": "."},
            }),
            json.dumps({
                "suggestions": ["Read the requested file instead."]
            }),
        ])

        self.intelligence.verification_response = json.dumps({
            "valid": False,
            "reason": "A directory listing does not establish that sample.txt was read.",
        })

        result = self.controller.run("Read sample.txt")

        self.assertEqual(result["status"], "needs_attention")

        plan = self.planner.get_plan(result["plan_id"])
        task = plan["tasks"][0]

        self.assertEqual(task["status"], "failed")
        self.assertIn("directory listing", task["error"])
        self.assertIsNotNone(task["result"])

    def test_verification_receives_actual_tool_result(self):
        self.build_controller([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.controller.run("Read sample.txt")

        self.assertEqual(result["status"], "completed")

        verification_calls = [
            call for call in self.intelligence.calls
            if any(
                "independent task verification engine" in
                message.get("content", "").lower()
                for message in call
                if message.get("role") == "system"
            )
        ]

        self.assertEqual(len(verification_calls), 1)

        verification_prompt = verification_calls[0][1]["content"]

        self.assertIn("RAHL controller test", verification_prompt)
        self.assertIn("sample.txt", verification_prompt)

    def test_action_selection_receives_previous_task_evidence(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Read first file",
                    "description": "Read sample.txt.",
                    "depends_on": [],
                },
                {
                    "id": "task_2",
                    "title": "Read second file",
                    "description": "Read sample.txt again.",
                    "depends_on": ["task_1"],
                },
            ]),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.controller.run("Read files in sequence")

        self.assertEqual(result["status"], "completed")

        action_calls = [
            call for call in self.intelligence.calls
            if any(
                "controlled execution decision engine" in
                message.get("content", "").lower()
                for message in call
                if message.get("role") == "system"
            )
        ]

        self.assertEqual(len(action_calls), 2)

        second_prompt = action_calls[1][1]["content"]

        self.assertIn("COMPLETED TASK EVIDENCE", second_prompt)
        self.assertIn("RAHL controller test", second_prompt)

    def test_write_waits_for_human_approval(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create new.txt with approved content.",
                    "depends_on": [],
                }
            ]),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "new.txt",
                    "content": "Human-approved content",
                },
            }),
        ])

        result = self.controller.run("Create new.txt")

        self.assertEqual(result["status"], "awaiting_approval")
        self.assertFalse((self.project / "new.txt").exists())

        self.assertEqual(
            len(self.controller.get_pending_actions(result["plan_id"])),
            1,
        )

    def test_approved_write_executes(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create new.txt.",
                    "depends_on": [],
                }
            ]),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "new.txt",
                    "content": "Approved content",
                },
            }),
        ])

        waiting = self.controller.run("Create new.txt")

        result = self.controller.approve_action(
            waiting["plan_id"],
            "task_1",
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(
            (self.project / "new.txt").read_text(encoding="utf-8"),
            "Approved content",
        )

    def test_rejected_action_does_not_execute(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create new.txt.",
                    "depends_on": [],
                }
            ]),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "new.txt",
                    "content": "Rejected content",
                },
            }),
        ])

        waiting = self.controller.run("Create new.txt")

        result = self.controller.reject_action(
            waiting["plan_id"],
            "task_1",
            "Not authorized.",
        )

        self.assertEqual(result["status"], "needs_attention")
        self.assertFalse((self.project / "new.txt").exists())

    def test_unknown_tool_fails_closed(self):
        self.build_controller([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "arbitrary_shell",
                "arguments": {"command": "whoami"},
            }),
            json.dumps({"suggestions": ["Choose a registered tool."]}),
        ])

        result = self.controller.run("Read sample.txt")

        self.assertEqual(result["status"], "needs_attention")
        self.assertIn("Unregistered tool", result["error"])

    def test_invalid_action_fails_closed(self):
        self.build_controller([
            make_plan(),
            "not valid JSON",
            json.dumps({"suggestions": ["Review the action response."]}),
        ])

        result = self.controller.run("Read sample.txt")

        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(
            self.planner.get_plan(result["plan_id"])["tasks"][0]["status"],
            "failed",
        )

    def test_manual_action_does_not_claim_completion(self):
        self.build_controller([
            make_plan(),
            json.dumps({
                "action": "manual",
                "reason": "A human must provide additional information.",
            }),
        ])

        result = self.controller.run("Complete a manual task")

        self.assertEqual(result["status"], "needs_attention")

        plan = self.planner.get_plan(result["plan_id"])

        self.assertEqual(plan["tasks"][0]["status"], "blocked")

    def test_task_dependencies_are_respected(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Read first file",
                    "description": "Read sample.txt.",
                    "depends_on": [],
                },
                {
                    "id": "task_2",
                    "title": "Read second file",
                    "description": "Read sample.txt again.",
                    "depends_on": ["task_1"],
                },
            ]),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.controller.run("Read files in sequence")

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["completed_tasks"], 2)

    def test_execution_limit_pauses_run(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Read first",
                    "description": "Read sample.txt.",
                    "depends_on": [],
                },
                {
                    "id": "task_2",
                    "title": "Read second",
                    "description": "Read sample.txt again.",
                    "depends_on": [],
                },
            ]),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.controller.run(
            "Read sample twice",
            max_steps=1,
        )

        self.assertEqual(result["status"], "paused")
        self.assertEqual(result["steps_used"], 1)

    def test_paused_run_can_resume(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Read first",
                    "description": "Read sample.txt.",
                    "depends_on": [],
                },
                {
                    "id": "task_2",
                    "title": "Read second",
                    "description": "Read sample.txt again.",
                    "depends_on": [],
                },
            ]),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        paused = self.controller.run(
            "Read sample twice",
            max_steps=1,
        )

        result = self.controller.resume(
            paused["plan_id"],
            max_steps=1,
        )

        self.assertEqual(result["status"], "completed")

    def test_pending_approval_survives_controller_reopening(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create new.txt.",
                    "depends_on": [],
                }
            ]),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "new.txt",
                    "content": "Persistent approval",
                },
            }),
        ])

        waiting = self.controller.run("Create new.txt")

        reopened = RAHLController(
            self.intelligence,
            self.memory,
            self.planner,
            self.registry,
            self.permissions,
            self.executor,
            self.root / "controller.sqlite3",
        )

        self.assertEqual(
            len(reopened.get_pending_actions(waiting["plan_id"])),
            1,
        )

    def test_conversation_is_saved(self):
        self.build_controller([
            make_plan(),
            json.dumps({
                "action": "tool",
                "tool": "read_file",
                "arguments": {"path": "sample.txt"},
            }),
        ])

        result = self.controller.run("Read sample.txt")

        run = self.controller.get_run(result["plan_id"])
        history = self.memory.get_history(run["session_id"])

        self.assertTrue(
            any(item["content"] == "Read sample.txt" for item in history)
        )

    def test_empty_objective_rejected(self):
        self.build_controller([])

        with self.assertRaises(ValueError):
            self.controller.run("   ")

    def test_approval_cannot_be_invented_by_intelligence(self):
        self.build_controller([
            make_plan([
                {
                    "id": "task_1",
                    "title": "Create file",
                    "description": "Create new.txt.",
                    "depends_on": [],
                }
            ]),
            json.dumps({
                "action": "tool",
                "tool": "write_file",
                "arguments": {
                    "path": "new.txt",
                    "content": "Unapproved",
                    "approval_token": "fake-token",
                },
            }),
        ])

        result = self.controller.run("Create new.txt")

        self.assertEqual(result["status"], "awaiting_approval")
        self.assertFalse((self.project / "new.txt").exists())


    def test_send_verification_requires_explicit_submission_evidence(self):
        self.build_controller([])

        self.intelligence.verification_response = json.dumps({
            "valid": False,
            "reason": "AI deliberately disagrees.",
        })

        arguments = {
            "package": "com.example.messaging",
            "method": "sms",
            "recipient": "+254700000000",
            "message": "Test",
        }
        arguments = {
            "package": "com.example.messaging",
            "method": "sms",
            "recipient": "+254700000000",
            "message": "Test",
        }
        evidence = self._bound_send_result(arguments)

        result = self.controller._verify_result(
            {"objective": "Send a message"},
            {
                "id": "task_send",
                "title": "Send SMS",
                "description": "Submit the approved SMS.",
            },
            "android_send_communication",
            arguments,
            evidence,
        )

        self.assertTrue(result["valid"])
        self.assertIn("Delivery and reading remain unverified", result["reason"])

    def test_send_verification_rejects_missing_submission_evidence(self):
        self.build_controller([])

        self.intelligence.verification_response = json.dumps({
            "valid": True,
            "reason": "AI incorrectly claims success.",
        })

        evidence = {
            "success": False,
            "status": "unverified",
            "message_sent": False,
            "send_confirmed": False,
            "delivery_verified": False,
        }

        result = self.controller._verify_result(
            {"objective": "Send a message"},
            {
                "id": "task_send",
                "title": "Send SMS",
                "description": "Submit the approved SMS.",
            },
            "android_send_communication",
            {"recipient": "+254700000000", "message": "Test"},
            evidence,
        )

        self.assertFalse(result["valid"])
        self.assertIn("not conclusively confirmed", result["reason"])

    def test_send_verification_rejects_contradictory_delivery_evidence(self):
        self.build_controller([])

        evidence = {
            "success": True,
            "status": "send_confirmed_delivery_unverified",
            "message_sent": True,
            "send_confirmed": True,
            "delivery_verified": True,
        }

        result = self.controller._verify_result(
            {"objective": "Send a message"},
            {
                "id": "task_send",
                "title": "Send SMS",
                "description": "Submit the approved SMS.",
            },
            "android_send_communication",
            {"recipient": "+254700000000", "message": "Test"},
            evidence,
        )

        self.assertFalse(result["valid"])



    def _bound_send_result(self, arguments):
        import hashlib

        message = arguments["message"]
        package = arguments["package"]
        method = arguments["method"]
        recipient = arguments["recipient"]

        return {
            "success": True,
            "status": "send_confirmed_delivery_unverified",
            "package": package,
            "method": method,
            "recipient": recipient,
            "message": message,
            "message_sent": True,
            "send_confirmed": True,
            "delivery_verified": False,
            "read_confirmed": False,
            "evidence": {
                "type": "recipient_bound_outgoing_record",
                "version": 1,
                "source": "app_adapter",
                "package": package,
                "method": method,
                "recipient": recipient,
                "message_sha256": hashlib.sha256(
                    message.encode("utf-8")
                ).hexdigest(),
                "direction": "outgoing",
                "same_record": True,
                "observed_after_send": True,
                "baseline_record_absent": True,
                "record_id": "adapter-record-test-001",
            },
        }
    def _build_approved_send_scenario(self, handler, method="sms"):
        arguments = {
            "package": "com.example.messaging",
            "recipient": (
                "+254700000000"
                if method == "sms"
                else "recipient@example.com"
            ),
            "message": "Hello from RAHL",
            "method": method,
        }

        self.build_controller([
            make_plan([{
                "id": "task_send",
                "title": "Send message",
                "description": "Send the approved message to the recipient.",
                "depends_on": [],
            }]),
            json.dumps({
                "action": "tool",
                "tool": "android_send_communication",
                "arguments": arguments,
            }),
        ])

        definition = self.registry.register(
            "android_send_communication",
            "Send a communication after explicit approval.",
            handler,
            permission="write",
        )

        self.assertTrue(definition.requires_approval)
        return arguments

    def test_android_send_waits_for_approval_without_execution(self):
        calls = []

        self._build_approved_send_scenario(
            lambda **kwargs: calls.append(kwargs)
        )

        waiting = self.controller.run("Send a message.")

        self.assertEqual(waiting["status"], "awaiting_approval")
        self.assertEqual(calls, [])
        self.assertEqual(len(self.controller.get_pending_actions(
            waiting["plan_id"]
        )), 1)

        task = self.planner.get_plan(waiting["plan_id"])["tasks"][0]
        self.assertEqual(task["status"], "blocked")

    def test_approved_android_send_executes_exactly_once(self):
        calls = []


        def fake_send(**kwargs):
            calls.append(kwargs)
            return self._bound_send_result(kwargs)

        arguments = self._build_approved_send_scenario(fake_send)

        waiting = self.controller.run("Send a message.")
        self.assertEqual(waiting["status"], "awaiting_approval")
        self.assertEqual(calls, [])

        result = self.controller.approve_action(
            waiting["plan_id"],
            "task_send",
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], arguments)
        self.assertEqual(
            len(self.controller.get_pending_actions(waiting["plan_id"])),
            0,
        )

        task = self.planner.get_plan(waiting["plan_id"])["tasks"][0]
        self.assertEqual(task["status"], "completed")

        saved_evidence = json.loads(task["result"])
        self.assertTrue(saved_evidence["send_confirmed"])
        self.assertFalse(saved_evidence["delivery_verified"])

        with self.assertRaises(Exception):
            self.controller.approve_action(
                waiting["plan_id"],
                "task_send",
            )

        self.assertEqual(len(calls), 1)

    def test_rejected_android_send_never_executes(self):
        calls = []

        self._build_approved_send_scenario(
            lambda **kwargs: calls.append(kwargs)
        )

        waiting = self.controller.run("Send a message.")

        result = self.controller.reject_action(
            waiting["plan_id"],
            "task_send",
            "Human rejected the message.",
        )

        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(calls, [])
        self.assertEqual(
            self.controller.get_pending_actions(waiting["plan_id"]),
            [],
        )

        task = self.planner.get_plan(waiting["plan_id"])["tasks"][0]
        self.assertEqual(task["status"], "failed")

    def test_failed_android_send_cannot_complete_task(self):
        calls = []

        def failed_send(**kwargs):
            calls.append(kwargs)
            raise RuntimeError("Communication submission failed.")

        self._build_approved_send_scenario(failed_send)

        waiting = self.controller.run("Send a message.")

        result = self.controller.approve_action(
            waiting["plan_id"],
            "task_send",
        )

        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            self.planner.get_plan(waiting["plan_id"])["tasks"][0]["status"],
            "failed",
        )

    def test_android_send_verification_resume_never_resends(self):
        calls = []


        def fake_send(**kwargs):
            calls.append(kwargs)
            return self._bound_send_result(kwargs)

        self._build_approved_send_scenario(fake_send)

        waiting = self.controller.run("Send a message.")

        original_verifier = self.controller._verify_result
        verification_calls = []

        def timeout_once(*args, **kwargs):
            verification_calls.append(True)
            if len(verification_calls) == 1:
                raise RuntimeError("Simulated verification timeout.")
            return original_verifier(*args, **kwargs)

        from unittest.mock import patch

        with patch.object(
            self.controller,
            "_verify_result",
            side_effect=timeout_once,
        ):
            first = self.controller.approve_action(
                waiting["plan_id"],
                "task_send",
            )

            self.assertEqual(first["status"], "needs_attention")
            self.assertEqual(len(calls), 1)

            saved_task = self.planner.get_plan(
                waiting["plan_id"]
            )["tasks"][0]

            self.assertEqual(saved_task["status"], "verification_pending")
            self.assertIn("send_confirmed", saved_task["result"])

            resumed = self.controller.resume(waiting["plan_id"])

        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(verification_calls), 2)

        task = self.planner.get_plan(waiting["plan_id"])["tasks"][0]
        self.assertEqual(task["status"], "completed")


    def test_email_send_waits_for_approval_without_execution(self):
        calls = []

        self._build_approved_send_scenario(
            lambda **kwargs: calls.append(kwargs),
            method="email",
        )

        waiting = self.controller.run("Send an email.")

        self.assertEqual(waiting["status"], "awaiting_approval")
        self.assertEqual(calls, [])

        pending = self.controller.get_pending_actions(waiting["plan_id"])
        self.assertEqual(len(pending), 1)

    def test_approved_email_send_executes_exactly_once(self):
        calls = []


        def fake_send(**kwargs):
            calls.append(kwargs)
            return self._bound_send_result(kwargs)

        arguments = self._build_approved_send_scenario(
            fake_send,
            method="email",
        )

        waiting = self.controller.run("Send an email.")

        self.assertEqual(waiting["status"], "awaiting_approval")
        self.assertEqual(calls, [])

        result = self.controller.approve_action(
            waiting["plan_id"],
            "task_send",
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], arguments)

        task = self.planner.get_plan(waiting["plan_id"])["tasks"][0]
        self.assertEqual(task["status"], "completed")

        saved_evidence = json.loads(task["result"])
        self.assertEqual(saved_evidence["method"], "email")
        self.assertTrue(saved_evidence["send_confirmed"])
        self.assertFalse(saved_evidence["delivery_verified"])

    def test_rejected_email_send_never_executes(self):
        calls = []

        self._build_approved_send_scenario(
            lambda **kwargs: calls.append(kwargs),
            method="email",
        )

        waiting = self.controller.run("Send an email.")

        result = self.controller.reject_action(
            waiting["plan_id"],
            "task_send",
            "Human rejected the email.",
        )

        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(calls, [])
        self.assertEqual(
            self.controller.get_pending_actions(waiting["plan_id"]),
            [],
        )

        task = self.planner.get_plan(waiting["plan_id"])["tasks"][0]
        self.assertEqual(task["status"], "failed")

    def test_email_verification_resume_never_resends(self):
        calls = []


        def fake_send(**kwargs):
            calls.append(kwargs)
            return self._bound_send_result(kwargs)

        self._build_approved_send_scenario(
            fake_send,
            method="email",
        )

        waiting = self.controller.run("Send an email.")

        original_verifier = self.controller._verify_result
        verification_calls = []

        def timeout_once(*args, **kwargs):
            verification_calls.append(True)
            if len(verification_calls) == 1:
                raise RuntimeError("Simulated verification timeout.")
            return original_verifier(*args, **kwargs)

        from unittest.mock import patch

        with patch.object(
            self.controller,
            "_verify_result",
            side_effect=timeout_once,
        ):
            first = self.controller.approve_action(
                waiting["plan_id"],
                "task_send",
            )

            self.assertEqual(first["status"], "needs_attention")
            self.assertEqual(len(calls), 1)

            saved_task = self.planner.get_plan(
                waiting["plan_id"]
            )["tasks"][0]

            self.assertEqual(saved_task["status"], "verification_pending")

            resumed = self.controller.resume(waiting["plan_id"])

        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(verification_calls), 2)

    def test_email_verification_rejects_wrong_method_evidence(self):
        self.build_controller([])

        evidence = {
            "success": True,
            "status": "send_confirmed_delivery_unverified",
            "method": "sms",
            "message_sent": True,
            "send_confirmed": True,
            "delivery_verified": False,
        }

        result = self.controller._verify_result(
            {"objective": "Send an email"},
            {
                "id": "task_send",
                "title": "Send email",
                "description": "Submit the approved email.",
            },
            "android_send_communication",
            {
                "method": "email",
                "recipient": "recipient@example.com",
                "message": "Test",
            },
            evidence,
        )

        self.assertFalse(result["valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
