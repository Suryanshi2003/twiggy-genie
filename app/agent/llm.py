"""Streaming chat-completions wrapper (OpenAI-compatible, defaults to Gemini)."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, BadRequestError, RateLimitError

from app.config import settings

logger = logging.getLogger("twiggy.agent.llm")

# Free/low-tier LLM endpoints answer 429 (rate limit) and 503 (overloaded) in bursts.
# These waits cover a rolling one-minute window without hammering the provider.
RETRY_DELAYS = (2.0, 5.0, 10.0, 20.0, 30.0)


class LLMNotConfigured(RuntimeError):
    pass


@dataclass
class LLMResult:
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    finish_reason: str | None = None
    usage_estimated: bool = False


_client_cache: dict[tuple, AsyncOpenAI] = {}


def get_client() -> AsyncOpenAI:
    if not settings.llm_api_key:
        raise LLMNotConfigured("LLM_API_KEY is not configured on the server.")
    key = (settings.llm_api_key, settings.llm_base_url, settings.llm_timeout_seconds)
    client = _client_cache.get(key)
    if client is None:
        client = AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
        )
        _client_cache[key] = client
    return client


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def is_transient_error(exc: Exception) -> bool:
    if isinstance(exc, (RateLimitError, APIConnectionError)):
        return True
    return isinstance(exc, APIStatusError) and (exc.status_code in (408, 409, 429) or exc.status_code >= 500)


def _retry_delay(exc: Exception, attempt: int) -> float:
    response = getattr(exc, "response", None)
    if response is not None:
        retry_after = response.headers.get("retry-after")
        if retry_after:
            try:
                return max(0.5, min(float(retry_after), 45.0))
            except ValueError:
                pass
    return RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]


async def _open_stream(client: AsyncOpenAI, kwargs: dict[str, Any]):
    try:
        return await client.chat.completions.create(**kwargs, stream=True, stream_options={"include_usage": True})
    except BadRequestError as exc:
        if "stream_options" in str(exc).lower() or "include_usage" in str(exc).lower():
            logger.info("Provider rejected stream_options, retrying without usage chunk")
            return await client.chat.completions.create(**kwargs, stream=True)
        raise


def _accumulate_tool_call(calls: dict[int, dict], tc) -> None:
    raw = tc.model_dump(exclude_none=True)
    idx = raw.get("index")
    if idx is None:
        idx = len(calls) if not calls or raw.get("id") else max(calls)
    entry = calls.setdefault(idx, {"id": None, "name": "", "arguments": "", "extra": {}})
    if raw.get("id"):
        entry["id"] = raw["id"]
    fn = raw.get("function") or {}
    if fn.get("name"):
        entry["name"] += fn["name"]
    if fn.get("arguments"):
        entry["arguments"] += fn["arguments"]
    # Providers such as Gemini attach extra_content (thought_signature) that must be echoed back.
    for k, v in raw.items():
        if k not in ("index", "id", "type", "function"):
            entry["extra"][k] = v


def _final_tool_calls(calls: dict[int, dict]) -> list[dict]:
    out = []
    for idx in sorted(calls):
        entry = calls[idx]
        call = {
            "id": entry["id"] or f"call_{idx}",
            "type": "function",
            "function": {"name": entry["name"], "arguments": entry["arguments"] or "{}"},
        }
        call.update(entry["extra"])
        out.append(call)
    return out


async def stream_completion(
    messages: list[dict],
    tools: list[dict] | None = None,
    *,
    model: str | None = None,
) -> AsyncIterator[tuple[str, Any]]:
    """Yields ("text", delta) events while streaming, then a single ("result", LLMResult).

    Transient provider failures (429/5xx/connection) are retried with backoff as long as no
    text has been yielded yet, so a retry never duplicates streamed tokens. Final exceptions
    propagate to the caller (the agent turns them into an SSE error event).
    """
    client = get_client()
    model = model or settings.llm_model
    kwargs: dict[str, Any] = {"model": model, "messages": messages}
    if tools:
        kwargs["tools"] = tools

    attempt = 0
    emitted_text = False
    while True:
        calls: dict[int, dict] = {}
        content_parts: list[str] = []
        usage = None
        finish_reason: str | None = None
        try:
            stream = await _open_stream(client, kwargs)
            async for chunk in stream:
                chunk_usage = getattr(chunk, "usage", None)
                if chunk_usage:
                    usage = chunk_usage
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
                delta = choice.delta
                if delta is None:
                    continue
                if delta.content:
                    content_parts.append(delta.content)
                    emitted_text = True
                    yield ("text", delta.content)
                tool_deltas = getattr(delta, "tool_calls", None)
                if tool_deltas:
                    for tc in tool_deltas:
                        _accumulate_tool_call(calls, tc)
            break
        except Exception as exc:
            if emitted_text or not is_transient_error(exc) or attempt >= len(RETRY_DELAYS):
                raise
            delay = _retry_delay(exc, attempt)
            attempt += 1
            logger.warning(
                "LLM call failed (%s: %s); retrying in %.1fs (retry %d/%d)",
                type(exc).__name__,
                str(exc)[:120],
                delay,
                attempt,
                len(RETRY_DELAYS),
            )
            await asyncio.sleep(delay)

    content = "".join(content_parts)
    tool_calls = _final_tool_calls(calls)

    if usage is not None:
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        total_tokens = int(getattr(usage, "total_tokens", 0) or 0) or prompt_tokens + completion_tokens
        estimated = False
    else:
        prompt_blob = "".join(str(m.get("content") or "") for m in messages)
        completion_blob = content + "".join(tc["function"]["arguments"] for tc in tool_calls)
        prompt_tokens = estimate_tokens(prompt_blob)
        completion_tokens = estimate_tokens(completion_blob)
        total_tokens = prompt_tokens + completion_tokens
        estimated = True

    yield (
        "result",
        LLMResult(
            content=content,
            tool_calls=tool_calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            finish_reason=finish_reason,
            usage_estimated=estimated,
        ),
    )
