
import asyncio
from rahl.agent import api


class FakeRuntime:
    def get_pending_actions(self, plan_id=None):
        return [{"task_id": "task-1", "status": "pending_approval"}]

    def approve_action(self, plan_id, task_id, max_steps=20, progress_callback=None):
        return {"status": "approved", "plan_id": plan_id, "task_id": task_id}

    def reject_action(self, plan_id, task_id, reason, progress_callback=None):
        return {"status": "rejected", "reason": reason}

    def resume(self, plan_id, max_steps=20, progress_callback=None):
        return {"status": "resumed", "plan_id": plan_id}


def test_pending_approvals_contract(monkeypatch):
    monkeypatch.setattr(api, "get_runtime", lambda: FakeRuntime())
    route = next(
        r for r in api.app.routes
        if getattr(r, "path", "") == "/api/agent/plans/{plan_id}/approvals"
    )
    result = asyncio.run(route.endpoint("plan-1"))
    assert "pending_actions" in result
    assert result["pending_actions"][0]["task_id"] == "task-1"


def test_explicit_approval_contract(monkeypatch):
    monkeypatch.setattr(api, "get_runtime", lambda: FakeRuntime())
    result = asyncio.run(api.approve_agent_action("plan-1", "task-1", 20))
    assert result["status"] == "approved"


def test_rejection_contract(monkeypatch):
    monkeypatch.setattr(api, "get_runtime", lambda: FakeRuntime())
    request = api.RejectRequest(reason="Test rejection")
    result = asyncio.run(
        api.reject_agent_action("plan-1", "task-1", request)
    )
    assert result["status"] == "rejected"
    assert result["reason"] == "Test rejection"


def test_resume_contract(monkeypatch):
    monkeypatch.setattr(api, "get_runtime", lambda: FakeRuntime())
    result = asyncio.run(api.resume_agent_run("plan-1", 20))
    assert result["status"] == "resumed"
