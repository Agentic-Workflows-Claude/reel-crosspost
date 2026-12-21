"""Check queue rows before anything is posted, so mistakes are caught for free."""

from __future__ import annotations

import json
import shutil
import subprocess
from fractions import Fraction

import requests

from . import captions
from .queue import PLATFORMS, STATUSES, Row


def check_row(row: Row, check_urls: bool = False, probe: bool = False,
              session: requests.Session | None = None) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors block posting; warnings don't."""
    errors: list[str] = []
    warnings: list[str] = []

    if row.status not in STATUSES:
        errors.append(f"status {row.status!r} is not one of {', '.join(STATUSES)}")
    bad = [p for p in row.platform_list if p not in PLATFORMS]
    if bad:
        errors.append(f"unknown platforms {bad}; use ig, fb, yt")
    if not row.platform_list:
        errors.append("no platforms listed")
    try:
        row.publish_time()
    except ValueError as exc:
        errors.append(str(exc) if "time zone" in str(exc) else f"publish_at {row.publish_at!r} is not an ISO date-time")
    if not row.video_url.startswith("https://"):
        errors.append("video_url must be a public https:// link (Meta fetches it from its own servers)")
    if not row.caption.strip():
        errors.append("caption is empty")
    errors.extend(captions.caption_problems(row.caption))
    if "yt" in row.platform_list and len(row.yt_title) > captions.YT_TITLE_MAX:
        warnings.append(f"yt_title is {len(row.yt_title)} characters and will be cut to {captions.YT_TITLE_MAX}")

    if check_urls and row.video_url.startswith("https://"):
        errors.extend(_check_url(row.video_url, session or requests.Session()))
    if probe and row.video_url.startswith("https://"):
        w = probe_video(row.video_url)
        warnings.extend(w)
    return errors, warnings


def _check_url(url: str, session: requests.Session) -> list[str]:
    try:
        resp = session.head(url, allow_redirects=True, timeout=30)
        if resp.status_code in (403, 405):  # some hosts refuse HEAD
            resp = session.get(url, stream=True, timeout=30)
            resp.close()
    except requests.RequestException as exc:
        return [f"video_url can't be reached: {type(exc).__name__}"]
    if resp.status_code >= 400:
        return [f"video_url answers HTTP {resp.status_code}"]
    ctype = resp.headers.get("Content-Type", "")
    if ctype and not (ctype.startswith("video/") or ctype == "application/octet-stream"):
        return [f"video_url serves {ctype!r}, not a video file (a share page instead of the file?)"]
    size = int(resp.headers.get("Content-Length") or 0)
    if size > 100 * 1024 * 1024:
        return [f"video is {size // (1024 * 1024)} MB; Instagram takes at most 100 MB"]
    return []


def probe_video(url: str) -> list[str]:
    """Spec check with ffprobe if it is installed. Limits that all three
    platforms accept for a Reel or Short: 9:16, 5 to 90 seconds."""
    if not shutil.which("ffprobe"):
        return ["ffprobe not installed; skipped the video spec check"]
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,codec_name:format=duration",
             "-of", "json", url],
            capture_output=True, text=True, timeout=120, check=True,
        ).stdout
        info = json.loads(out)
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        return [f"ffprobe could not read the video: {type(exc).__name__}"]
    return spec_warnings(info)


def spec_warnings(info: dict) -> list[str]:
    warnings = []
    stream = (info.get("streams") or [{}])[0]
    width, height = stream.get("width"), stream.get("height")
    duration = float((info.get("format") or {}).get("duration") or 0)
    if width and height and Fraction(width, height) != Fraction(9, 16):
        warnings.append(f"video is {width}x{height}, not 9:16; it may not show as a Reel or Short")
    if duration and not 5 <= duration <= 90:
        warnings.append(f"video is {duration:.1f}s; Reels need 5 to 90 seconds on Instagram")
    if stream.get("codec_name") and stream["codec_name"] not in ("h264", "hevc"):
        warnings.append(f"video codec is {stream['codec_name']}; use H.264 or HEVC")
    return warnings
