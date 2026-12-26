"""Delegation follows the frozen definition; a later edit cannot widen a grant."""

from .agents import ROLES
from .ledger import Conflict, check_version, field
from .materials import prepare
from .runner import prompt


def selected_agent(ledger, body):
    agent = ledger.get("agents", field(body, "agent"))
    check_version(agent, {"version": body.get("agentVersion")})
    if agent["archived"]:
        raise Conflict("已归档的 Agent 不能接受新委派。")
    return agent


def dependencies(ledger, project, ids):
    if (not isinstance(ids, list) or len(ids) > 20 or
            not all(isinstance(key, str) for key in ids) or len(set(ids)) != len(ids)):
        raise ValueError("前置任务列表无效。")
    rows = [ledger.get("assignments", key) for key in ids]
    if any(row["project"] != project for row in rows):
        raise ValueError("只能引用同一课题的前置任务。")
    return rows


def create(ledger, project, body):
    ledger.get("projects", project)
    agent = selected_agent(ledger, body)
    # Only existing tasks can be predecessors; this ordering rules out cycles.
    ids = body.get("depends", [])
    parents = dependencies(ledger, project, ids)
    if any(item["status"] == "cancelled" for item in parents):
        raise ValueError("已取消的任务不能作为前置条件。")
    role = agent["role"]
    if role == "reviewer" and not parents:
        raise ValueError("复核任务需要选择待核对的前置成果。")
    title = field(body, "title", 100)
    ready = all(item["status"] == "accepted" for item in parents)
    return ledger.put("assignments", {
        "title": title, "agent": agent, "depends": ids, "status": "ready" if ready else "waiting",
        "acceptance": field(body, "acceptance", 600), "brief": field(body, "brief", 2000, False),
        "output": ROLES[role][2], "attempt": "", "reason": "",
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


def decide(ledger, item, action, body):
    if item["status"] != "review":
        raise Conflict("只有待复核的交付物可以通过或退回。")
    reason = field(body, "reason", 800)
    attempt = ledger.get("attempts", item["attempt"])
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
    if attempt["status"] in {"running", "review"}:
        ledger.put("attempts", {"status": "superseded"}, "", previous=attempt)


def adjust(ledger, item, action, body):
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
    elif action == "reassign":
        agent = selected_agent(ledger, body)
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
    if action in {"accept", "return"}:
        return decide(ledger, item, action, body)
    if action in {"reassign", "pause", "resume", "cancel"}:
        return adjust(ledger, item, action, body)
    raise KeyError("未知委派操作。")


def invalidate(ledger, project, roles):
    """Reopen work that used changed inputs. Old decisions remain in attempt history."""
    rows = ledger.all("assignments", project)
    changed = {row["id"] for row in rows if row["agent"]["role"] in roles
               and row["status"] != "cancelled" and row["attempt"]}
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
