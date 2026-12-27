"""A seven-day, write-only capability for the progress of one experiment."""

import hashlib
import re
import secrets
import time
from datetime import datetime, timezone

from . import assignments, experiments
from .ledger import Conflict, Ledger, check_version


SCHEMA = """
CREATE TABLE IF NOT EXISTS research_reporters (
    owner TEXT NOT NULL, experiment TEXT NOT NULL, digest TEXT NOT NULL UNIQUE,
    expires INTEGER NOT NULL, last_seq INTEGER NOT NULL, PRIMARY KEY(owner,experiment)
);
"""


def fingerprint(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def revoke(ledger, item_id):
    ledger.db.execute("DELETE FROM research_reporters WHERE owner=? AND experiment=?",
                      (ledger.owner, item_id))


def issue(ledger, item_id, body):
    row = ledger.get("experiments", item_id)
    check_version(row, body)
    revoke(ledger, item_id)
    if body.get("revoke") is True:
        ledger.put("experiments", {"silenceMinutes": None}, f"撤销进度回传 · {row['group']}", previous=row)
        return {"revoked": True}
    if row["status"] in {"finished", "failed"} or row["confirmed"]:
        raise Conflict("已结束的实验不能签发回传凭据。")
    minutes = body.get("silenceMinutes", 30)
    if type(minutes) is not int or not 1 <= minutes <= 10080:
        raise ValueError("请设置 1 到 10080 分钟的回传提醒间隔。")
    token = secrets.token_urlsafe(32)
    expires = int(time.time()) + 7 * 86400
    ledger.db.execute(
        "INSERT INTO research_reporters(owner,experiment,digest,expires,last_seq) VALUES(?,?,?,?,0)",
        (ledger.owner, item_id, fingerprint(token), expires)
    )
    ledger.put("experiments", {"silenceMinutes": minutes}, f"签发进度回传 · {row['group']}", previous=row)
    return {"token": token, "expires": expires}


def active(ledger, rows):
    now = time.time()
    expires = {r["experiment"]: r["expires"] for r in ledger.db.execute(
        "SELECT experiment, expires FROM research_reporters WHERE owner=?", (ledger.owner,)
    )}
    for row in rows:
        end = expires.get(row["id"])
        if end is None:
            continue
        if end <= now:
            row["attention"] = "expired"
        elif now - datetime.fromisoformat(row["updated"]).timestamp() >= 60 * (row.get("silenceMinutes") or 30):
            row["attention"] = "silent"
    return {key: end for key, end in expires.items() if end > now}


def observe(store, authorization, body, hosted):
    if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", authorization):
        raise PermissionError()
    digest = fingerprint(authorization[7:])
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        grant = db.execute(
            "SELECT * FROM research_reporters WHERE digest=? AND expires>?", (digest, int(time.time()))
        ).fetchone()
        if not grant or hosted != grant["owner"].startswith("user:"):
            raise PermissionError()
        if hosted and not db.execute(
            "SELECT 1 FROM web_users WHERE id=? AND status='active'", (grant["owner"][5:],)
        ).fetchone():
            raise PermissionError()
        if not isinstance(body, dict) or body.keys() - {"seq", "status", "progress", "result"}:
            raise ValueError("回传只允许序号、运行状态、进度和结果。")
        seq = body.get("seq")
        if type(seq) is not int or not 0 < seq < 2**63:
            raise ValueError("请提供递增的正整数序号。")
        if seq <= grant["last_seq"]:
            raise Conflict("重复或过期的观测。")
        ledger = Ledger(db, grant["owner"])
        row = ledger.get("experiments", grant["experiment"])
        if row["confirmed"] or row["status"] in {"finished", "failed"}:
            raise Conflict("运行已封存。")
        if "result" in body and body.get("status") != "finished":
            raise ValueError("请在评测结束时回传最终结果。")
        if body.get("status") not in ("queued", "running", "finished", "failed", "unknown"):
            raise ValueError("请提供新的状态。")
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        sample = {**body, "version": row["version"], "result": body.get("result")}
        updated = experiments.record(ledger, row["project"], sample, row, observed=stamp)
        if updated["status"] in {"finished", "failed"}:
            revoke(ledger, row["id"])
        else:
            db.execute("UPDATE research_reporters SET last_seq=? WHERE digest=?", (seq, digest))
        # Keep every observation for timing and history. Only material changes
        # to the fields a reporter can write supersede existing deliveries.
        if any(updated[key] != row[key] for key in ("status", "progress", "result")):
            assignments.invalidate(ledger, row["project"], {"experiment", "analysis"},
                                   {experiments.grouping(row)})
        return {"received": seq}
