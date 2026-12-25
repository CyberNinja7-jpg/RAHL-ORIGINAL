import json
import tempfile
import unittest

from pathlib import Path

from rahl.agent.reporting import RAHLReporter, ReportingError


VALID_REPORT = json.dumps({
    "title": "Evidence Report",
    "executive_summary": "The recorded evidence confirms the test operation.",
    "findings": ["The sample file was successfully read."],
    "conclusions": ["The read operation completed."],
    "limitations": ["No external verification was performed."],
})


class FakeIntelligence:
    def __init__(self, response=None, error=None):
        self.response = response if response is not None else VALID_REPORT
        self.error = error
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)

        if self.error:
            raise self.error

        return self.response


def sample_plan():
    return {
        "id": "test-plan-001",
        "objective": "Read a sample file.",
        "title": "Sample plan",
        "summary": "Read and inspect a file.",
        "tasks": [{
            "id": "task_1",
            "title": "Read sample",
            "description": "Read sample.txt.",
            "depends_on": [],
            "status": "completed",
            "result": json.dumps({
                "content": "RAHL reporting test evidence."
            }),
            "error": None,
        }],
    }


class TestRAHLReporter(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.intelligence = FakeIntelligence()

        self.reporter = RAHLReporter(
            self.intelligence,
            self.root / "reports.sqlite3",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_generates_evidence_based_report(self):
        report = self.reporter.generate(sample_plan())

        self.assertEqual(report["title"], "Evidence Report")
        self.assertEqual(len(report["evidence"]), 1)
        self.assertEqual(
            report["evidence"][0]["task_id"],
            "task_1",
        )
        self.assertEqual(len(self.intelligence.calls), 1)

    def test_report_persists_and_can_be_retrieved(self):
        report = self.reporter.generate(sample_plan())

        retrieved = self.reporter.get_report(report["report_id"])
        by_plan = self.reporter.get_report_by_plan("test-plan-001")

        self.assertEqual(retrieved["report_id"], report["report_id"])
        self.assertEqual(by_plan["plan_id"], "test-plan-001")
        self.assertEqual(len(self.reporter.list_reports()), 1)

    def test_incomplete_task_evidence_is_rejected(self):
        plan = sample_plan()
        plan["tasks"][0]["status"] = "pending"

        with self.assertRaises(ReportingError):
            self.reporter.generate(plan)

        self.assertEqual(len(self.intelligence.calls), 0)

    def test_missing_task_result_is_rejected(self):
        plan = sample_plan()
        plan["tasks"][0]["result"] = None

        with self.assertRaises(ReportingError):
            self.reporter.generate(plan)

    def test_invalid_report_json_is_rejected(self):
        self.intelligence.response = "This is not JSON."

        with self.assertRaises(ReportingError):
            self.reporter.generate(sample_plan())

    def test_missing_report_fields_are_rejected(self):
        self.intelligence.response = json.dumps({
            "title": "Incomplete",
            "executive_summary": "Summary only.",
            "findings": [],
            "conclusions": [],
            "limitations": [],
        })

        with self.assertRaises(ReportingError):
            self.reporter.generate(sample_plan())

    def test_intelligence_failure_preserves_execution_evidence(self):
        self.intelligence.error = RuntimeError("Model unavailable")

        with self.assertRaises(ReportingError):
            self.reporter.generate(sample_plan())

        self.assertIsNone(
            self.reporter.get_report_by_plan("test-plan-001")
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
