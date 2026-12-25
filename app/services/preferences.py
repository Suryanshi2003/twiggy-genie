"""Preference memory ("your usual") and time-of-day suggestions."""

from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Order, User
from app.timeutil import as_utc, utcnow

IST = timezone(timedelta(hours=5, minutes=30))


def usual_order_summary(db: Session, user: User) -> dict | None:
    """The user's most frequently ordered combination (restaurant + dishes)."""
    orders = list(
        db.scalars(
            select(Order).where(Order.user_id == user.id, Order.status != "CANCELLED").order_by(Order.placed_at.desc()).limit(50)
        ).all()
    )
    if not orders:
        return None

    dish_counts: Counter[str] = Counter()
    dish_meta: dict[str, dict] = {}
    restaurant_counts: Counter[str] = Counter()
    restaurant_names: dict[str, str] = {}
    last_ordered: dict[str, datetime] = {}
    for order in orders:
        restaurant_counts[order.restaurant_id] += 1
        restaurant_names[order.restaurant_id] = order.restaurant_name
        placed = as_utc(order.placed_at)
        prev = last_ordered.get(order.restaurant_id)
        if prev is None or placed > prev:
            last_ordered[order.restaurant_id] = placed
        for item in order.items or []:
            dish_counts[item["dish_id"]] += int(item.get("quantity", 1))
            dish_meta[item["dish_id"]] = {k: item.get(k) for k in ("dish_id", "name", "unit_price")}

    if not dish_counts:
        return None
    top_restaurant = restaurant_counts.most_common(1)[0][0]
    # Prefer items from the most recent order at the top restaurant
    recent_at_restaurant = next((o for o in orders if o.restaurant_id == top_restaurant), orders[0])
    usual_items = [
        {"dish_id": i["dish_id"], "name": i["name"], "quantity": i.get("quantity", 1), "unit_price": i.get("unit_price")}
        for i in recent_at_restaurant.items or []
    ]
    return {
        "restaurant_id": top_restaurant,
        "restaurant_name": restaurant_names.get(top_restaurant, top_restaurant),
        "items": usual_items,
        "items_summary": ", ".join(f"{i['quantity']}x {i['name']}" for i in usual_items),
        "order_count": restaurant_counts[top_restaurant],
        "total_orders": len(orders),
        "last_ordered_at": last_ordered[top_restaurant].isoformat() if last_ordered.get(top_restaurant) else None,
    }


def recent_orders_brief(db: Session, user: User, limit: int = 3) -> list[dict]:
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(limit)
    ).all()
    out = []
    for o in orders:
        out.append(
            {
                "order_id": o.id,
                "restaurant_name": o.restaurant_name,
                "items_summary": ", ".join(f"{i['quantity']}x {i['name']}" for i in (o.items or [])),
                "total": o.total,
                "status": o.status,
                "placed_at": as_utc(o.placed_at).isoformat(),
            }
        )
    return out


def time_of_day(now: datetime | None = None) -> str:
    hour = (now or utcnow()).astimezone(IST).hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "snacks"
    if 19 <= hour < 23:
        return "dinner"
    return "late_night"


def suggestions(db: Session, user: User) -> list[dict]:
    """Prompt chips for the chat UI: usual order + time-of-day ideas."""
    chips: list[dict] = []
    usual = usual_order_summary(db, user)
    if usual:
        chips.append(
            {
                "kind": "usual",
                "label": f"Your usual from {usual['restaurant_name']}?",
                "prompt": f"Order my usual from {usual['restaurant_name']}",
            }
        )
    slot = time_of_day()
    diet_phrase = {"veg": "veg", "jain": "Jain", "eggetarian": "eggetarian", "nonveg": ""}.get(user.diet, "")
    slot_prompts = {
        "breakfast": (f"Suggest a quick {diet_phrase} breakfast under ₹250".strip(), "Breakfast ideas"),
        "lunch": (f"Get me a light {diet_phrase} lunch".strip(), "Light lunch"),
        "snacks": (f"Something nice to snack on under ₹150".strip(), "Evening snack"),
        "dinner": (f"Plan a {diet_phrase} dinner for tonight under ₹400".strip(), "Dinner tonight"),
        "late_night": (f"Late-night craving: something {diet_phrase} under ₹300".strip(), "Late-night craving"),
    }
    prompt, label = slot_prompts[slot]
    prompt = " ".join(prompt.split())
    chips.append({"kind": "time_of_day", "label": label, "prompt": prompt})
    chips.append(
        {
            "kind": "hinglish",
            "label": "Hinglish: kuch spicy",
            "prompt": "Mujhe kuch spicy veg khana hai under ₹300, jaldi aaye",
        }
    )
    return chips[:4]
