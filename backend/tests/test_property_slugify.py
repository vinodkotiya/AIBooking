"""Property test for slug normalization.

Feature: self-service-signin, Property 3: Slug normalization always yields a valid slug
**Validates: Requirements 8.1, 8.2**
"""
import re
import unicodedata

from hypothesis import given, settings, strategies as st

from app.tenancy.onboarding import slugify

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@settings(max_examples=200, deadline=None)
@given(st.text())
def test_slugify_always_valid(name):
    result = slugify(name)
    assert SLUG_RE.match(result)
    assert len(result) <= 40
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    if not re.search(r"[A-Za-z0-9]", folded):
        assert result == "business"
