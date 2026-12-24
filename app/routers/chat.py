import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.genie import run_genie_turn
from app.db import SessionLocal, get_db
from app.deps import get_current_user, resolve_user_by_token
from app.errors import ServiceError
from app.models import Conversation, User
from app.schemas import ChatRequest
from app.security import extract_bearer
from app.timeutil import as_utc

logger = logging.getLogger("twiggy.chat")
router = APIRouter(prefix="/api", tags=["chat"])


def _validate_token(authorization: str | None) -> tuple[str, str]:
    token = extract_bearer(authorization)
    with SessionLocal() as db:
        user = resolve_user_by_token(db, token)
        if user is None:
            raise ServiceError("UNAUTHORIZED", "Missing or invalid bearer token. Send Authorization: Bearer <token>.", status_code=401)
        return user.id, token


def _sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False, default=str)}\n\n"


@router.post("/chat")
async def chat(payload: ChatRequest, request: Request, authorization: str | None = Header(default=None)):
    """Streaming Genie chat. Responds with Server-Sent Events: meta, token, tool_call,
    tool_result, cart, preview, order, guardrail, error, done."""
    user_id, token = _validate_token(authorization)
    message = (payload.message or "").strip()
    if not message:
        raise ServiceError("EMPTY_MESSAGE", "Message must not be empty.", status_code=422)
    mcp_url = str(request.base_url).rstrip("/") + "/mcp"
    conversation_id = (payload.conversation_id or "").strip() or None

    async def gen() -> AsyncIterator[str]:
        try:
            async for event in run_genie_turn(
                user_id=user_id,
                token=token,
                message=message,
                conversation_id=conversation_id,
                mcp_url=mcp_url,
            ):
                yield _sse(event)
        except Exception as exc:  # last-resort: the stream already started so report in-band
            logger.exception("chat stream failed")
            yield _sse({"event": "error", "data": {"code": "INTERNAL_ERROR", "message": f"{type(exc).__name__}: {exc}"[:300]}})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations")
def list_conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).limit(30)
    ).all()
    return {
        "conversations": [
            {
                "id": c.id,
                "title": c.title or "New chat",
                "message_count": sum(1 for m in (c.messages or []) if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("content")),
                "updated_at": as_utc(c.updated_at).isoformat() if c.updated_at else None,
            }
            for c in rows
        ]
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    convo = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if convo is None:
        raise ServiceError("CONVERSATION_NOT_FOUND", "That conversation does not exist.", status_code=404)
    chat_messages = [
        {"role": m.get("role"), "content": m.get("content")}
        for m in (convo.messages or [])
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m.get("content").strip()
    ]
    return {"id": convo.id, "title": convo.title or "New chat", "messages": chat_messages, "updated_at": as_utc(convo.updated_at).isoformat() if convo.updated_at else None}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    convo = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if convo is None:
        raise ServiceError("CONVERSATION_NOT_FOUND", "That conversation does not exist.", status_code=404)
    db.delete(convo)
    db.commit()
    return Response(status_code=204)
