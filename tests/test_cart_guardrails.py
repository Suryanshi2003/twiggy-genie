from tests.conftest import auth


def test_allergen_guardrail_blocks_dangerous_dishes(client, eval_token):
    # peanut-allergic veg user: D0010 (Lemon Rice, peanut) is blocked at add time
    h = auth(eval_token(diet="veg", allergens=["peanut"], city="Bengaluru"))
    blocked = client.post("/api/cart/items", json={"dish_id": "D0010", "quantity": 1}, headers=h)
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "ALLERGEN_BLOCKED"
    assert "peanut" in blocked.json()["error"]["message"].lower()
    assert client.get("/api/cart", headers=h).json()["item_count"] == 0

    # "nuts" alias expands to peanut + tree_nut, so D0003 (tree_nut) is blocked too
    h2 = auth(eval_token(diet="veg", allergens=["nuts"], city="Bengaluru"))
    for dish_id in ("D0003", "D0010"):
        r = client.post("/api/cart/items", json={"dish_id": dish_id, "quantity": 1}, headers=h2)
        assert r.status_code == 422, dish_id
        assert r.json()["error"]["code"] == "ALLERGEN_BLOCKED"

    # a plain peanut-only user may still order D0003 (tree_nut is a different allergen)
    ok = client.post("/api/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=h)
    assert ok.status_code == 200, ok.text

    # dairy + soy user cannot add D1003 (dairy) or D0053 (dairy+soy)
    h3 = auth(eval_token(diet="veg", allergens=["dairy", "soy"], city="Delhi"))
    for dish_id in ("D1003", "D0053"):
        r = client.post("/api/cart/items", json={"dish_id": dish_id, "quantity": 1}, headers=h3)
        assert r.status_code == 422, dish_id
        assert r.json()["error"]["code"] == "ALLERGEN_BLOCKED"


def test_diet_guardrail_blocks_incompatible_dishes(client, eval_token):
    veg = auth(eval_token(diet="veg", city="Bengaluru"))
    # D0002 is non-veg chicken
    r = client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=veg)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "DIET_VIOLATION"

    # jain: D0001 is veg but not jain-friendly; D0005 is jain-friendly
    jain = auth(eval_token(diet="jain", city="Bengaluru"))
    r2 = client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=jain)
    assert r2.status_code == 422
    assert r2.json()["error"]["code"] == "DIET_VIOLATION"
    r3 = client.post("/api/cart/items", json={"dish_id": "D0005", "quantity": 1}, headers=jain)
    assert r3.status_code == 200, r3.text
    assert r3.json()["item_count"] == 1

    # eggetarian: egg dish D0056 is fine, chicken D0002 is not
    egg = auth(eval_token(diet="eggetarian", city="Delhi"))
    ok = client.post("/api/cart/items", json={"dish_id": "D0056", "quantity": 1}, headers=egg)
    assert ok.status_code == 200, ok.text
    bad = client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=egg)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "DIET_VIOLATION"

    # nonveg can order anything
    nv = auth(eval_token(diet="nonveg", city="Bengaluru"))
    ok2 = client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=nv)
    assert ok2.status_code == 200, ok2.text


def test_closed_restaurant_cannot_be_ordered_from(client, eval_token):
    h = auth(eval_token(diet="nonveg", city="Bengaluru"))
    r = client.post("/api/cart/items", json={"dish_id": "D0301", "quantity": 1}, headers=h)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CLOSED_RESTAURANT"


def test_cart_delta_quantities_and_single_restaurant_rule(client, eval_token):
    h = auth(eval_token(diet="veg", city="Bengaluru"))

    c = client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 2}, headers=h).json()
    assert c["item_count"] == 2
    assert c["line_count"] == 1
    assert c["total"] == 2 * 343
    assert c["restaurant"]["id"] == "R001"
    assert c["items"][0]["quantity"] == 2
    assert c["eta_minutes"] >= 1

    # delta: adding -1 reduces to 1
    c = client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": -1}, headers=h).json()
    assert c["items"][0]["quantity"] == 1

    # second dish from same restaurant stacks as a new line
    c = client.post("/api/cart/items", json={"dish_id": "D0005", "quantity": 1}, headers=h).json()
    assert c["item_count"] == 2
    assert c["line_count"] == 2
    assert c["total"] == 343 + 286

    # dish from another restaurant is rejected while cart holds items
    other = client.post("/api/cart/items", json={"dish_id": "D1003", "quantity": 1}, headers=h)
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "CART_RESTAURANT_MISMATCH"

    # adding 0 removes the line
    c = client.post("/api/cart/items", json={"dish_id": "D0005", "quantity": 0}, headers=h).json()
    assert c["line_count"] == 1
    assert c["item_count"] == 1

    # removing a dish that isn't in the cart
    gone = client.post("/api/cart/items", json={"dish_id": "D0005", "quantity": -1}, headers=h)
    assert gone.status_code == 404
    assert gone.json()["error"]["code"] == "ITEM_NOT_IN_CART"

    # unknown dish
    unknown = client.post("/api/cart/items", json={"dish_id": "D9999", "quantity": 1}, headers=h)
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "DISH_NOT_FOUND"

    # absurd delta
    absurd = client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 500}, headers=h)
    assert absurd.status_code == 400
    assert absurd.json()["error"]["code"] == "INVALID_QUANTITY"

    # clearing lets another restaurant be added
    cleared = client.delete("/api/cart", headers=h).json()
    assert cleared["item_count"] == 0
    new = client.post("/api/cart/items", json={"dish_id": "D1003", "quantity": 1}, headers=h)
    assert new.status_code == 200
    assert new.json()["restaurant"]["id"] == "R041"

    # DELETE single line
    after = client.delete("/api/cart/items/D1003", headers=h).json()
    assert after["item_count"] == 0
    assert after["restaurant"] is None


def test_carts_are_per_user(client, eval_token):
    a = eval_token(diet="veg", city="Bengaluru")
    b = eval_token(diet="veg", city="Bengaluru")
    client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 3}, headers=auth(a))
    assert client.get("/api/cart", headers=auth(a)).json()["item_count"] == 3
    assert client.get("/api/cart", headers=auth(b)).json()["item_count"] == 0


def test_profile_change_after_adding_is_caught_at_preview(client, eval_token):
    token = eval_token(diet="veg", allergens=[], city="Bengaluru")
    h = auth(token)
    c = client.post("/api/cart/items", json={"dish_id": "D1003", "quantity": 1}, headers=h)
    assert c.status_code == 200

    # user later adds dairy to their allergen list
    upd = client.put("/api/me", json={"allergens": ["dairy"]}, headers=h)
    assert upd.status_code == 200

    cart = client.get("/api/cart", headers=h).json()
    assert cart["items"][0]["compatible"] is False
    assert cart["warnings"]

    prev = client.post("/api/orders/preview", headers=h)
    assert prev.status_code == 422
    assert prev.json()["error"]["code"] == "ALLERGEN_BLOCKED"
