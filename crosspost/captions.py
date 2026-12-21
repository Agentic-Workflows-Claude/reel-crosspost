"""Turn one caption into what each platform accepts.

Limits come from the platforms' docs: Instagram captions up to 2,200
characters with at most 30 hashtags and 20 @mentions; YouTube titles up to
100 characters, descriptions up to 5,000 bytes, and no < or > in either.
"""

from __future__ import annotations

import re

IG_MAX_CHARS = 2200
IG_MAX_HASHTAGS = 30
IG_MAX_MENTIONS = 20
YT_TITLE_MAX = 100
YT_DESC_MAX_BYTES = 5000

HASHTAG = re.compile(r"(?<!\w)#\w+", re.UNICODE)
MENTION = re.compile(r"(?<![\w@])@[\w.]+", re.UNICODE)


def hashtags(text: str) -> list[str]:
    return HASHTAG.findall(text)


def mentions(text: str) -> list[str]:
    return MENTION.findall(text)


def caption_problems(caption: str) -> list[str]:
    problems = []
    if len(caption) > IG_MAX_CHARS:
        problems.append(f"caption is {len(caption)} characters; Instagram allows {IG_MAX_CHARS}")
    if len(hashtags(caption)) > IG_MAX_HASHTAGS:
        problems.append(f"caption has {len(hashtags(caption))} hashtags; Instagram allows {IG_MAX_HASHTAGS}")
    if len(mentions(caption)) > IG_MAX_MENTIONS:
        problems.append(f"caption has {len(mentions(caption))} @mentions; Instagram allows {IG_MAX_MENTIONS}")
    return problems


def _strip_angles(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›")


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut + "…"


def youtube_title(caption: str, yt_title: str = "") -> str:
    """Use yt_title if given, else the caption's first line without hashtags.
    Adds #Shorts when it fits, which helps YouTube file the video as a Short."""
    base = yt_title.strip()
    if not base:
        first_line = next((ln for ln in caption.splitlines() if ln.strip()), "")
        base = HASHTAG.sub("", first_line).strip() or "New Short"
    base = re.sub(r"\s+", " ", _strip_angles(base))
    if "#shorts" in base.lower():
        return _cut(base, YT_TITLE_MAX)
    suffix = " #Shorts"
    if len(base) + len(suffix) <= YT_TITLE_MAX:
        return base + suffix
    return _cut(base, YT_TITLE_MAX)


def youtube_description(caption: str) -> str:
    text = _strip_angles(caption)
    if "#shorts" not in text.lower():
        text = (text + "\n\n#Shorts").strip()
    data = text.encode("utf-8")
    if len(data) <= YT_DESC_MAX_BYTES:
        return text
    return data[: YT_DESC_MAX_BYTES - 3].decode("utf-8", errors="ignore") + "…"


def youtube_tags(caption: str) -> list[str]:
    tags, total = [], 0
    for tag in (h.lstrip("#") for h in hashtags(caption)):
        if tag.lower() == "shorts" or tag in tags:
            continue
        # YouTube caps all tags together at 500 characters.
        if total + len(tag) + 1 > 500:
            break
        tags.append(tag)
        total += len(tag) + 1
    return tags
