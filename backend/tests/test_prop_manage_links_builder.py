"""Feature: manage-booking-emails, Property 1: Link builders.

**Validates: Requirements 1.2, 1.3, 1.4, 7.3**
"""

from hypothesis import given, settings, strategies as st

from app.config import DEFAULT_PUBLIC_BASE_URL, Settings
from app.email.links import action_url, book_again_url, manage_url

_host = st.from_regex(r"[a-z][a-z0-9]{0,10}(\.[a-z][a-z0-9]{0,8}){0,2}", fullmatch=True)
_slashes = st.text(alphabet="/", max_size=4)
_token = st.from_regex(r"[A-Za-z0-9_-]{1,64}", fullmatch=True)
_slug = st.from_regex(r"[a-z0-9][a-z0-9-]{0,30}", fullmatch=True)
_action = st.sampled_from(["cancel", "reschedule", "ics"])

_https_base = st.builds(lambda h: "https://" + h, _host)
_local_base = st.builds(
    lambda h, p: f"http://{h}:{p}",
    st.sampled_from(["localhost", "127.0.0.1"]),
    st.integers(1, 65535),
)
_valid_base = st.one_of(_https_base, _local_base)

_invalid_base = st.one_of(
    st.just(""),
    st.builds(lambda h: "http://" + h, _host),  # http on a non-local host
    st.builds(lambda h: "ftp://" + h, _host),
    _host,  # no scheme
    st.text(max_size=30).filter(lambda s: not s.strip().lower().startswith("http")),
)


@settings(max_examples=100)
@given(base=_valid_base, slashes=_slashes, token=_token, action=_action, slug=_slug)
def test_builders_ignore_trailing_slashes(base, slashes, token, action, slug):
    b = base + slashes
    assert manage_url(b, token) == f"{base}/manage/{token}"
    assert action_url(b, token, action) == f"{base}/manage/{token}?action={action}"
    assert book_again_url(b, slug) == f"{base}/book/{slug}"


@settings(max_examples=100)
@given(base=_valid_base, slashes=_slashes)
def test_clean_setting_strips_trailing_slashes_when_valid(base, slashes):
    assert Settings(public_base_url=base + slashes).public_base_url_clean == base


@settings(max_examples=100)
@given(value=_invalid_base)
def test_clean_setting_falls_back_to_default_when_invalid(value):
    assert Settings(public_base_url=value).public_base_url_clean == DEFAULT_PUBLIC_BASE_URL
