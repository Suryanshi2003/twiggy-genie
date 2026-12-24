"""Agent-side approval gate for place_order.

The server already refuses place_order without a real, unexpired, cart-matching
confirmation id. This gate adds the conversational requirement on top: the agent
may only place an order when the preview was actually shown in an earlier reply
and the user's latest message is an explicit yes. If the model skips that step the
tool call is blocked here and the model is told to show the preview and ask.
"""

import json
import re
from dataclasses import dataclass

_STRONG_YES = {
    "yes",
    "yeah",
    "yep",
    "yea",
    "yup",
    "ya",
    "sure",
    "ok",
    "okay",
    "okey",
    "confirm",
    "confirmed",
    "proceed",
    "absolutely",
    "definitely",
    "haan",
    "han",
    "haa",
    "ha",
    "theek",
    "thik",
    "theekhai",
    "chalo",
    "chal",
    "karo",
    "kardo",
    "kardoo",
    "bilkul",
    "zaroor",
    "sahi",
}

_AFFIRMATIVE_PHRASES = (
    "go ahead",
    "place it",
    "place the order",
    "place my order",
    "order it",
    "do it",
    "sounds good",
    "kar do",
    "kar-do",
    "order kar",
    "place kar",
    "bhej do",
    "lag do",
    "dedo",
    "de do",
    "confirm the order",
    "confirm karo",
    "haan ji",
    "yes please",
    "yes ji",
    "please place",
    "please order",
    "book it",
    "send it",
)

# Any of these means the message is not a plain yes to what was just shown.
_NEGATIVE = {
    "no",
    "nope",
    "nah",
    "nahi",
    "nahin",
    "naa",
    "mat",
    "not",
    "never",
    "dont",
    "don't",
    "wait",
    "ruko",
    "stop",
    "cancel",
    "hold",
    "change",
    "swap",
    "replace",
    "remove",
    "delete",
    "add",
    "also",
    "extra",
    "more",
    "another",
    "aur",
    "instead",
    "but",
    "however",
    "actually",
    "show",
    "list",
    "what",
    "which",
    "when",
    "where",
    "why",
    "how",
    "kya",
    "kaun",
    "kab",
    "kahan",
    "kitna",
    "later",
    "maybe",
    "perhaps",
    "think",
    "hmm",
}


def is_affirmative(text: str) -> bool:
    """True only for a clear yes-like reply with no negation or change request."""
    raw = (text or "").lower().strip()
    if not raw:
        return False
    tokens = set(re.findall(r"[a-z']+", raw))
    if tokens & _NEGATIVE:
        return False
    if tokens & _STRONG_YES:
        return True
    collapsed = re.sub(r"\s+", " ", re.sub(r"[^a-z\s-]", " ", raw)).strip()
    return any(phrase in collapsed for phrase in _AFFIRMATIVE_PHRASES)


@dataclass
class PreviewUse:
    msg_idx: int  # index of the tool message that carries the preview result
    call_id: str | None
    args: dict
    data: dict


def _parse_json(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except Exception:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _iter_previews(messages: list[dict]):
    calls: dict[str | None, tuple[str | None, dict]] = {}
    for i, msg in enumerate(messages):
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        if role == "assistant":
            for tc in msg.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") or {}
                args = _parse_json(fn.get("arguments"))
                calls[tc.get("id")] = (fn.get("name"), args)
        elif role == "tool":
            info = calls.get(msg.get("tool_call_id"))
            if not info or info[0] != "preview_order":
                continue
            data = _parse_json(msg.get("content"))
            if data.get("confirmation_id") and not data.get("error"):
                yield PreviewUse(msg_idx=i, call_id=msg.get("tool_call_id"), args=info[1], data=data)


def _user_messages_after(messages: list[dict], idx: int) -> list[str]:
    out = []
    for msg in messages[idx + 1 :]:
        if isinstance(msg, dict) and msg.get("role") == "user" and isinstance(msg.get("content"), str):
            out.append(msg["content"])
    return out


def check_place_order_allowed(messages: list[dict], confirmation_id: str) -> tuple[bool, str]:
    """Decide whether the agent may call place_order right now.

    `messages` is the OpenAI-format conversation so far (system prompt optional),
    already including the assistant message that requests place_order.
    """
    confirmation_id = (confirmation_id or "").strip()

    user_idxs = [
        i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str)
    ]
    if not user_idxs:
        return False, "NO_USER_MESSAGE: There is no user message to confirm this order."
    last_user_idx = user_idxs[-1]
    last_user = messages[last_user_idx]["content"]
    if not is_affirmative(last_user):
        return False, (
            "NEEDS_USER_CONFIRMATION: The user has not clearly said yes to an order yet. Show them the cart preview "
            "(restaurant, items with quantities, total, ETA) from preview_order and ask them to confirm. Only call "
            "place_order after their next reply is an explicit yes."
        )

    previews = list(_iter_previews(messages))
    if not previews:
        return False, (
            "PREVIEW_REQUIRED: No preview_order result exists in this conversation. Call preview_order, show the "
            "summary to the user and wait for their explicit yes before calling place_order."
        )

    matching = [p for p in previews if p.data.get("confirmation_id") == confirmation_id]
    if not matching:
        latest = previews[-1].data
        return False, (
            f"CONFIRMATION_MISMATCH: confirmation_id {confirmation_id!r} did not come from a preview_order call in "
            f"this conversation. Use the confirmation_id from the latest preview_order result "
            f"({latest.get('confirmation_id')!r}) or call preview_order again."
        )

    match = matching[-1]
    if match.data.get("requires_extra_confirmation"):
        return False, (
            "HIGH_VALUE_CONFIRMATION_REQUIRED: This order's total is above the high-value limit and needs a second, "
            "explicit confirmation. Show the total to the user, ask them to confirm this larger amount, and after they "
            "say yes call preview_order(acknowledge_high_value=true) and place the order with the NEW confirmation_id "
            "it returns."
        )

    user_after = _user_messages_after(messages, match.msg_idx)
    if user_after:
        # The preview was shown in an earlier reply; every user message since must be a plain yes.
        if not all(is_affirmative(text) for text in user_after):
            return False, (
                "NEEDS_USER_CONFIRMATION: The conversation moved on after that preview (the user replied with something "
                "other than a clear yes, or changed the request). Call preview_order again, show the fresh summary and "
                "wait for the user's explicit yes."
            )
        return True, "approved"

    # The preview was created in this same reply, so the user has not seen it yet.
    # The one allowed exception is the high-value re-preview after the user already
    # said yes to an earlier preview of the same large total.
    if match.args.get("acknowledge_high_value"):
        earlier = [p for p in previews if p.msg_idx < last_user_idx and p.data.get("requires_extra_confirmation")]
        if earlier:
            prev = earlier[-1]
            user_after_earlier = _user_messages_after(messages, prev.msg_idx)
            if user_after_earlier and all(is_affirmative(text) for text in user_after_earlier):
                return True, "approved"
        return False, (
            "HIGH_VALUE_CONFIRMATION_REQUIRED: The user has not yet been shown and confirmed the large total. Show the "
            "total from preview_order, ask them to confirm the higher amount explicitly, and only then re-preview with "
            "acknowledge_high_value=true and place the order."
        )

    return False, (
        "PREVIEW_NOT_SHOWN: You created a preview in this same reply but the user has not seen or confirmed it yet. "
        "Show the summary from preview_order (restaurant, items, total, ETA) and ask them to confirm; call place_order "
        "only after their next reply is an explicit yes."
    )
