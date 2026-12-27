"""Role-specific input selection for deterministic reports and optional text models."""

from .experiments import STATES, compare, grouping, summary
from .ledger import Conflict


def coordinator_inputs(ledger, item):
    return {f"assignments/{job['id']}@{job['version']}": job
            for job in ledger.all("assignments", item["project"]) if job["id"] != item["id"]}


def prepare(ledger, item, parents):
    project_id = item["project"]
    project = ledger.get("projects", project_id)
    role = item["agent"]["role"]
    context = [project["question"]]
    refs = [f"projects/{project_id}@{project['version']}"]
    if role in {"literature", "writer"}:
        sources = ledger.all("sources", project_id)
        if role == "writer":
            sources = [source for source in sources if source["confirmed"]]
            if not sources and not any(parent["agent"]["role"] == "analysis" for parent in parents):
                raise Conflict("请核对原文，或选择已通过的分析表作为前置成果。")
            context.append("结果段草稿 · 根据已确认材料整理，引用前仍需复核。")
        elif not sources:
            raise Conflict("请先添加文献候选。")
        for source in sources:
            refs.append(f"sources/{source['id']}@{source['version']}")
            state = "已核对" if source["confirmed"] else "候选，尚未核对"
            context.append(f"《{source['title']}》· {source['locator'] or '未定位'} · {state}\n"
                           f"{source['finding']}\n{source['link']}")
    if role == "reviewer":
        context.append("复核清单 · 逐项核对来源、比较范围、遗漏和局限。由课题所有者决定是否采纳。")
    if role in {"experiment", "analysis"}:
        rows = ledger.all("experiments", project_id)
        if item.get("comparison"):
            rows = [row for row in rows if grouping(row) == grouping(item["comparison"])]
        if not rows:
            raise Conflict("请先登记实验。")
        if role == "analysis" and not all(row["confirmed"] for row in rows):
            raise Conflict("仍有未核对或缺失的配对结果，尚不能派发正式分析。")
        for row in rows:
            refs.append(f"experiments/{row['id']}@{row['version']}")
            baseline = row["baseline"] or "缺失"
            result = row["result"] or "缺失"
            context.append(f"{row['protocol']} · {row['group']} · {row['metric']} · "
                           f"{STATES[row['status']]} · 基线 {baseline} · 实验值 {result} · "
                           f"{row['source']} {row['progress']}")
        context.extend(summary(group) for group in compare(rows))
        context.append("仅为配对描述，未做显著性检验。")
        # Predecessors gate dispatch only. Their text may contain unverified
        # sources or results from outside this assignment's comparison.
        return {"text": "\n\n".join(context), "refs": refs}
    if role == "coordinator":
        others = coordinator_inputs(ledger, item)
        refs.extend(others)
        context.extend(f"· {job['title']} · {job['agent']['name']} · {job['status']}"
                       for job in others.values())
        if not others:
            context.append("还没有其他委派。下一步可登记实验或关联原文。")
    for parent in parents:
        if role == "writer" and parent["agent"]["role"] != "analysis":
            continue
        attempt = ledger.get("attempts", parent["attempt"])
        refs.append(f"attempts/{attempt['id']}@{attempt['version']}")
        if role == "reviewer":
            context.append(f"验收要求 · {parent['acceptance']}")
        context.append(f"已确认交付 · {parent['title']}\n{attempt['text']}")
    return {"text": "\n\n".join(context), "refs": refs}
