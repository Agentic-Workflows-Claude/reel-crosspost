"""Publish a Reel to an Instagram professional account (Graph API, free).

Steps from Meta's content publishing docs: create a REELS container from a
public video URL, wait until its status_code is FINISHED, then media_publish.
"""

from __future__ import annotations

import time

import requests

from . import http


class Instagram:
    def __init__(self, user_id: str, token: str, version: str = "v26.0",
                 session: requests.Session | None = None,
                 poll_every: float = 15, poll_timeout: float = 600):
        self.base = f"https://graph.facebook.com/{version}"
        self.user_id = user_id
        self.token = token
        self.session = session or requests.Session()
        self.poll_every = poll_every
        self.poll_timeout = poll_timeout

    def publish(self, video_url: str, caption: str) -> str:
        container = self._create_container(video_url, caption)
        self._wait_until_finished(container)
        return self._publish(container)

    def publishing_quota(self) -> dict:
        resp = http.read(self.session, "GET", f"{self.base}/{self.user_id}/content_publishing_limit",
                         "instagram quota", params={"fields": "quota_usage,config", "access_token": self.token})
        data = resp.json().get("data") or [{}]
        return data[0]

    def _create_container(self, video_url: str, caption: str) -> str:
        # Creating a container posts nothing, so an unclear answer here is safe to redo later.
        try:
            resp = http.write(self.session, "POST", f"{self.base}/{self.user_id}/media", "instagram container", data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": self.token,
            })
        except http.AmbiguousResult as exc:
            raise http.RetryLater(str(exc)) from exc
        return resp.json()["id"]

    def _wait_until_finished(self, container: str) -> None:
        deadline = time.monotonic() + self.poll_timeout
        while True:
            resp = http.read(self.session, "GET", f"{self.base}/{container}", "instagram container status",
                             params={"fields": "status_code,status", "access_token": self.token})
            body = resp.json()
            code = body.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise http.PlatformError(f"instagram container {code}: {body.get('status', '')}")
            if code == "PUBLISHED":
                raise http.AmbiguousResult(f"instagram container {container} is already published")
            if time.monotonic() >= deadline:
                raise http.RetryLater(f"instagram container {container} still {code} after {self.poll_timeout:.0f}s")
            time.sleep(self.poll_every)

    def _publish(self, container: str) -> str:
        try:
            resp = http.write(self.session, "POST", f"{self.base}/{self.user_id}/media_publish", "instagram publish",
                              data={"creation_id": container, "access_token": self.token})
        except http.PlatformError as exc:
            if "2207042" in str(exc):  # publishing rate limit
                raise http.RetryLater(str(exc)) from exc
            raise
        return resp.json()["id"]
