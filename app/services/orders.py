"""Preview -> place (confirmation-gated) -> track -> cancel."""

import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import ServiceError
from app.events import order_bus
from app.models import Cart, CartItem, Dish, Order, OrderConfirmation, Restaurant, User
from app.services import cart as cart_service
from app.services.guardrails import check_dish_for_user
from app.services.lifecycle import (
    CANCELLABLE,
    STAGES,
    TERMINAL,
    compute_status,
    sync_order_status,
    timeline_with_missing,
)
from app.timeutil import as_utc, utcnow

_ITEM_SNAPSHOT_KEYS = ("dish_id", "name", "quantity", "unit_price", "line_total", "veg_type", "jain_friendly", "spice_level", "allergens")


def _iso(dt) -> str | None:
    dt = as_utc(dt) if dt is not None else None
    return dt.isoformat() if dt else None


def _revalidate_items(db: Session, user: User, items: list[dict]) -> Restaurant:
    """Re-check diet/allergen/open rules against the current profile and catalog."""
    restaurant: Restaurant | None = None
    for item in items:
        dish = db.get(Dish, item["dish_id"])
        if dish is None:
            raise ServiceError("DISH_UNAVAILABLE", f"{item.get('name', item['dish_id'])} is no longer on the menu. Remove it from the cart.", status_code=409)
        compat = check_dish_for_user(dish, user)
        if not compat.ok:
            if any(r.startswith("allergen:") for r in compat.reasons):
                raise ServiceError("ALLERGEN_BLOCKED", f"{dish.name} {compat.message}. Remove it from the cart to continue.", status_code=422)
            raise ServiceError("DIET_VIOLATION", f"{dish.name} {compat.message}. Remove it from the cart to continue.", status_code=422)
        restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise ServiceError("EMPTY_CART", "Your cart is empty.", status_code=400)
    if not restaurant.is_open:
        raise ServiceError("CLOSED_RESTAURANT", f"{restaurant.name} is currently closed and cannot accept orders. Remove its items or try another restaurant.", status_code=409)
    return restaurant


def preview_order(db: Session, user: User, acknowledge_high_value: bool = False) -> dict:
    snapshot = cart_service.get_cart_snapshot(db, user)
    if snapshot["item_count"] == 0 or not snapshot["restaurant"]:
        raise ServiceError("EMPTY_CART", "Your cart is empty. Add dishes with add_to_cart before previewing an order.", status_code=400)

    restaurant = _revalidate_items(db, user, snapshot["items"])
    total = snapshot["total"]
    high_value = total > settings.high_value_limit
    ack = bool(acknowledge_high_value)
    requires_extra = high_value and not ack
    over_budget = user.budget is not None and total > user.budget
    now = utcnow()
    expires = now + timedelta(minutes=settings.confirmation_ttl_minutes)

    conf = OrderConfirmation(
        user_id=user.id,
        cart_fingerprint=snapshot["fingerprint"],
        snapshot={
            "restaurant": snapshot["restaurant"],
            "items": snapshot["items"],
            "item_count": snapshot["item_count"],
            "total": total,
            "eta_minutes": snapshot["eta_minutes"],
        },
        total=total,
        high_value=high_value,
        high_value_acknowledged=ack if high_value else False,
        expires_at=expires,
    )
    db.add(conf)
    db.commit()
    db.refresh(conf)

    item_brief = [
        {"dish_id": i["dish_id"], "name": i["name"], "quantity": i["quantity"], "unit_price": i["unit_price"], "line_total": i["line_total"]}
        for i in snapshot["items"]
    ]
    parts = [
        f"Order from {restaurant.name}: {snapshot['item_count']} item(s), total ₹{total}, ETA ~{snapshot['eta_minutes']} min."
    ]
    if requires_extra:
        parts.append(
            f"Total ₹{total} is above ₹{settings.high_value_limit}. Show this total to the user and ask them to confirm again; "
            "after an explicit yes, call preview_order(acknowledge_high_value=true) and place the order with the new confirmation id."
        )
    elif over_budget:
        parts.append(f"Note: this is above the user's default budget of ₹{user.budget}.")
    parts.append(f"Confirmation id valid for {settings.confirmation_ttl_minutes} minutes. Show this summary to the user and wait for their explicit yes before calling place_order.")

    return {
        "confirmation_id": conf.id,
        "expires_at": _iso(conf.expires_at),
        "expires_in_seconds": int(settings.confirmation_ttl_minutes * 60),
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "items": item_brief,
        "item_count": snapshot["item_count"],
        "subtotal": total,
        "total": total,
        "eta_minutes": snapshot["eta_minutes"],
        "budget": user.budget,
        "over_budget": over_budget,
        "high_value": high_value,
        "high_value_limit": settings.high_value_limit,
        "high_value_acknowledged": bool(high_value and ack),
        "requires_extra_confirmation": requires_extra,
        "message": " ".join(parts),
    }


def _new_order_id(db: Session) -> str:
    for _ in range(10):
        oid = "ORD-" + secrets.token_hex(4).upper()
        if db.get(Order, oid) is None:
            return oid
    raise ServiceError("ORDER_ID_ERROR", "Could not allocate an order id, please retry.", status_code=500)


def place_order(db: Session, user: User, confirmation_id: str) -> dict:
    conf = db.get(OrderConfirmation, (confirmation_id or "").strip())
    if conf is None or conf.user_id != user.id:
        raise ServiceError(
            "INVALID_CONFIRMATION",
            "Unknown confirmation id. Call preview_order first, show the preview to the user, and only place the order with the confirmation id it returned.",
            status_code=400,
        )
    now = utcnow()
    if conf.used_at is not None:
        extra = f" It already created order {conf.order_id}." if conf.order_id else ""
        raise ServiceError("CONFIRMATION_ALREADY_USED", f"This confirmation id was already used.{extra} Do not place twice.", status_code=409)
    if as_utc(conf.expires_at) <= now:
        raise ServiceError("CONFIRMATION_EXPIRED", "This confirmation expired. Call preview_order again and re-confirm with the user.", status_code=410)
    if conf.high_value and not conf.high_value_acknowledged:
        raise ServiceError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Order total ₹{conf.total} is above ₹{settings.high_value_limit}. Ask the user to confirm again, then call "
            "preview_order(acknowledge_high_value=true) and place the order with the new confirmation id.",
            status_code=409,
        )

    snapshot = cart_service.get_cart_snapshot(db, user)
    if snapshot["item_count"] == 0 or snapshot["fingerprint"] != conf.cart_fingerprint:
        raise ServiceError(
            "CONFIRMATION_STALE",
            "The cart changed after this preview, so the confirmation no longer matches what the user saw. Call preview_order again and confirm the new summary with the user.",
            status_code=409,
        )

    restaurant = _revalidate_items(db, user, snapshot["items"])
    items = [{k: i.get(k) for k in _ITEM_SNAPSHOT_KEYS} for i in snapshot["items"]]
    address = (user.address or "").strip() or f"Default address, {user.city}"

    order = Order(
        id=_new_order_id(db),
        user_id=user.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=items,
        item_count=snapshot["item_count"],
        subtotal=snapshot["total"],
        total=snapshot["total"],
        status="PLACED",
        eta_minutes=snapshot["eta_minutes"],
        address=address,
        confirmation_id=conf.id,
        timeline=[{"status": "PLACED", "at": now.isoformat()}],
        placed_at=now,
        updated_at=now,
    )
    db.add(order)
    conf.used_at = now
    conf.order_id = order.id
    db.flush()

    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is not None:
        for item in list(db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()):
            db.delete(item)
        cart.restaurant_id = None
        cart.updated_at = now
    db.commit()

    out = order_to_dict(order, now)
    order_bus.publish_threadsafe(order.id, order_event(order, now))
    return out


def order_to_dict(order: Order, now=None) -> dict:
    now = now or utcnow()
    if order.status == "CANCELLED":
        status = "CANCELLED"
        next_status = None
        next_change = None
        can_cancel = False
    elif order.status == "DELIVERED":
        status = "DELIVERED"
        next_status = None
        next_change = None
        can_cancel = False
    else:
        status, idx, next_change = compute_status(order.placed_at, now)
        next_status = STAGES[idx + 1] if idx + 1 < len(STAGES) else None
        can_cancel = status in CANCELLABLE
    return {
        "order_id": order.id,
        "status": status,
        "restaurant": {"id": order.restaurant_id, "name": order.restaurant_name},
        "items": order.items,
        "item_count": order.item_count,
        "subtotal": order.subtotal,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "address": order.address,
        "placed_at": _iso(order.placed_at),
        "updated_at": _iso(order.updated_at),
        "cancelled_at": _iso(order.cancelled_at),
        "timeline": timeline_with_missing(order, now),
        "stages": list(STAGES),
        "can_cancel": can_cancel,
        "next_status": next_status,
        "next_change_in_seconds": round(next_change, 1) if next_change is not None else None,
    }


def order_event(order: Order, now=None) -> dict:
    return {"type": "order_update", **order_to_dict(order, now)}


def _get_owned_order(db: Session, user: User, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ServiceError("ORDER_NOT_FOUND", f"No order {order_id!r} found for this user.", status_code=404)
    return order


def _latest_order(db: Session, user: User, *, active_only: bool = False) -> Order | None:
    q = select(Order).where(Order.user_id == user.id)
    if active_only:
        q = q.where(Order.status.notin_(list(TERMINAL)))
    return db.scalar(q.order_by(Order.placed_at.desc()).limit(1))


def track_order(db: Session, user: User, order_id: str | None = None) -> dict:
    order = _get_owned_order(db, user, order_id) if order_id else _latest_order(db, user)
    if order is None:
        raise ServiceError("NO_ORDERS", "You have no orders yet.", status_code=404)
    now = utcnow()
    changed, _old, _new = sync_order_status(order, now)
    if changed:
        db.commit()
        order_bus.publish_threadsafe(order.id, order_event(order, now))
    return order_to_dict(order, now)


def cancel_order(db: Session, user: User, order_id: str | None = None) -> dict:
    if order_id:
        order = _get_owned_order(db, user, order_id)
    else:
        order = _latest_order(db, user, active_only=True)
        if order is None:
            latest = _latest_order(db, user)
            if latest is None:
                raise ServiceError("NO_ORDERS", "You have no orders to cancel.", status_code=404)
            order = latest
    now = utcnow()
    changed, _old, _new = sync_order_status(order, now)
    if changed:
        db.commit()
    live, _idx, _ = compute_status(order.placed_at, now)
    if order.status == "CANCELLED":
        raise ServiceError("ORDER_ALREADY_CANCELLED", f"Order {order.id} is already cancelled.", status_code=409)
    if order.status == "DELIVERED" or live == "DELIVERED":
        raise ServiceError("ORDER_NOT_CANCELLABLE", f"Order {order.id} is already DELIVERED and cannot be cancelled.", status_code=409)
    if live not in CANCELLABLE:
        raise ServiceError("ORDER_NOT_CANCELLABLE", f"Order {order.id} is already {live} and can no longer be cancelled.", status_code=409)

    timeline = list(order.timeline or [])
    timeline.append({"status": "CANCELLED", "at": now.isoformat()})
    order.status = "CANCELLED"
    order.timeline = timeline
    order.cancelled_at = now
    order.updated_at = now
    db.commit()
    out = order_to_dict(order, now)
    order_bus.publish_threadsafe(order.id, order_event(order, now))
    return out


def list_orders(db: Session, user: User, limit: int = 10) -> list[dict]:
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(max(1, min(limit, 50)))
    ).all()
    now = utcnow()
    return [order_to_dict(o, now) for o in orders]
