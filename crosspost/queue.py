"""The post queue: one CSV row per Reel, read and written by the runner.

The queue is the only thing a person or an agent edits. Everything else in
this workflow is fixed code, so a run only "thinks" about what is new.
"""

from __future__ import annotations

import csv
import os
import tempfile
from dataclasses import dataclass, field, fields
from datetime import datetime
from pathlib import Path

PLATFORMS = ("ig", "fb", "yt")
ID_COLUMN = {"ig": "ig_media_id", "fb": "fb_video_id", "yt": "yt_video_id"}

# Rows move draft -> approved -> done. "check" means a write may have landed
# without us seeing the answer: a person must look before anything is retried.
STATUSES = ("draft", "approved", "done", "partial", "failed", "check")


@dataclass
class Row:
    id: str
    status: str = "draft"
    publish_at: str = ""
    platforms: str = "ig;fb;yt"
    video_url: str = ""
    caption: str = ""
    yt_title: str = ""
    ig_media_id: str = ""
    fb_video_id: str = ""
    yt_video_id: str = ""
    attempts: str = "0"
    last_error: str = ""
    extra: dict = field(default_factory=dict, repr=False)

    @property
    def platform_list(self) -> list[str]:
        return [p.strip().lower() for p in self.platforms.replace(",", ";").split(";") if p.strip()]

    def posted_id(self, platform: str) -> str:
        return getattr(self, ID_COLUMN[platform])

    def set_posted_id(self, platform: str, value: str) -> None:
        setattr(self, ID_COLUMN[platform], value)

    def pending_platforms(self) -> list[str]:
        return [p for p in self.platform_list if p in PLATFORMS and not self.posted_id(p)]

    def publish_time(self) -> datetime:
        """Parse publish_at. A time zone is required, so a run on a server in
        another zone can never post at the wrong hour."""
        value = self.publish_at.strip()
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        when = datetime.fromisoformat(value)
        if when.tzinfo is None:
            raise ValueError(
                f"publish_at {self.publish_at!r} has no time zone; write it like 2026-12-24T20:00:00+05:30"
            )
        return when

    def is_due(self, now: datetime) -> bool:
        return self.status in ("approved", "partial") and self.publish_time() <= now


COLUMNS = [f.name for f in fields(Row) if f.name != "extra"]


def load(path: str | Path) -> list[Row]:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = []
        for raw in reader:
            known = {k: (raw.get(k) or "").strip() for k in COLUMNS}
            extra = {k: v for k, v in raw.items() if k not in COLUMNS and k is not None}
            if not known["id"]:
                continue
            rows.append(Row(**known, extra=extra))
    ids = [r.id for r in rows]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate ids in queue: {sorted(dupes)}")
    return rows


def save(path: str | Path, rows: list[Row]) -> None:
    """Write atomically, keeping any extra columns the user added."""
    extra_cols: list[str] = []
    for r in rows:
        for k in r.extra:
            if k not in extra_cols:
                extra_cols.append(k)
    header = COLUMNS + extra_cols
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".queue-", suffix=".csv")
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=header)
            writer.writeheader()
            for r in rows:
                data = {c: getattr(r, c) for c in COLUMNS}
                data.update({k: r.extra.get(k, "") for k in extra_cols})
                writer.writerow(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
