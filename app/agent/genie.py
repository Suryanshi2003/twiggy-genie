"""Genie agent loop: LLM <-> MCP tools, streamed as SSE-friendly events.

Each turn opens one authenticated MCP session against our own /mcp endpoint using
the caller's bearer token, so the agent uses exactly the same tools and guardrails
as any external MCP client.
"""

import json
import logging
import time
from typing import Any, AsyncIterator

from sqlalchemy import select

from app.agent import approval
from app.agent.llm import LLMNotConfigured, LLMResult, is_transient_error, stream_completion
from app.agent.mcp_client import McpToolClient, parse_tool_error
from app.agent.prompts import build_system_prompt
from app.config import settings
from app.db import SessionLocal
from app.models import Conversation, User, gen_id
from app.services import preferences
from app.timeutil import utcnow

logger = logging.getLogger("twiggy.agent")

MAX_HISTORY_MESSAGES = 80
KEEP_HISTORY_MESSAGES = 60
MAX_TOOL_CONTENT_CHARS = 24000


def _event(event_name: str, **data: Any) -> dict:
    return {"event": event_name, "data": data}


def _trim_history(messages: list[dict]) -> list[dict]:
    """Keep the recent window, starting at a user message so tool calls stay paired."""
    if len(messages) <= MAX_HISTORY_MESSAGES:
        return messages
    tail = messages[-KEEP_HISTORY_MESSAGES:]
    for i, msg in enumerate(tail):
        if isinstance(msg, dict) and msg.get("role") == "user":
            return tail[i:]
    return tail


def _tool_summary(name: str, data: Any) -> str:
    d = data if isinstance(data, dict) else {}
    try:
        if name == "search_restaurants":
            if not d.get("count"):
                return d.get("message") or "No matching restaurants"
            names = ", ".join(r.get("name", "?") for r in (d.get("restaurants") or [])[:3])
            return f"{d.get('count')} restaurant(s) matched: {names}"
        if name == "get_menu":
            rname = (d.get("restaurant") or {}).get("name", "restaurant")
            return f"{rname}: {d.get('dish_count', 0)} dishes, {d.get('compatible_dish_count', '?')} compatible"
        if name == "add_to_cart":
            return f"Cart: {d.get('item_count')} item(s), total ₹{d.get('total')}"
        if name == "view_cart":
            if not d.get("item_count"):
                return "Cart is empty"
            return f"Cart: {d.get('item_count')} item(s) from {(d.get('restaurant') or {}).get('name')}, total ₹{d.get('total')}"
        if name == "preview_order":
            flag = " (needs high-value confirmation)" if d.get("requires_extra_confirmation") else ""
            return f"Preview for {(d.get('restaurant') or {}).get('name')}: ₹{d.get('total')}, ETA {d.get('eta_minutes')} min{flag}"
        if name == "place_order":
            return f"Order {d.get('order_id')} placed: ₹{d.get('total')}, ETA {d.get('eta_minutes')} min"
        if name == "track_order":
            return f"Order {d.get('order_id')}: {d.get('status')}"
        if name == "cancel_order":
            return f"Order {d.get('order_id')}: {d.get('status')}"
    except Exception:  # the summary is cosmetic - never break the turn
        pass
    return "ok"


def _derived_events(name: str, data: Any) -> list[dict]:
    """Turn a successful tool result into UI-friendly events (cart panel, preview card, order tracker)."""
    events: list[dict] = []
    if not isinstance(data, dict):
        return events
    if "fingerprint" in data and "items" in data and "item_count" in data:
        events.append(_event("cart", cart=data))
    if "confirmation_id" in data:
        events.append(_event("preview", preview=data))
    if "order_id" in data and "timeline" in data and "status" in data:
        action = "placed" if name == "place_order" else "cancelled" if name == "cancel_order" else "tracked"
        events.append(_event("order", order=data, action=action))
    return events


def _load_turn_context(user_id: str, conversation_id: str | None):
    """Returns (profile, system_prompt, convo_id, history) or None when the conversation is not the user's."""
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            return None
        usual = preferences.usual_order_summary(db, user)
        recent = preferences.recent_orders_brief(db, user, limit=3)
        system_prompt = build_system_prompt(user=user, usual=usual, recent=recent)
        profile = {
            "name": user.name,
            "diet": user.diet,
            "allergens": list(user.allergens or []),
            "city": user.city,
            "budget": user.budget,
            "address": user.address,
        }
        convo = None
        if conversation_id:
            convo = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id))
            if convo is None:
                return None
            history = [dict(m) for m in (convo.messages or []) if isinstance(m, dict)]
        else:
            convo = Conversation(id=gen_id(), user_id=user_id, title=None, messages=[])
            db.add(convo)
            history = []
        db.commit()
        return profile, system_prompt, convo.id, history


def _persist_conversation(convo_id: str, history: list[dict], title: str) -> None:
    try:
        with SessionLocal() as db:
            convo = db.get(Conversation, convo_id)
            if convo is None:
                return
            convo.messages = _trim_history(history)
            convo.title = title
            convo.updated_at = utcnow()
            db.commit()
    except Exception:
        logger.exception("failed to persist conversation %s", convo_id)


async def run_genie_turn(
    *,
    user_id: str,
    token: str,
    message: str,
    conversation_id: str | None,
    mcp_url: str,
) -> AsyncIterator[dict]:
    message = (message or "").strip()
    ctx = _load_turn_context(user_id, conversation_id)
    if ctx is None:
        code = "CONVERSATION_NOT_FOUND" if conversation_id else "UNAUTHORIZED"
        yield _event("error", code=code, message="That conversation does not exist." if conversation_id else "User not found.")
        return
    profile, system_prompt, convo_id, history = ctx

    yield _event("meta", conversation_id=convo_id, profile=profile)

    history.append({"role": "user", "content": message})
    title = message[:80]
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "llm_calls": 0, "tool_calls": 0, "estimates": 0}
    final_content = ""
    error_code: str | None = None
    error_message: str | None = None
    mcp: McpToolClient | None = None

    try:
        if not settings.llm_api_key:
            raise LLMNotConfigured("The Genie agent needs an LLM_API_KEY on the server. Add it to .env and restart.")

        mcp = McpToolClient(mcp_url, token)
        try:
            await mcp.__aenter__()
        except Exception as exc:
            logger.warning("agent could not open MCP session: %s", exc)
            mcp = None
            error_code, error_message = "MCP_UNAVAILABLE", "Could not reach the ordering tools right now. Please try again."
            yield _event("error", code=error_code, message=error_message)
            return
        tools = mcp.openai_tools()

        # Cart-thrash guard: remember every cart state (fingerprint) seen in this turn. A weak
        # model can ping-pong add/remove forever; the first repeated state earns a warning in the
        # tool result, the second stops the tool loop so the turn ends with a real reply.
        cart_seen: set[str] = set()
        start_ok, start_cart, _ = await mcp.call_tool("view_cart", {})
        if start_ok and isinstance(start_cart, dict) and start_cart.get("fingerprint"):
            cart_seen.add(str(start_cart["fingerprint"]))
        cart_repeats = 0
        stop_tools = False

        for round_no in range(settings.llm_max_tool_rounds):
            messages = [{"role": "system", "content": system_prompt}, *history]
            result: LLMResult | None = None
            async for kind, payload in stream_completion(messages, tools):
                if kind == "text":
                    yield _event("token", text=payload)
                elif kind == "result":
                    result = payload
            if result is None:  # pragma: no cover - defensive
                break

            usage["llm_calls"] += 1
            usage["prompt_tokens"] += result.prompt_tokens
            usage["completion_tokens"] += result.completion_tokens
            usage["total_tokens"] += result.total_tokens
            if result.usage_estimated:
                usage["estimates"] += 1

            if not result.tool_calls:
                final_content = result.content
                history.append({"role": "assistant", "content": result.content})
                break

            history.append({"role": "assistant", "content": result.content or "", "tool_calls": result.tool_calls})
            for tc in result.tool_calls:
                call_id = tc.get("id") or "call_0"
                fn = tc.get("function") or {}
                name = fn.get("name") or ""
                raw_args = fn.get("arguments")
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) and raw_args.strip() else (raw_args or {})
                except Exception:
                    args = None
                yield _event("tool_call", id=call_id, name=name, arguments=args if isinstance(args, dict) else {}, round=round_no + 1)
                if not isinstance(args, dict):
                    msg = "INVALID_ARGUMENTS: Tool arguments must be a JSON object."
                    yield _event("tool_result", id=call_id, name=name, ok=False, code="INVALID_ARGUMENTS", message=msg, duration_ms=0)
                    history.append(
                        {"role": "tool", "tool_call_id": call_id, "content": json.dumps({"error": {"code": "INVALID_ARGUMENTS", "message": msg}})}
                    )
                    continue

                started = time.perf_counter()
                usage["tool_calls"] += 1

                if name == "place_order":
                    allowed, reason = approval.check_place_order_allowed(history, str(args.get("confirmation_id") or ""))
                    if not allowed:
                        code = reason.split(":", 1)[0].strip() or "APPROVAL_REQUIRED"
                        msg = reason.split(":", 1)[1].strip() if ":" in reason else reason
                        duration_ms = int((time.perf_counter() - started) * 1000)
                        yield _event("guardrail", tool=name, code=code, message=msg)
                        yield _event("tool_result", id=call_id, name=name, ok=False, code=code, message=msg, duration_ms=duration_ms)
                        history.append(
                            {"role": "tool", "tool_call_id": call_id, "content": json.dumps({"error": {"code": code, "message": msg}}, ensure_ascii=False)}
                        )
                        continue

                ok, data, err_text = await mcp.call_tool(name, args)
                duration_ms = int((time.perf_counter() - started) * 1000)
                if ok:
                    summary = _tool_summary(name, data)
                    yield _event("tool_result", id=call_id, name=name, ok=True, message=summary, duration_ms=duration_ms)
                    for ev in _derived_events(name, data):
                        yield ev
                    payload = data
                    if isinstance(data, dict) and "fingerprint" in data and "items" in data and "item_count" in data:
                        fp = str(data["fingerprint"])
                        if fp in cart_seen:
                            cart_repeats += 1
                            payload = dict(data)
                            payload["agent_note"] = (
                                "CART_LOOP: the cart is back in a state it was already in earlier in this turn. "
                                "Stop adding and removing items. Call preview_order for the current cart if it "
                                "fits the user's limit, or move to cheaper dishes at another restaurant."
                            )
                            if cart_repeats >= 2:
                                stop_tools = True
                        else:
                            cart_seen.add(fp)
                    content_str = json.dumps(payload, ensure_ascii=False, default=str)
                    if len(content_str) > MAX_TOOL_CONTENT_CHARS:
                        content_str = content_str[:MAX_TOOL_CONTENT_CHARS] + " ...(truncated)"
                    history.append({"role": "tool", "tool_call_id": call_id, "content": content_str})
                else:
                    code, err_msg = parse_tool_error(name, err_text)
                    yield _event("tool_result", id=call_id, name=name, ok=False, code=code, message=err_msg, duration_ms=duration_ms)
                    history.append(
                        {"role": "tool", "tool_call_id": call_id, "content": json.dumps({"error": {"code": code, "message": err_msg}}, ensure_ascii=False)}
                    )
            if stop_tools:
                break
        if not final_content:
            # Tool budget used up (round limit or cart-thrash guard): one tool-less completion lets
            # the model give a useful reply from what it already gathered instead of a dead end.
            wrap_note = (
                "(System note: the tool budget for this message is used up. Do not call any tools. "
                "Reply to the user directly in at most 3 short sentences: say what is in the cart right "
                "now with its restaurant and total, and ask what they would like to do next.)"
            )
            wrap_messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": wrap_note}]
            wrap_result: LLMResult | None = None
            try:
                async for kind, payload_ in stream_completion(wrap_messages, []):
                    if kind == "text":
                        yield _event("token", text=payload_)
                    elif kind == "result":
                        wrap_result = payload_
            except Exception:
                logger.exception("genie wrap-up completion failed")
            if wrap_result is not None:
                usage["llm_calls"] += 1
                usage["prompt_tokens"] += wrap_result.prompt_tokens
                usage["completion_tokens"] += wrap_result.completion_tokens
                usage["total_tokens"] += wrap_result.total_tokens
                if wrap_result.usage_estimated:
                    usage["estimates"] += 1
                final_content = (wrap_result.content or "").strip()
            if final_content:
                history.append({"role": "assistant", "content": final_content})
            else:
                error_code = "TOO_MANY_TOOL_CALLS"
                error_message = "I got stuck going back and forth with the ordering tools. Please try rephrasing your request."
                yield _event("error", code=error_code, message=error_message)

    except LLMNotConfigured as exc:
        error_code, error_message = "LLM_NOT_CONFIGURED", str(exc)
        yield _event("error", code=error_code, message=error_message)
    except Exception as exc:
        logger.exception("genie turn failed")
        error_code = "LLM_ERROR"
        if is_transient_error(exc):
            # Retries in llm.stream_completion were exhausted: tell the user it is busy, not broken.
            error_message = "The AI service is busy right now. Please try again in a moment."
        else:
            error_message = f"The AI service had a problem ({type(exc).__name__}). Please try again."
        yield _event("error", code=error_code, message=error_message)
    finally:
        if mcp is not None:
            try:
                await mcp.__aexit__(None, None, None)
            except Exception:
                pass
        if history and history[-1].get("role") == "user":
            note = "Sorry, I couldn't finish that request. Please try again."
            history.append({"role": "assistant", "content": note})
            final_content = final_content or note
        _persist_conversation(convo_id, history, title)

    cost = (usage["prompt_tokens"] / 1_000_000) * settings.llm_price_input_per_m + (
        usage["completion_tokens"] / 1_000_000
    ) * settings.llm_price_output_per_m
    yield _event(
        "done",
        conversation_id=convo_id,
        message=final_content,
        usage={
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "total_tokens": usage["total_tokens"],
            "llm_calls": usage["llm_calls"],
            "tool_calls": usage["tool_calls"],
            "cost_usd": round(cost, 6),
            "estimated_tokens": usage["estimates"] > 0,
        },
        error={"code": error_code, "message": error_message} if error_code else None,
    )
