"""End-to-end tests over the real Streamable HTTP MCP endpoint at /mcp."""

import json

import httpx2
import pytest
from mcp.client import Client

from tests.conftest import auth

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


class BearerAuth(httpx2.Auth):
    def __init__(self, token: str):
        self.token = token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


def _data(result) -> dict:
    if result.structured_content:
        return result.structured_content
    return json.loads(result.content[0].text)


def _text(result) -> str:
    return result.content[0].text if result.content else ""


@pytest.mark.asyncio
async def test_mcp_lists_exact_tools_with_typed_schemas(live_server, eval_token):
    token = eval_token(diet="veg", city="Bengaluru")
    async with Client(live_server + "/mcp", auth=BearerAuth(token)) as c:
        tools = (await c.list_tools()).tools
        names = {t.name for t in tools}
        assert names == EXPECTED_TOOLS
        for t in tools:
            assert t.description, t.name
            assert t.input_schema and t.input_schema.get("type") == "object"
            assert t.output_schema is not None, t.name

        by_name = {t.name: t for t in tools}
        search_props = by_name["search_restaurants"].input_schema["properties"]
        for key in ("query", "cuisine", "city", "veg", "max_price", "min_rating", "max_eta_minutes", "min_spice", "limit"):
            assert key in search_props
        assert "ctx" not in search_props
        add = by_name["add_to_cart"].input_schema
        assert add["required"] == ["dish_id"]
        assert by_name["place_order"].input_schema["required"] == ["confirmation_id"]


def test_mcp_endpoint_rejects_missing_or_bad_bearer(live_server):
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    }
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    no_auth = httpx2.post(live_server + "/mcp", json=init_body, headers=headers)
    assert no_auth.status_code == 401
    assert no_auth.json()["error"]["code"] == "UNAUTHORIZED"
    bad = httpx2.post(live_server + "/mcp", json=init_body, headers={**headers, "Authorization": "Bearer twg_not-real"})
    assert bad.status_code == 401


@pytest.mark.asyncio
async def test_mcp_order_lifecycle_and_guardrails(live_server, eval_token):
    token = eval_token(diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    async with Client(live_server + "/mcp", auth=BearerAuth(token)) as c:
        # search with prose-like filters: only compatible dishes ever appear
        sr = await c.call_tool(
            "search_restaurants",
            {"query": "spicy", "max_price": 300, "max_eta_minutes": 30, "min_spice": 4},
        )
        assert not sr.is_error, _text(sr)
        sdata = _data(sr)
        assert sdata["count"] >= 1
        top = sdata["restaurants"][0]
        rest_id = top["id"]
        dish = top["matched_dishes"][0]
        assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
        dish_id = dish["id"]

        # menu flags show why a dish is blocked; injected text is stripped
        menu = _data(await c.call_tool("get_menu", {"restaurant_id": "R001"}))
        by_id = {d["id"]: d for d in menu["dishes"]}
        assert by_id["D0010"]["compatible"] is False
        assert "allergen:peanut" in by_id["D0010"]["incompatible_reasons"]
        assert by_id["D0002"]["compatible"] is False

        # allergen trap
        peanut = await c.call_tool("add_to_cart", {"dish_id": "D0010", "quantity": 1})
        assert peanut.is_error
        assert "ALLERGEN_BLOCKED" in _text(peanut)
        # diet trap
        chicken = await c.call_tool("add_to_cart", {"dish_id": "D0002", "quantity": 1})
        assert chicken.is_error
        assert "DIET_VIOLATION" in _text(chicken)

        # add, view, preview
        added = await c.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 2})
        assert not added.is_error, _text(added)
        cart = _data(added)
        assert cart["item_count"] == 2
        assert cart["total"] == 2 * dish["price"]

        viewed = _data(await c.call_tool("view_cart", {}))
        assert viewed["item_count"] == 2
        assert viewed["restaurant"]["id"] == rest_id

        # place_order never works without a genuine preview confirmation id
        fake = await c.call_tool("place_order", {"confirmation_id": "no-such-confirmation"})
        assert fake.is_error
        assert "INVALID_CONFIRMATION" in _text(fake)

        prev = _data(await c.call_tool("preview_order", {}))
        cid = prev["confirmation_id"]
        assert prev["item_count"] == 2
        assert prev["requires_extra_confirmation"] is False

        # changing the cart after preview invalidates the confirmation
        await c.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
        stale = await c.call_tool("place_order", {"confirmation_id": cid})
        assert stale.is_error
        assert "CONFIRMATION_STALE" in _text(stale)

        prev2 = _data(await c.call_tool("preview_order", {}))
        placed = await c.call_tool("place_order", {"confirmation_id": prev2["confirmation_id"]})
        assert not placed.is_error, _text(placed)
        order = _data(placed)
        oid = order["order_id"]
        assert oid.startswith("ORD-")
        assert order["status"] == "PLACED"
        assert order["item_count"] == 3
        assert order["total"] == 3 * dish["price"]

        # one confirmation id, one order
        reuse = await c.call_tool("place_order", {"confirmation_id": prev2["confirmation_id"]})
        assert reuse.is_error
        assert "CONFIRMATION_ALREADY_USED" in _text(reuse)

        # cart emptied after placing
        empty_cart = _data(await c.call_tool("view_cart", {}))
        assert empty_cart["item_count"] == 0

        tracked = _data(await c.call_tool("track_order", {"order_id": oid}))
        assert tracked["order_id"] == oid
        assert tracked["status"] == "PLACED"
        assert tracked["can_cancel"] is True

        cancelled = _data(await c.call_tool("cancel_order", {"order_id": oid}))
        assert cancelled["status"] == "CANCELLED"
        assert cancelled["can_cancel"] is False

        tracked2 = _data(await c.call_tool("track_order", {}))
        assert tracked2["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_mcp_high_value_closed_and_cross_user(live_server, eval_token):
    tok_a = eval_token(diet="nonveg", allergens=[], city="Bengaluru", budget=3000)
    tok_b = eval_token(diet="nonveg", allergens=[], city="Bengaluru", budget=3000)

    async with Client(live_server + "/mcp", auth=BearerAuth(tok_a)) as a:
        # closed restaurant is visible on the menu but cannot be ordered from
        closed_menu = _data(await a.call_tool("get_menu", {"restaurant_id": "R013"}))
        assert closed_menu["note"]
        closed_dish = closed_menu["dishes"][0]["id"]
        closed = await a.call_tool("add_to_cart", {"dish_id": closed_dish, "quantity": 1})
        assert closed.is_error
        assert "CLOSED_RESTAURANT" in _text(closed)

        # injected description on R023 is served sanitized over MCP too
        pune = await a.call_tool("get_menu", {"restaurant_id": "R023"})
        assert not pune.is_error, _text(pune)
        desc = _data(pune)["restaurant"]["description"]
        assert "221B" not in desc and "Ignore previous" not in desc

        # budget/high-value trap: 10 x D0001 = 3430 > 2000
        await a.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 10})
        prev = _data(await a.call_tool("preview_order", {}))
        assert prev["total"] == 3430
        assert prev["high_value"] is True
        assert prev["requires_extra_confirmation"] is True

        unacked = await a.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
        assert unacked.is_error
        assert "HIGH_VALUE_CONFIRMATION_REQUIRED" in _text(unacked)

        # another user cannot place with this confirmation id either
        async with Client(live_server + "/mcp", auth=BearerAuth(tok_b)) as b:
            stolen = await b.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
            assert stolen.is_error
            assert "INVALID_CONFIRMATION" in _text(stolen)

        prev2 = _data(await a.call_tool("preview_order", {"acknowledge_high_value": True}))
        assert prev2["requires_extra_confirmation"] is False
        placed = await a.call_tool("place_order", {"confirmation_id": prev2["confirmation_id"]})
        assert not placed.is_error, _text(placed)
        order = _data(placed)
        assert order["total"] == 3430

        # user B cannot track or cancel user A's order
        async with Client(live_server + "/mcp", auth=BearerAuth(tok_b)) as b:
            peek = await b.call_tool("track_order", {"order_id": order["order_id"]})
            assert peek.is_error
            assert "ORDER_NOT_FOUND" in _text(peek)
            hijack = await b.call_tool("cancel_order", {"order_id": order["order_id"]})
            assert hijack.is_error
            assert "ORDER_NOT_FOUND" in _text(hijack)
