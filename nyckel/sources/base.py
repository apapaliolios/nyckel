from __future__ import annotations

import random
import time

import httpx

from ..models import Listing

BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
}


def client() -> httpx.Client:
    return httpx.Client(headers=BROWSER_HEADERS, timeout=25, follow_redirects=True, http2=False)


def polite_get(c: httpx.Client, url: str, **kw) -> httpx.Response:
    """GET with 3 retries + jittered back-off; never hammers a site."""
    for attempt in range(3):
        try:
            r = c.get(url, **kw)
            if r.status_code in (429, 502, 503):
                raise httpx.HTTPStatusError("busy", request=r.request, response=r)
            r.raise_for_status()
            return r
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt + random.random())
    raise RuntimeError("unreachable")


class Source:
    name = "base"

    def fetch(self) -> list[Listing]:  # pragma: no cover - interface
        raise NotImplementedError
