"""Tiny in-process pub/sub for live order-status events (SSE)."""

import asyncio
from typing import Any


class OrderEventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, order_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subs.setdefault(order_id, set()).add(q)
        return q

    def unsubscribe(self, order_id: str, q: asyncio.Queue) -> None:
        subs = self._subs.get(order_id)
        if not subs:
            return
        subs.discard(q)
        if not subs:
            self._subs.pop(order_id, None)

    def publish(self, order_id: str, event: dict[str, Any]) -> None:
        for q in list(self._subs.get(order_id, ())):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def publish_threadsafe(self, order_id: str, event: dict[str, Any]) -> None:
        """Safe to call from sync code / worker threads (MCP tools, REST handlers)."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self.publish, order_id, event)
        except RuntimeError:
            pass


order_bus = OrderEventBus()
