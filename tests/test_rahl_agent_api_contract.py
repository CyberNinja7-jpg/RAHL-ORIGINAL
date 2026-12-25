import asyncio

from rahl.agent import api


class FakeRuntime:
    def __init__(self):
        self.calls = []
        self.pending = [
            {"task_id": "task-approval-1", "status": "pending"}
        ]

    def get_pending_actions(self, plan_id=None):
        self.calls.append(("get_pending_actions", plan_id))
        return self.pending

    def approve_action(
        self, plan_id, task_id, max_steps=20, progress_callback=None
    ):
        self.calls.append(
            ("approve_action", plan_id, task_id, max_steps)
        )
        return {"status": "approved", "task_id": task_id}

    def reject_action(
        self, plan_id, task_id, reason, progress_callback=None
    ):
        self.calls.append(
            ("reject_action", plan_id, task_id, reason)
        )
        return {"status": "rejected", "task_id": task_id}

    def resume(self, plan_id, max_steps=20, progress_callback=None):
        self.calls.append(("resume", plan_id, max_steps))
        return {"status": "resumed", "plan_id": plan_id}


def run_async(coroutine):
    return asyncio.run(coroutine)


def install_fake_runtime(monkeypatch):
    runtime = FakeRuntime()
    monkeypatch.setattr(api, "get_runtime", lambda: runtime)
    return runtime


def test_pending_approvals_endpoint(monkeypatch):
    runtime = install_fake_runtime(monkeypatch)

    result = run_async(api.get_plan_approvals("plan-123"))

    assert "pending_actions" in result
    assert len(result["pending_actions"]) == 1
    assert result["pending_actions"][0]["task_id"] == "task-approval-1"
    assert ("get_pending_actions", "plan-123") in runtime.calls


def test_explicit_approval_endpoint(monkeypatch):
    runtime = install_fake_runtime(monkeypatch)

    result = run_async(
        api.approve_agent_action("plan-123", "task-approval-1", 20)
    )

    assert result["status"] == "approved"
    assert (
        "approve_action", "plan-123", "task-approval-1", 20
    ) in runtime.calls


def test_explicit_rejection_endpoint(monkeypatch):
    runtime = install_fake_runtime(monkeypatch)

    request = api.RejectRequest(
        reason="Rejected by test operator."
    )

    result = run_async(
        api.reject_agent_action(
            "plan-123", "task-approval-1", request
        )
    )

    assert result["status"] == "rejected"
    assert (
        "reject_action",
        "plan-123",
        "task-approval-1",
        "Rejected by test operator."
    ) in runtime.calls


def test_resume_endpoint(monkeypatch):
    runtime = install_fake_runtime(monkeypatch)

    result = run_async(api.resume_agent_run("plan-123", 20))

    assert result["status"] == "resumed"
    assert ("resume", "plan-123", 20) in runtime.calls
