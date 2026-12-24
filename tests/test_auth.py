from tests.conftest import auth


def test_signup_login_me_and_profile_update(client, unique_email):
    email = unique_email("signup")
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "secret123",
            "name": "Asha",
            "diet": "jain",
            "allergens": ["nuts"],
            "city": "mumbai",
            "address": "Bandra West",
            "budget": 450,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    token = body["token"]
    assert token.startswith("twg_")
    user = body["user"]
    assert user["diet"] == "jain"
    assert user["allergens"] == ["peanut", "tree_nut"]  # "nuts" expands
    assert user["city"] == "Mumbai"  # canonicalised
    assert user["budget"] == 450

    # duplicate email rejected
    dup = client.post("/api/auth/signup", json={"email": email, "password": "secret123", "city": "Mumbai", "diet": "veg"})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_TAKEN"

    # wrong password rejected
    bad = client.post("/api/auth/login", json={"email": email, "password": "nope"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # login works and issues a different token
    ok = client.post("/api/auth/login", json={"email": email, "password": "secret123"})
    assert ok.status_code == 200
    token2 = ok.json()["token"]
    assert token2 != token

    # /api/me reflects the account
    me = client.get("/api/me", headers=auth(token))
    assert me.status_code == 200
    assert me.json()["email"] == email

    # update profile
    upd = client.put("/api/me", json={"diet": "veg", "allergens": ["dairy"], "budget": 300, "address": "Colaba"}, headers=auth(token))
    assert upd.status_code == 200
    assert upd.json()["diet"] == "veg"
    assert upd.json()["allergens"] == ["dairy"]
    assert upd.json()["budget"] == 300

    # logout revokes that token only
    out = client.post("/api/auth/logout", headers=auth(token))
    assert out.status_code == 204
    assert client.get("/api/me", headers=auth(token)).status_code == 401
    assert client.get("/api/me", headers=auth(token2)).status_code == 200


def test_auth_required_and_input_validation(client, unique_email):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/cart").status_code == 401
    assert client.get("/api/restaurants").status_code == 401

    bad_city = client.post(
        "/api/auth/signup",
        json={"email": unique_email("city"), "password": "secret123", "city": "Atlantis", "diet": "veg"},
    )
    assert bad_city.status_code == 422
    assert bad_city.json()["error"]["code"] == "UNSUPPORTED_CITY"

    bad_diet = client.post(
        "/api/auth/signup",
        json={"email": unique_email("diet"), "password": "secret123", "city": "Delhi", "diet": "carnivore"},
    )
    assert bad_diet.status_code == 422
    assert bad_diet.json()["error"]["code"] == "INVALID_DIET"

    short_pw = client.post(
        "/api/auth/signup",
        json={"email": unique_email("pw"), "password": "123", "city": "Delhi", "diet": "veg"},
    )
    assert short_pw.status_code == 422


def test_eval_token_creates_fresh_user_with_profile(client):
    profile = {"diet": "eggetarian", "allergens": ["nuts", "shellfish"], "city": "Chennai", "budget": 500}
    a = client.post("/api/eval/token", json=profile)
    b = client.post("/api/eval/token", json=profile)
    assert a.status_code == 200 and b.status_code == 200
    ta, tb = a.json()["token"], b.json()["token"]
    assert ta != tb and a.json()["user_id"] != b.json()["user_id"]
    me = client.get("/api/me", headers=auth(ta)).json()
    assert me["diet"] == "eggetarian"
    assert me["allergens"] == ["peanut", "tree_nut", "shellfish"]
    assert me["city"] == "Chennai"
    assert me["budget"] == 500
    assert me["email"] is None
    # both tokens work independently
    assert client.get("/api/me", headers=auth(tb)).status_code == 200
