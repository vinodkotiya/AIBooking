from datetime import time

import pytest
from pydantic import ValidationError

from app.domain.availability import group_availability
from app.domain.models import TenantUpdateIn, validate_provider_label


def test_group_availability_groups_and_sorts():
    wh = [
        {"weekday": 2, "start": time(11, 0), "end": time(17, 0)},
        {"weekday": 0, "start": "11:00", "end": "17:00:00"},
        {"weekday": 1, "start": "09:00", "end": "12:00"},
        {"weekday": 0, "start": "11:00", "end": "17:00"},
        {"weekday": 9, "start": "09:00", "end": "12:00"},
        {"weekday": 3, "start": "bad", "end": "12:00"},
    ]
    assert group_availability(wh) == [
        {"days": [0, 2], "start": "11:00", "end": "17:00"},
        {"days": [1], "start": "09:00", "end": "12:00"},
    ]


def test_group_availability_empty():
    assert group_availability([]) == []


@pytest.mark.parametrize("v", ["", "   ", "123", "a" * 31, "Doc7", "Dr. Who"])
def test_label_rejects(v):
    with pytest.raises(ValueError):
        validate_provider_label(v)


def test_label_accepts_and_trims():
    assert validate_provider_label("  Stylist ") == "Stylist"
    assert validate_provider_label("O’Neil-Smith coach") == "O’Neil-Smith coach"


def test_tenant_update_label_counts_as_field():
    assert TenantUpdateIn(provider_label="Coach").provider_label == "Coach"
    with pytest.raises(ValidationError):
        TenantUpdateIn()
    with pytest.raises(ValidationError):
        TenantUpdateIn(provider_label="x1")
