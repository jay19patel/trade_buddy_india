"""Events: something worth knowing happened, in the API or in the Celery worker.

`publish` writes it to the event log, from either process. The API's `EventHub` follows that table and
pushes every new row to the open dashboards, so the database is the only thing the two share.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Any

from sqlmodel import col, func, select

from app.core.db import session
from app.core.models import EventLog

log = logging.getLogger(__name__)

CLIENT_QUEUE = 500  # a browser tab that stops reading loses its oldest events
TAIL_SECONDS = 2.0


def publish(type: str, message: str = "", level: str = "info", **data: Any) -> None:
    with session() as s:
        s.add(EventLog(ts=time.time(), type=type, level=level, message=message, data=data or None))
        s.commit()
    if level != "info":
        log.log(logging.ERROR if level == "error" else logging.WARNING, "%s: %s", type, message)


class EventHub:
    def __init__(self) -> None:
        self._clients: set[asyncio.Queue[dict[str, Any]]] = set()
        self._task: asyncio.Task[None] | None = None
        self._last = 0

    def start(self) -> None:
        with session() as s:
            self._last = s.exec(select(func.max(EventLog.id))).one() or 0
        self._task = asyncio.create_task(self._tail(), name="events:tail")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    def connect(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(CLIENT_QUEUE)
        self._clients.add(queue)
        return queue

    def disconnect(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._clients.discard(queue)

    @property
    def clients(self) -> int:
        return len(self._clients)

    def push(self) -> None:
        """Every event stored since the last call, to every dashboard; a ping when there is none, so a
        dashboard can tell a quiet socket from a dead one."""
        with session() as s:
            rows = s.exec(select(EventLog).where(col(EventLog.id) > self._last).order_by(col(EventLog.id)).limit(CLIENT_QUEUE)).all()
        if rows:
            self._last = rows[-1].id or self._last
        for payload in [r.model_dump() for r in rows] or [{"type": "Ping"}]:
            for client in list(self._clients):
                if client.full():
                    client.get_nowait()
                client.put_nowait(payload)

    async def _tail(self) -> None:
        while True:
            await asyncio.sleep(TAIL_SECONDS)
            try:
                self.push()
            except Exception:
                log.exception("event_tail_failed")
