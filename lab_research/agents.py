"""Versioned team definitions. Instructions are data, never system permissions."""

from .ledger import check_version, field


# Each role receives a server-selected input and can only return one text artifact.
ROLES = {
    "coordinator": ("课题助理", "汇总课题进展与阻塞，列出下一步。", "推进清单"),
    "literature": ("文献 Agent", "按原文位置整理证据，标注仅有摘要的材料。", "文献表"),
    "experiment": ("实验 Agent", "核对实验运行、缺失评测和失败原因。", "运行核查单"),
    "analysis": ("分析 Agent", "核对配对结果与缺失项，计算描述性统计。", "对照表"),
    "writer": ("写作 Agent", "只根据已确认材料起草结果段，保留局限和出处。", "段落草稿"),
    "reviewer": ("复核 Agent", "对照验收要求，指出遗漏或需要人工核对的内容。", "复核意见"),
}


def seed(ledger):
    if not ledger.db.execute(
        "SELECT 1 FROM research_items WHERE owner=? AND kind='agents' LIMIT 1",
        (ledger.owner,),
    ).fetchone():
        for role, (name, description, _) in reversed(list(ROLES.items())):
            ledger.put("agents", {
                "name": name, "description": description, "role": role, "instructions": "",
                "skills": "", "engine": "builtin", "archived": False,
            }, "")


def save_agent(ledger, path, body):
    previous = None
    if len(path) > 1:
        previous = ledger.get("agents", path[1])
        check_version(previous, body)
    if len(path) == 3 and path[2] in {"archive", "restore"}:
        archived = path[2] == "archive"
        return ledger.put("agents", {"archived": archived},
                          ("归档 " if archived else "恢复 ") + previous["name"], previous=previous)
    if len(path) > 2:
        raise KeyError("未知 Agent 操作。")
    if previous and previous["archived"]:
        raise ValueError("请先恢复 Agent。")
    if body.keys() - {"name", "role", "description", "instructions", "skills", "engine", "version"}:
        raise ValueError("Agent 定义不能修改权限或执行环境。")
    role = field(body, "role")
    engine = field(body, "engine")
    if role not in ROLES or engine not in ("builtin", "model"):
        raise ValueError("未知科研角色或执行方式。")
    name = field(body, "name", 48)
    if any(item["name"].casefold() == name.casefold() and item["id"] != (previous or {}).get("id")
           for item in ledger.all("agents")):
        raise ValueError("已存在同名 Agent，请检查已归档的定义。")
    fields = {
        "name": name, "role": role, "engine": engine, "archived": False,
        "description": field(body, "description", 300),
        "instructions": field(body, "instructions", 4000, False),
        "skills": field(body, "skills", 4000, False),
    }
    return ledger.put("agents", fields, ("更新 " if previous else "创建 ") + name, previous=previous)
