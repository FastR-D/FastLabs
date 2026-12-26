"""Accepted predecessors unlock work without extending its evidence scope."""

import pytest

from test_research import act, assign, confirm, register, setup_project
from lab_research import ResearchWorkspace
from server import Store


@pytest.mark.parametrize("role", ["experiment", "analysis"])
def test_scoped_work_does_not_republish_unverified_parent_material(tmp_path, role):
    lab = ResearchWorkspace(Store(tmp_path / "scope.db"))
    project, agents = setup_project(lab)
    pair = confirm(lab, register(lab, project, protocol="selected split"))
    register(lab, project, protocol="unverified split", result="92")
    lab.change("local", f"projects/{project}/sources", {
        "title": "Candidate", "link": "https://example.test/paper", "finding": "unverified finding",
    })
    parents = [assign(lab, project, agents[key]) for key in ("experiment", "literature")]
    job = lab.change("local", f"projects/{project}/assignments", {
        "title": "Scoped work", "acceptance": "Only selected split",
        "agent": agents[role]["id"], "agentVersion": 1, "comparison": pair["id"],
        "depends": [parent["id"] for parent in parents],
    })
    assert job["status"] == "waiting"
    for parent in parents:
        act(lab, act(lab, parent, "run"), "accept", reason="Reviewed inventory")
    ready = next(row for row in lab.view("local")["assignments"] if row["id"] == job["id"])
    assert ready["status"] == "ready"
    result = act(lab, ready, "run")
    text = lab.view("local")["attempts"][0]["text"]
    assert "selected split" in text
    assert "unverified split" not in text and "unverified finding" not in text
    if role == "analysis":
        act(lab, result, "accept", reason="Checked selected split")
        writer = assign(lab, project, agents["writer"], [job["id"]])
        act(lab, writer, "run")
        draft = lab.view("local")["attempts"][0]["text"]
        assert "selected split" in draft
        assert "unverified split" not in draft and "unverified finding" not in draft
