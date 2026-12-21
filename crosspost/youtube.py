"""Upload a Short to YouTube (Data API v3 resumable upload, free quota).

Auth is your own Google Cloud OAuth client plus a refresh token for the
youtube.upload scope. Note from Google: uploads from API projects that have
not passed YouTube's (free) audit are locked to private.
"""

from __future__ import annotations

import os
import tempfile
import time

import requests

from . import captions, http

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
CHUNK = 8 * 1024 * 1024  # multiple of 256 KiB, as the API requires


class YouTube:
    def __init__(self, client_id: str, client_secret: str, refresh_token: str,
                 privacy: str = "public", category_id: str = "22",
                 session: requests.Session | None = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.privacy = privacy
        self.category_id = category_id
        self.session = session or requests.Session()

    def publish(self, video_url: str, caption: str, yt_title: str = "") -> str:
        token = self._access_token()
        path = self._download(video_url)
        try:
            meta = {
                "snippet": {
                    "title": captions.youtube_title(caption, yt_title),
                    "description": captions.youtube_description(caption),
                    "tags": captions.youtube_tags(caption),
                    "categoryId": self.category_id,
                },
                "status": {"privacyStatus": self.privacy, "selfDeclaredMadeForKids": False},
            }
            session_url = self._start_session(token, meta, os.path.getsize(path))
            return self._send(token, session_url, path)
        finally:
            os.unlink(path)

    def _access_token(self) -> str:
        resp = http.read(self.session, "POST", TOKEN_URL, "youtube token", data={
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
        })
        return resp.json()["access_token"]

    def _download(self, video_url: str) -> str:
        fd, path = tempfile.mkstemp(suffix=".mp4")
        try:
            with os.fdopen(fd, "wb") as fh:
                resp = http.read(self.session, "GET", video_url, "download video", stream=True)
                for chunk in resp.iter_content(1024 * 1024):
                    fh.write(chunk)
        except BaseException:
            os.unlink(path)
            raise
        return path

    def _start_session(self, token: str, meta: dict, size: int) -> str:
        try:
            resp = http.write(self.session, "POST", UPLOAD_URL, "youtube start upload",
                              params={"uploadType": "resumable", "part": "snippet,status"},
                              headers={"Authorization": f"Bearer {token}",
                                       "X-Upload-Content-Type": "video/mp4",
                                       "X-Upload-Content-Length": str(size)},
                              json=meta)
        except http.AmbiguousResult as exc:
            raise http.RetryLater(str(exc)) from exc  # an empty session creates no video
        return resp.headers["Location"]

    def _send(self, token: str, session_url: str, path: str) -> str:
        size = os.path.getsize(path)
        offset = 0
        resumes = 0
        with open(path, "rb") as fh:
            while True:
                fh.seek(offset)
                chunk = fh.read(CHUNK)
                end = offset + len(chunk) - 1
                try:
                    resp = self.session.put(session_url, data=chunk, timeout=300, headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    })
                except requests.RequestException:
                    # The upload session is resumable: ask YouTube how much it has.
                    resumes += 1
                    if resumes > 5:
                        raise http.AmbiguousResult("youtube upload kept failing; check YouTube Studio before retrying")
                    received = self._received(token, session_url, size)
                    if received is None:
                        raise http.AmbiguousResult("youtube upload finished but its answer was lost; check YouTube Studio")
                    offset = received
                    continue
                if resp.status_code in (200, 201):
                    return resp.json()["id"]
                if resp.status_code == 308:
                    offset = _next_offset(resp)
                    continue
                if resp.status_code == 403 and "quota" in resp.text.lower():
                    raise http.RetryLater(f"youtube quota: {resp.text[:200]}")
                http._raise_for(resp, "youtube upload")
                raise http.PlatformError(f"youtube upload: unexpected HTTP {resp.status_code}")

    def _received(self, token: str, session_url: str, size: int) -> int | None:
        """Bytes YouTube already holds, or None if the upload is complete."""
        for attempt in range(3):
            try:
                resp = self.session.put(session_url, timeout=60, headers={
                    "Authorization": f"Bearer {token}", "Content-Range": f"bytes */{size}"})
            except requests.RequestException:
                time.sleep(5 * (attempt + 1))
                continue
            if resp.status_code == 308:
                return _next_offset(resp)
            if resp.status_code in (200, 201):
                return None
            http._raise_for(resp, "youtube upload status")
            return None
        raise http.AmbiguousResult("youtube upload status unknown; check YouTube Studio before retrying")


def _next_offset(resp: requests.Response) -> int:
    rng = resp.headers.get("Range")  # e.g. "bytes=0-8388607"
    if not rng:
        return 0
    return int(rng.split("-")[-1]) + 1
