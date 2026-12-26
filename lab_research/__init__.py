"""Personal research workspace for FastLab. All writes use the authenticated owner."""

import re

from . import assignments, experiments, reporters, sources
from .agents import ROLES, save_agent, seed
from .ledger import SCHEMA, Conflict, Ledger, check_version, field
from .runner import Runner


class ResearchWorkspace:
    def __init__(self, store, *, model=None, model_name="", spawn=None, gate=None, shutdown=None):
        self.store = store
        self.model_name = model_name if model and spawn and gate and shutdown else ""
        self.runner = Runner(store, model, gate, spawn, shutdown)
        with store.connect() as db:
            db.executescript(SCHEMA + reporters.SCHEMA)
        self.runner.recover()

    def revision(self, owner, ref):
        match = re.fullmatch(
            r"(agents|assignments|attempts|projects|experiments|sources)/([a-f0-9]{32})@([1-9][0-9]{0,9})",
            ref,
        )
        if not match:
            raise KeyError("版本引用无效。")
        with self.store.connect() as db:
            ledger = Ledger(db, owner)
            row = db.execute(
                "SELECT * FROM research_items WHERE owner=? AND kind=? AND id=? AND version=?",
                (ledger.owner, *match.groups())
            ).fetchone()
            if not row:
                raise KeyError("找不到该版本。")
            return ledger.unpack(row)

    def view(self, owner):
        with self.store.connect() as db:
            db.execute("BEGIN")
            ledger = Ledger(db, owner)
            if not ledger.all("agents"):
                db.rollback()
                db.execute("BEGIN IMMEDIATE")
                seed(ledger)
            rows = ledger.all("experiments")
            for row in rows:
                row["difference"] = experiments.difference(row)
            return {"projects": ledger.all("projects"), "events": ledger.events(),
                    "codeTasks": ledger.code_tasks(),
                    "experiments": rows, "comparisons": experiments.compare(rows),
                    "reporters": reporters.active(ledger, rows),
                    "sources": ledger.all("sources"),
                    "agents": ledger.all("agents"), "roles": ROLES,
                    "model": self.model_name,
                    "assignments": ledger.all("assignments"), "attempts": ledger.all("attempts")}

    def change(self, owner, path, body):
        messages = []
        result = self._change(owner, path, body, messages)
        if messages:
            self.runner.submit(owner, result, messages)
            with self.store.connect() as db:
                return Ledger(db, owner).get("assignments", result["id"])
        return result

    def _change(self, owner, path, body, messages):
        if not isinstance(body, dict):
            raise ValueError("请求需要 JSON 对象。")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            ledger = Ledger(db, owner)
            seed(ledger)
            parts = path.split("/")
            if parts[0] == "agents":
                return save_agent(ledger, parts, body)
            if len(parts) == 3 and parts[0] == "projects" and parts[2] == "sources":
                ledger.get("projects", parts[1])
                row = sources.save(ledger, parts[1], body)
                assignments.invalidate(ledger, row["project"], {"literature"})
                return row
            if len(parts) >= 2 and parts[0] == "sources":
                previous = ledger.get("sources", parts[1])
                row = sources.edit(ledger, parts, body)
                roles = {"literature"}
                if previous["confirmed"] or row["confirmed"]:
                    roles.add("writer")
                assignments.invalidate(ledger, row["project"], roles)
                return row
            if len(parts) == 3 and parts[0] == "projects" and parts[2] == "import":
                ledger.get("projects", parts[1])
                count, touched = experiments.import_csv(ledger, parts[1], body)
                assignments.invalidate(ledger, parts[1], {"experiment", "analysis"}, touched)
                return {"count": count}
            if len(parts) == 3 and parts[0] == "projects" and parts[2] == "experiments":
                ledger.get("projects", parts[1])
                row = experiments.record(ledger, parts[1], body)
                assignments.invalidate(ledger, row["project"], {"experiment", "analysis"},
                                       {experiments.grouping(row)})
                return row
            if len(parts) == 3 and parts[0] == "experiments" and parts[2] == "reporter":
                return reporters.issue(ledger, parts[1], body)
            if len(parts) >= 2 and parts[0] == "experiments":
                row = experiments.edit(ledger, parts, body)
                reporters.revoke(ledger, row["id"])
                assignments.invalidate(ledger, row["project"], {"experiment", "analysis"},
                                       {experiments.grouping(row)})
                return row
            if len(parts) == 3 and parts[0] == "projects" and parts[2] == "assignments":
                return assignments.create(ledger, parts[1], body, self.model_name)
            if len(parts) == 3 and parts[0] == "assignments":
                return assignments.act(ledger, parts[1], parts[2], body, self.model_name, messages)
            if parts[0] == "projects" and len(parts) <= 2:
                previous = None
                if len(parts) == 2:
                    previous = ledger.get("projects", parts[1])
                    check_version(previous, body)
                title = field(body, "title", 80)
                question = field(body, "question", 800)
                task_ids = body.get("taskIds", (previous or {}).get("taskIds", []))
                if (not isinstance(task_ids, list) or len(task_ids) > 50
                        or not all(isinstance(task_id, str) for task_id in task_ids)):
                    raise ValueError("请最多关联 50 个当前账号的代码任务。")
                if task_ids and not set(task_ids).issubset(task["id"] for task in ledger.code_tasks()):
                    raise KeyError("关联的代码任务不可用。")
                if previous and question != previous["question"]:
                    assignments.invalidate(ledger, previous["id"], ROLES)
                return ledger.put("projects", {"title": title, "question": question,
                                               "taskIds": list(dict.fromkeys(task_ids))},
                                  ("更新课题 · " if previous else "建立课题 · ") + title,
                                  previous=previous)
            raise KeyError("未知科研操作。")
