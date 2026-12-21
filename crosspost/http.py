"""Small HTTP helpers shared by the platform clients.

The one rule that matters: a request that may have reached the platform is
never sent twice. Reads are retried; writes are retried only when the
connection was never made.
"""

from __future__ import annotations

import time

import requests


class PlatformError(Exception):
    """The platform answered with an error. Safe to retry on a later run."""


class RetryLater(PlatformError):
    """Rate limit or temporary trouble. Try again on a later run."""


class AmbiguousResult(Exception):
    """A write may or may not have gone through. Never retried automatically:
    a person checks the account first, so nothing is posted twice."""


def _raise_for(resp: requests.Response, what: str) -> None:
    if resp.status_code < 400:
        return
    try:
        detail = resp.json()
    except ValueError:
        detail = resp.text[:300]
    if resp.status_code == 429 or resp.status_code >= 500:
        raise RetryLater(f"{what}: HTTP {resp.status_code}: {detail}")
    raise PlatformError(f"{what}: HTTP {resp.status_code}: {detail}")


def read(session: requests.Session, method: str, url: str, what: str, tries: int = 3, **kw) -> requests.Response:
    """A request with no side effects: retried on network errors and 5xx."""
    kw.setdefault("timeout", 60)
    last: Exception | None = None
    for attempt in range(tries):
        try:
            resp = session.request(method, url, **kw)
        except requests.RequestException as exc:
            last = exc
        else:
            if resp.status_code < 500 or attempt == tries - 1:
                _raise_for(resp, what)
                return resp
            last = RetryLater(f"{what}: HTTP {resp.status_code}")
        time.sleep(min(2 ** attempt, 10))
    raise RetryLater(f"{what}: {last}")


def write(session: requests.Session, method: str, url: str, what: str, **kw) -> requests.Response:
    """A request that changes something on the platform."""
    kw.setdefault("timeout", 120)
    for attempt in range(2):
        try:
            resp = session.request(method, url, **kw)
        except requests.ConnectTimeout as exc:
            # The connection never opened, so nothing was sent.
            if attempt == 0:
                time.sleep(2)
                continue
            raise RetryLater(f"{what}: {exc}") from exc
        except requests.RequestException as exc:
            # Read timeout, reset mid-request, etc: the platform may have it.
            raise AmbiguousResult(f"{what}: no clear answer ({type(exc).__name__}); check the account before retrying") from exc
        _raise_for(resp, what)
        return resp
    raise AssertionError("unreachable")
