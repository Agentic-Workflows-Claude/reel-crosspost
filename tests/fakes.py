"""A scripted stand-in for requests.Session, so tests never touch the network."""

from __future__ import annotations

import json as jsonlib

import requests


def response(status: int = 200, body=None, headers: dict | None = None, raw: bytes = b"") -> requests.Response:
    resp = requests.Response()
    resp.status_code = status
    resp.headers.update(headers or {})
    if body is not None:
        resp._content = jsonlib.dumps(body).encode()
    else:
        resp._content = raw
    return resp


class FakeSession:
    """Each expected call is (METHOD, url fragment, response or exception),
    answered strictly in order."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        assert self.script, f"unexpected call {method} {url}"
        want_method, fragment, answer = self.script.pop(0)
        assert method == want_method and fragment in url, f"expected {want_method} *{fragment}*, got {method} {url}"
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def put(self, url, **kw):
        return self.request("PUT", url, **kw)

    def head(self, url, **kw):
        return self.request("HEAD", url, **kw)

    def done(self):
        assert not self.script, f"calls never made: {self.script}"
