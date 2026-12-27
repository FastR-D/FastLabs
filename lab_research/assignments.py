"""Delegation follows the frozen definition; a later edit cannot widen a grant."""

from .agents import ROLES
from .experiments import grouping
from .ledger import Conflict, check_version, field
from .materials import coordinator_inputs, prepare
from .runner import prompt


def selected_agent(ledger, body, model_name):
    agent = ledger.get("agents", field(body, "agent"))
    check_version(agent, {"version": body.get("agentVersion")})
    if agent["archived"]:
        raise Conflict("已归档的 Agent 不能接受新委派。")
    if agent["engine"] == "model" and not model_name:
        raise Conflict("服务端未配置文本模型，请选择本地规则定义。")
    return agent


def selected_reviewer(ledger, body, agent, model_name):
    reviewer = selected_agent(ledger, {
        "agent": body.get("reviewer"), "agentVersion": body.get("reviewerVersion"),
    }, model_name)
    if (reviewer["id"] == agent["id"] or reviewer["role"] != "reviewer"
            or agent["role"] == "reviewer"):
        raise ValueError("请选择单独的复核角色。复核任务不能递归派发。")
    return reviewer


def dependencies(ledger, project, ids):
    if (not isinstance(ids, list) or len(ids) > 20 or
            not all(isinstance(key, str) for key in ids) or len(set(ids)) != len(ids)):
        raise ValueError("前置任务列表无效。")
    rows = [ledger.get("assignments", key) for key in ids]
    if any(row["project"] != project for row in rows):
        raise ValueError("只能引用同一课题的前置任务。")
    return rows


def create(ledger, project, body, model_name=""):
    ledger.get("projects", project)
    agent = selected_agent(ledger, body, model_name)
    # Only existing tasks can be predecessors; this ordering rules out cycles.
    ids = body.get("depends", [])
    parents = dependencies(ledger, project, ids)
    if any(item["status"] == "cancelled" for item in parents):
        raise ValueError("已取消的任务不能作为前置条件。")
    role = agent["role"]
    comparison = None
    if body.get("comparison"):
        row = ledger.get("experiments", field(body, "comparison"))
        if row["project"] != project or role not in {"experiment", "analysis"}:
            raise ValueError("只能选择本课题中适用于该角色的比较组。")
        comparison = {"protocol": row["protocol"], "metric": row["metric"]}
    reviewer = selected_reviewer(ledger, body, agent, model_name) if body.get("reviewer") else None
    if role == "reviewer" and not parents:
        raise ValueError("复核任务需要选择待核对的前置成果。")
    title = field(body, "title", 100)
    ready = all(item["status"] == "accepted" for item in parents)
    return ledger.put("assignments", {
        "title": title, "agent": agent, "depends": ids, "status": "ready" if ready else "waiting",
        "acceptance": field(body, "acceptance", 600), "brief": field(body, "brief", 2000, False),
        "output": ROLES[role][2], "attempt": "", "reason": "", "reviewer": reviewer,
        "comparison": comparison,
    }, f"委派 {agent['name']} · {title}", project=project)


def refresh_dependents(ledger, project):
    jobs = ledger.all("assignments", project)
    approved = {row["id"] for row in jobs if row["status"] == "accepted"}
    for row in jobs:
        if row["status"] == "waiting" and approved.issuperset(row["depends"]):
            ledger.put("assignments", {"status": "ready"}, f"前置成果已齐 · {row['title']}",
                       previous=row)


def dispatch(ledger, item, body, model_name, messages):
    if item["status"] not in {"ready", "returned", "failed"}:
        raise Conflict("该任务当前不能派发，请先检查前置条件。")
    parents = dependencies(ledger, item["project"], item["depends"])
    if any(parent["status"] != "accepted" for parent in parents):
        raise Conflict("需要先确认前置任务的成果。")
    material = prepare(ledger, item, parents)
    use_model = item["agent"]["engine"] == "model"
    if len(material["text"]) > 60000:
        raise Conflict("本轮材料过长，请缩小任务范围。")
    if use_model:
        if not model_name or body.get("allowModel") is not True:
            raise Conflict("需要已配置的文本模型，并明确授权本次发送。")
        messages.extend(prompt(item, material))
    status = "running" if use_model else "review"
    attempt = ledger.put("attempts", {
        "job": item["id"], "agent": item["agent"], "refs": material["refs"],
        "model": model_name if use_model else "", "text": "" if use_model else material["text"],
        "decision": "", "reason": "", "status": status,
    }, "", project=item["project"])
    label = "派发模型" if use_model else "交付" + item["output"]
    return ledger.put("assignments", {"attempt": attempt["id"], "status": status, "reason": ""},
                      f"{label} · {item['title']}", previous=item)


def consult(ledger, item, body, model_name, messages):
    reviewer = item.get("reviewer")
    if item["status"] != "review" or not reviewer:
        raise Conflict("当前委派没有可执行的复核步骤。")
    attempt = ledger.get("attempts", item["attempt"])
    if attempt.get("check", {}).get("text"):
        raise Conflict("当前版本已有复核意见。")
    checklist = [
        f"验收要求 · {item['acceptance']}",
        f"执行者 {item['agent']['name']}，复核者 {reviewer['name']}，两项定义不同。",
        f"输入版本 {len(attempt['refs'])} 项，交付文本 {len(attempt['text'])} 字。",
    ]
    if item["agent"]["role"] in {"experiment", "analysis"}:
        scope = item.get("comparison")
        missing = [r["group"] for r in ledger.all("experiments", item["project"])
                   if not r["confirmed"] and (not scope or grouping(r) == grouping(scope))]
        checklist.append("仍未核对的实验组 · " + "、".join(missing) if missing else "已登记的实验组均已核对。")
    checklist.append("请人工检查交付内容是否逐项满足验收要求。")
    use_model = reviewer["engine"] == "model"
    note = "\n".join(checklist)
    if use_model:
        if not model_name or body.get("allowModel") is not True:
            raise Conflict("需要授权向复核模型单独发送本次交付。")
        review = {**item, "agent": reviewer, "brief": "列出证据、缺口和局限。", "reason": ""}
        messages.extend(prompt(review, {"text": note + "\n待核对的交付：\n" + attempt["text"]}))
        note = ""
    check = {"text": note, "reviewer": reviewer, "model": model_name if use_model else ""}
    ledger.put("attempts", {"status": "checking" if use_model else "review", "check": check}, "",
               previous=attempt)
    label = "请求复核" if use_model else "生成规则复核清单"
    return ledger.put("assignments", {"status": "running" if use_model else "review", "reason": ""},
                      f"{label} · {item['title']}", previous=item)


def decide(ledger, item, action, body):
    if item["status"] != "review":
        raise Conflict("只有待复核的交付物可以通过或退回。")
    reason = field(body, "reason", 800)
    attempt = ledger.get("attempts", item["attempt"])
    if action == "accept" and item.get("reviewer") and not attempt.get("check", {}).get("text"):
        raise Conflict("请先完成指定的复核步骤，再由你确认。")
    if action == "accept" and item["agent"]["role"] == "coordinator":
        # Check the snapshot at approval, without turning observed jobs into
        # dependencies. Approving this very checklist can unlock one of them.
        frozen = {ref for ref in attempt["refs"] if ref.startswith("assignments/")}
        if frozen != coordinator_inputs(ledger, item).keys():
            raise Conflict("课题分工已更新，请退回清单并重新派发。")
    status = "accepted" if action == "accept" else "returned"
    label = "通过" if status == "accepted" else "退回"
    ledger.put("attempts", {"decision": action, "reason": reason, "status": status}, "",
               previous=attempt)
    result = ledger.put("assignments", {"status": status, "reason": reason},
                        f"{label} · {item['title']} · {reason}", previous=item)
    if status == "accepted":
        refresh_dependents(ledger, item["project"])
    return result


def withdraw(ledger, item):
    if not item["attempt"]:
        return
    attempt = ledger.get("attempts", item["attempt"])
    if attempt["status"] in {"running", "review", "checking"}:
        ledger.put("attempts", {"status": "superseded"}, "", previous=attempt)


def adjust(ledger, item, action, body, model_name):
    status = item["status"]
    if status in {"accepted", "cancelled"}:
        raise Conflict("已结束的委派只能查看历史。")
    fields = {}
    if action == "pause":
        if status == "paused":
            raise Conflict("任务已经暂停。")
        if status == "running":
            withdraw(ledger, item)
            status = "ready"
        fields.update(status="paused", beforePause=status)
        label = "暂停"
    elif action == "resume":
        if status != "paused":
            raise Conflict("只能恢复已暂停的委派。")
        fields.update(status=item["beforePause"])
        label = "恢复"
    elif action == "replace-reviewer":
        previous = item.get("reviewer")
        if status != "review" or not previous:
            raise Conflict("只能更换待复核交付的指定复核者。")
        attempt = ledger.get("attempts", item["attempt"])
        if attempt.get("check", {}).get("text"):
            raise Conflict("本次交付已有复核意见，不能更换复核者。")
        reviewer = selected_reviewer(ledger, body, item["agent"], model_name)
        if reviewer == previous:
            raise ValueError("请选择其他复核者或更新的定义版本。")
        fields.update(reviewer=reviewer, reason="")
        label = (f"更换复核者 {previous['name']} v{previous['version']} → "
                 f"{reviewer['name']} v{reviewer['version']}")
    elif action == "reassign":
        agent = selected_agent(ledger, body, model_name)
        if item.get("reviewer") and agent["id"] == item["reviewer"]["id"]:
            raise Conflict("执行者和复核者必须使用不同定义。")
        if agent["role"] != item["agent"]["role"]:
            raise ValueError("只能改派给同一职责的 Agent。")
        withdraw(ledger, item)
        fields.update(agent=agent, attempt="", reason="", status="waiting")
        label = f"改派给 {agent['name']} v{agent['version']}"
    else:
        if any(item["id"] in job["depends"] and job["status"] != "cancelled"
               for job in ledger.all("assignments", item["project"])):
            raise Conflict("请先取消依赖它的下游任务，或选择暂停。")
        withdraw(ledger, item)
        fields.update(status="cancelled")
        label = "取消"
    ledger.put("assignments", fields, f"{label} · {item['title']}", previous=item)
    refresh_dependents(ledger, item["project"])
    return ledger.get("assignments", item["id"])


def act(ledger, item_id, action, body, model_name, messages):
    item = ledger.get("assignments", item_id)
    check_version(item, body)
    if action == "run":
        return dispatch(ledger, item, body, model_name, messages)
    if action == "consult":
        return consult(ledger, item, body, model_name, messages)
    if action in {"accept", "return"}:
        return decide(ledger, item, action, body)
    if action in {"reassign", "replace-reviewer", "pause", "resume", "cancel"}:
        return adjust(ledger, item, action, body, model_name)
    raise KeyError("未知委派操作。")


def invalidate(ledger, project, roles, touched=None):
    """Reopen work that used changed inputs. Old decisions remain in attempt history."""
    rows = ledger.all("assignments", project)
    changed = {row["id"] for row in rows if row["agent"]["role"] in roles
               and row["status"] != "cancelled" and row["attempt"]
               and (not touched or not row.get("comparison") or grouping(row["comparison"]) in touched)}
    while True:
        children = {row["id"] for row in rows if row["status"] != "cancelled"
                    and changed.intersection(row["depends"])}
        if children.issubset(changed):
            break
        changed.update(children)
    for row in rows:
        if row["id"] not in changed:
            continue
        withdraw(ledger, row)
        fields = {"attempt": "", "reason": "依据已变更，请重新派发并复核。"}
        if row["status"] == "paused":
            fields["beforePause"] = "waiting"
        else:
            fields["status"] = "waiting"
        ledger.put("assignments", fields, f"依据变更 · {row['title']}", previous=row)
    refresh_dependents(ledger, project)
