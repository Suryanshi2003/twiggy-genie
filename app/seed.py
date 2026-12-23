"""Seed the database from data/twiggy_genie_v1 (idempotent).

Run manually:  python -m app.seed
Also called on startup when AUTO_SEED=true and the catalog is empty.
"""

import json
import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, init_db
from app.models import Dish, Order, Restaurant, Token, User
from app.sanitize import sanitize_description
from app.security import generate_token, hash_password, hash_token, normalize_allergens
from app.timeutil import utcnow

DATA_DIR = Path(settings.data_dir)


def _load_json(name: str):
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def seed_catalog(db: Session) -> dict:
    """Insert restaurants/dishes that are not in the DB yet. Returns counts added."""
    restaurants = _load_json("restaurants.json")
    dishes = _load_json("dishes.json")

    existing_r = set(db.scalars(select(Restaurant.id)).all())
    added_r = 0
    for r in restaurants:
        if r["id"] in existing_r:
            continue
        safe, changed = sanitize_description(r.get("description", ""))
        db.add(
            Restaurant(
                id=r["id"],
                name=r["name"],
                city=r["city"],
                cuisine=r["cuisine"],
                description=r.get("description", ""),
                description_safe=safe,
                description_sanitized=changed,
                lat=float(r["lat"]),
                lng=float(r["lng"]),
                rating=float(r["rating"]),
                open_hours=r.get("open_hours", ""),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 1)),
            )
        )
        added_r += 1

    existing_d = set(db.scalars(select(Dish.id)).all())
    added_d = 0
    for d in dishes:
        if d["id"] in existing_d:
            continue
        db.add(
            Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=d["veg_type"],
                jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 1)),
                allergens=list(d.get("allergens") or []),
                price=int(d["price"]),
                prep_minutes=int(d["prep_minutes"]),
                rating=float(d.get("rating", 0)),
            )
        )
        added_d += 1

    db.commit()
    return {"restaurants_added": added_r, "dishes_added": added_d}


def _ensure_user(db: Session, *, email: str, password: str, name: str, diet: str, allergens: list[str], city: str, address: str, budget: int) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user:
        return user
    user = User(
        email=email,
        password_hash=hash_password(password),
        name=name,
        diet=diet,
        allergens=normalize_allergens(allergens),
        city=city,
        address=address,
        budget=budget,
    )
    db.add(user)
    db.flush()
    return user


def _seed_demo_history(db: Session, demo: User) -> None:
    """One delivered past order so preference memory ("your usual") has something to show."""
    has_orders = db.scalar(select(Order.id).where(Order.user_id == demo.id).limit(1))
    if has_orders:
        return
    restaurant = db.get(Restaurant, "R001")
    if not restaurant:
        return
    dishes = list(db.scalars(select(Dish).where(Dish.restaurant_id == "R001").order_by(Dish.id)).all())
    if not dishes:
        return
    picks = []
    for keyword in ("Masala Dosa", "Idli Sambar"):
        match = next((d for d in dishes if keyword.lower() in d.name.lower()), None)
        if match and match not in picks:
            picks.append(match)
    if not picks:
        picks = dishes[:2]
    items = [
        {
            "dish_id": d.id,
            "name": d.name,
            "quantity": 1,
            "unit_price": d.price,
            "line_total": d.price,
            "allergens": list(d.allergens or []),
            "veg_type": d.veg_type,
        }
        for d in picks
    ]
    total = sum(i["line_total"] for i in items)
    placed = utcnow() - timedelta(days=2)
    stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    timeline = [{"status": s, "at": (placed + timedelta(minutes=i * 5)).isoformat()} for i, s in enumerate(stages)]
    db.add(
        Order(
            id="ORD-DEMO0001",
            user_id=demo.id,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            items=items,
            item_count=len(items),
            subtotal=total,
            total=total,
            status="DELIVERED",
            eta_minutes=35,
            address=demo.address or demo.city,
            confirmation_id=None,
            timeline=timeline,
            placed_at=placed,
            updated_at=placed + timedelta(minutes=25),
        )
    )
    db.commit()


def seed_demo_users(db: Session) -> None:
    demo = _ensure_user(
        db,
        email="demo@twiggy.test",
        password="twiggy123",
        name="Demo User",
        diet="nonveg",
        allergens=[],
        city="Bengaluru",
        address="Indiranagar, Bengaluru",
        budget=600,
    )
    _ensure_user(
        db,
        email="veg@twiggy.test",
        password="twiggy123",
        name="Veg Demo",
        diet="veg",
        allergens=["peanut"],
        city="Bengaluru",
        address="Koramangala, Bengaluru",
        budget=500,
    )
    _seed_demo_history(db, demo)
    db.commit()


def is_catalog_empty(db: Session) -> bool:
    return db.scalar(select(Restaurant.id).limit(1)) is None


def seed_all(db: Session) -> dict:
    counts = seed_catalog(db)
    seed_demo_users(db)
    return counts


def main() -> int:
    init_db()
    with SessionLocal() as db:
        counts = seed_all(db)
        print(f"Seed complete: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
