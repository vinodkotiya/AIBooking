"""Request and response models for the AI booking API (/api/v1).

Field descriptions and examples here become the OpenAPI file that AI agents read, so they
are written for a model that has no other context.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Status = Literal["confirmed", "pending", "cancelled"]


class ErrorOut(BaseModel):
    detail: str = Field(description="Human-readable reason the request failed.")

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"detail": "Slot is no longer available"}]}
    )


class DurationOption(BaseModel):
    duration_minutes: int = Field(description="Length of the appointment in minutes.", examples=[30])
    price: str | None = Field(
        description="Price as a decimal string (for example '45.00') in the business currency. "
        "null when the business hides the price; do not invent one.",
        examples=["45.00"],
    )


class ServiceOut(BaseModel):
    service_id: str = Field(description="Use this as `service_id` in other tools.")
    name: str
    description: str | None = None
    provider_id: str = Field(description="The provider (staff member) who delivers this service.")
    provider_name: str
    session_type: str | None = Field(
        default=None, description="'online' or 'in_person'.", examples=["in_person"]
    )
    booking_type: str | None = Field(
        default=None,
        description="'free' confirms immediately. 'prepay' creates a 'pending' booking "
        "that is confirmed after the customer pays the returned `payment_url`.",
        examples=["free"],
    )
    durations: list[DurationOption] = Field(
        description="The only allowed lengths for this service. A booking must use one of them."
    )


class ServicesOut(BaseModel):
    timezone: str = Field(description="IANA timezone of the business. All times are in this zone.")
    currency: str = Field(examples=["CAD"])
    services: list[ServiceOut]
    message: str

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "timezone": "America/Vancouver",
                    "currency": "CAD",
                    "services": [
                        {
                            "service_id": "665f1c2e9b1e8a0012345678",
                            "name": "Haircut",
                            "description": "Cut and style",
                            "provider_id": "665f1c2e9b1e8a0087654321",
                            "provider_name": "Ana",
                            "session_type": "in_person",
                            "booking_type": "free",
                            "durations": [
                                {"duration_minutes": 30, "price": "45.00"},
                                {"duration_minutes": 60, "price": "80.00"},
                            ],
                        }
                    ],
                    "message": "1 service available.",
                }
            ]
        }
    )


class AvailabilityGroup(BaseModel):
    days: list[int] = Field(description="Weekdays, 0 = Monday ... 6 = Sunday.", examples=[[0, 1, 2]])
    start: str = Field(description="Local start of the working day, HH:MM.", examples=["09:00"])
    end: str = Field(description="Local end of the working day, HH:MM.", examples=["17:00"])


class ProviderOut(BaseModel):
    provider_id: str
    name: str
    description: str | None = None
    weekly_availability: list[AvailabilityGroup] = Field(
        description="General weekly working hours. Not a guarantee a slot is free; "
        "call get_availability for real open times."
    )
    service_ids: list[str] = Field(description="Services this provider delivers.")


class ProvidersOut(BaseModel):
    timezone: str
    providers: list[ProviderOut]
    message: str


class AvailabilityOut(BaseModel):
    timezone: str = Field(description="IANA timezone of every time in this response.")
    service_id: str | None = Field(
        default=None, description="Echo of the requested service (null when `manage_token` was used)."
    )
    duration_minutes: int
    date: str | None = Field(
        default=None, description="The requested day (YYYY-MM-DD), or null when listing days."
    )
    slots: list[str] = Field(
        description="Open start times for `date` as ISO 8601 with UTC offset. "
        "Pass one of them unchanged as `start_datetime` to create_booking or reschedule_booking. "
        "Empty when `date` was not given or nothing is free."
    )
    available_dates: list[str] = Field(
        description="Days (YYYY-MM-DD) that have at least one open slot. Filled only when `date` was "
        "not given."
    )
    message: str

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "timezone": "America/Vancouver",
                    "service_id": "665f1c2e9b1e8a0012345678",
                    "duration_minutes": 30,
                    "date": "2026-03-05",
                    "slots": ["2026-03-05T09:00:00-08:00", "2026-03-05T09:45:00-08:00"],
                    "available_dates": [],
                    "message": "2 open times on 2026-03-05.",
                }
            ]
        }
    )


class CreateBookingIn(BaseModel):
    service_id: str = Field(description="From list_services.", examples=["665f1c2e9b1e8a0012345678"])
    duration_minutes: Literal[15, 30, 45, 60, 90, 120] = Field(
        description="Must be one of the durations listed for the service.", examples=[30]
    )
    start_datetime: datetime = Field(
        description="Start time copied unchanged from a get_availability slot "
        "(ISO 8601 with UTC offset).",
        examples=["2026-03-05T09:00:00-08:00"],
    )
    customer_name: str = Field(min_length=1, examples=["Sam Lee"])
    customer_email: EmailStr = Field(description="Confirmation and manage links are sent here.")
    customer_phone: str = Field(min_length=1, examples=["+1 604 555 0100"])
    provider_id: str | None = Field(
        default=None,
        description="Optional. The provider is implied by the service; if set it must match.",
    )

    @field_validator("customer_name", "customer_phone")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be empty")
        return v

    model_config = ConfigDict(
        extra="ignore",
        json_schema_extra={
            "examples": [
                {
                    "service_id": "665f1c2e9b1e8a0012345678",
                    "duration_minutes": 30,
                    "start_datetime": "2026-03-05T09:00:00-08:00",
                    "customer_name": "Sam Lee",
                    "customer_email": "sam@example.com",
                    "customer_phone": "+1 604 555 0100",
                }
            ]
        },
    )


class RescheduleBookingIn(BaseModel):
    start_datetime: datetime = Field(
        description="New start time copied unchanged from a get_availability slot "
        "(call it with `manage_token`).",
        examples=["2026-03-06T10:00:00-08:00"],
    )

    model_config = ConfigDict(extra="ignore")


class BookingOut(BaseModel):
    manage_token: str | None = Field(
        description="Secret identifier of the booking. Keep it; get_booking, cancel_booking and "
        "reschedule_booking need it. Only give it to the customer who made the booking. "
        "null only if it could not be issued."
    )
    booking_ref: str = Field(description="Short reference to quote to the customer.")
    status: Status = Field(
        description="'confirmed' is booked. 'pending' is held until payment is made at "
        "`payment_url`. 'cancelled' is cancelled."
    )
    service_name: str
    provider_name: str | None = None
    start_datetime: str = Field(description="Local start time, ISO 8601 with UTC offset.")
    end_datetime: str
    timezone: str
    duration_minutes: int
    price: str | None = Field(default=None, description="null when the price is hidden.")
    currency: str | None = None
    payment_url: str | None = Field(
        default=None, description="Present only while status is 'pending'. Ask the customer to pay here."
    )
    session_type: str | None = None
    location: str | None = None
    meeting_link: str | None = Field(default=None, description="Online sessions, once confirmed.")
    manage_url: str | None = Field(
        default=None, description="Web page where the customer can also manage the booking."
    )
    can_cancel: bool | None = Field(
        default=None, description="Whether cancel_booking would succeed now (null on creation)."
    )
    can_reschedule: bool | None = None
    reason: str | None = Field(
        default=None,
        description="Why cancel or reschedule is not allowed: 'cancelled', 'past', 'cutoff' "
        "(too close to the start) or 'unavailable'.",
    )
    cutoff_hours: int | None = Field(
        default=None, description="Changes are not allowed within this many hours of the start."
    )
    message: str = Field(description="Sentence to relay to the customer.")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "manage_token": "Zk3q...43-plus-characters...",
                    "booking_ref": "A1B2C3D4",
                    "status": "confirmed",
                    "service_name": "Haircut",
                    "provider_name": "Ana",
                    "start_datetime": "2026-03-05T09:00:00-08:00",
                    "end_datetime": "2026-03-05T09:30:00-08:00",
                    "timezone": "America/Vancouver",
                    "duration_minutes": 30,
                    "price": "45.00",
                    "currency": "CAD",
                    "payment_url": None,
                    "session_type": "in_person",
                    "location": "12 Lonsdale Ave",
                    "meeting_link": None,
                    "manage_url": "https://booking.onekarma.ai/manage/Zk3q...",
                    "can_cancel": None,
                    "can_reschedule": None,
                    "reason": None,
                    "cutoff_hours": None,
                    "message": "Booked: Haircut with Ana on 2026-03-05 at 09:00 (America/Vancouver). "
                    "Reference A1B2C3D4.",
                }
            ]
        }
    )
