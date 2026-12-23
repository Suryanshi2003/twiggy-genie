"""Order-status simulator: drives PLACED -> ... -> DELIVERED and publishes SSE events."""

import asyncio
import logging

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.events import order_bus
from app.models import Order
from app.services.lifecycle import TERMINAL, sync_order_status
from app.services.orders import order_event

logger = logging.getLogger("twiggy.simulator")


def tick_once() -> int:
    """Advance every non-terminal order to the status its placed_at implies."""
    changed_count = 0
    with SessionLocal() as db:
        orders = db.scalars(select(Order).where(Order.status.notin_(list(TERMINAL)))).all()
        for order in orders:
            changed, old, new = sync_order_status(order)
            if not changed:
                continue
            db.commit()
            changed_count += 1
            logger.info("order %s: %s -> %s", order.id, old, new)
            order_bus.publish_threadsafe(order.id, order_event(order))
    return changed_count


async def simulator_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(tick_once)
        except Exception:  # keep the ticker alive across transient DB errors
            logger.exception("simulator tick failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.simulator_tick_seconds)
        except asyncio.TimeoutError:
            pass
