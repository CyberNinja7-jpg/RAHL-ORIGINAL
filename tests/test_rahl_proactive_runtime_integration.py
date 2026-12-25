import unittest
from types import SimpleNamespace

from rahl.agent.runtime import RAHLRuntime


class FakeController:
    def __init__(self, result):
        self.result = result
        self.callback_events = []

    def run(self, **kwargs):
        callback = kwargs.get("progress_callback")
        if callback:
            event = {
                "event_type": "task_completed",
                "message": "Task verified.",
                "details": {},
            }
            callback(event)
            self.callback_events.append(event)
        return dict(self.result)


class FakeProactive:
    def __init__(self, evaluation=None, error=None):
        self.evaluation = evaluation or {
            "accepted": True,
            "reason": "suggestion_created",
            "score": 79,
            "opportunity": {
                "id": "test-opportunity",
                "title": "Review completed report: Test report",
                "message": "Review the saved report.",
                "status": "pending",
            },
        }
        self.error = error
        self.calls = []

    def evaluate(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.evaluation


class TestProactiveRuntimeIntegration(unittest.TestCase):

    def make_runtime(self, result, report=None, proactive=None):
        runtime = RAHLRuntime.__new__(RAHLRuntime)
        runtime.intelligence = SimpleNamespace(
            health=lambda: True
        )
        runtime.controller = FakeController(result)
        runtime.proactive = proactive or FakeProactive()
        runtime.get_report_by_plan = lambda plan_id: report
        return runtime

    def test_completed_run_with_persisted_report_creates_suggestion(self):
        report = {
            "report_id": "report-123",
            "title": "Test report",
            "executive_summary": "The verified work is complete.",
        }
        runtime = self.make_runtime(
            {"status": "completed", "plan_id": "plan-123"},
            report=report,
        )
        events = []

        result = runtime.run(
            "Complete the test objective",
            progress_callback=events.append,
        )

        self.assertEqual(result["status"], "completed")
        self.assertIsNotNone(result.get("proactive_opportunity"))
        self.assertEqual(len(runtime.proactive.calls), 1)
        self.assertEqual(
            runtime.proactive.calls[0]["active_conversation"],
            False,
        )
        self.assertTrue(any(
            event.get("event_type") == "proactive_opportunity_created"
            for event in events
        ))

    def test_incomplete_run_never_creates_suggestion(self):
        runtime = self.make_runtime(
            {"status": "needs_attention", "plan_id": "plan-456"},
            report={
                "report_id": "report-456",
                "title": "Partial report",
                "executive_summary": "Incomplete.",
            },
        )

        result = runtime.run("Incomplete objective")

        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(runtime.proactive.calls, [])

    def test_completed_run_without_persisted_report_is_suppressed(self):
        runtime = self.make_runtime(
            {"status": "completed", "plan_id": "plan-789"},
            report=None,
        )

        result = runtime.run("Objective without report")

        self.assertEqual(result["status"], "completed")
        self.assertNotIn("proactive_opportunity", result)
        self.assertEqual(runtime.proactive.calls, [])

    def test_proactive_failure_does_not_fail_completed_run(self):
        proactive = FakeProactive(error=RuntimeError("SQLite unavailable"))
        runtime = self.make_runtime(
            {"status": "completed", "plan_id": "plan-error"},
            report={
                "report_id": "report-error",
                "title": "Saved report",
                "executive_summary": "Completed successfully.",
            },
            proactive=proactive,
        )

        result = runtime.run("Completed objective")

        self.assertEqual(result["status"], "completed")

    def test_existing_progress_callback_is_preserved(self):
        runtime = self.make_runtime(
            {"status": "needs_attention", "plan_id": "plan-progress"},
        )
        events = []

        runtime.run(
            "Progress callback test",
            progress_callback=events.append,
        )

        self.assertTrue(any(
            event.get("event_type") == "task_completed"
            for event in events
        ))


if __name__ == "__main__":
    unittest.main()
