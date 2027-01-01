"""Function-calling tool definitions and their dispatch to the /api/v1 booking tools.

The tools call the existing v1 route functions in-process, so every booking rule (slots,
buffers, cutoffs, emails) stays exactly as the public API defines it.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

from fastapi import HTTPException, Request
from pydantic import BaseModel, ValidationError

from app.db import Repositories
from app.domain.v1_models import CreateBookingIn, RescheduleBookingIn
from app.routers import v1

logger = logging.getLogger(__name__)


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


_TOKEN = {
    "type": "string",
    "description": "The booking's manage_token (from create_booking in this chat, or pasted by the customer).",
}

TOOLS: list[dict] = [
    _fn(
        "list_services",
        "List the services that can be booked, with provider, allowed durations and prices.",
        {},
        [],
    ),
    _fn("list_providers", "List providers (staff) and which services each offers.", {}, []),
    _fn(
        "get_availability",
        "Get open appointment times. With `date` returns open `slots` for that day. Without `date` "
        "returns `available_dates`, the upcoming days that have openings. For a new booking pass "
        "service_id and duration_minutes. To reschedule an existing booking pass manage_token instead.",
        {
            "service_id": {"type": "string", "description": "From list_services."},
            "duration_minutes": {"type": "integer", "description": "One of the service's durations."},
            "date": {"type": "string", "description": "Day to check, YYYY-MM-DD."},
            "manage_token": _TOKEN,
        },
        [],
    ),
    _fn(
        "create_booking",
        "Book an appointment. Only call after the customer confirmed the details. start_datetime must "
        "be copied unchanged from a slot returned by get_availability.",
        {
            "service_id": {"type": "string"},
            "duration_minutes": {"type": "integer"},
            "start_datetime": {"type": "string", "description": "Slot from get_availability, unchanged."},
            "customer_name": {"type": "string"},
            "customer_email": {"type": "string"},
            "customer_phone": {"type": "string"},
        },
        ["service_id", "duration_minutes", "start_datetime", "customer_name", "customer_email", "customer_phone"],
    ),
    _fn(
        "get_booking",
        "Get a booking's status and whether it can still be cancelled or rescheduled.",
        {"manage_token": _TOKEN},
        ["manage_token"],
    ),
    _fn(
        "cancel_booking",
        "Cancel a booking. Only call after the customer clearly confirmed the cancellation.",
        {"manage_token": _TOKEN},
        ["manage_token"],
    ),
    _fn(
        "reschedule_booking",
        "Move a booking to a new time. Only call after the customer confirmed. start_datetime must be "
        "a slot from get_availability called with this manage_token.",
        {"manage_token": _TOKEN, "start_datetime": {"type": "string"}},
        ["manage_token", "start_datetime"],
    ),
]

TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


@dataclass
class ToolContext:
    request: Request
    tenant: dict
    repos: Repositories


def _dump(obj: Any) -> Any:
    return obj.model_dump(mode="json") if isinstance(obj, BaseModel) else obj


def _compact(obj: Any) -> Any:
    """Drop null values so tool results cost fewer tokens."""
    if isinstance(obj, dict):
        return {k: _compact(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_compact(v) for v in obj]
    return obj


def _validation_message(exc: ValidationError) -> str:
    parts = []
    for e in exc.errors():
        loc = ".".join(str(p) for p in e.get("loc", ()))
        parts.append(f"{loc}: {e.get('msg')}")
    return "Invalid arguments. " + "; ".join(parts)


async def _dispatch(name: str, a: dict, ctx: ToolContext) -> Any:
    t, repos = ctx.tenant, ctx.repos
    if name == "list_services":
        return await v1.list_services(tenant=t, repos=repos)
    if name == "list_providers":
        return await v1.list_providers(tenant=t, repos=repos)
    if name == "get_availability":
        on_date = date.fromisoformat(a["date"]) if a.get("date") else None
        return await v1.get_availability(
            request=ctx.request,
            on_date=on_date,
            service_id=a.get("service_id"),
            duration_minutes=a.get("duration_minutes"),
            manage_token=a.get("manage_token"),
            days=28,
            api_key=None,
            tenant_slug=t["tenant_slug"],
            repos=repos,
        )
    if name == "create_booking":
        return await v1.create_booking(body=CreateBookingIn(**a), tenant=t, repos=repos)
    if name == "get_booking":
        return await v1.get_booking(manage_token=a["manage_token"], repos=repos)
    if name == "cancel_booking":
        return await v1.cancel_booking(manage_token=a["manage_token"], repos=repos)
    if name == "reschedule_booking":
        return await v1.reschedule_booking(
            manage_token=a["manage_token"],
            body=RescheduleBookingIn(start_datetime=a["start_datetime"]),
            repos=repos,
        )
    return {"error": f"Unknown tool {name}"}


async def run_tool(name: str, raw_args: str | None, ctx: ToolContext) -> str:
    """Run one tool call and return a JSON string for the model. Never raises."""
    if name not in TOOL_NAMES:
        return json.dumps({"error": f"Unknown tool {name}"})
    try:
        args = json.loads(raw_args) if raw_args else {}
        if not isinstance(args, dict):
            raise ValueError("arguments must be an object")
    except ValueError:
        return json.dumps({"error": "Arguments were not valid JSON."})
    try:
        result = await _dispatch(name, args, ctx)
        return json.dumps(_compact(_dump(result)), default=str, separators=(",", ":"))
    except HTTPException as exc:
        return json.dumps({"error": str(exc.detail), "status": exc.status_code})
    except ValidationError as exc:
        return json.dumps({"error": _validation_message(exc)})
    except (KeyError, ValueError, TypeError) as exc:
        return json.dumps({"error": f"Invalid arguments ({type(exc).__name__}). Check the required fields."})
    except Exception:
        logger.exception("Agent tool %s failed", name)
        return json.dumps({"error": "The booking system had a problem. Please try again shortly."})
