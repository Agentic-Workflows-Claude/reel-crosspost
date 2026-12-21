"""Command line: `python -m crosspost validate|run|quota`."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from . import queue as q
from . import runner, validate
from .facebook import Facebook
from .instagram import Instagram
from .youtube import YouTube


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def build_publishers() -> dict:
    """Only platforms with credentials set get a publisher."""
    version = _env("GRAPH_API_VERSION") or "v26.0"
    pubs = {}
    if _env("IG_USER_ID") and _env("IG_ACCESS_TOKEN"):
        ig = Instagram(_env("IG_USER_ID"), _env("IG_ACCESS_TOKEN"), version)
        pubs["ig"] = lambda row: ig.publish(row.video_url, row.caption)
    if _env("FB_PAGE_ID") and _env("FB_PAGE_TOKEN"):
        fb = Facebook(_env("FB_PAGE_ID"), _env("FB_PAGE_TOKEN"), version)
        pubs["fb"] = lambda row: fb.publish(row.video_url, row.caption)
    if _env("YT_CLIENT_ID") and _env("YT_CLIENT_SECRET") and _env("YT_REFRESH_TOKEN"):
        yt = YouTube(_env("YT_CLIENT_ID"), _env("YT_CLIENT_SECRET"), _env("YT_REFRESH_TOKEN"),
                     privacy=_env("YT_PRIVACY") or "public")
        pubs["yt"] = lambda row: yt.publish(row.video_url, row.caption, row.yt_title)
    return pubs


def cmd_validate(args) -> int:
    rows = q.load(args.queue)
    failed = 0
    for row in rows:
        errors, warnings = validate.check_row(row, check_urls=args.check_urls, probe=args.probe)
        for w in warnings:
            print(f"warn  {row.id}: {w}")
        for e in errors:
            print(f"ERROR {row.id}: {e}")
        failed += bool(errors)
    print(f"{len(rows)} rows checked, {failed} with errors")
    return 1 if failed else 0


def cmd_run(args) -> int:
    rows = q.load(args.queue)
    runnable = []
    for row in rows:
        errors, _ = validate.check_row(row)
        if errors and row.status in ("approved", "partial"):
            print(f"skip  {row.id}: {errors[0]}")
            if args.live:
                row.last_error = f"not posted: {errors[0]}"
            continue
        runnable.append(row)
    pubs = build_publishers()
    results = runner.run(runnable, pubs, live=args.live,
                         save=(lambda: q.save(args.queue, rows)) if args.live else None)
    if args.live:
        q.save(args.queue, rows)
    for r in results:
        print(f"{r.outcome:<10} {r.row_id} -> {r.platform} {r.detail}".rstrip())
    if not results:
        print("nothing due")
    if not args.live and results:
        print("dry run: nothing was posted. Add --live to post.")
    return 1 if any(r.outcome in ("failed", "check") for r in results) else 0


def cmd_quota(args) -> int:
    pubs_ok = _env("IG_USER_ID") and _env("IG_ACCESS_TOKEN")
    if not pubs_ok:
        print("set IG_USER_ID and IG_ACCESS_TOKEN first")
        return 1
    ig = Instagram(_env("IG_USER_ID"), _env("IG_ACCESS_TOKEN"), _env("GRAPH_API_VERSION") or "v26.0")
    print(ig.publishing_quota())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosspost", description="Post one Reel to Instagram, a Facebook Page and YouTube Shorts.")
    parser.add_argument("--queue", default=os.environ.get("CROSSPOST_QUEUE", "queue.csv"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check every row; posts nothing")
    v.add_argument("--check-urls", action="store_true", help="also check each video link answers with a video file")
    v.add_argument("--probe", action="store_true", help="also check size, length and codec with ffprobe")
    r = sub.add_parser("run", help="post due, approved rows (dry run unless --live)")
    r.add_argument("--live", action="store_true", help="really post")
    sub.add_parser("quota", help="show Instagram's publishing quota use")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return {"validate": cmd_validate, "run": cmd_run, "quota": cmd_quota}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
