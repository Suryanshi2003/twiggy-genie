"""Restaurant search and menu reads with diet/allergen awareness and live ETA."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import ServiceError
from app.geo import CITY_CENTERS, city_center, delivery_eta_minutes, travel_minutes, user_location
from app.models import Dish, Restaurant, User
from app.sanitize import display_description
from app.services.guardrails import check_dish_for_user

SORTS = ("relevance", "rating", "eta", "price")

# Words that carry no menu-search meaning; price/ETA/spice are structured filters.
_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "for", "from", "in", "on", "at", "to", "with", "without", "no",
    "me", "i", "my", "some", "any", "something", "anything", "food", "dish", "dishes", "item", "items",
    "order", "want", "need", "get", "give", "find", "show", "have", "eat", "please",
    "under", "below", "less", "than", "within", "max", "around", "about", "upto", "up",
    "nice", "good", "best", "light", "quick", "quickly", "fast", "soon", "cheap", "budget", "affordable",
    "rs", "rupees", "inr", "min", "mins", "minutes", "minute", "delivery", "arrives", "arrive", "it",
}


def dish_public(dish, eta_minutes: int, *, compatible: bool = True, reasons: list[str] | None = None) -> dict:
    out = {
        "id": dish.id,
        "name": dish.name,
        "price": dish.price,
        "veg_type": dish.veg_type,
        "jain_friendly": bool(dish.jain_friendly),
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens or []),
        "prep_minutes": dish.prep_minutes,
        "eta_minutes": eta_minutes,
        "rating": dish.rating,
        "compatible": compatible,
    }
    if reasons:
        out["incompatible_reasons"] = reasons
    return out


def restaurant_public(r, *, distance_km: float | None = None, eta_minutes: int | None = None) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "description": display_description(r.description_safe),
        "rating": r.rating,
        "price_band": r.price_band,
        "open_hours": r.open_hours,
        "is_open": bool(r.is_open),
        "distance_km": round(distance_km, 2) if distance_km is not None else None,
        "eta_minutes": eta_minutes,
    }


def _match_score(r, tokens: list[str]) -> bool:
    haystack = f"{r.name} {r.cuisine} {r.description_safe}".lower()
    return any(tok in haystack for tok in tokens)


def search_restaurants(
    db: Session,
    user: User,
    *,
    query: str | None = None,
    cuisine: str | None = None,
    city: str | None = None,
    veg: bool | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    open_only: bool = True,
    sort_by: str = "relevance",
    limit: int = 8,
) -> dict:
    target_city = (city or user.city or "").strip()
    u_lat, u_lng = user_location(user)
    tokens: list[str] = []
    for raw in (query or "").lower().replace("₹", " ").split():
        tok = raw.strip(".,!?;:()[]{}\"'")
        if not tok or tok in _STOPWORDS or tok.isdigit():
            continue
        if tok in ("spicy",):
            if min_spice is None:
                min_spice = settings.spicy_min_level
            continue
        if tok in ("veg", "vegetarian"):
            if veg is None:
                veg = True
            continue
        tokens.append(tok)
    sort_by = sort_by if sort_by in SORTS else "relevance"
    limit = max(1, min(int(limit or 8), 20))

    restaurants = list(db.scalars(select(Restaurant)).all())
    supported_cities = sorted({r.city for r in restaurants})
    city_l = target_city.lower()
    candidates = [r for r in restaurants if r.city.lower() == city_l]

    applied = {
        "city": target_city or None,
        "query": query or None,
        "cuisine": cuisine or None,
        "veg": veg,
        "max_price": max_price,
        "min_rating": min_rating,
        "max_eta_minutes": max_eta_minutes,
        "min_spice": min_spice,
        "max_spice": max_spice,
        "open_only": open_only,
        "sort_by": sort_by,
    }

    results = []
    for r in candidates:
        if open_only and not r.is_open:
            continue
        if cuisine and cuisine.lower() not in r.cuisine.lower():
            continue
        if min_rating is not None and r.rating < float(min_rating):
            continue

        restaurant_hit = bool(tokens) and _match_score(r, tokens)
        travel = travel_minutes(r.lat, r.lng, u_lat, u_lng)
        matched_dishes = []
        for dish in r.dishes:
            compat = check_dish_for_user(dish, user)
            if not compat.ok:
                continue
            if veg is True and dish.veg_type != "veg":
                continue
            if veg is False and dish.veg_type == "veg":
                continue
            if max_price is not None and dish.price > int(max_price):
                continue
            if min_spice is not None and dish.spice_level < int(min_spice):
                continue
            if max_spice is not None and dish.spice_level > int(max_spice):
                continue
            if tokens and not restaurant_hit and not any(tok in dish.name.lower() for tok in tokens):
                continue
            eta = int(dish.prep_minutes) + travel
            if max_eta_minutes is not None and eta > int(max_eta_minutes):
                continue
            matched_dishes.append((dish, eta))

        if not matched_dishes:
            continue

        if sort_by == "eta":
            matched_dishes.sort(key=lambda p: (p[1], -p[0].rating, p[0].price))
        elif sort_by == "price":
            matched_dishes.sort(key=lambda p: (p[0].price, -p[0].rating, p[1]))
        else:
            matched_dishes.sort(key=lambda p: (-p[0].rating, p[1], p[0].price))

        eta_min = min(e for _, e in matched_dishes)
        min_price = min(d.price for d, _ in matched_dishes)
        distance_km = travel * settings.travel_speed_kmh / 60.0
        entry = restaurant_public(r, distance_km=distance_km, eta_minutes=eta_min)
        entry["total_matching_dishes"] = len(matched_dishes)
        entry["cheapest_matching_price"] = min_price
        entry["matched_dishes"] = [
            dish_public(d, eta) for d, eta in matched_dishes[:6]
        ]
        results.append(entry)

    if sort_by == "eta":
        results.sort(key=lambda e: (e["eta_minutes"], -e["rating"]))
    elif sort_by == "rating":
        results.sort(key=lambda e: (-e["rating"], e["eta_minutes"]))
    elif sort_by == "price":
        results.sort(key=lambda e: (e["cheapest_matching_price"], -e["rating"]))
    else:
        results.sort(key=lambda e: (-e["rating"], e["eta_minutes"], e["cheapest_matching_price"]))

    total_matched = len(results)
    page = results[:limit]
    out = {
        "restaurants": page,
        "count": len(page),
        "total_restaurants_matched": total_matched,
        "applied_filters": applied,
        "message": None,
    }
    if not page:
        if not target_city:
            out["message"] = f"No city given. Supported cities: {', '.join(supported_cities)}."
        elif city_l not in {c.lower() for c in supported_cities}:
            out["message"] = f"Unknown city {target_city!r}. Supported cities: {', '.join(supported_cities)}."
        else:
            out["message"] = (
                "No open restaurants with dishes matching all filters and your diet/allergen profile. "
                "Try relaxing price, ETA or cuisine, or ask the user what they prefer."
            )
    return out


def get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    r = db.get(Restaurant, restaurant_id)
    if not r:
        raise ServiceError("RESTAURANT_NOT_FOUND", f"No restaurant with id {restaurant_id!r}.", status_code=404)
    u_lat, u_lng = user_location(user)
    travel = travel_minutes(r.lat, r.lng, u_lat, u_lng)
    dishes_out = []
    for dish in sorted(r.dishes, key=lambda d: d.id):
        compat = check_dish_for_user(dish, user)
        dishes_out.append(
            dish_public(
                dish,
                int(dish.prep_minutes) + travel,
                compatible=compat.ok,
                reasons=compat.reasons,
            )
        )
    entry = restaurant_public(r, distance_km=travel * settings.travel_speed_kmh / 60.0)
    note = None
    if not r.is_open:
        note = f"{r.name} is currently closed and cannot accept orders."
    return {
        "restaurant": entry,
        "dishes": dishes_out,
        "dish_count": len(dishes_out),
        "compatible_dish_count": sum(1 for d in dishes_out if d["compatible"]),
        "note": note,
    }


def get_restaurant(db: Session, user: User, restaurant_id: str) -> dict:
    return get_menu(db, user, restaurant_id)


def supported_cities() -> list[str]:
    return sorted(CITY_CENTERS.keys())
