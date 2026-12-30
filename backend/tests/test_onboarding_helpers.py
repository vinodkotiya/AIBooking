from itertools import islice

from app.auth.identity import Identity
from app.repo.registry import SLUG_RE
from app.tenancy.onboarding import (
    RESERVED_SLUGS,
    derive_tenant_name,
    resolve_timezone,
    slug_candidates,
    slugify,
)


def test_slugify_basic_and_fold():
    assert slugify("  Café  Déjà-Vu!! ") == "cafe-deja-vu"
    assert slugify("日本語") == "business"
    assert slugify("") == "business"


def test_slugify_truncates_and_trims():
    s = slugify("a" * 39 + " bbb")
    assert len(s) <= 40 and SLUG_RE.match(s) and not s.endswith("-")


def test_candidates_suffix_and_reserved():
    assert list(islice(slug_candidates("acme"), 3)) == ["acme", "acme-2", "acme-3"]
    got = list(slug_candidates("admin"))
    assert got[0] == "admin-2" and "admin" not in got and len(got) == 100
    assert all(SLUG_RE.match(c) and c not in RESERVED_SLUGS for c in got)


def test_derive_tenant_name():
    assert derive_tenant_name(Identity("o", "a@b.com", " Ann ")) == "Ann"
    assert derive_tenant_name(Identity("o", "bob@b.com", None)) == "bob"
    assert len(derive_tenant_name(Identity("o", "a@b.com", "x" * 300))) == 100
    assert derive_tenant_name(Identity("o", "@b.com", " ")) == "business"


def test_resolve_timezone():
    assert resolve_timezone("Europe/Paris") == "Europe/Paris"
    assert resolve_timezone("Nope/Zone") == "UTC"
    assert resolve_timezone(None) == "UTC"
    assert resolve_timezone("") == "UTC"
