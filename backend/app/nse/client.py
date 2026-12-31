"""The only code that talks to NSE: plain GETs of the files and lists its website publishes, one at a
time with a pause between them, so a year's backfill is no more load than a person clicking."""

from __future__ import annotations

import time

import httpx

ARCHIVES = "https://nsearchives.nseindia.com"
SITE = "https://www.nseindia.in"
PAUSE_SECONDS = 0.5
TRIES = 3


class NotPublished(Exception):
    """The file is not there, or NSE served another day's in its place (it does, on a holiday)."""


class NseClient:
    def __init__(self, transport: httpx.BaseTransport | None = None, pause: float = PAUSE_SECONDS) -> None:
        self._http = httpx.Client(timeout=60, follow_redirects=True, transport=transport, headers={"User-Agent": "TradeBuddy-Research/1.0"})
        self._pause = pause

    def get(self, url: str) -> bytes:
        for attempt in range(1, TRIES + 1):
            time.sleep(self._pause * attempt**2)
            try:
                res = self._http.get(url)
            except httpx.TransportError:
                if attempt == TRIES:
                    raise
                continue
            if res.status_code == 404:
                raise NotPublished(url)
            if res.status_code < 500 or attempt == TRIES:
                res.raise_for_status()
                return res.content
        raise AssertionError("unreachable")

    def close(self) -> None:
        self._http.close()
