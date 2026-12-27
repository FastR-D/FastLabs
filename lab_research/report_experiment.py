#!/usr/bin/env python3
"""Standalone, standard-library-only progress reporter. No login or task permissions."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROUTE = "/api/experiment-observations"
STATES = ("queued", "running", "unknown", "finished", "failed")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(origin, token, sample):
    seq = sample.get("seq")
    if (type(seq) is not int or not 0 < seq < 2**63 or sample.get("status") not in STATES
            or set(sample) - {"seq", "status", "result", "progress"}):
        raise ValueError("观测内容无效。请只提供 seq、status、progress 和 result。")
    data = json.dumps(sample, ensure_ascii=False, allow_nan=False).encode()
    if len(data) > 8192:
        raise ValueError("观测内容过长。")
    request = Request(origin + ROUTE, data=data, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + token,
    })
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        if json.loads(response.read(1024)).get("received") != seq:
            raise ValueError("回执不匹配，请在面板核实。")
    print(f"received {seq} · {sample['status']}", flush=True)


def watch(origin, token, path, interval):
    last = 0
    while True:
        # Producers replace the file atomically. Never follow paths from file contents.
        if path.is_file():
            with path.open("rb") as source:
                data = source.read(8193)
            if len(data) > 8192:
                raise ValueError("进度文件最多 8192 字节。")
            # Preserve the lexical result across the file -> JSON round trip.
            sample = json.loads(data.decode("utf-8-sig"), parse_float=str)
            if (not isinstance(sample, dict) or type(sample.get("seq")) is not int
                    or sample["seq"] <= 0):
                raise ValueError("请提供正整数 seq。")
            if sample["seq"] > last:
                try:
                    post(origin, token, sample)
                except HTTPError as error:
                    # Restarted watchers may see their own previously accepted sequence.
                    if error.code != 409 or sample["status"] in ("finished", "failed"):
                        raise
                    print("已跳过陈旧的观测。", file=sys.stderr)
                last = sample["seq"]
                if sample["status"] in ("finished", "failed"):
                    return
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="回传一条运行记录，或跟随指定 JSON 文件。")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--watch", type=Path, help="执行端原子替换的进度文件")
    mode.add_argument("--status", choices=STATES)
    parser.add_argument("--seq", type=int, help="单调递增的正整数，默认使用当前时间纳秒")
    parser.add_argument("--progress")
    parser.add_argument("--result")
    parser.add_argument("--interval", type=int, default=30)
    args = parser.parse_args()
    origin = os.environ.get("FASTLAB_REPORT_URL", "").strip().rstrip("/").removesuffix(ROUTE)
    token = os.environ.get("FASTLAB_REPORT_TOKEN", "").strip()
    url = urlsplit(origin)
    local = url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
    if ((not local and url.scheme != "https") or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.path):
        parser.error("请设置 FASTLAB_REPORT_URL 为 HTTPS 站点或本机回环地址。")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        parser.error("缺少有效的 FASTLAB_REPORT_TOKEN。")
    if args.watch:
        if args.interval < 5 or any(value is not None for value in (args.seq, args.progress, args.result)):
            parser.error("监测文件时请只指定 --watch 和至少 5 秒的 --interval。")
        watch(origin, token, args.watch, args.interval)
        return
    sample = {"seq": args.seq if args.seq is not None else time.time_ns(), "status": args.status}
    if args.progress is not None:
        sample["progress"] = args.progress
    if args.result is not None:
        sample["result"] = args.result
    post(origin, token, sample)


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        sys.exit(f"回传失败 HTTP {exc.code}，请核实凭据、观测序号和任务状态。")
    except (ValueError, OSError, AttributeError):
        sys.exit("进度文件、网络或回执异常。请核实面板记录后再继续。")
