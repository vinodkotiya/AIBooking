"""Chat booking agent: POST /api/v1/agent/chat.

Azure OpenAI function calling over the /api/v1 booking tools. The business is identified the
same way as the other v1 routes: the ``X-API-Key`` header (server-to-server) or ``tenant_slug``
(public chat link, so no secret is needed in a browser).
"""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.agent.budget import daily_budget
from app.agent.llm import Llm, LlmError, get_llm, is_configured
from app.agent.prompt import system_prompt
from app.agent.store import store, trim
from app.agent.tools import TOOLS, ToolContext, run_tool
from app.config import get_settings
from app.db import Repositories, get_repos
from app.domain.timeutil import get_zone, utc_now, utc_to_local
from app.ratelimit import SlidingWindowRateLimiter
from app.routers.v1 import _caller_key, resolve_tenant

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])

# LLM calls cost money: stricter than the booking tools. Per API key, else per IP.
_chat_limiter = SlidingWindowRateLimiter(limit=20, window_seconds=60.0)
_hourly_limiter: SlidingWindowRateLimiter | None = None


def _hourly() -> SlidingWindowRateLimiter:
    global _hourly_limiter
    if _hourly_limiter is None:
        _hourly_limiter = SlidingWindowRateLimiter(
            limit=get_settings().agent_hourly_messages_per_caller, window_seconds=3600.0
        )
    return _hourly_limiter

MAX_MESSAGE_CHARS = 500
MAX_HISTORY = 10
LIMIT_REPLY = (
    "This chat has reached its limit. Please use the booking form, or contact the business directly."
)
BUSY_REPLY = (
    "The assistant is very busy right now. Please use the booking form, or try again later."
)
FALLBACK_REPLY = (
    "Sorry, I could not finish that. Please try again, or contact the business directly."
)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1000)


class ChatIn(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=MAX_MESSAGE_CHARS,
        description="The customer's latest message.",
        examples=["Book me 30 minutes this Thursday morning."],
    )
    conversation_id: str | None = Field(
        default=None,
        max_length=64,
        description="Returned by the previous reply. Omit to start a new conversation.",
    )
    history: list[ChatTurn] | None = Field(
        default=None,
        max_length=MAX_HISTORY,
        description="Optional earlier turns (text only). Used when the conversation_id is unknown, "
        "for example after a server restart or when the client keeps its own state.",
    )

    model_config = ConfigDict(extra="ignore")


class ChatOut(BaseModel):
    reply: str = Field(description="The assistant's answer in natural language.")
    conversation_id: str = Field(description="Send this back with the next message.")
    tools_used: list[str] = Field(description="Booking tools the assistant called this turn.")
    ended: bool = Field(
        default=False, description="True when a usage limit stopped this conversation. Start a new one."
    )


@router.get("/health", operation_id="agent_health", summary="Agent status")
async def agent_health() -> dict:
    """Says whether Azure OpenAI is configured. Makes no model call."""
    s = get_settings()
    return {"status": "ok" if is_configured(s) else "not_configured", "configured": is_configured(s)}


@router.post(
    "/chat",
    operation_id="agent_chat",
    summary="Chat with the booking assistant",
    response_model=ChatOut,
)
async def chat(
    body: ChatIn,
    request: Request,
    tenant: dict = Depends(resolve_tenant),
    repos: Repositories = Depends(get_repos),
    llm: Llm = Depends(get_llm),
) -> ChatOut:
    """Send one customer message and get the assistant's reply. The assistant looks up services
    and real availability, and can book, check, reschedule and cancel by calling the booking tools.
    Identify the business with `X-API-Key` or `tenant_slug`.
    """
    settings = get_settings()
    if not is_configured(settings):
        raise HTTPException(503, "The AI assistant is not configured")
    caller = _caller_key(request, request.headers.get("x-api-key"))
    for limiter in (_chat_limiter, _hourly()):
        wait = limiter.check(caller)
        if wait is not None:
            raise HTTPException(429, "Too many requests", headers={"Retry-After": str(max(1, wait))})

    tenant_id = str(tenant["_id"])
    if daily_budget.exceeded(tenant_id, settings.agent_tenant_daily_token_budget):
        logger.warning("Agent daily token budget reached for tenant %s", tenant_id)
        return ChatOut(reply=BUSY_REPLY, conversation_id=body.conversation_id or store.new_id(), tools_used=[], ended=True)

    conv = store.get_conversation(body.conversation_id, tenant_id)
    if conv is not None:
        conv_id, prior, tokens, turns = body.conversation_id, conv.messages, conv.tokens, conv.turns
    else:
        conv_id, tokens, turns = store.new_id(), 0, 0
        prior = [{"role": t.role, "content": t.content} for t in (body.history or [])]
    turns += 1
    budget = settings.agent_conversation_token_budget
    if turns > settings.agent_conversation_max_turns or (budget > 0 and tokens >= budget):
        return ChatOut(reply=LIMIT_REPLY, conversation_id=conv_id, tools_used=[], ended=True)

    tz_name = tenant["timezone"]
    prompt = system_prompt(
        tenant.get("name") or tenant.get("tenant_slug") or "",
        tz_name,
        utc_to_local(utc_now(), get_zone(tz_name)),
    )
    messages: list[dict] = [*prior, {"role": "user", "content": body.message}]
    ctx = ToolContext(request=request, tenant=tenant, repos=repos)
    tools_used: list[str] = []
    reply: str | None = None

    try:
        for _ in range(max(1, settings.agent_max_tool_rounds)):
            msg = await llm.chat([{"role": "system", "content": prompt}, *messages], TOOLS)
            used = int((msg.pop("_usage", None) or {}).get("total_tokens") or 0)
            tokens += used
            daily_budget.add(tenant_id, used)
            calls = msg.get("tool_calls") or []
            if not calls:
                reply = (msg.get("content") or "").strip() or FALLBACK_REPLY
                messages.append({"role": "assistant", "content": reply})
                break
            messages.append(
                {"role": "assistant", "content": msg.get("content"), "tool_calls": calls}
            )
            for call in calls:
                fn = call.get("function") or {}
                name = fn.get("name") or ""
                tools_used.append(name)
                result = await run_tool(name, fn.get("arguments"), ctx)
                messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": result})
    except LlmError:
        raise HTTPException(502, "The AI assistant is temporarily unavailable")

    if reply is None:
        logger.warning("Agent hit the tool round limit for tenant %s", tenant_id)
        reply = FALLBACK_REPLY
        messages.append({"role": "assistant", "content": reply})

    store.put(conv_id, tenant_id, trim(messages), tokens, turns)
    logger.info(
        "Agent turn tenant=%s turn=%d conv_tokens=%d tools=%s", tenant_id, turns, tokens, tools_used
    )
    return ChatOut(reply=reply, conversation_id=conv_id, tools_used=tools_used)
