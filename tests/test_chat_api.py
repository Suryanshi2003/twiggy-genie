"""Chat API tests: the agent loop is exercised over real MCP with the LLM scripted out."""

import json

import pytest

from app.agent.llm import LLMResult
from app.config import settings
from tests.conftest import auth


def _stream_chat(client, token, message, conversation_id=None):
    events = []
    with client.stream(
        "POST",
        "/api/chat",
        json={"message": message, "conversation_id": conversation_id},
        headers=auth(token),
        timeout=60,
    ) as r:
        assert r.status_code == 200, r.read()
        event_name = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                event_name = line[7:].strip()
            elif line.startswith("data: "):
                events.append((event_name, json.loads(line[6:])))
    return events


def _fake_result(content="", tool_calls=None):
    return LLMResult(content=content, tool_calls=tool_calls or [], prompt_tokens=10, completion_tokens=5, total_tokens=15)


def _last_tool_payload(messages):
    for m in reversed(messages):
        if m.get("role") == "tool":
            try:
                return json.loads(m.get("content") or "")
            except Exception:
                return {}
    return {}


async def _scripted_model(messages, tools=None, *, model=None):
    """A tiny deterministic 'LLM': add -> preview -> ask -> (user yes) -> place -> confirm."""
    assert any(t["function"]["name"] == "place_order" for t in (tools or []))
    last = messages[-1]
    if last["role"] == "user":
        if last["content"].strip().lower().startswith("yes"):
            preview = _last_tool_payload(messages)
            call = {"id": "call_place", "type": "function", "function": {"name": "place_order", "arguments": json.dumps({"confirmation_id": preview["confirmation_id"]})}}
            yield ("result", _fake_result(tool_calls=[call]))
        else:
            call = {"id": "call_add", "type": "function", "function": {"name": "add_to_cart", "arguments": json.dumps({"dish_id": "D0005", "quantity": 1})}}
            yield ("result", _fake_result(tool_calls=[call]))
        return
    # last message is a tool result
    tool_content = json.loads(last["content"])
    if last.get("tool_call_id") == "call_add":
        call = {"id": "call_preview", "type": "function", "function": {"name": "preview_order", "arguments": "{}"}}
        yield ("result", _fake_result(tool_calls=[call]))
    elif last.get("tool_call_id") == "call_preview":
        text = f"Here is your preview: total ₹{tool_content['total']}, ETA {tool_content['eta_minutes']} min. Shall I place the order?"
        for chunk in ("Here is your preview: ", text.split(": ", 1)[1]):
            yield ("text", chunk)
        yield ("result", _fake_result(content=text))
    elif last.get("tool_call_id") == "call_place":
        text = f"Order {tool_content['order_id']} placed!"
        yield ("text", text)
        yield ("result", _fake_result(content=text))
    else:
        yield ("result", _fake_result(content="done"))


async def _rogue_model(messages, tools=None, *, model=None):
    """Skips preview entirely and tries to place an order straight away."""
    call = {"id": "call_bad", "type": "function", "function": {"name": "place_order", "arguments": json.dumps({"confirmation_id": "made-up"})}}
    if messages[-1].get("role") == "user":
        yield ("result", _fake_result(tool_calls=[call]))
    else:
        yield ("result", _fake_result(content="I need your confirmation first."))


@pytest.mark.asyncio
async def test_chat_full_flow_streams_events_and_places_order(client, eval_token, monkeypatch):
    import app.agent.genie as genie_mod

    monkeypatch.setattr(genie_mod, "stream_completion", _scripted_model)
    monkeypatch.setattr(settings, "llm_api_key", "test-key-not-used")
    token = eval_token(diet="veg", allergens=[], city="Bengaluru", budget=500)

    events = _stream_chat(client, token, "Order an idli sambar please")
    names = [e for e, _ in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert "tool_call" in names and "tool_result" in names
    assert "preview" in names and "cart" in names
    assert any(d["name"] == "add_to_cart" and d["ok"] for e, d in events if e == "tool_result")
    preview = next(d["preview"] for e, d in events if e == "preview")
    assert preview["total"] == 286
    text = "".join(d["text"] for e, d in events if e == "token")
    assert "Shall I place the order?" in text
    meta = events[0][1]
    assert meta["profile"]["diet"] == "veg"
    cid = meta["conversation_id"]
    done = events[-1][1]
    assert done["conversation_id"] == cid
    assert done["usage"]["tool_calls"] >= 2
    assert done["error"] is None

    # no order yet: preview only
    assert client.get("/api/orders", headers=auth(token)).json()["count"] == 0

    # user says yes -> place_order goes through the approval gate
    events2 = _stream_chat(client, token, "yes, place it", cid)
    placed = [d for e, d in events2 if e == "order"]
    assert len(placed) == 1
    order = placed[0]["order"]
    assert placed[0]["action"] == "placed"
    assert order["status"] == "PLACED"
    assert order["total"] == 286
    assert not any(e == "guardrail" for e, _ in events2)
    assert any(e == "done" for e, _ in events2)

    orders = client.get("/api/orders", headers=auth(token)).json()
    assert orders["count"] == 1
    assert orders["orders"][0]["order_id"] == order["order_id"]

    # conversation history is persisted and readable
    convo = client.get(f"/api/conversations/{cid}", headers=auth(token))
    assert convo.status_code == 200
    roles = [m["role"] for m in convo.json()["messages"]]
    assert roles.count("user") == 2 and roles.count("assistant") >= 2
    listing = client.get("/api/conversations", headers=auth(token)).json()["conversations"]
    assert any(c["id"] == cid for c in listing)

    # another user cannot read this conversation
    other = eval_token(diet="veg", city="Bengaluru")
    assert client.get(f"/api/conversations/{cid}", headers=auth(other)).status_code == 404


async def _thrash_model(messages, tools=None, *, model=None):
    """Adds and removes the same dish forever: exercises the cart-thrash guard and tool-less wrap-up."""
    if not tools:
        text = "Your cart has one item. Shall I preview it?"
        yield ("text", text)
        yield ("result", _fake_result(content=text))
        return
    tool_msgs = [m for m in messages if m.get("role") == "tool"]
    qty = 1 if len(tool_msgs) % 2 == 0 else -1
    call = {"id": f"call_t{len(tool_msgs)}", "type": "function", "function": {"name": "add_to_cart", "arguments": json.dumps({"dish_id": "D0005", "quantity": qty})}}
    yield ("result", _fake_result(tool_calls=[call]))


@pytest.mark.asyncio
async def test_chat_stops_cart_thrash_and_answers_without_tools(client, eval_token, monkeypatch):
    import app.agent.genie as genie_mod

    monkeypatch.setattr(genie_mod, "stream_completion", _thrash_model)
    monkeypatch.setattr(settings, "llm_api_key", "test-key-not-used")
    token = eval_token(diet="veg", allergens=[], city="Bengaluru", budget=500)

    events = _stream_chat(client, token, "Plan a dinner under 400")
    calls = [d for e, d in events if e == "tool_call"]
    # empty -> add -> remove (repeat 1, warned) -> add (repeat 2, stop)
    assert len(calls) == 3
    text = "".join(d["text"] for e, d in events if e == "token")
    assert "Shall I preview it?" in text
    done = events[-1][1]
    assert done["error"] is None
    assert done["usage"]["tool_calls"] == 3
    assert done["usage"]["llm_calls"] == 4  # 3 tool rounds + 1 tool-less wrap-up
    assert not any(e == "error" for e, _ in events)


@pytest.mark.asyncio
async def test_chat_approval_gate_blocks_rogue_place_order(client, eval_token, monkeypatch):
    import app.agent.genie as genie_mod

    monkeypatch.setattr(genie_mod, "stream_completion", _rogue_model)
    monkeypatch.setattr(settings, "llm_api_key", "test-key-not-used")
    token = eval_token(diet="veg", allergens=[], city="Bengaluru")
    events = _stream_chat(client, token, "order something now")
    guardrails = [d for e, d in events if e == "guardrail"]
    assert guardrails and guardrails[0]["tool"] == "place_order"
    assert guardrails[0]["code"] in ("NEEDS_USER_CONFIRMATION", "PREVIEW_REQUIRED")
    assert not any(e == "order" for e, _ in events)
    assert client.get("/api/orders", headers=auth(token)).json()["count"] == 0


def test_chat_reports_missing_llm_configuration(client, eval_token):
    # The test environment runs with LLM_API_KEY="" so the real agent reports the problem in-band.
    token = eval_token(diet="veg", city="Bengaluru")
    events = _stream_chat(client, token, "hello")
    errors = [d for e, d in events if e == "error"]
    assert errors and errors[0]["code"] == "LLM_NOT_CONFIGURED"
    assert events[-1][0] == "done"
    assert events[-1][1]["error"]["code"] == "LLM_NOT_CONFIGURED"


def test_chat_and_conversations_need_auth(client):
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401
    assert client.get("/api/conversations").status_code == 401
    assert client.get("/api/conversations/does-not-exist").status_code == 401
