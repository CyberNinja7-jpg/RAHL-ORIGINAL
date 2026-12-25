import json
import tempfile
from pathlib import Path

from rahl.agent.runtime import RAHLRuntime


class FakeIntelligence:
    def __init__(self):
        self.model = "stage153-test-model"
        self.responses = [
            json.dumps({
                "title": "Personal context approval",
                "summary": "Test controlled personal context storage.",
                "tasks": [{
                    "id": "task_1",
                    "title": "Remember user preference",
                    "description": "Save the user's preference for concise reports.",
                    "depends_on": [],
                }],
            }),
            json.dumps({
                "action": "tool",
                "tool": "personal_context_remember",
                "arguments": {
                    "category": "preference",
                    "key": "reports",
                    "value": "Concise reports",
                },
            }),
        ]

    def health(self):
        return True

    def chat(self, messages, **kwargs):
        system = "\n".join(
            item.get("content", "").lower()
            for item in messages
            if item.get("role") == "system"
        )

        if self.responses:
            return self.responses.pop(0)

        if "independent task verification engine" in system:
            return json.dumps({
                "valid": True,
                "reason": "The saved personal context matches the requested preference.",
            })

        if "reporting engine" in system:
            return json.dumps({
                "title": "Approval test report",
                "executive_summary": "Approval test completed.",
                "findings": ["Personal context operation verified."],
                "conclusions": ["Test successful."],
                "limitations": [],
            })

        raise RuntimeError("Unexpected intelligence request.")


def build_runtime():
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name)

    runtime = RAHLRuntime(
        project_root=root,
        data_directory=root / "data",
        intelligence=FakeIntelligence(),
    )

    return temp, runtime


def test_rejected_personal_context_write_never_executes():
    temp, runtime = build_runtime()

    try:
        result = runtime.run("Remember that I prefer concise reports.")

        assert result["status"] == "awaiting_approval"

        assert runtime.personal.get(
            "preference", "reports"
        ) is None

        rejected = runtime.reject_action(
            result["plan_id"],
            "task_1",
            "Human rejected this test action.",
        )

        assert rejected["status"] == "needs_attention"

        assert runtime.personal.get(
            "preference", "reports"
        ) is None

    finally:
        temp.cleanup()


def test_approved_personal_context_write_executes_and_verifies():
    temp, runtime = build_runtime()

    try:
        waiting = runtime.run(
            "Remember that I prefer concise reports."
        )

        assert waiting["status"] == "awaiting_approval"

        assert runtime.personal.get(
            "preference", "reports"
        ) is None

        completed = runtime.approve_action(
            waiting["plan_id"],
            "task_1",
        )

        assert completed["status"] == "completed"

        saved = runtime.personal.get(
            "preference", "reports"
        )

        assert saved is not None
        assert saved["value"] == "Concise reports"

        plan = runtime.planner.get_plan(waiting["plan_id"])

        assert plan["tasks"][0]["status"] == "completed"
        assert runtime.controller.get_pending_actions(
            waiting["plan_id"]
        ) == []

    finally:
        temp.cleanup()
