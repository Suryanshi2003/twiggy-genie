from datetime import timedelta

from app.db import SessionLocal
from app.models import Order, OrderConfirmation
from app.timeutil import utcnow
from tests.conftest import auth


def _add(client, h, dish_id, qty=1):
    r = client.post("/api/cart/items", json={"dish_id": dish_id, "quantity": qty}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_preview_requires_cart_and_place_requires_real_confirmation(client, eval_token):
    h = auth(eval_token(diet="veg", city="Bengaluru"))

    empty = client.post("/api/orders/preview", headers=h)
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "EMPTY_CART"

    fake = client.post("/api/orders", json={"confirmation_id": "made-up-id"}, headers=h)
    assert fake.status_code == 400
    assert fake.json()["error"]["code"] == "INVALID_CONFIRMATION"

    # confirmation ids belong to the user who created them
    _add(client, h, "D0001")
    prev = client.post("/api/orders/preview", headers=h).json()
    other = auth(eval_token(diet="veg", city="Bengaluru"))
    stolen = client.post("/api/orders", json={"confirmation_id": prev["confirmation_id"]}, headers=other)
    assert stolen.status_code == 400
    assert stolen.json()["error"]["code"] == "INVALID_CONFIRMATION"


def test_happy_path_order_track_cancel_and_reuse(client, eval_token):
    h = auth(eval_token(diet="veg", city="Bengaluru", budget=500))
    _add(client, h, "D0001", 1)
    _add(client, h, "D0005", 2)

    prev = client.post("/api/orders/preview", headers=h)
    assert prev.status_code == 200, prev.text
    p = prev.json()
    assert p["restaurant"]["id"] == "R001"
    assert p["item_count"] == 3
    assert p["total"] == 343 + 2 * 286
    assert p["requires_extra_confirmation"] is False
    assert p["high_value"] is False
    assert p["confirmation_id"]

    placed = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h)
    assert placed.status_code == 201, placed.text
    order = placed.json()
    oid = order["order_id"]
    assert oid.startswith("ORD-")
    assert order["status"] == "PLACED"
    assert order["restaurant"]["id"] == "R001"
    assert order["item_count"] == 3
    assert order["total"] == 343 + 2 * 286
    assert order["can_cancel"] is True
    assert order["next_status"] == "ACCEPTED"
    assert order["timeline"][0]["status"] == "PLACED"
    assert order["address"]  # falls back to a default address for eval users

    # cart is cleared after placing
    assert client.get("/api/cart", headers=h).json()["item_count"] == 0

    # reusing the same confirmation id is rejected
    again = client.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"
    assert oid in again.json()["error"]["message"]

    # track by id and default (latest)
    t = client.get(f"/api/orders/{oid}", headers=h)
    assert t.status_code == 200
    assert t.json()["order_id"] == oid
    t_latest = client.get("/api/orders/latest", headers=h)
    # "/latest" is not a route: it is treated as an unknown order id -> 404 ORDER_NOT_FOUND
    assert t_latest.status_code == 404
    assert t_latest.json()["error"]["code"] == "ORDER_NOT_FOUND"

    # list includes the order
    lst = client.get("/api/orders", headers=h).json()
    assert lst["count"] >= 1
    assert lst["orders"][0]["order_id"] == oid

    # another user cannot see or cancel it
    other = auth(eval_token(diet="veg", city="Bengaluru"))
    assert client.get(f"/api/orders/{oid}", headers=other).status_code == 404
    assert client.post(f"/api/orders/{oid}/cancel", headers=other).status_code == 404

    # cancel works while PLACED, then is final
    cancelled = client.post(f"/api/orders/{oid}/cancel", headers=h)
    assert cancelled.status_code == 200
    c = cancelled.json()
    assert c["status"] == "CANCELLED"
    assert c["can_cancel"] is False
    assert c["timeline"][-1]["status"] == "CANCELLED"
    assert c["cancelled_at"]

    again_cancel = client.post(f"/api/orders/{oid}/cancel", headers=h)
    assert again_cancel.status_code == 409
    assert again_cancel.json()["error"]["code"] == "ORDER_ALREADY_CANCELLED"

    # track reflects CANCELLED
    assert client.get(f"/api/orders/{oid}", headers=h).json()["status"] == "CANCELLED"


def test_track_with_no_orders(client, eval_token):
    h = auth(eval_token(diet="veg", city="Bengaluru"))
    r = client.post("/api/orders/preview", headers=h)  # empty cart first
    assert r.status_code == 400
    # track without an order id path: use the orders list
    lst = client.get("/api/orders", headers=h).json()
    assert lst["count"] == 0


def test_stale_and_expired_confirmations(client, eval_token):
    h = auth(eval_token(diet="veg", city="Bengaluru"))
    _add(client, h, "D0001", 1)
    prev = client.post("/api/orders/preview", headers=h).json()

    # cart changes after preview -> confirmation is stale
    _add(client, h, "D0001", 1)
    stale = client.post("/api/orders", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "CONFIRMATION_STALE"

    # fresh preview, then force it to expire
    prev2 = client.post("/api/orders/preview", headers=h).json()
    with SessionLocal() as db:
        conf = db.get(OrderConfirmation, prev2["confirmation_id"])
        conf.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    expired = client.post("/api/orders", json={"confirmation_id": prev2["confirmation_id"]}, headers=h)
    assert expired.status_code == 410
    assert expired.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

    # cart is still intact so a new preview can be placed
    prev3 = client.post("/api/orders/preview", headers=h).json()
    ok = client.post("/api/orders", json={"confirmation_id": prev3["confirmation_id"]}, headers=h)
    assert ok.status_code == 201, ok.text


def test_high_value_orders_require_second_acknowledgement(client, eval_token):
    h = auth(eval_token(diet="veg", city="Bengaluru", budget=1000))
    _add(client, h, "D0001", 10)  # 3430 > 2000

    prev = client.post("/api/orders/preview", headers=h).json()
    assert prev["total"] == 3430
    assert prev["high_value"] is True
    assert prev["requires_extra_confirmation"] is True
    assert prev["over_budget"] is True
    assert "acknowledge_high_value" in prev["message"]

    # placing with the plain preview id is refused
    refused = client.post("/api/orders", json={"confirmation_id": prev["confirmation_id"]}, headers=h)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # after re-preview with explicit acknowledgement, the order goes through
    prev2 = client.post("/api/orders/preview", json={"acknowledge_high_value": True}, headers=h).json()
    assert prev2["requires_extra_confirmation"] is False
    assert prev2["high_value_acknowledged"] is True
    assert prev2["confirmation_id"] != prev["confirmation_id"]
    ok = client.post("/api/orders", json={"confirmation_id": prev2["confirmation_id"]}, headers=h)
    assert ok.status_code == 201, ok.text
    assert ok.json()["total"] == 3430


def test_order_status_progression_and_cancel_window(client, eval_token):
    h = auth(eval_token(diet="veg", city="Bengaluru"))
    _add(client, h, "D0001", 1)
    prev = client.post("/api/orders/preview", headers=h).json()
    order = client.post("/api/orders", json={"confirmation_id": prev["confirmation_id"]}, headers=h).json()
    oid = order["order_id"]

    def backdate(seconds: int):
        with SessionLocal() as db:
            row = db.get(Order, oid)
            row.placed_at = utcnow() - timedelta(seconds=seconds)
            db.commit()

    # default stage length is 45s: 50s -> ACCEPTED
    backdate(50)
    t = client.get(f"/api/orders/{oid}", headers=h).json()
    assert t["status"] == "ACCEPTED"
    assert t["can_cancel"] is True
    assert [e["status"] for e in t["timeline"]] == ["PLACED", "ACCEPTED"]

    # 100s -> PREPARING (still cancellable)
    backdate(100)
    t = client.get(f"/api/orders/{oid}", headers=h).json()
    assert t["status"] == "PREPARING"
    assert t["can_cancel"] is True

    # 160s -> OUT_FOR_DELIVERY (no longer cancellable)
    backdate(160)
    t = client.get(f"/api/orders/{oid}", headers=h).json()
    assert t["status"] == "OUT_FOR_DELIVERY"
    assert t["can_cancel"] is False
    assert t["next_status"] == "DELIVERED"
    refused = client.post(f"/api/orders/{oid}/cancel", headers=h)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"

    # 200s -> DELIVERED
    backdate(200)
    t = client.get(f"/api/orders/{oid}", headers=h).json()
    assert t["status"] == "DELIVERED"
    assert t["can_cancel"] is False
    assert t["next_status"] is None
    assert [e["status"] for e in t["timeline"]] == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
