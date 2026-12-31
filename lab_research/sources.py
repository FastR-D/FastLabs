"""Literature evidence belongs to an owner and needs a locatable original."""

from urllib.parse import urlsplit

from .ledger import Conflict, check_version, field


def save(ledger, project, body, previous=None):
    if previous:
        check_version(previous, body)
    title = field(body, "title", 300)
    link = field(body, "link", 1000)
    parsed = urlsplit(link)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
            or parsed.password or any(char.isspace() for char in link)):
        raise ValueError("请提供可访问的 HTTP 或 HTTPS 原文链接。")
    values = {"title": title, "link": link, "locator": field(body, "locator", 200, False),
              "finding": field(body, "finding", 2000, False), "confirmed": False}
    return ledger.put("sources", values, f"登记文献 · {title}", project=project, previous=previous)


def edit(ledger, path, body):
    row = ledger.get("sources", path[1])
    if len(path) == 2:
        return save(ledger, row["project"], body, row)
    if len(path) != 3 or path[2] != "confirm":
        raise KeyError("未知文献操作。")
    check_version(row, body)
    if row["confirmed"] or not row["locator"] or not row["finding"]:
        raise Conflict("请先填写原文位置和与研究问题相关的发现。")
    return ledger.put("sources", {"confirmed": True}, f"核对原文 · {row['title']}", previous=row)
