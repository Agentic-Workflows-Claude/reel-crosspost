"""Post every due, approved row to each platform it lists, once."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol

from . import http
from .queue import Row

log = logging.getLogger("crosspost")
MAX_ATTEMPTS = 3


class Publisher(Protocol):
    def __call__(self, row: Row) -> str: ...


@dataclass
class Result:
    row_id: str
    platform: str
    outcome: str  # posted | would-post | retry | failed | check
    detail: str = ""


def run(rows: list[Row], publishers: dict[str, Publisher], now: datetime | None = None,
        live: bool = False, save: Callable[[], None] | None = None) -> list[Result]:
    """Walk the queue. Rows change in place; `save` is called after every
    platform so a crash never forgets a post that already went out."""
    now = now or datetime.now(timezone.utc)
    results: list[Result] = []
    for row in rows:
        if row.status not in ("approved", "partial"):
            continue
        try:
            if not row.is_due(now):
                continue
        except ValueError as exc:
            row.status, row.last_error = "failed", str(exc)
            results.append(Result(row.id, "-", "failed", str(exc)))
            continue
        for platform in row.pending_platforms():
            if platform not in publishers:
                results.append(Result(row.id, platform, "failed", "no credentials configured for this platform"))
                continue
            if not live:
                results.append(Result(row.id, platform, "would-post"))
                continue
            results.append(_post_one(row, platform, publishers[platform]))
            if save:
                save()
            if row.status == "check":
                break  # stop this row until a person looks
        if live:
            _settle(row)
            if save:
                save()
    return results


def _post_one(row: Row, platform: str, publish: Publisher) -> Result:
    try:
        post_id = publish(row)
    except http.AmbiguousResult as exc:
        row.status, row.last_error = "check", f"{platform}: {exc}"
        return Result(row.id, platform, "check", str(exc))
    except http.RetryLater as exc:
        row.last_error = f"{platform}: {exc}"
        return Result(row.id, platform, "retry", str(exc))
    except (http.PlatformError, KeyError, ValueError) as exc:
        row.attempts = str(int(row.attempts or 0) + 1)
        row.last_error = f"{platform}: {exc}"
        return Result(row.id, platform, "failed", str(exc))
    row.set_posted_id(platform, post_id)
    log.info("posted %s to %s: %s", row.id, platform, post_id)
    return Result(row.id, platform, "posted", post_id)


def _settle(row: Row) -> None:
    if row.status == "check":
        return
    if not row.pending_platforms():
        row.status, row.last_error = "done", ""
    elif int(row.attempts or 0) >= MAX_ATTEMPTS:
        row.status = "failed"
    elif any(row.posted_id(p) for p in row.platform_list):
        row.status = "partial"
