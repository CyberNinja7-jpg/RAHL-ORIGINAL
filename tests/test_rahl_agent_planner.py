import json
import tempfile
import unittest

from pathlib import Path

from rahl.agent.planner import RAHLPlanner, PlanningError


class FakeIntelligence:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)

        if not self.responses:
            raise RuntimeError("No fake response configured.")

        return self.responses.pop(0)


def valid_plan():
    return json.dumps({
        "title": "Build a website",
        "summary": "Create and verify a simple website.",
        "tasks": [
            {
                "id": "task_1",
                "title": "Prepare",
                "description": "Define the website requirements.",
                "depends_on": [],
            },
            {
                "id": "task_2",
                "title": "Build",
                "description": "Implement the website.",
                "depends_on": ["task_1"],
            },
        ],
    })


class TestRAHLPlanner(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "plans.sqlite3"
        self.intelligence = FakeIntelligence([valid_plan()])
        self.planner = RAHLPlanner(
            self.intelligence,
            self.database,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_create_plan(self):
        plan = self.planner.create_plan("Build a website")

        self.assertEqual(plan["title"], "Build a website")
        self.assertEqual(len(plan["tasks"]), 2)
        self.assertEqual(plan["status"], "pending")

    def test_plan_persists_after_reopening(self):
        plan = self.planner.create_plan("Build a website")

        reopened = RAHLPlanner(
            FakeIntelligence(),
            self.database,
        )

        saved = reopened.get_plan(plan["id"])

        self.assertEqual(saved["objective"], "Build a website")
        self.assertEqual(len(saved["tasks"]), 2)

    def test_task_dependencies_are_enforced(self):
        plan = self.planner.create_plan("Build a website")

        with self.assertRaises(ValueError):
            self.planner.update_task(
                plan["id"],
                "task_2",
                "in_progress",
            )

    def test_task_status_tracking(self):
        plan = self.planner.create_plan("Build a website")

        self.planner.update_task(
            plan["id"],
            "task_1",
            "in_progress",
        )

        self.planner.update_task(
            plan["id"],
            "task_1",
            "completed",
            result="Requirements prepared.",
        )

        updated = self.planner.update_task(
            plan["id"],
            "task_2",
            "in_progress",
        )

        self.assertEqual(updated["tasks"][0]["status"], "completed")
        self.assertEqual(updated["tasks"][1]["status"], "in_progress")

    def test_verification_pending_execution_evidence_persists(self):
        plan = self.planner.create_plan("Build a website")

        self.planner.update_task(
            plan["id"],
            "task_1",
            "in_progress",
        )

        execution = {
            "tool": "read_file",
            "arguments": {"path": "sample.txt"},
        }

        self.planner.update_task(
            plan["id"],
            "task_1",
            "verification_pending",
            result='"Saved source evidence"',
            execution=execution,
        )

        reopened = RAHLPlanner(
            FakeIntelligence(),
            self.database,
        )

        saved = reopened.get_plan(plan["id"])
        task = saved["tasks"][0]

        self.assertEqual(task["status"], "verification_pending")
        self.assertEqual(task["result"], '"Saved source evidence"')
        self.assertEqual(task["execution"], execution)
        self.assertEqual(saved["status"], "needs_attention")

        reopened.update_task(
            plan["id"],
            "task_1",
            "completed",
        )

        completed = reopened.get_plan(plan["id"])

        self.assertEqual(
            completed["tasks"][0]["status"],
            "completed",
        )

    def test_completed_plan(self):
        plan = self.planner.create_plan("Build a website")

        self.planner.update_task(plan["id"], "task_1", "in_progress")
        self.planner.update_task(plan["id"], "task_1", "completed")
        completed = self.planner.update_task(
            plan["id"],
            "task_2",
            "in_progress",
        )
        completed = self.planner.update_task(
            plan["id"],
            "task_2",
            "completed",
        )

        self.assertEqual(completed["status"], "completed")

    def test_failed_task_requires_attention(self):
        plan = self.planner.create_plan("Build a website")

        updated = self.planner.update_task(
            plan["id"],
            "task_1",
            "failed",
            error="Build environment unavailable.",
        )

        self.assertEqual(updated["status"], "needs_attention")
        self.assertEqual(updated["tasks"][0]["status"], "failed")

    def test_recovery_suggestions_persist(self):
        plan = self.planner.create_plan("Build a website")

        updated = self.planner.record_recovery(
            plan["id"],
            "task_1",
            ["Check the build environment."],
        )

        self.assertEqual(
            updated["tasks"][0]["recovery"],
            ["Check the build environment."],
        )

    def test_circular_dependencies_rejected(self):
        data = {
            "title": "Circular",
            "summary": "Invalid plan.",
            "tasks": [
                {
                    "id": "a",
                    "title": "A",
                    "description": "Task A",
                    "depends_on": ["b"],
                },
                {
                    "id": "b",
                    "title": "B",
                    "description": "Task B",
                    "depends_on": ["a"],
                },
            ],
        }

        with self.assertRaises(PlanningError):
            self.planner._validate_plan(data, "Test", 12)

    def test_unknown_dependency_rejected(self):
        data = {
            "title": "Invalid",
            "summary": "Invalid dependency.",
            "tasks": [
                {
                    "id": "a",
                    "title": "A",
                    "description": "Task A",
                    "depends_on": ["missing"],
                },
            ],
        }

        with self.assertRaises(PlanningError):
            self.planner._validate_plan(data, "Test", 12)

    def test_invalid_json_rejected(self):
        intelligence = FakeIntelligence(["not JSON"])
        planner = RAHLPlanner(intelligence, self.database)

        with self.assertRaises(PlanningError):
            planner.create_plan("Test objective")

    def test_empty_objective_rejected(self):
        with self.assertRaises(ValueError):
            self.planner.create_plan("   ")

    def test_duplicate_task_ids_rejected(self):
        data = {
            "title": "Duplicate",
            "summary": "Duplicate task identifiers.",
            "tasks": [
                {
                    "id": "a",
                    "title": "A",
                    "description": "First task.",
                    "depends_on": [],
                },
                {
                    "id": "a",
                    "title": "B",
                    "description": "Second task.",
                    "depends_on": [],
                },
            ],
        }

        with self.assertRaises(PlanningError):
            self.planner._validate_plan(data, "Test", 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
