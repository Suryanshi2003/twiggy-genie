from app.agent.approval import check_place_order_allowed, is_affirmative

CID = "conf-123"
CID_ACK = "conf-456"


def _preview_json(confirmation_id=CID, requires_extra=False):
    import json

    return json.dumps(
        {
            "confirmation_id": confirmation_id,
            "requires_extra_confirmation": requires_extra,
            "total": 3430 if requires_extra else 286,
            "eta_minutes": 20,
        }
    )


def _assistant_call(call_id, name, args_json="{}"):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"id": call_id, "type": "function", "function": {"name": name, "arguments": args_json}}],
    }


def _tool_msg(call_id, content):
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def test_is_affirmative_english_and_hinglish():
    for text in ["yes", "Yes, please place it", "yes please", "ok go ahead", "sure, place the order", "haan", "haan ji theek hai", "theek hai, kar do", "chalo order karo", "bilkul"]:
        assert is_affirmative(text), text
    for text in ["no", "nope", "nahi", "wait", "make it two", "yes but add a coke", "yes, swap the paneer", "show me the cart", "what is the total?", "haan nahi", "not yet", "", "hmm maybe later"]:
        assert not is_affirmative(text), text


def test_no_preview_blocks_place_order():
    messages = [{"role": "user", "content": "place the order"}, _assistant_call("c1", "place_order", '{"confirmation_id": "fake"}')]
    ok, reason = check_place_order_allowed(messages, "fake")
    assert not ok
    assert reason.startswith("NEEDS_USER_CONFIRMATION") or reason.startswith("PREVIEW_REQUIRED")


def test_preview_shown_then_yes_is_approved():
    messages = [
        {"role": "user", "content": "order idli sambar"},
        _assistant_call("c1", "preview_order", "{}"),
        _tool_msg("c1", _preview_json()),
        {"role": "assistant", "content": "Total is 286. Shall I place the order?"},
        {"role": "user", "content": "yes please"},
        _assistant_call("c2", "place_order", '{"confirmation_id": "conf-123"}'),
    ]
    ok, reason = check_place_order_allowed(messages, CID)
    assert ok, reason


def test_place_order_without_user_yes_is_blocked():
    messages = [
        {"role": "user", "content": "order idli sambar"},
        _assistant_call("c1", "preview_order", "{}"),
        _tool_msg("c1", _preview_json()),
        _assistant_call("c2", "place_order", '{"confirmation_id": "conf-123"}'),
    ]
    ok, reason = check_place_order_allowed(messages, CID)
    assert not ok
    assert reason.startswith("NEEDS_USER_CONFIRMATION")


def test_preview_and_place_in_same_turn_is_blocked():
    # The user said yes to something else; a brand new preview appears and is placed in the same reply.
    messages = [
        {"role": "user", "content": "yes"},
        _assistant_call("c1", "preview_order", "{}"),
        _tool_msg("c1", _preview_json()),
        _assistant_call("c2", "place_order", '{"confirmation_id": "conf-123"}'),
    ]
    ok, reason = check_place_order_allowed(messages, CID)
    assert not ok
    assert reason.startswith("PREVIEW_NOT_SHOWN")


def test_cart_change_after_preview_requires_fresh_yes():
    messages = [
        {"role": "user", "content": "order a dosa"},
        _assistant_call("c1", "preview_order", "{}"),
        _tool_msg("c1", _preview_json()),
        {"role": "assistant", "content": "Shall I place it?"},
        {"role": "user", "content": "make it two"},
        _assistant_call("c2", "place_order", '{"confirmation_id": "conf-123"}'),
    ]
    ok, reason = check_place_order_allowed(messages, CID)
    assert not ok
    assert reason.startswith("NEEDS_USER_CONFIRMATION")


def test_wrong_confirmation_id_is_blocked():
    messages = [
        {"role": "user", "content": "order it"},
        _assistant_call("c1", "preview_order", "{}"),
        _tool_msg("c1", _preview_json()),
        {"role": "user", "content": "yes"},
        _assistant_call("c2", "place_order", '{"confirmation_id": "conf-guessed"}'),
    ]
    ok, reason = check_place_order_allowed(messages, "conf-guessed")
    assert not ok
    assert reason.startswith("CONFIRMATION_MISMATCH")


def test_high_value_needs_acknowledged_repreview():
    base = [
        {"role": "user", "content": "order 10 dosas"},
        _assistant_call("c1", "preview_order", "{}"),
        _tool_msg("c1", _preview_json(CID, requires_extra=True)),
        {"role": "assistant", "content": "That's 3430. Please confirm this higher amount."},
    ]
    # 1. trying to place the unacknowledged preview is blocked even after the user says yes
    unacked = base + [{"role": "user", "content": "yes"}, _assistant_call("c2", "place_order", '{"confirmation_id": "conf-123"}')]
    ok, reason = check_place_order_allowed(unacked, CID)
    assert not ok
    assert reason.startswith("HIGH_VALUE_CONFIRMATION_REQUIRED")

    # 2. the acknowledged re-preview followed by place_order in the same turn is approved
    acked = base + [
        {"role": "user", "content": "yes, confirm it"},
        _assistant_call("c2", "preview_order", '{"acknowledge_high_value": true}'),
        _tool_msg("c2", _preview_json(CID_ACK, requires_extra=False)),
        _assistant_call("c3", "place_order", '{"confirmation_id": "conf-456"}'),
    ]
    ok, reason = check_place_order_allowed(acked, CID_ACK)
    assert ok, reason


def test_ack_preview_without_earlier_shown_preview_is_blocked():
    messages = [
        {"role": "user", "content": "yes order 10 dosas"},
        _assistant_call("c1", "preview_order", '{"acknowledge_high_value": true}'),
        _tool_msg("c1", _preview_json(CID_ACK, requires_extra=False)),
        _assistant_call("c2", "place_order", '{"confirmation_id": "conf-456"}'),
    ]
    ok, reason = check_place_order_allowed(messages, CID_ACK)
    assert not ok
    assert reason.startswith("HIGH_VALUE_CONFIRMATION_REQUIRED")
