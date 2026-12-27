"""Paired results keep planned rows and frozen comparison keys, even after a failure."""

import csv
import io
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from statistics import median

from .ledger import Conflict, check_version, field


STATES = {"queued": "排队中", "running": "运行中", "finished": "已结束",
          "failed": "失败", "unknown": "待确认"}
IDENTITY = ("protocol", "metric", "group")
CSV_FIELDS = ["protocol", "metric", "group", "baseline", "result", "status", "source"]


def number(value):
    if value in (None, ""):
        return None
    text = str(value).strip()
    if not re.fullmatch(r"[+-]?(?:[0-9]{1,12}(?:\.[0-9]{1,12})?"
                        r"|[0-9]{1,24}(?:\.[0-9]{1,23})?[eE][+-]?[0-9]{1,3})", text):
        raise ValueError("实验数值应为有限小数，缺失请留空。")
    decimal = Decimal(text)
    # Check the expanded integer and fractional widths before formatting.
    if decimal.adjusted() >= 12 or decimal.as_tuple().exponent < -12:
        raise ValueError("实验数值的整数和小数部分各最多 12 位。")
    return format(decimal, "f")


def fixed(value):
    # Preserve small non-zero effects instead of rounding every metric to two places.
    digits = max(2, min(12, -value.adjusted() + 1)) if value else 2
    return format(round_decimal(value, digits), "f")


def round_decimal(value, digits):
    return value.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def grouping(row):
    return row["protocol"], row["metric"]


def compare(rows):
    sets = defaultdict(list)
    for row in rows:
        sets[(row["project"], row["protocol"], row["metric"])].append(row)
    results = []
    for (project, protocol, metric), group in sets.items():
        diffs = [Decimal(r["result"]) - Decimal(r["baseline"]) for r in group if r["confirmed"]]
        complete = len(diffs) == len(group)
        results.append({
            "project": project, "protocol": protocol, "metric": metric, "total": len(group),
            "sample": group[0]["id"],
            "confirmed": len(diffs), "positive": sum(d > 0 for d in diffs),
            "negative": sum(d < 0 for d in diffs),
            "mean": fixed(sum(diffs) / len(diffs)) if complete else None,
            "median": fixed(median(diffs)) if complete else None,
        })
    return results


def difference(row):
    if row["baseline"] is None or row["result"] is None or row["status"] != "finished":
        return None
    return format(Decimal(row["result"]) - Decimal(row["baseline"]), "+f")


def summary(group):
    label = f"{group['protocol']} · {group['metric']} · 已核对 {group['confirmed']}/{group['total']}"
    if group["mean"] is None:
        return label + "，暂不汇总差值。"
    return (f"{label}。实验值减基线，平均差 {group['mean']}，中位差 {group['median']}，"
            f"{group['positive']} 组上升，{group['negative']} 组下降。")


def import_csv(ledger, project, body):
    source = field(body, "csv", 500000).lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(source, newline=""), strict=True)
    keys = {tuple(row[key] for key in IDENTITY) for row in ledger.all("experiments", project)}
    count = 0
    touched = set()
    try:
        if reader.fieldnames != CSV_FIELDS:
            raise ValueError("CSV 首行必须为 " + ",".join(CSV_FIELDS))
        for row in reader:
            if count >= 300 or None in row or None in row.values():
                raise ValueError("请检查列数，每次最多导入 300 组。")
            touched.add(grouping(record(ledger, project, row, known=keys)))
            count += 1
    except (csv.Error, ValueError) as exc:
        raise ValueError(f"CSV 第 {reader.line_num} 行未导入，整批已撤回。{exc}") from exc
    if not count:
        raise ValueError("CSV 缺少实验记录。")
    return count, touched


def record(ledger, project, body, previous=None, known=None, observed=""):
    if previous:
        check_version(previous, body)
        if any(key in body and body[key] != previous[key] for key in IDENTITY):
            raise ValueError("比较口径、指标和组别已固定，新口径请另行登记。")
        body = {**previous, **body}
    values = {key: field(body, key, 80) for key in IDENTITY}
    if not previous:
        if known is None:
            known = {tuple(r[key] for key in IDENTITY) for r in ledger.all("experiments", project)}
        identity = tuple(values[key] for key in IDENTITY)
        if identity in known:
            raise Conflict("同一口径与指标下的组别已经登记，请更新原记录。")
        known.add(identity)
    status = field(body, "status")
    if status not in STATES:
        raise ValueError("未知运行状态。")
    values.update(status=status, source=field(body, "source", 500), observed=observed,
                  progress=field(body, "progress", 400, False), confirmed=False,
                  baseline=number(body.get("baseline")), result=number(body.get("result")))
    # An old score remains available in its revision, never in an unfinished run.
    if status != "finished":
        values["result"] = None
    # Preserve every observation as a revision without flooding reports with heartbeats.
    message = f"{values['group']} · {STATES[status]}"
    if observed and previous:
        values["silenceMinutes"] = previous.get("silenceMinutes", 30)
        if previous["observed"] and status == previous["status"]:
            message = ""
    else:
        values["silenceMinutes"] = None
    return ledger.put("experiments", values, message,
                      project=project, previous=previous)


def edit(ledger, path, body):
    row = ledger.get("experiments", path[1])
    if len(path) == 2:
        return record(ledger, row["project"], body, row)
    if len(path) != 3 or path[2] != "confirm":
        raise KeyError("未知实验操作。")
    check_version(row, body)
    if row["confirmed"] or row["status"] != "finished" or None in (row["baseline"], row["result"]):
        raise Conflict("请先核实已结束的配对结果和来源。")
    return ledger.put("experiments", {"confirmed": True}, f"核对结果 · {row['group']}", previous=row)
