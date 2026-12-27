"""Regression coverage for verification decisions and the shared agent queue."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fake_adapter import FakeAgentAdapter
from server import AgentRunCancelled, AgentRunGate, FastLab


@pytest.fixture
def pending(tmp_path, monkeypatch):
    for key in ("FASTLAB_PUBLIC_URL", "FEISHU_APP_ID", "FASTLAB_FASTCAS_ISSUER"):
        monkeypatch.setenv(key, "")
    app = FastLab(data_dir=tmp_path, agent_adapter=FakeAgentAdapter(), claude_bin="missing-claude")
    try:
        key = app.store.create_task("Review", "Goal", "", str(tmp_path), 1,
                                    role_settings={"verifier": {"executor": "codex"}})
        app.store.replace_subtasks(key, [
            dict(key="S1", title="Step", instructions="Test", weight=1, dependencies=[])
        ])
        app.store.update_subtask(key + ":S1", status="succeeded")
        app._deliver_integration = Mock(return_value="commit")
        app._cleanup_task_git = Mock(return_value=[])
        yield app, key
    finally:
        app.shutdown()


def record(app, key, passed, checks):
    plan = {
        "acceptance": [{"id": code, "criterion": code} for code in ("A1", "A2")],
        "verification": {
            "passed": passed, "summary": "Report", "manualReviewAllowed": True,
            "results": [dict(id=code, status=status, evidence="Checked") for code, status in checks],
        },
    }
    app.store.update_task(key, status="needs_attention", plan_json=json.dumps(plan))
    return plan


@pytest.mark.parametrize("passed,checks", [
    (True, [("A1", "passed"), ("A2", "failed")]),
    (True, [("A1", "unclear")]),
    (True, [("A1", "passed"), ("A2", "passed"), ("A2", "passed")]),
    (False, [("A1", "unclear"), ("A2", "passed"), ("A2", "passed")]),
    (False, [("A1", "unclear"), ("A2", "invalid")]),
    (False, [("A1", "unclear"), ("A3", "passed")]),
    ("True", [("A1", "passed"), ("A2", "passed")]),
    (False, [("A1", "passed"), ("A2", "passed")]),
])
def test_legacy_verification_cannot_authorize_delivery(pending, passed, checks):
    app, key = pending
    record(app, key, passed, checks)
    for task in (app.task_payload(key), app.list_payload()[0]):
        result = task["plan"]["verification"]
        assert result["passed"] is False
        assert result["manualReviewAllowed"] is False
    with pytest.raises(ValueError):
        app.deliver_task(key)
    with pytest.raises(ValueError):
        app.accept_verification(key, "Checked manually")
    app._deliver_integration.assert_not_called()


def test_verifier_stores_checked_decision_before_manual_review(pending, tmp_path):
    app, key = pending
    plan = record(app, key, True, [("A2", "passed"), ("A1", "unclear")])
    app.store.update_task(key, status="verifying")
    app._create_verification_worktree = Mock(return_value=tmp_path)
    app._remove_verification_worktree = Mock()
    app._git = Mock(return_value=SimpleNamespace(stdout="commit"))
    app._run_agent = Mock(return_value=(0, "thread", json.dumps(plan["verification"])))
    app._verify_task(key)
    assert app.store.get_task(key)["plan"]["verification"]["passed"] is False
    assert app.task_payload(key)["plan"]["verification"]["manualReviewAllowed"] is True
    with pytest.raises(ValueError):
        app.deliver_task(key)
    app._deliver_integration.assert_not_called()
    reviewed = app.accept_verification(key, "Checked in browser")["plan"]["verification"]
    assert reviewed["passed"] is True
    assert reviewed["manualReviewAllowed"] is False
    app._deliver_integration.assert_called_once_with(key)


def test_reverification_discards_previous_pass_before_starting(pending, tmp_path):
    app, key = pending
    record(app, key, True, [("A1", "passed"), ("A2", "passed")])
    app.store.update_task(key, integration_worktree=str(tmp_path))
    app._spawn = Mock()
    assert "verification" not in app.verify_task(key)["plan"]
    with pytest.raises(ValueError):
        app.deliver_task(key)
    app._deliver_integration.assert_not_called()


@pytest.mark.parametrize("cancelled,error", [
    (Mock(side_effect=RuntimeError), RuntimeError),
    (lambda: True, AgentRunCancelled),
])
def test_gate_withdraws_waiter_on_cancel_or_callback_error(cancelled, error):
    gate = AgentRunGate(1)
    gate.acquire(lambda: False)
    gate.condition.notify_all = Mock(wraps=gate.condition.notify_all)
    with pytest.raises(error):
        gate.acquire(cancelled)
    gate.condition.notify_all.assert_called_once()
    assert gate.snapshot() == {"active": 1, "queued": 0, "limit": 1}
    gate.release()
    gate.acquire(lambda: False)
    gate.release()
    assert gate.snapshot() == {"active": 0, "queued": 0, "limit": 1}
