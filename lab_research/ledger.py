"""Owner-scoped revisions. No implicit access to repositories or Git tasks."""

import json
import uuid
from datetime import datetime, timedelta, timezone


SCHEMA = """
CREATE TABLE IF NOT EXISTS research_items (
    owner TEXT NOT NULL,
    kind TEXT NOT NULL,
    id TEXT NOT NULL,
    project TEXT NOT NULL,
    version INTEGER NOT NULL,
    current INTEGER NOT NULL,
    updated TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (owner, kind, id, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS research_latest
ON research_items(owner, kind, id) WHERE current = 1;
CREATE TABLE IF NOT EXISTS research_events (
    seq INTEGER PRIMARY KEY,
    owner TEXT NOT NULL,
    project TEXT NOT NULL,
    kind TEXT NOT NULL,
    item TEXT NOT NULL,
    version INTEGER NOT NULL,
    message TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS research_recent ON research_events(owner, seq DESC);
"""


class Conflict(ValueError):
    """A stale revision or an action that is no longer allowed."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def field(body, key, limit=200, required=True):
    value = body.get(key, "")
    if not isinstance(value, str) or "\x00" in value or len(value) > limit:
        raise ValueError(f"{key} 需要不超过 {limit} 字的文本。")
    if required and not value.strip():
        raise ValueError(f"请填写 {key}。")
    return value.strip()


def check_version(item, body):
    version = body.get("version")
    if type(version) is not int or version != item["version"]:
        raise Conflict("记录已更新，请刷新后核对再操作。")


class Ledger:
    def __init__(self, db, owner):
        if not owner or not isinstance(owner, str):
            raise ValueError("缺少有效的工作区身份。")
        self.db = db
        self.owner = owner

    @staticmethod
    def unpack(row):
        return {**json.loads(row["payload"]), "id": row["id"], "project": row["project"],
                "updated": row["updated"], "version": row["version"]}

    def get(self, kind, item_id):
        row = self.db.execute(
            "SELECT * FROM research_items WHERE owner=? AND kind=? AND id=? AND current=1",
            (self.owner, kind, item_id),
        ).fetchone()
        if not row:
            raise KeyError("记录不存在或已不可访问。")
        return self.unpack(row)

    def all(self, kind, project=None):
        sql = "SELECT * FROM research_items WHERE owner=? AND kind=? AND current=1"
        params = [self.owner, kind]
        if project is not None:
            sql += " AND project=?"
            params.append(project)
        return [self.unpack(row) for row in self.db.execute(
            sql + " ORDER BY updated DESC, rowid DESC", params
        )]

    def put(self, kind, fields, message, *, previous=None, project=""):
        stamp = now()
        version = 1
        item_id = uuid.uuid4().hex
        if previous:
            item_id = previous["id"]
            project = previous["project"]
            version = previous["version"] + 1
            result = self.db.execute(
                "UPDATE research_items SET current=0 WHERE owner=? AND kind=? AND id=? "
                "AND version=? AND current=1", (self.owner, kind, item_id, version - 1)
            )
            if result.rowcount != 1:
                raise Conflict("记录已更新，请刷新后核对再操作。")
        if kind == "projects":
            project = item_id
        data = {**(previous or {}), **fields}
        for key in ("id", "version", "project", "updated"):
            data.pop(key, None)
        self.db.execute(
            "INSERT INTO research_items(owner,kind,id,project,version,current,updated,payload) "
            "VALUES(?,?,?,?,?,1,?,?)",
            (self.owner, kind, item_id, project, version, stamp,
             json.dumps(data, ensure_ascii=False, allow_nan=False)),
        )
        if message:
            self.db.execute(
                "INSERT INTO research_events(owner,project,kind,item,version,message,updated) "
                "VALUES(?,?,?,?,?,?,?)", (self.owner, project, kind, item_id, version, message, stamp)
            )
        return {**data, "id": item_id, "version": version, "project": project, "updated": stamp}

    def events(self):
        # Keep the latest 200 changes for the timeline, plus the whole local reporting
        # week. The browser applies its own time zone and calendar-day boundary.
        cutoff = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
        return [dict(row) for row in self.db.execute(
            "SELECT seq,project,kind,item,version,message,updated FROM research_events "
            "WHERE owner=? AND (updated>=? OR seq IN (SELECT seq FROM research_events "
            "WHERE owner=? ORDER BY seq DESC LIMIT 200)) ORDER BY seq DESC",
            (self.owner, cutoff, self.owner)
        )]

    def code_tasks(self):
        # Expose only summaries, scoped to direct ownership even for hosted administrators.
        sql = "SELECT id,title,status,updated_at FROM tasks"
        params = []
        if self.owner.startswith("user:"):
            sql += " WHERE id IN (SELECT task_id FROM web_task_owners WHERE user_id=?)"
            params.append(self.owner[5:])
        elif self.owner != "local":
            return []
        return [dict(row) for row in self.db.execute(sql + " ORDER BY updated_at DESC", params)]
