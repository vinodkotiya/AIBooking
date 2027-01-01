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
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_core import core_schema

from app.domain import validation as rules
from app.domain.currency import validate_currency
from app.domain.schema import SCHEMA_VERSION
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
Duration = Literal[15, 30, 45, 60, 90, 120]
ThemeName = Literal["neutral", "wellness", "warm"]


def validate_provider_label(v: str) -> str:
    """Trim; 1-30 chars; letters, spaces, hyphens, apostrophes; at least one letter."""
    if not isinstance(v, str):
        raise ValueError("provider_label must be a string")
    v = v.strip()
    if not 1 <= len(v) <= 30:
        raise ValueError("provider_label must be 1 to 30 characters")
    if not any(c.isalpha() for c in v):
        raise ValueError("provider_label must contain a letter")
    if not all(c.isalpha() or c in " -'’" for c in v):
        raise ValueError("provider_label may contain only letters, spaces, hyphens and apostrophes")
    return v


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
    currency: str = "CAD"
    theme: ThemeName = "neutral"
    provider_label: str = "Provider"
    logo_url: str | None = None
    notification_email: str | None = None
    business_phone: str | None = None
    business_email: str | None = None
    cancellation_cutoff_hours: StrictInt | None = Field(default=None, ge=0, le=720)

    @field_validator("notification_email", "business_email")
    @classmethod
    def _notification_email(cls, v: str | None) -> str | None:
        return rules.validate_contact_email(v)

    @field_validator("business_phone")
    @classmethod
    def _business_phone(cls, v: str | None) -> str | None:
        return rules.validate_contact_phone(v)

    @field_validator("logo_url")
    @classmethod
    def _logo(cls, v: str | None) -> str | None:
        return rules.validate_logo_url(v)

    @field_validator("provider_label")
    @classmethod
    def _label(cls, v: str) -> str:
        return validate_provider_label(v)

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
    currency: str | None = None
    theme: ThemeName | None = None
    provider_label: str | None = None
    logo_url: str | None = None  # empty string clears; check model_fields_set to detect "sent"
    notification_email: str | None = None  # empty string clears; check model_fields_set
    business_phone: str | None = None  # empty string clears; check model_fields_set
    business_email: str | None = None  # empty string clears; check model_fields_set
    cancellation_cutoff_hours: StrictInt | None = Field(default=None, ge=0, le=720)

    @field_validator("notification_email", "business_email")
    @classmethod
    def _notification_email(cls, v: str | None) -> str | None:
        return rules.validate_contact_email(v)

    @field_validator("business_phone")
    @classmethod
    def _business_phone(cls, v: str | None) -> str | None:
        return rules.validate_contact_phone(v)

    @field_validator("logo_url")
    @classmethod
    def _logo(cls, v: str | None) -> str | None:
        return rules.validate_logo_url(v)

    @field_validator("provider_label")
    @classmethod
    def _label(cls, v: str | None) -> str | None:
        return None if v is None else validate_provider_label(v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return None if v is None else rules.validate_timezone(v)

    @field_validator("currency")
    @classmethod
    def _cur(cls, v: str | None) -> str | None:
        return None if v is None else validate_currency(v)

    @model_validator(mode="after")
    def _at_least_one(self):
        if (
            self.name is None
            and self.timezone is None
            and self.currency is None
            and self.theme is None
            and self.provider_label is None
            and "logo_url" not in self.model_fields_set
            and "notification_email" not in self.model_fields_set
            and "business_phone" not in self.model_fields_set
            and "business_email" not in self.model_fields_set
            and self.cancellation_cutoff_hours is None
        ):
            raise ValueError(
                "at least one of name, timezone, currency, theme, provider_label, logo_url, "
                "notification_email, business_phone, business_email or cancellation_cutoff_hours is required"
            )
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


# ------------------------------------------------------------------- providers


class ProviderIn(_Request):
    name: NonEmptyStr
    image_url: str | None = None
    description: str = ""
    buffer_minutes: int = Field(default=0, ge=0)
    weekly_hours: list[WeeklyWindowModel] = Field(default_factory=list)
    contact_email: str | None = None
    contact_phone: str | None = None
    display_order: StrictInt | None = Field(default=None, ge=0, le=9999)  # None = not sent
    booking_count: StrictInt | None = Field(default=None, ge=0)  # None = not sent

    @field_validator("contact_email")
    @classmethod
    def _contact_email(cls, v: str | None) -> str | None:
        return rules.validate_contact_email(v)

    @field_validator("contact_phone")
    @classmethod
    def _contact_phone(cls, v: str | None) -> str | None:
        return rules.validate_contact_phone(v)

    @model_validator(mode="after")
    def _no_overlap(self):
        rules.validate_weekly_hours([(w.weekday, w.start, w.end) for w in self.weekly_hours])
        return self


class Provider(_Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId
    kind: Literal["provider"] = "provider"
    name: NonEmptyStr
    image_url: str | None = None
    description: str = ""
    buffer_minutes: int = Field(default=0, ge=0)
    weekly_hours: list[WeeklyWindowModel] = Field(default_factory=list)
    contact_email: str | None = None
    contact_phone: str | None = None
    display_order: int = 0
    booking_count: int = 0
    active: bool = True
    schema_version: int = SCHEMA_VERSION


# -------------------------------------------------------------------- services


class DurationPriceIn(_Request):
    duration_minutes: Duration
    price: Decimal = Field(ge=0)
    hide_price: bool = False


class ServiceIn(_Request):
    """Admin create/update body for a service. No tenant_id."""

    provider_id: PyObjectId
    name: NonEmptyStr
    description: str = ""
    image_url: str | None = None
    booking_type: Literal["free", "prepay"]
    session_type: Literal["in_person", "online"]
    meeting_link: str | None = None
    location: str | None = None
    payment_url: str | None = None
    duration_prices: list[DurationPriceIn] = Field(min_length=1)

    @model_validator(mode="after")
    def _cross_field(self):
        durations = [d.duration_minutes for d in self.duration_prices]
        if len(set(durations)) != len(durations):
            raise ValueError("duplicate duration in duration_prices")
        rules.validate_service_conditionals(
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
    schema_version: int = SCHEMA_VERSION

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

# -------------------------------------------------------------------- bookings


class BookingIn(_Request):
    """Public booking request body."""

    provider_id: PyObjectId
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
    resource_id: PyObjectId | None = None
    provider_id: PyObjectId | None = None
    duration_minutes: Duration | None = None
    price: Decimal | None = None
    currency: str | None = None
    schema_version: int = SCHEMA_VERSION
    customer_name: NonEmptyStr
    customer_email: EmailStr
    customer_phone: NonEmptyStr
    start_datetime: datetime
    end_datetime: datetime
    buffer_end_datetime: datetime
    status: Literal["confirmed", "cancelled", "pending"]
    payment_url: str | None = None
    hide_price: bool | None = None
    last_reminded_at: datetime | None = None
    created_at: datetime
    confirmed_at: datetime | None = None
    confirmed_by: PyObjectId | None = None
    manage_token_hash: str | None = None
    manage_expires_at: datetime | None = None
    rescheduled_at: datetime | None = None
    reschedule_count: int = 0


# ---------------------------------------------------------------- availability


class AvailabilityEntryIn(_Request):
    provider_id: PyObjectId
    date: date
    start_time: time
    end_time: time
    type: Literal["blocked", "available"]

    @model_validator(mode="after")
    def _check(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be later than start_time")
        return self


class AvailabilityEntry(AvailabilityEntryIn, _Document):
    id: PyObjectId = Field(default_factory=ObjectId, alias="_id")
    tenant_id: PyObjectId

    model_config = ConfigDict(populate_by_name=True, extra="ignore")
