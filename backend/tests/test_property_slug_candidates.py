# Feature: self-service-signin, Property 4: Slug selection avoids reserved and taken slugs
"""**Validates: Requirements 8.3, 8.4**"""
from __future__ import annotations

from hypothesis import given, settings, strategies as st

from app.repo.registry import SLUG_RE
from app.tenancy.onboarding import RESERVED_SLUGS, slug_candidates, slugify

names = st.one_of(
    st.text(max_size=120),
    st.sampled_from(sorted(RESERVED_SLUGS)),
    st.sampled_from(["", "   ", "!!!", "Café Déjà Vu", "Admin", "A" * 80]),
)


@st.composite
def name_and_claimed(draw):
    name = draw(names)
    base = slugify(name)
    pool = [base] + [f"{base}-{n}" for n in range(2, 60)]
    claimed = set(draw(st.lists(st.sampled_from(pool), max_size=60)))
    claimed |= set(draw(st.lists(st.sampled_from(sorted(RESERVED_SLUGS)), max_size=5)))
    claimed |= set(draw(st.lists(st.from_regex(r"[a-z0-9]{1,6}", fullmatch=True), max_size=5)))
    if len(claimed) >= 100:
        claimed = set(list(claimed)[:99])
    return name, claimed


@settings(max_examples=200, deadline=None)
@given(name_and_claimed())
def test_slug_selection_avoids_reserved_and_taken(data):
    name, claimed = data
    base = slugify(name)
    cands = list(slug_candidates(base))

    assert len(cands) == len(set(cands))
    assert all(SLUG_RE.match(c) and c not in RESERVED_SLUGS for c in cands)

    chosen = next(c for c in cands if c not in claimed)
    assert SLUG_RE.match(chosen)
    assert chosen not in RESERVED_SLUGS
    assert chosen not in claimed

    if base not in RESERVED_SLUGS and base not in claimed:
        assert chosen == base
    else:
        n = 2
        while f"{base}-{n}" in RESERVED_SLUGS or f"{base}-{n}" in claimed:
            n += 1
        assert chosen == f"{base}-{n}"
