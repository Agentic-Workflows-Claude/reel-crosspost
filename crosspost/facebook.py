"""Publish a Reel to a Facebook Page (Graph API Reels publishing, free).

Steps from Meta's Reels publishing guide: start an upload session, hand
rupload.facebook.com the hosted video URL, wait for the upload, then finish
with video_state=PUBLISHED.
"""

from __future__ import annotations

import time

import requests

from . import http


class Facebook:
    def __init__(self, page_id: str, token: str, version: str = "v26.0",
                 session: requests.Session | None = None,
                 poll_every: float = 10, poll_timeout: float = 600):
        self.base = f"https://graph.facebook.com/{version}"
        self.upload_base = f"https://rupload.facebook.com/video-upload/{version}"
        self.page_id = page_id
        self.token = token
        self.session = session or requests.Session()
        self.poll_every = poll_every
        self.poll_timeout = poll_timeout

    def publish(self, video_url: str, description: str) -> str:
        video_id = self._start()
        self._upload(video_id, video_url)
        self._wait_for_upload(video_id)
        self._finish(video_id, description)
        return video_id

    def _start(self) -> str:
        try:
            resp = http.write(self.session, "POST", f"{self.base}/{self.page_id}/video_reels", "facebook start",
                              json={"upload_phase": "start", "access_token": self.token})
        except http.AmbiguousResult as exc:
            raise http.RetryLater(str(exc)) from exc  # an empty session posts nothing
        return resp.json()["video_id"]

    def _upload(self, video_id: str, video_url: str) -> None:
        try:
            http.write(self.session, "POST", f"{self.upload_base}/{video_id}", "facebook upload",
                       headers={"Authorization": f"OAuth {self.token}", "file_url": video_url})
        except http.AmbiguousResult as exc:
            raise http.RetryLater(str(exc)) from exc  # not published until finish

    def _wait_for_upload(self, video_id: str) -> None:
        deadline = time.monotonic() + self.poll_timeout
        while True:
            resp = http.read(self.session, "GET", f"{self.base}/{video_id}", "facebook status",
                             params={"fields": "status", "access_token": self.token})
            status = resp.json().get("status", {})
            uploading = (status.get("uploading_phase") or {}).get("status")
            if status.get("video_status") == "error" or uploading == "error":
                raise http.PlatformError(f"facebook upload failed: {status}")
            if uploading == "complete":
                return
            if time.monotonic() >= deadline:
                raise http.RetryLater(f"facebook upload {video_id} not complete after {self.poll_timeout:.0f}s")
            time.sleep(self.poll_every)

    def _finish(self, video_id: str, description: str) -> None:
        resp = http.write(self.session, "POST", f"{self.base}/{self.page_id}/video_reels", "facebook publish", data={
            "access_token": self.token,
            "video_id": video_id,
            "upload_phase": "finish",
            "video_state": "PUBLISHED",
            "description": description,
        })
        if not resp.json().get("success"):
            raise http.AmbiguousResult(f"facebook publish for {video_id} did not report success: {resp.text[:200]}")
