"""Public research workspace behaviors, with the same SQLite store as FastLab."""

import pytest

from server import Store
from lab_research import ResearchWorkspace


@pytest.fixture
def workspace(tmp_path):
    return ResearchWorkspace(Store(tmp_path / "fastlab.db"))


def test_project_can_exist_without_a_repository_and_is_private(workspace):
    created = workspace.change("user-a", "projects", {
        "title": "检索增强", "question": "检索能否改善长文问答？",
    })
    view = workspace.view("user-a")
    assert [project["id"] for project in view["projects"]] == [created["id"]]
    assert view["projects"][0]["question"] == "检索能否改善长文问答？"
    assert view["events"][0]["project"] == created["id"]
    assert workspace.view("user-b")["projects"] == []
    with pytest.raises(KeyError):
        workspace.change("user-b", f"projects/{created['id']}", {
            "version": 1, "title": "其他人", "question": "无权修改",
        })


def test_agent_versions_are_private_with_fixed_role_capabilities(workspace):
    view = workspace.view("local")
    assert {agent["role"] for agent in view["agents"]} == {
        "coordinator", "literature", "experiment", "analysis", "writer", "reviewer",
    }
    body = {"name": "阅读助手", "role": "literature", "description": "核对出处",
            "instructions": "注明原文位置", "engine": "builtin", "skills": "列出局限"}
    with pytest.raises(ValueError):
        workspace.change("local", "agents", {**body, "permissions": ["shell"]})
    agent = workspace.change("local", "agents", body)
    path = f"agents/{agent['id']}"
    edit = {**body, "name": "阅读与引用", "version": 1}
    assert workspace.change("local", path, edit)["version"] == 2
    with pytest.raises(ValueError):
        workspace.change("local", path, edit)
    with pytest.raises(KeyError):
        workspace.change("other", path + "/archive", {"version": 2})
    assert workspace.change("local", path + "/archive", {"version": 2})["archived"]
    assert not workspace.change("local", path + "/restore", {"version": 3})["archived"]


def setup_project(workspace, owner="local"):
    project = workspace.change(owner, "projects", {"title": "RAG", "question": "能否提升 F1？"})
    agents = {a["role"]: a for a in workspace.view(owner)["agents"]}
    return project["id"], agents


def assign(workspace, project, agent, depends=None, owner="local"):
    return workspace.change(owner, f"projects/{project}/assignments", {
        "agent": agent["id"], "agentVersion": agent["version"], "title": "检查材料",
        "acceptance": "逐条列出依据", "depends": depends or [],
    })


def test_assignment_snapshot_and_dependencies_are_bound_to_the_project(workspace):
    project, agents = setup_project(workspace)
    first = assign(workspace, project, agents["coordinator"])
    agent = agents["coordinator"]
    workspace.change("local", f"agents/{agent['id']}/archive", {"version": 1})
    with pytest.raises(ValueError):
        assign(workspace, project, agent)
    second = assign(workspace, project, agents["writer"], [first["id"]])
    assert second["status"] == "waiting"
    with pytest.raises(ValueError):
        workspace.change("local", f"assignments/{second['id']}/run", {"version": 1})
    other = workspace.change("local", "projects", {"title": "外部", "question": "是什么？"})
    with pytest.raises(ValueError):
        assign(workspace, other["id"], agents["writer"], [first["id"]])
    saved = workspace.view("local")["assignments"][-1]
    assert saved["agent"]["name"] == "课题助理" and saved["agent"]["version"] == 1
    assert saved["status"] == "ready"


def detail(workspace, item, owner="local"):
    return next(row for row in workspace.view(owner)["assignments"] if row["id"] == item["id"])


def act(workspace, item, action, **kwargs):
    return workspace.change("local", f"assignments/{item['id']}/{action}",
                            {"version": item["version"], **kwargs})


def test_run_needs_explicit_review_before_unblocking_and_stale_clicks_fail(workspace):
    project, agents = setup_project(workspace)
    job = assign(workspace, project, agents["coordinator"])
    writer = assign(workspace, project, agents["writer"], [job["id"]])
    result = act(workspace, job, "run")
    assert result["status"] == "review"
    with pytest.raises(ValueError):
        act(workspace, job, "run")
    assert detail(workspace, writer)["status"] == "waiting"
    with pytest.raises(ValueError):
        act(workspace, result, "accept", reason="")
    returned = act(workspace, result, "return", reason="分开列出证据和待办")
    resubmitted = act(workspace, returned, "run")
    with pytest.raises(ValueError):
        act(workspace, result, "accept", reason="旧页面")
    act(workspace, resubmitted, "accept", reason="已经核查")
    attempts = workspace.view("local")["attempts"]
    assert [a["decision"] for a in attempts] == ["accept", "return"]
    assert "能否提升 F1？" in attempts[0]["text"]
    assert detail(workspace, writer)["status"] == "ready"


def test_reassign_requires_same_role_and_preserves_returned_attempt(workspace):
    project, agents = setup_project(workspace)
    task = assign(workspace, project, agents["coordinator"])
    other = workspace.change("local", "agents", {"name": "助理 B", "role": "coordinator",
        "description": "候补", "engine": "builtin"})
    submitted = act(workspace, task, "run")
    paused = act(workspace, submitted, "pause")
    with pytest.raises(ValueError):
        act(workspace, paused, "run")
    resumed = act(workspace, paused, "resume")
    assert resumed["status"] == "review"
    with pytest.raises(ValueError):
        act(workspace, resumed, "reassign", agent=agents["writer"]["id"], agentVersion=1)
    after = act(workspace, resumed, "reassign", agent=other["id"], agentVersion=1)
    assert after["status"] == "ready" and after["agent"]["name"] == "助理 B"
    assert workspace.view("local")["attempts"][0]["status"] == "superseded"
    cancelled = act(workspace, after, "cancel")
    assert cancelled["status"] == "cancelled"
    with pytest.raises(ValueError):
        act(workspace, cancelled, "run")


def test_coordinator_checks_frozen_task_versions_without_cascading(workspace):
    from lab_research import Conflict

    project, agents = setup_project(workspace)
    summary = assign(workspace, project, agents["coordinator"])
    step = assign(workspace, project, agents["literature"])
    followup = assign(workspace, project, agents["coordinator"], [summary["id"]])
    submitted = act(workspace, summary, "run")
    attempt = workspace.view("local")["attempts"][0]
    ref = f"assignments/{step['id']}@1"
    assert ref in attempt["refs"]
    assert not any(summary["id"] in key for key in attempt["refs"])
    act(workspace, step, "pause")
    assert workspace.revision("local", ref)["status"] == "ready"
    with pytest.raises(Conflict, match="退回"):
        act(workspace, submitted, "accept", reason="清单已过期")
    returned = act(workspace, submitted, "return", reason="重新检查任务状态")
    fresh = act(workspace, returned, "run")
    act(workspace, fresh, "accept", reason="状态最新")
    # Accepting the summary unlocks its own downstream task, without withdrawing itself.
    assert detail(workspace, followup)["status"] == "ready"
    assert detail(workspace, summary)["status"] == "accepted"


def test_observation_heartbeat_preserves_decisions_but_progress_reopens_work(workspace):
    from lab_research.reporters import observe

    project, agents = setup_project(workspace)
    pair = register(workspace, project, status="running", result=None)
    grant = workspace.change("local", f"experiments/{pair['id']}/reporter", {"version": 1})
    auth = "Bearer " + grant["token"]
    observe(workspace.store, auth, {"seq": 1, "status": "running", "progress": "epoch 1"}, False)

    def approved(role, depends=None):
        job = assign(workspace, project, agents[role], depends)
        return act(workspace, act(workspace, job, "run"), "accept", reason="已核对")

    checked = approved("experiment")
    review = approved("reviewer", [checked["id"]])
    for seq, fields in [(2, {"progress": "epoch 1"}), (3, {})]:
        observe(workspace.store, auth, {"seq": seq, "status": "running", **fields}, False)
        assert detail(workspace, checked) == checked
        assert detail(workspace, review) == review
    assert workspace.view("local")["experiments"][0]["version"] == 5
    observe(workspace.store, auth, {"seq": 4, "status": "running", "progress": "epoch 2"}, False)
    assert detail(workspace, checked)["status"] == "ready"
    assert detail(workspace, review)["status"] == "waiting"


def register(workspace, project, group="S1", **extra):
    return workspace.change("local", f"projects/{project}/experiments", {
        "group": group, "protocol": "eval v1", "metric": "F1 (%)", "source": "vps/log",
        "baseline": "71.4", "result": "72.2", "status": "finished", **extra,
    })


def confirm(workspace, row):
    return workspace.change("local", f"experiments/{row['id']}/confirm", {"version": row["version"]})


def test_comparison_keeps_the_denominator_and_never_substitutes_a_missing_cell(workspace):
    project, agents = setup_project(workspace)
    confirm(workspace, register(workspace, project))
    confirm(workspace, register(workspace, project, "S2", baseline=71.9, result=72.5))
    missing = register(workspace, project, "S3", baseline=71.6, result="")
    with pytest.raises(ValueError):
        confirm(workspace, missing)
    with pytest.raises(ValueError):
        register(workspace, project, "S3")
    with pytest.raises(ValueError):
        register(workspace, project, "S4", result="NaN")
    comparison = workspace.view("local")["comparisons"][0]
    assert (comparison["confirmed"], comparison["total"], comparison["mean"]) == (2, 3, None)
    job = assign(workspace, project, agents["analysis"])
    with pytest.raises(ValueError):
        act(workspace, job, "run")
    filled = workspace.change("local", f"experiments/{missing['id']}", {
        "version": 1, "result": "70.7", "status": "finished", "source": "vps/rerun",
    })
    confirm(workspace, filled)
    assert workspace.view("local")["comparisons"][0]["mean"] == "0.17"
    submitted = act(workspace, job, "run")
    assert submitted["status"] == "review"
    assert "0.17" in workspace.view("local")["attempts"][0]["text"]


def test_averaging_small_paired_differences_keeps_their_sign(workspace):
    from decimal import Decimal

    project, agents = setup_project(workspace)
    for index, result in enumerate(["-1e-12", "0", "0", "0"]):
        confirm(workspace, register(workspace, project, str(index), baseline="0", result=result))
        if index == 1:
            pair = workspace.view("local")["comparisons"][0]
            assert Decimal(pair["median"]) == Decimal("-5e-13")
    summary = workspace.view("local")["comparisons"][0]
    assert summary["negative"] == 1 and summary["positive"] == 0
    assert Decimal(summary["mean"]) == Decimal("-2.5e-13")
    assert summary["median"] == "0.00"
    act(workspace, assign(workspace, project, agents["analysis"]), "run")
    assert "平均差 -0.00000000000025" in workspace.view("local")["attempts"][0]["text"]


def test_source_correction_reopens_analysis_and_blocks_its_writing_only(workspace):
    project, agents = setup_project(workspace)
    pair = confirm(workspace, register(workspace, project))
    analysis = assign(workspace, project, agents["analysis"])
    writer = assign(workspace, project, agents["writer"], [analysis["id"]])
    for row in (analysis, writer):
        act(workspace, act(workspace, detail(workspace, row), "run"), "accept", reason="核实")
    unrelated = assign(workspace, project, agents["coordinator"])
    workspace.change("local", f"experiments/{pair['id']}", {
        "version": pair["version"], "status": "finished", "result": "0",
    })
    assert detail(workspace, analysis)["status"] == "ready"
    assert detail(workspace, writer)["status"] == "waiting"
    assert detail(workspace, unrelated)["version"] == unrelated["version"]
    assert workspace.view("local")["attempts"][0]["status"] == "accepted"
    assert not workspace.view("local")["experiments"][0]["confirmed"]


def test_writer_uses_verified_sources_only_and_reviewer_cannot_approve(workspace):
    project, agents = setup_project(workspace)
    path = f"projects/{project}/sources"
    body = {"title": "A study", "link": "https://example.org/paper", "locator": "p.6",
            "finding": "Only studied long texts."}
    with pytest.raises(ValueError):
        workspace.change("local", path, {**body, "link": "javascript:alert(1)"})
    source = workspace.change("local", path, body)
    writer = assign(workspace, project, agents["writer"])
    with pytest.raises(ValueError):
        act(workspace, writer, "run")
    workspace.change("local", f"sources/{source['id']}/confirm", {"version": 1})
    workspace.change("local", path, {**body, "title": "Unverified", "finding": "Do not use."})
    delivered = act(workspace, writer, "run")
    text = workspace.view("local")["attempts"][0]["text"]
    assert "p.6" in text and "Do not use." not in text
    review = assign(workspace, project, agents["reviewer"], [writer["id"]])
    assert review["status"] == "waiting"
    act(workspace, delivered, "accept", reason="核对原文")
    advice = act(workspace, detail(workspace, review), "run")
    assert advice["status"] == "review"


def test_reassigned_model_never_publishes_a_late_result(tmp_path):
    from server import AgentRunGate

    turns = []
    sent = []

    def model(messages):
        sent.append(messages)
        current = detail(lab, job)
        act(lab, current, "reassign", agent=agents["coordinator"]["id"], agentVersion=1)
        return "old message"

    lab = ResearchWorkspace(Store(tmp_path / "test.db"), model=model, model_name="fake",
                            spawn=lambda target, *args: turns.append((target, args)) or True,
                            gate=AgentRunGate(), shutdown=lambda: False)
    project, agents = setup_project(lab)
    custom = lab.change("local", "agents", {"role": "coordinator", "name": "主控",
        "engine": "model", "instructions": "逐项排序", "description": "提取阻塞", "skills": "选三项"})
    job = assign(lab, project, custom)
    with pytest.raises(ValueError):
        act(lab, job, "run")
    running = act(lab, job, "run", allowModel=True)
    assert running["status"] == "running"
    with pytest.raises(ValueError):
        act(lab, job, "run", allowModel=True)
    assert len(turns) == 1
    fn, args = turns.pop()
    fn(*args)
    assert "逐项排序" in str(sent) and "选三项" in str(sent)
    assert detail(lab, job)["status"] == "ready"
    assert "old message" not in str(lab.view("local"))


def test_csv_import_is_atomic_scoped_and_keeps_missing_cells(workspace):
    project, _ = setup_project(workspace)
    path = f"projects/{project}/import"
    data = "protocol,metric,group,baseline,result,status,source\nv1,F1,S1,0,0,finished,file1\n"
    with pytest.raises(ValueError):
        workspace.change("local", path, {"csv": data + "v1,F1,S2,bad,,running,file2"})
    assert not workspace.view("local")["experiments"]
    result = workspace.change("local", path, {"csv": data + 'v1,F1,S2,1,,running,"file,2"'})
    assert result["count"] == 2
    comparison = workspace.view("local")["comparisons"][0]
    assert comparison["total"] == 2 and comparison["confirmed"] == 0


def test_reviewer_snapshot_is_required_before_human_acceptance(workspace):
    project, agents = setup_project(workspace)
    agent = agents["coordinator"]
    path = f"projects/{project}/assignments"
    body = {"title": "Review scope", "agent": agent["id"], "agentVersion": 1,
            "acceptance": "核对本轮范围", "reviewerVersion": 1}
    with pytest.raises(ValueError):
        workspace.change("local", path, {**body, "reviewer": agent["id"]})
    reviewer = agents["reviewer"]
    job = workspace.change("local", path, {**body, "reviewer": reviewer["id"]})
    result = act(workspace, job, "run")
    with pytest.raises(ValueError):
        act(workspace, result, "accept", reason="试图跳过复核")
    checked = act(workspace, result, "consult")
    assert checked["status"] == "review"
    attempt = workspace.view("local")["attempts"][0]
    assert attempt["check"]["reviewer"]["id"] == reviewer["id"]
    assert "核对本轮范围" in attempt["check"]["text"] and not attempt["decision"]
    with pytest.raises(ValueError):
        act(workspace, checked, "consult")
    accepted = act(workspace, checked, "accept", reason="我已核对")
    assert accepted["status"] == "accepted"


def test_unconfigured_model_cannot_take_a_new_assignment_or_review(workspace):
    project, agents = setup_project(workspace)
    executor, reviewer = [workspace.change("local", "agents", {
        "name": role, "role": role, "description": "测试", "engine": "model",
    }) for role in ("coordinator", "reviewer")]
    with pytest.raises(ValueError):
        assign(workspace, project, executor)
    with pytest.raises(ValueError):
        workspace.change("local", f"projects/{project}/assignments", {
            "title": "复核", "acceptance": "核对", "agent": agents["coordinator"]["id"],
            "agentVersion": 1, "reviewer": reviewer["id"], "reviewerVersion": 1,
        })


def test_replace_unavailable_reviewer_keeps_delivery_and_required_check(tmp_path):
    from server import AgentRunGate

    store = Store(tmp_path / "review.db")
    lab = ResearchWorkspace(store, model=lambda _: "unused", model_name="demo",
                            gate=AgentRunGate(), spawn=lambda *_: True, shutdown=lambda: False)
    project, agents = setup_project(lab)
    reviewer = lab.change("local", "agents", {"name": "复核备选", "role": "reviewer",
                                              "description": "核对", "engine": "model"})
    job = lab.change("local", f"projects/{project}/assignments", {
        "title": "交付", "acceptance": "列出阻塞", "agent": agents["coordinator"]["id"],
        "agentVersion": 1, "reviewer": reviewer["id"], "reviewerVersion": 1,
    })
    result = act(lab, job, "run")
    checking = act(lab, result, "consult", allowModel=True)
    recovered = ResearchWorkspace(store)
    pending = detail(recovered, job)
    assert pending["status"] == "review"

    def replace(item, candidate):
        return act(recovered, item, "replace-reviewer", reviewer=candidate["id"], reviewerVersion=1)

    for invalid in (agents["coordinator"], agents["writer"], reviewer):
        with pytest.raises(ValueError):
            replace(pending, invalid)
    changed = replace(pending, agents["reviewer"])
    assert changed["attempt"] == result["attempt"] and changed["status"] == "review"
    with pytest.raises(ValueError):
        act(recovered, changed, "accept", reason="不得跳过新复核")
    lab.runner.publish("local", checking, "过时的意见", "")
    checked = act(recovered, changed, "consult")
    with pytest.raises(ValueError):
        replace(checked, agents["reviewer"])
    act(recovered, checked, "accept", reason="已核对")
    attempts = recovered.view("local")["attempts"]
    assert len(attempts) == 1 and attempts[0]["check"]["reviewer"] == agents["reviewer"]
    assert recovered.revision("local", f"assignments/{job['id']}@1")["reviewer"] == reviewer


def test_parallel_comparisons_can_be_analyzed_and_invalidated_separately(workspace):
    project, agents = setup_project(workspace)
    pair = confirm(workspace, register(workspace, project))
    extra = register(workspace, project, protocol="different split", status="running", result=None)
    agent = agents["analysis"]
    job = workspace.change("local", f"projects/{project}/assignments", {
        "title": "One comparison", "acceptance": "Only eval v1",
        "agent": agent["id"], "agentVersion": 1, "comparison": pair["id"],
    })
    submitted = act(workspace, job, "run")
    assert "different split" not in workspace.view("local")["attempts"][0]["text"]
    workspace.change("local", f"experiments/{extra['id']}", {"version": 1, "progress": "epoch 2"})
    assert detail(workspace, submitted)["status"] == "review"
    register(workspace, project, "S2")
    assert detail(workspace, submitted)["status"] == "ready"


def test_two_concurrent_dispatch_clicks_produce_one_delivery(workspace):
    from concurrent.futures import ThreadPoolExecutor

    project, agents = setup_project(workspace)
    job = assign(workspace, project, agents["coordinator"])

    def click():
        try:
            return act(workspace, job, "run")["status"]
        except ValueError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: click(), range(2))) == ["conflict", "review"]
    assert len(workspace.view("local")["attempts"]) == 1


def test_restart_leaves_in_flight_work_failed_without_resending(tmp_path):
    from server import AgentRunGate

    store = Store(tmp_path / "interruption.db")
    lab = ResearchWorkspace(store, model=lambda _: "unused", model_name="offline",
                            gate=AgentRunGate(), spawn=lambda *_: True, shutdown=lambda: False)
    project, _ = setup_project(lab)
    agent = lab.change("local", "agents", {"name": "模型助手", "role": "coordinator",
                                         "description": "汇总本轮进展", "engine": "model"})
    job = assign(lab, project, agent)
    assert act(lab, job, "run", allowModel=True)["status"] == "running"
    recovered = ResearchWorkspace(store)
    assert detail(recovered, job)["status"] == "failed"
    assert "重启" in detail(recovered, job)["reason"]
    assert len(recovered.view("local")["attempts"]) == 1


def test_revision_links_open_the_frozen_version_not_the_latest(workspace):
    project, agents = setup_project(workspace)
    first = register(workspace, project)
    job = assign(workspace, project, agents["experiment"])
    act(workspace, job, "run")
    ref = workspace.view("local")["attempts"][0]["refs"][1]
    workspace.change("local", f"experiments/{first['id']}", {"version": 1, "result": "45.0"})
    assert workspace.revision("local", ref)["result"] == "72.2"
    with pytest.raises(KeyError):
        workspace.revision("user-b", ref)
    with pytest.raises(KeyError):
        workspace.revision("local", "reporters/" + first["id"] + "@1")



def test_weekly_activity_includes_early_decisions_after_large_imports(workspace):
    project, _ = setup_project(workspace)
    data = "protocol,metric,group,baseline,result,status,source\n" + "".join(
        f"v1,F1,S{i},0,1,finished,test\n" for i in range(210)
    )
    workspace.change("other", "projects", {"title": "Private", "question": "Q"})
    workspace.change("local", f"projects/{project}/import", {"csv": data})
    events = workspace.view("local")["events"]
    assert len(events) == 211 and events[-1]["message"] == "建立课题 · RAG"
    assert all(event["project"] == project for event in events)


def test_silent_reporter_flags_attention_without_inventing_a_failure(workspace, monkeypatch):
    from datetime import datetime, timezone
    from lab_research import reporters

    project, _ = setup_project(workspace)
    row = register(workspace, project, status="running", result=None)
    path = f"experiments/{row['id']}/reporter"
    with pytest.raises(ValueError):
        workspace.change("local", path, {"version": 1, "silenceMinutes": -1})
    grant = workspace.change("local", path, {"version": 1, "silenceMinutes": 15})
    auth = "Bearer " + grant["token"]
    start = datetime.now(timezone.utc).timestamp()

    def latest():
        return workspace.view("local")["experiments"][0]

    assert not latest().get("attention")
    monkeypatch.setattr(reporters.time, "time", lambda: start + 16 * 60)
    assert latest()["attention"] == "silent" and latest()["status"] == "running"
    monkeypatch.setattr(reporters.time, "time", lambda: start)
    for seq in (1, 2):
        reporters.observe(workspace.store, auth, {"seq": seq, "status": "running",
                                                "progress": f"epoch {seq}"}, False)
    current = latest()
    assert not current.get("attention") and current["progress"] == "epoch 2"
    assert current["version"] == 4
    assert len(workspace.view("local")["events"]) <= 4
    monkeypatch.setattr(reporters.time, "time", lambda: grant["expires"] + 1)
    assert latest()["attention"] == "expired"
    assert workspace.view("local")["reporters"] == {}
    workspace.change("local", path, {"version": 4, "revoke": True})
    assert not latest().get("attention")



def test_research_model_config_is_read_once_without_passing_keys_to_workers(tmp_path, monkeypatch):
    import os
    from server import FastLab, load_local_env

    for key in ("FASTLAB_RESEARCH_MODEL_URL", "FASTLAB_RESEARCH_MODEL", "FASTLAB_RESEARCH_MODEL_KEY"):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    monkeypatch.setenv("FASTLAB_PUBLIC_URL", "")
    monkeypatch.setenv("FEISHU_APP_ID", "")
    config = tmp_path / "fastlab.env"
    config.write_text("FASTLAB_RESEARCH_MODEL_URL=https://example.test/v1/chat/completions\n"
                      "FASTLAB_RESEARCH_MODEL=demo\nFASTLAB_RESEARCH_MODEL_KEY=example-only\n")
    assert len(load_local_env(config)) == 3
    app = FastLab(data_dir=tmp_path, codex_bin="missing-codex", claude_bin="missing-claude")
    try:
        view = app.research.view("local")
        assert view["model"] == "demo" and "example-only" not in str(view)
        assert "FASTLAB_RESEARCH_MODEL_KEY" not in os.environ
    finally:
        app.shutdown()



def test_editing_an_unverified_candidate_does_not_retract_an_unrelated_draft(workspace):
    project, agents = setup_project(workspace)
    confirm(workspace, register(workspace, project))
    analysis = assign(workspace, project, agents["analysis"])
    act(workspace, act(workspace, analysis, "run"), "accept", reason="verified")
    writer = assign(workspace, project, agents["writer"], [analysis["id"]])
    draft = act(workspace, act(workspace, writer, "run"), "accept", reason="verified")
    fields = {"title": "New study", "link": "https://example.org/paper",
              "locator": "Table 1", "finding": "Not yet checked"}
    source = workspace.change("local", f"projects/{project}/sources", fields)
    path = f"sources/{source['id']}"
    workspace.change("local", path, {**fields, "finding": "Review later", "version": 1})
    assert detail(workspace, draft)["status"] == "accepted"
    workspace.change("local", path + "/confirm", {"version": 2})
    assert detail(workspace, draft)["status"] == "ready"
    renewed = act(workspace, detail(workspace, draft), "run")
    assert "Review later" in workspace.view("local")["attempts"][0]["text"]
    workspace.change("local", path, {**fields, "version": 3})
    assert detail(workspace, renewed)["status"] == "ready"
