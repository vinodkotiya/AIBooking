"""Pydantic models for the five collections plus admin request models.

Stored models carry ``tenant_id``. Request models (``*In``) never declare it and use
``extra="ignore"``, so a ``tenant_id`` in a request body is dropped (Requirement 9.5).
"""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any, Literal

from bson import ObjectId
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    PlainSerializer,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_core import core_schema

from app.domain import validation as rules
from app.repo import codec


class _ObjectIdAnnotation:
    @classmethod
    def __get_pydantic_core_schema__(cls, _source, _handler):
        def parse(v: Any) -> ObjectId:
            if isinstance(v, ObjectId):
                return v
            if isinstance(v, str) and ObjectId.is_valid(v):
                return ObjectId(v)
            raise ValueError("invalid ObjectId")

        return core_schema.no_info_plain_validator_function(
            parse,
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda v: str(v), when_used="json"
            ),
            metadata={"pydantic_js_functions": [lambda *_: {"type": "string"}]},
        )


PyObjectId = Annotated[ObjectId, _ObjectIdAnnotation]
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Duration = Literal[15, 30, 45, 60]


def _to_item(value: dict[str, Any]) -> dict[str, Any]:
    return codec.to_item(value)


def _from_item(value: dict[str, Any]) -> dict[str, Any]:
    return codec.from_item(value)


class _Document(BaseModel):
    """Base for stored documents: round-trips to a Cosmos item dict (``id`` key)."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    def to_document(self) -> dict[str, Any]:
        return _to_item(self.model_dump(by_alias=True))

    @classmethod
    def from_document(cls, doc: dict[str, Any]):
        return cls.model_validate(_from_item(doc))


class _Request(BaseModel):
    """Base for admin request bodies: unknown keys (including tenant_id) are ignored."""

    model_config = ConfigDict(extra="ignore")


# ---------------------------------------------------------------- weekly hours


class WeeklyWindowModel(_Request):
    weekday: int = Field(ge=0, le=6)
    start: time
    end: time

    @model_validator(mode="after")
    def _check(self):
        rules.validate_weekly_window(self.weekday, self.start, self.end)
        return self


# --------------------------------------------------------------------- tenants


class Tenant(_Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId | None = None  # equals id
    name: NonEmptyStr
    tenant_slug: str
    timezone: str

    @field_validator("tenant_slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        return rules.validate_slug(v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        return rules.validate_timezone(v)

    @model_validator(mode="after")
    def _own_tenant_id(self):
        if self.tenant_id is None:
            self.tenant_id = self.id
        elif self.tenant_id != self.id:
            raise ValueError("tenant_id must equal id on a tenant document")
        return self


class TenantUpdateIn(_Request):
    """Optional name and/or timezone; at least one required. Slug is never accepted."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    timezone: str | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return None if v is None else rules.validate_timezone(v)

    @model_validator(mode="after")
    def _at_least_one(self):
        if self.name is None and self.timezone is None:
            raise ValueError("at least one of name or timezone is required")
        return self


class UserRecord(_Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId
    oid: str | None = None
    email: str
    role: Literal["admin"] = "admin"

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.strip().lower()


# -------------------------------------------------------------------- services


class ServiceIn(_Request):
    """Admin create/update body for a service. No tenant_id."""

    name: NonEmptyStr
    description: str = ""
    image_url: str | None = None
    durations: list[Duration] = Field(min_length=1)
    buffer_minutes: int = Field(default=0, ge=0)
    price: Decimal = Field(ge=0)
    booking_type: Literal["free", "prepay"]
    session_type: Literal["in_person", "online"]
    meeting_link: str | None = None
    location: str | None = None
    payment_url: str | None = None
    provider_id: PyObjectId | None = None
    weekly_hours: list[WeeklyWindowModel] = Field(default_factory=list)

    @model_validator(mode="after")
    def _cross_field(self):
        rules.validate_service_rules(
            durations=list(self.durations),
            price=self.price,
            buffer_minutes=self.buffer_minutes,
            booking_type=self.booking_type,
            session_type=self.session_type,
            payment_url=self.payment_url,
            meeting_link=self.meeting_link,
            location=self.location,
        )
        return self


class Service(ServiceIn, _Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId
    kind: Literal["service"] = "service"
    active: bool = True

    model_config = ConfigDict(populate_by_name=True, extra="ignore")


class ProviderIn(_Request):
    name: NonEmptyStr
    image_url: str | None = None


class Provider(_Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId
    kind: Literal["provider"] = "provider"
    name: NonEmptyStr
    image_url: str | None = None
    weekly_hours: list[WeeklyWindowModel] = Field(default_factory=list)


# -------------------------------------------------------------------- bookings


class BookingIn(_Request):
    """Public booking request body."""

    service_id: PyObjectId
    start_datetime: datetime
    duration: Duration
    customer_name: NonEmptyStr
    customer_email: EmailStr
    customer_phone: NonEmptyStr

    @field_validator("start_datetime")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None or v.utcoffset() is None:
            raise ValueError("start_datetime must include a UTC offset")
        return v


class Booking(_Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId
    service_id: PyObjectId
    resource_id: PyObjectId
    customer_name: NonEmptyStr
    customer_email: EmailStr
    customer_phone: NonEmptyStr
    start_datetime: datetime
    end_datetime: datetime
    buffer_end_datetime: datetime
    status: Literal["confirmed", "cancelled", "pending"]
    payment_url: str | None = None
    created_at: datetime


# ---------------------------------------------------------------- availability


class AvailabilityEntryIn(_Request):
    service_id: PyObjectId | None = None
    provider_id: PyObjectId | None = None
    date: date
    start_time: time
    end_time: time
    type: Literal["blocked", "available"]

    @model_validator(mode="after")
    def _check(self):
        if (self.service_id is None) == (self.provider_id is None):
            raise ValueError("exactly one of service_id or provider_id is required")
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be later than start_time")
        return self


class AvailabilityEntry(AvailabilityEntryIn, _Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId

    model_config = ConfigDict(populate_by_name=True, extra="ignore")
