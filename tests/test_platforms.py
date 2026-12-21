import pytest
import requests

from crosspost import http
from crosspost.facebook import Facebook
from crosspost.instagram import Instagram
from crosspost.youtube import YouTube

from .fakes import FakeSession, response


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)


def test_instagram_waits_for_finished_then_publishes():
    s = FakeSession([
        ("POST", "/17841/media", response(200, {"id": "c1"})),
        ("GET", "/c1", response(200, {"status_code": "IN_PROGRESS"})),
        ("GET", "/c1", response(200, {"status_code": "FINISHED"})),
        ("POST", "/17841/media_publish", response(200, {"id": "m1"})),
    ])
    ig = Instagram("17841", "tok", session=s)
    assert ig.publish("https://x.test/v.mp4", "hi #ai") == "m1"
    s.done()
    sent = s.calls[0][2]["data"]
    assert sent["media_type"] == "REELS" and sent["video_url"] == "https://x.test/v.mp4"


def test_instagram_container_error_is_a_platform_error():
    s = FakeSession([
        ("POST", "/media", response(200, {"id": "c1"})),
        ("GET", "/c1", response(200, {"status_code": "ERROR", "status": "bad codec"})),
    ])
    with pytest.raises(http.PlatformError, match="bad codec"):
        Instagram("1", "t", session=s).publish("https://x.test/v.mp4", "c")


def test_instagram_rate_limit_is_retried_later():
    s = FakeSession([
        ("POST", "/media", response(200, {"id": "c1"})),
        ("GET", "/c1", response(200, {"status_code": "FINISHED"})),
        ("POST", "/media_publish", response(400, {"error": {"code": 9, "error_subcode": 2207042}})),
    ])
    with pytest.raises(http.RetryLater):
        Instagram("1", "t", session=s).publish("https://x.test/v.mp4", "c")


def test_instagram_publish_timeout_is_never_resent():
    s = FakeSession([
        ("POST", "/media", response(200, {"id": "c1"})),
        ("GET", "/c1", response(200, {"status_code": "FINISHED"})),
        ("POST", "/media_publish", requests.ReadTimeout("slow")),
    ])
    with pytest.raises(http.AmbiguousResult):
        Instagram("1", "t", session=s).publish("https://x.test/v.mp4", "c")
    s.done()  # exactly one publish call was made


def test_instagram_connect_timeout_is_retried_once():
    s = FakeSession([
        ("POST", "/media", requests.ConnectTimeout("no route")),
        ("POST", "/media", response(200, {"id": "c1"})),
        ("GET", "/c1", response(200, {"status_code": "FINISHED"})),
        ("POST", "/media_publish", response(200, {"id": "m9"})),
    ])
    assert Instagram("1", "t", session=s).publish("https://x.test/v.mp4", "c") == "m9"


def test_facebook_reel_flow():
    s = FakeSession([
        ("POST", "/55/video_reels", response(200, {"video_id": "v1", "upload_url": "u"})),
        ("POST", "rupload.facebook.com/video-upload/v26.0/v1", response(200, {"success": True})),
        ("GET", "/v1", response(200, {"status": {"video_status": "upload_complete", "uploading_phase": {"status": "complete"}}})),
        ("POST", "/55/video_reels", response(200, {"success": True})),
    ])
    assert Facebook("55", "tok", session=s).publish("https://x.test/v.mp4", "desc") == "v1"
    s.done()
    assert s.calls[1][2]["headers"]["file_url"] == "https://x.test/v.mp4"
    finish = s.calls[3][2]["data"]
    assert finish["upload_phase"] == "finish" and finish["video_state"] == "PUBLISHED"


def test_facebook_finish_without_success_needs_a_check():
    s = FakeSession([
        ("POST", "/video_reels", response(200, {"video_id": "v1"})),
        ("POST", "rupload", response(200, {"success": True})),
        ("GET", "/v1", response(200, {"status": {"uploading_phase": {"status": "complete"}}})),
        ("POST", "/video_reels", response(200, {"success": False})),
    ])
    with pytest.raises(http.AmbiguousResult):
        Facebook("55", "tok", session=s).publish("https://x.test/v.mp4", "d")


class FakeStream(requests.Response):
    def __init__(self, data):
        super().__init__()
        self.status_code = 200
        self._data = data

    def iter_content(self, n):
        yield self._data


def test_youtube_resumable_upload_resumes_after_a_dropped_chunk(monkeypatch):
    monkeypatch.setattr("crosspost.youtube.CHUNK", 4)
    s = FakeSession([
        ("POST", "oauth2.googleapis.com/token", response(200, {"access_token": "at"})),
        ("GET", "x.test/v.mp4", FakeStream(b"0123456789")),
        ("POST", "upload/youtube/v3/videos", response(200, {}, headers={"Location": "https://up.test/s1"})),
        ("PUT", "up.test/s1", response(308, headers={"Range": "bytes=0-3"})),
        ("PUT", "up.test/s1", requests.ConnectionError("reset")),
        ("PUT", "up.test/s1", response(308, headers={"Range": "bytes=0-5"})),  # status query
        ("PUT", "up.test/s1", response(200, {"id": "yt1"})),
    ])
    yt = YouTube("cid", "sec", "rt", session=s)
    assert yt.publish("https://x.test/v.mp4", "Papa meets AI\n#ai #family") == "yt1"
    s.done()
    meta = s.calls[2][2]["json"]
    assert meta["snippet"]["title"] == "Papa meets AI #Shorts"
    assert meta["snippet"]["tags"] == ["ai", "family"]
    assert meta["status"]["selfDeclaredMadeForKids"] is False
    assert s.calls[6][2]["headers"]["Content-Range"] == "bytes 6-9/10"


def test_youtube_quota_error_is_retried_later():
    s = FakeSession([
        ("POST", "token", response(200, {"access_token": "at"})),
        ("GET", "v.mp4", FakeStream(b"abc")),
        ("POST", "upload/youtube", response(200, {}, headers={"Location": "https://up.test/s"})),
        ("PUT", "up.test/s", response(403, {"error": {"errors": [{"reason": "quotaExceeded"}]}})),
    ])
    with pytest.raises(http.RetryLater):
        YouTube("c", "s", "r", session=s).publish("https://x.test/v.mp4", "t")
