from datetime import datetime, timezone

import pytest

from crosspost import captions, http, queue, runner, validate
from crosspost.cli import main

NOW = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)  # 20:30 IST


def make_row(**kw):
    base = dict(id="r1", status="approved", publish_at="2026-12-24T20:00:00+05:30",
                video_url="https://x.test/v.mp4", caption="Hello #ai")
    base.update(kw)
    return queue.Row(**base)


def test_queue_round_trip_keeps_extra_columns(tmp_path):
    p = tmp_path / "q.csv"
    p.write_text("id,status,caption,notes\na,draft,\"line1\nline2\",keep me\n", encoding="utf-8")
    rows = queue.load(p)
    assert rows[0].caption == "line1\nline2" and rows[0].extra == {"notes": "keep me"}
    rows[0].ig_media_id = "m1"
    queue.save(p, rows)
    again = queue.load(p)
    assert again[0].ig_media_id == "m1" and again[0].extra["notes"] == "keep me"


def test_duplicate_ids_are_refused(tmp_path):
    p = tmp_path / "q.csv"
    p.write_text("id,status\na,draft\na,draft\n")
    with pytest.raises(ValueError, match="duplicate"):
        queue.load(p)


def test_publish_at_needs_a_time_zone():
    with pytest.raises(ValueError, match="time zone"):
        make_row(publish_at="2026-12-24T20:00:00").publish_time()
    assert make_row(publish_at="2026-12-24T14:30:00Z").publish_time() == make_row().publish_time()


def test_dry_run_posts_nothing():
    calls = []
    res = runner.run([make_row()], {p: (lambda r, p=p: calls.append(p) or "id") for p in "ig fb yt".split()}, now=NOW)
    assert calls == [] and [r.outcome for r in res] == ["would-post"] * 3


def test_live_run_posts_each_platform_once_and_marks_done():
    row = make_row(fb_video_id="already")
    calls = []
    pubs = {"ig": lambda r: calls.append("ig") or "m1", "fb": lambda r: calls.append("fb") or "x",
            "yt": lambda r: calls.append("yt") or "y1"}
    runner.run([row], pubs, now=NOW, live=True)
    assert calls == ["ig", "yt"]
    assert (row.status, row.ig_media_id, row.yt_video_id) == ("done", "m1", "y1")


def test_not_due_and_unapproved_rows_are_skipped():
    later = make_row(id="later", publish_at="2026-12-25T20:00:00+05:30")
    draft = make_row(id="draft", status="draft")
    assert runner.run([later, draft], {"ig": lambda r: "x"}, now=NOW, live=True) == []


def test_partial_failure_then_retry_finishes_the_rest():
    row = make_row(platforms="ig;yt")

    def yt_down(r):
        raise http.RetryLater("quota")

    runner.run([row], {"ig": lambda r: "m1", "yt": yt_down}, now=NOW, live=True)
    assert row.status == "partial" and row.ig_media_id == "m1"
    calls = []
    runner.run([row], {"ig": lambda r: calls.append("ig") or "m2", "yt": lambda r: "y1"}, now=NOW, live=True)
    assert calls == [] and row.status == "done" and row.ig_media_id == "m1"


def test_unclear_result_stops_the_row_for_a_person():
    row = make_row()

    def unclear(r):
        raise http.AmbiguousResult("timeout after send")

    calls = []
    runner.run([row], {"ig": unclear, "fb": lambda r: calls.append("fb") or "f"}, now=NOW, live=True)
    assert row.status == "check" and calls == []
    assert runner.run([row], {"ig": lambda r: "m"}, now=NOW, live=True) == []


def test_repeated_failures_end_as_failed():
    row = make_row(platforms="ig")

    def broken(r):
        raise http.PlatformError("bad token")

    for _ in range(3):
        runner.run([row], {"ig": broken}, now=NOW, live=True)
    assert row.status == "failed" and row.attempts == "3"


def test_saves_after_every_platform():
    saves = []
    runner.run([make_row()], {p: (lambda r: "id") for p in ("ig", "fb", "yt")}, now=NOW, live=True,
               save=lambda: saves.append(1))
    assert len(saves) >= 3


def test_validation_catches_common_mistakes():
    row = make_row(video_url="http://drive.test/share", caption="#a " * 31, platforms="ig;tiktok",
                   publish_at="tomorrow")
    errors, _ = validate.check_row(row)
    text = " ".join(errors)
    assert "https" in text and "30" in text and "tiktok" in text and "publish_at" in text


def test_spec_warnings():
    good = {"streams": [{"width": 1080, "height": 1920, "codec_name": "h264"}], "format": {"duration": "30"}}
    assert validate.spec_warnings(good) == []
    bad = {"streams": [{"width": 1920, "height": 1080, "codec_name": "vp8"}], "format": {"duration": "120"}}
    assert len(validate.spec_warnings(bad)) == 3


def test_youtube_title_rules():
    assert captions.youtube_title("Hi <there>\n#x") == "Hi ‹there› #Shorts"
    long = "word " * 40
    assert len(captions.youtube_title(long)) <= 100
    assert captions.youtube_title("x", "My #Shorts title") == "My #Shorts title"


def test_cli_dry_run_and_validate(tmp_path, capsys, monkeypatch):
    for k in ("IG_USER_ID", "IG_ACCESS_TOKEN", "FB_PAGE_ID", "FB_PAGE_TOKEN", "YT_CLIENT_ID"):
        monkeypatch.delenv(k, raising=False)
    p = tmp_path / "q.csv"
    queue.save(p, [make_row(publish_at="2020-01-01T00:00:00+00:00")])
    assert main(["--queue", str(p), "validate"]) == 0
    assert main(["--queue", str(p), "run"]) == 1  # no credentials -> reported, nothing posted
    out = capsys.readouterr().out
    assert "no credentials" in out
    assert queue.load(p)[0].status == "approved"  # dry run wrote nothing
