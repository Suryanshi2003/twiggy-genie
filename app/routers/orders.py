import asyncio
import json
from typing import AsyncIterator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.errors import ServiceError
from app.events import order_bus
from app.models import Order, User
from app.schemas import OrderListOutput, OrderOutput, PlaceOrderRequest, PreviewOutput, PreviewRequest
from app.services import orders as orders_service
from app.services.lifecycle import TERMINAL, sync_order_status
from app.timeutil import utcnow

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=PreviewOutput)
def preview_order(
    payload: PreviewRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ack = bool(payload.acknowledge_high_value) if payload else False
    return orders_service.preview_order(db, user, acknowledge_high_value=ack)


@router.post("", response_model=OrderOutput, status_code=201)
def place_order(payload: PlaceOrderRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return orders_service.place_order(db, user, payload.confirmation_id)


@router.get("", response_model=OrderListOutput)
def list_orders(limit: int = Query(default=10, ge=1, le=50), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orders = orders_service.list_orders(db, user, limit=limit)
    return {"orders": orders, "count": len(orders)}


@router.get("/{order_id}", response_model=OrderOutput)
def track_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return orders_service.track_order(db, user, order_id)


@router.post("/{order_id}/cancel", response_model=OrderOutput)
def cancel_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return orders_service.cancel_order(db, user, order_id)


def _sse(event: dict) -> str:
    return f"event: {event.get('type', 'message')}\ndata: {json.dumps(event)}\n\n"


@router.get("/{order_id}/events")
async def order_events(order_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Server-Sent Events stream of live order-status updates (G3)."""
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ServiceError("ORDER_NOT_FOUND", f"No order {order_id!r} found for this user.", status_code=404)
    changed, _old, _new = sync_order_status(order, utcnow())
    if changed:
        db.commit()
    first = orders_service.order_event(order)

    async def gen() -> AsyncIterator[str]:
        queue = order_bus.subscribe(order_id)
        try:
            yield _sse(first)
            if first["status"] in TERMINAL:
                yield "event: end\ndata: {}\n\n"
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield _sse(event)
                if event.get("status") in TERMINAL:
                    yield "event: end\ndata: {}\n\n"
                    break
        finally:
            order_bus.unsubscribe(order_id, queue)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
