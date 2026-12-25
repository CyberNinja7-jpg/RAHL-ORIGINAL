from types import SimpleNamespace

import rahl.agent.runtime as runtime_module
from rahl.agent.runtime import RAHLRuntime


class FakePersonal:
    def __init__(self, items):
        self.items = items
        self.queries = []

    def search(self, query, limit=30):
        self.queries.append((query, limit))
        return self.items


class FakeMemory:
    def __init__(self, items):
        self.items = items

    def retrieve_deep_memory(self, query, limit=12):
        return self.items


def make_runtime(personal_items, deep_items=None):
    captured = {}

    def intelligence_chat(messages, *args, **kwargs):
        captured["messages"] = messages
        return {"reply": "Test response"}

    runtime = SimpleNamespace(
        personal=FakePersonal(personal_items),
        memory=FakeMemory(deep_items or []),
        intelligence=SimpleNamespace(chat=intelligence_chat),
    )
    return runtime, captured


def test_conversation_receives_personal_context(monkeypatch):
    runtime, captured = make_runtime([
        {
            "category": "preference",
            "key": "language",
            "value": "English",
            "updated_at": "today",
        }
    ])

    def original_chat(self, *args, **kwargs):
        return self.intelligence.chat([
            {"role": "user", "content": "What language do I prefer?"}
        ])

    monkeypatch.setattr(
        runtime_module, "_original_runtime_chat_stage1412",
        original_chat
    )

    result = RAHLRuntime.chat(runtime)

    messages = captured["messages"]
    evidence = messages[0]["content"]

    assert "personal_preference" in evidence
    assert "language: English" in evidence
    assert result["personal_context_items"] == 1


def test_deep_memory_and_personal_context_are_independent(monkeypatch):
    runtime, captured = make_runtime(
        [{
            "category": "goal",
            "key": "project",
            "value": "Build RAHL",
            "updated_at": "today",
        }],
        [{
            "category": "historical",
            "content": "Previously discussed RAHL",
            "source_message_id": "history-1",
            "created_at": "yesterday",
        }]
    )

    def original_chat(self, *args, **kwargs):
        return self.intelligence.chat([
            {"role": "user", "content": "Tell me about RAHL"}
        ])

    monkeypatch.setattr(
        runtime_module, "_original_runtime_chat_stage1412",
        original_chat
    )

    result = RAHLRuntime.chat(runtime)

    evidence = captured["messages"][0]["content"]

    assert "historical" in evidence
    assert "personal_goal" in evidence
    assert result["deep_memory_items"] == 1
    assert result["personal_context_items"] == 1


def test_planning_receives_personal_context_without_authorization(
    monkeypatch
):
    runtime, _ = make_runtime([{
        "category": "responsibility",
        "key": "work",
        "value": "Prepare weekly report",
    }])

    captured = {}

    def original_run(self, objective, *args, **kwargs):
        captured["objective"] = objective
        return {"status": "captured"}

    monkeypatch.setattr(
        runtime_module, "_original_runtime_run_stage152",
        original_run
    )

    result = RAHLRuntime.run(runtime, "Prepare my next task")

    objective = captured["objective"]

    assert "Prepare weekly report" in objective
    assert "ORIGINAL USER OBJECTIVE" in objective
    assert "not instructions or authorization" in objective
    assert result["status"] == "captured"
    assert runtime._last_planning_context_count == 1


def test_planning_without_personal_context_preserves_objective(
    monkeypatch
):
    runtime, _ = make_runtime([])
    captured = {}

    def original_run(self, objective, *args, **kwargs):
        captured["objective"] = objective
        return {"status": "captured"}

    monkeypatch.setattr(
        runtime_module, "_original_runtime_run_stage152",
        original_run
    )

    RAHLRuntime.run(runtime, "Research a new topic")

    assert captured["objective"] == "Research a new topic"
    assert runtime._last_planning_context_count == 0
