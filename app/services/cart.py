"""Per-user cart with hard diet/allergen/closed-restaurant guardrails."""

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ServiceError
from app.geo import travel_minutes, user_location
from app.models import Cart, CartItem, Dish, Restaurant, User
from app.timeutil import utcnow
from app.services.guardrails import check_dish_for_user

MAX_LINE_QTY = 99


def _empty_snapshot() -> dict:
    return {
        "restaurant": None,
        "items": [],
        "item_count": 0,
        "line_count": 0,
        "subtotal": 0,
        "total": 0,
        "eta_minutes": None,
        "fingerprint": _fingerprint(None, []),
        "warnings": [],
    }


def _fingerprint(restaurant_id: str | None, lines: list[tuple[str, int, int]]) -> str:
    payload = json.dumps(
        {"r": restaurant_id, "l": sorted([list(x) for x in lines])},
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart:
        return cart
    cart = Cart(user_id=user.id)
    db.add(cart)
    try:
        db.commit()
    except IntegrityError:  # another request created it first
        db.rollback()
        cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    db.refresh(cart)
    return cart


def _load_lines(db: Session, cart: Cart | None) -> tuple[list[CartItem], dict[str, Dish]]:
    if not cart:
        return [], {}
    lines = list(db.scalars(select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.dish_id)).all())
    if not lines:
        return [], {}
    dishes = db.scalars(select(Dish).where(Dish.id.in_([i.dish_id for i in lines]))).all()
    return lines, {d.id: d for d in dishes}


def get_cart_snapshot(db: Session, user: User) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    lines, dishes = _load_lines(db, cart)
    if not lines:
        return _empty_snapshot()

    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    if restaurant is None:
        return _empty_snapshot()
    u_lat, u_lng = user_location(user)
    travel = travel_minutes(restaurant.lat, restaurant.lng, u_lat, u_lng)

    items_out = []
    warnings: list[str] = []
    fp_lines: list[tuple[str, int, int]] = []
    subtotal = 0
    max_prep = 0
    for line in lines:
        dish = dishes.get(line.dish_id)
        if dish is None:
            continue
        compat = check_dish_for_user(dish, user)
        if not compat.ok:
            warnings.append(f"{dish.name} is no longer safe for your profile ({compat.message}). Remove it before ordering.")
        line_total = dish.price * line.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        fp_lines.append((dish.id, line.quantity, dish.price))
        items_out.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": line.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
                "veg_type": dish.veg_type,
                "jain_friendly": bool(dish.jain_friendly),
                "spice_level": dish.spice_level,
                "allergens": list(dish.allergens or []),
                "prep_minutes": dish.prep_minutes,
                "eta_minutes": int(dish.prep_minutes) + travel,
                "compatible": compat.ok,
            }
        )
    if not items_out:
        return _empty_snapshot()

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "is_open": bool(restaurant.is_open),
            "rating": restaurant.rating,
        },
        "items": items_out,
        "item_count": sum(i["quantity"] for i in items_out),
        "line_count": len(items_out),
        "subtotal": subtotal,
        "total": subtotal,
        "eta_minutes": int(max_prep) + travel,
        "fingerprint": _fingerprint(restaurant.id, fp_lines),
        "warnings": warnings,
    }


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1) -> dict:
    quantity = int(quantity)
    if abs(quantity) > MAX_LINE_QTY:
        raise ServiceError("INVALID_QUANTITY", f"Quantity change must be between -{MAX_LINE_QTY} and {MAX_LINE_QTY}.", status_code=400)

    dish = db.get(Dish, dish_id)
    if dish is None:
        raise ServiceError("DISH_NOT_FOUND", f"No dish with id {dish_id!r}. Use search_restaurants / get_menu to find valid dish ids.", status_code=404)

    cart = get_or_create_cart(db, user)
    existing = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))

    # Removing or reducing never needs a safety check.
    if quantity <= 0:
        if existing is None:
            raise ServiceError("ITEM_NOT_IN_CART", f"{dish.name} is not in your cart.", status_code=404)
        new_qty = 0 if quantity == 0 else existing.quantity + quantity
        if new_qty <= 0:
            db.delete(existing)
            db.flush()
        else:
            existing.quantity = new_qty
        _cleanup_cart(db, cart)
        db.commit()
        return get_cart_snapshot(db, user)

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        name = restaurant.name if restaurant else dish.restaurant_id
        raise ServiceError("CLOSED_RESTAURANT", f"{name} is currently closed and cannot accept orders.", status_code=409)

    compat = check_dish_for_user(dish, user)
    if not compat.ok:
        if any(r.startswith("allergen:") for r in compat.reasons):
            raise ServiceError(
                "ALLERGEN_BLOCKED",
                f"Cannot add {dish.name}: it {compat.message}. This dish is blocked for your allergen profile.",
                status_code=422,
            )
        raise ServiceError(
            "DIET_VIOLATION",
            f"Cannot add {dish.name}: it {compat.message}. This dish does not fit your {user.diet} diet.",
            status_code=422,
        )

    if existing is not None:
        new_qty = existing.quantity + quantity
        if new_qty > MAX_LINE_QTY:
            raise ServiceError("QUANTITY_LIMIT", f"You can order at most {MAX_LINE_QTY} of one dish.", status_code=400)
        existing.quantity = new_qty
    else:
        has_items = db.scalar(select(CartItem.id).where(CartItem.cart_id == cart.id).limit(1)) is not None
        if cart.restaurant_id and cart.restaurant_id != restaurant.id and has_items:
            other = db.get(Restaurant, cart.restaurant_id)
            other_name = other.name if other else cart.restaurant_id
            raise ServiceError(
                "CART_RESTAURANT_MISMATCH",
                f"Your cart already has items from {other_name}. {dish.name} ({dish.id}) belongs to {restaurant.name} "
                f"({restaurant.id}), and a cart can only hold one restaurant. Either add dishes from {other_name} "
                f"(get_menu with restaurant_id {cart.restaurant_id}), or remove those items first "
                "(add_to_cart with quantity=0 or a negative quantity), then add this dish.",
                status_code=409,
            )
        cart.restaurant_id = restaurant.id
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    cart.updated_at = utcnow()
    db.commit()
    return get_cart_snapshot(db, user)


def remove_cart_item(db: Session, user: User, dish_id: str) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart:
        existing = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))
        if existing is not None:
            db.delete(existing)
            db.flush()
            _cleanup_cart(db, cart)
            db.commit()
    return get_cart_snapshot(db, user)


def clear_cart(db: Session, user: User) -> dict:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart:
        for item in list(db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()):
            db.delete(item)
        cart.restaurant_id = None
        cart.updated_at = utcnow()
        db.commit()
    return _empty_snapshot()


def _cleanup_cart(db: Session, cart: Cart) -> None:
    """If removing items emptied the cart, detach the restaurant so a new one can be added."""
    remaining = db.scalar(select(CartItem.id).where(CartItem.cart_id == cart.id).limit(1))
    if remaining is None:
        cart.restaurant_id = None
    cart.updated_at = utcnow()


def cart_estimated_delivery(restaurant: Restaurant, max_prep_minutes: int, user: User) -> int:
    u_lat, u_lng = user_location(user)
    return int(max_prep_minutes) + travel_minutes(restaurant.lat, restaurant.lng, u_lat, u_lng)
