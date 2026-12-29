"""Feature: deploy-and-onboarding, Property 2: Claim ids are deterministic and cover overlap

**Validates: Requirements 2.1, 2.8**
"""
from datetime import datetime, timedelta, timezone

from hypothesis import given, settings, strategies as st

from app.repo.claims import CELL_MIN, claim_cells, claim_id

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
CELL_US = CELL_MIN * 60 * 1_000_000

# microseconds since epoch, 2000..2060, mixing aligned and unaligned values
_us = st.integers(min_value=946_684_800_000_000, max_value=2_902_000_000_000_000)
_instant = st.one_of(_us, _us.map(lambda u: u // CELL_US * CELL_US))
_length_us = st.one_of(
    st.integers(min_value=1, max_value=6 * 3600 * 1_000_000),
    st.sampled_from([CELL_US, 2 * CELL_US, 30 * 60 * 1_000_000]),
)
_interval = st.tuples(_instant, _length_us)
_resource = st.text(alphabet="0123456789abcdef", min_size=24, max_size=24)


def _dt(us: int) -> datetime:
    return EPOCH + timedelta(microseconds=us)


@settings(max_examples=200, deadline=None)
@given(a=_interval, b=_interval, res=_resource)
def test_overlapping_intervals_share_claim_id(a, b, res):
    s1, e1 = a[0], a[0] + a[1]
    s2, e2 = b[0], b[0] + b[1]
    c1 = claim_cells(_dt(s1), _dt(e1))
    c2 = claim_cells(_dt(s2), _dt(e2))
    assert len(c1) >= 1 and len(c2) >= 1
    if s1 < e2 and s2 < e1:
        assert set(c1) & set(c2)
        ids1 = {claim_id(res, c) for c in c1}
        ids2 = {claim_id(res, c) for c in c2}
        assert ids1 & ids2


@settings(max_examples=200, deadline=None)
@given(a=_interval, res=_resource, other=_resource)
def test_cells_cover_touched_cells_and_ids_deterministic(a, res, other):
    s, e = a[0], a[0] + a[1]
    cells = claim_cells(_dt(s), _dt(e))
    # exact integer reference: every cell containing an instant in [s, e)
    first = s // CELL_US
    last = (e - 1) // CELL_US
    assert list(cells) == list(range(first, last + 1))
    # deterministic
    assert list(cells) == list(claim_cells(_dt(s), _dt(e)))
    ids = [claim_id(res, c) for c in cells]
    assert ids == [claim_id(res, c) for c in cells]
    assert len(set(ids)) == len(ids)
    if other != res:
        assert not set(ids) & {claim_id(other, c) for c in cells}


@settings(max_examples=100, deadline=None)
@given(res=_resource, c1=st.integers(0, 10**7), c2=st.integers(0, 10**7))
def test_claim_id_distinct_per_cell(res, c1, c2):
    assert (claim_id(res, c1) == claim_id(res, c2)) == (c1 == c2)
