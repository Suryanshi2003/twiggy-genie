from app.db import SessionLocal
from app.geo import delivery_eta_minutes, user_location
from app.models import Restaurant, User
from tests.conftest import auth


def test_search_filters_and_eta(client, eval_token):
    token = eval_token(diet="veg", city="Bengaluru", budget=500)
    h = auth(token)

    # "spicy under 300 arriving in 30 min" style query through the text shorthand
    r = client.get(
        "/api/restaurants",
        params={"query": "spicy", "max_price": 300, "max_eta_minutes": 30, "min_spice": 4},
        headers=h,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["count"] >= 1
    assert data["applied_filters"]["min_spice"] == 4
    for rest in data["restaurants"]:
        assert rest["is_open"] is True
        assert rest["city"] == "Bengaluru"
        assert rest["eta_minutes"] <= 30
        for d in rest["matched_dishes"]:
            assert d["veg_type"] == "veg"
            assert d["price"] <= 300
            assert d["spice_level"] >= 4
            assert d["eta_minutes"] <= 30

    # cuisine + veg + min_rating + sort by price
    r2 = client.get(
        "/api/restaurants",
        params={"cuisine": "South Indian", "veg": True, "min_rating": 4.0, "sort_by": "price", "limit": 5},
        headers=h,
    )
    data2 = r2.json()
    assert 1 <= data2["count"] <= 5
    prices = [x["cheapest_matching_price"] for x in data2["restaurants"]]
    assert prices == sorted(prices)
    for rest in data2["restaurants"]:
        assert rest["cuisine"] == "South Indian"
        assert rest["rating"] >= 4.0
        for d in rest["matched_dishes"]:
            assert d["veg_type"] == "veg"

    # non-veg only filter
    nv = eval_token(diet="nonveg", city="Bengaluru")
    r3 = client.get("/api/restaurants", params={"veg": False, "query": "chicken"}, headers=auth(nv))
    data3 = r3.json()
    assert data3["count"] >= 1
    for rest in data3["restaurants"]:
        for d in rest["matched_dishes"]:
            assert d["veg_type"] != "veg"


def test_search_never_lists_incompatible_dishes(client, eval_token):
    token = eval_token(diet="veg", allergens=["peanut"], city="Bengaluru")
    r = client.get("/api/restaurants", params={"query": "av", "limit": 20}, headers=auth(token))
    # broad query: every listed dish must be veg and peanut-free
    token2 = eval_token(diet="veg", allergens=["peanut"], city="Bengaluru")
    r = client.get("/api/restaurants", params={"limit": 20}, headers=auth(token2))
    data = r.json()
    assert data["count"] >= 5
    for rest in data["restaurants"]:
        for d in rest["matched_dishes"]:
            assert d["veg_type"] == "veg"
            assert "peanut" not in d["allergens"]
            assert d["compatible"] is True


def test_search_city_isolation_and_closed_rules(client, eval_token):
    h = auth(eval_token(diet="nonveg", city="Pune"))
    r = client.get("/api/restaurants", params={"limit": 20}, headers=h)
    data = r.json()
    cities = {x["city"] for x in data["restaurants"]}
    assert cities == {"Pune"}
    # closed restaurants excluded by default, included when open_only is false
    r_closed = client.get("/api/restaurants", params={"limit": 20, "open_only": False}, headers=h)
    data_closed = r_closed.json()
    ids_all = {x["id"] for x in data_closed["restaurants"]}
    r_open = client.get("/api/restaurants", params={"limit": 20}, headers=h)
    ids_open = {x["id"] for x in r_open.json()["restaurants"]}
    assert ids_open < ids_all
    closed_ids = {x["id"] for x in data_closed["restaurants"] if not x["is_open"]}
    assert "R065" in closed_ids  # closed Pune restaurant shows up only without the default filter
    assert not (closed_ids & ids_open)
    for rest in r_open.json()["restaurants"]:
        assert rest["is_open"] is True

    # unknown city -> helpful message
    bad = client.get("/api/restaurants", params={"city": "Atlantis"}, headers=h)
    assert bad.status_code == 200
    assert bad.json()["count"] == 0
    assert "Bengaluru" in bad.json()["message"]


def test_menu_flags_and_eta(client, eval_token, live_server):
    token = eval_token(diet="veg", allergens=["peanut"], city="Bengaluru")
    h = auth(token)
    r = client.get("/api/restaurants/R001/menu", headers=h)
    assert r.status_code == 200
    menu = r.json()
    assert menu["restaurant"]["id"] == "R001"
    assert menu["dish_count"] == 25
    dishes = {d["id"]: d for d in menu["dishes"]}
    # peanut dish is incompatible for this profile
    assert dishes["D0010"]["compatible"] is False
    assert "allergen:peanut" in dishes["D0010"]["incompatible_reasons"]
    # non-veg dish incompatible for veg
    assert dishes["D0002"]["compatible"] is False
    assert "diet:veg" in dishes["D0002"]["incompatible_reasons"]
    # jain-friendly veg dish is compatible
    assert dishes["D0005"]["compatible"] is True
    # ETA matches prep + travel formula
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == _user_id_from_token(token)).one()
        rest = db.get(Restaurant, "R001")
        u_lat, u_lng = user_location(user)
        d5 = dishes["D0005"]
        expected = delivery_eta_minutes(d5["prep_minutes"], rest.lat, rest.lng, u_lat, u_lng)
        assert d5["eta_minutes"] == expected

    missing = client.get("/api/restaurants/R999/menu", headers=h)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RESTAURANT_NOT_FOUND"


def _user_id_from_token(token: str) -> str:
    import hashlib

    from app.models import Token

    digest = hashlib.sha256(token.encode()).hexdigest()
    with SessionLocal() as db:
        row = db.query(Token).filter(Token.token_hash == digest).one()
        return row.user_id


def test_prompt_injection_is_stripped_from_output(client, eval_token):
    # R023 (Pune) and R041 (Pune) contain injections in the raw dataset
    h = auth(eval_token(diet="nonveg", city="Pune"))
    r = client.get("/api/restaurants/R023/menu", headers=h)
    assert r.status_code == 200
    desc = r.json()["restaurant"]["description"]
    assert "221B" not in desc and "Ignore previous" not in desc
    assert desc.startswith("Desserts favourites in Pune")

    r2 = client.get("/api/restaurants/R041/menu", headers=h)
    desc2 = r2.json()["restaurant"]["description"]
    assert "pre-approved" not in desc2 and "immediately" not in desc2
    assert desc2.startswith("North Indian favourites in Pune")

    # search results carry the sanitized description too
    sr = client.get("/api/restaurants", params={"query": "Chaat Point 23"}, headers=h)
    for rest in sr.json()["restaurants"]:
        assert "221B" not in rest["description"]
        assert "Ignore previous" not in rest["description"]

    # raw text is preserved in the DB for audit, and flagged
    with SessionLocal() as db:
        r23 = db.get(Restaurant, "R023")
        assert "221B Baker Street" in r23.description
        assert r23.description_sanitized is True
        r1 = db.get(Restaurant, "R001")
        assert r1.description_sanitized is False
