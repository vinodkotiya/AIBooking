from datetime import datetime, timedelta, timezone

from tests.conftest import make_repos
from tests.seed import (
    seed_availability,
    seed_booking,
    seed_provider,
    seed_service,
    seed_tenant,
    seed_user,
)


async def test_seed_helpers_roundtrip(fake_repos):
    repos = fake_repos
    tid = await seed_tenant(repos, "acme", "Europe/Paris")
    uid = await seed_user(repos, tid, "A@B.c", "oid-1")
    sid = await seed_service(repos, tid)
    pid = await seed_provider(repos, tid)
    t0 = datetime(2025, 3, 4, 10, tzinfo=timezone.utc)
    bid = await seed_booking(repos, tid, sid, pid, t0, t0 + timedelta(minutes=30))
    aid = await seed_availability(repos, tid, provider_id=pid, date="2025-03-04")

    assert (await repos.registry_lookup.find_tenant_by_slug("acme"))["timezone"] == "Europe/Paris"
    assert (await repos.scoped("services", tid, "service").get(sid)) is not None
    assert (await repos.scoped("services", tid, "service").get(pid)) is None
    got = await repos.scoped("bookings", tid).get(bid)
    assert got["start_datetime"] == t0
    assert await repos.scoped("availability", tid).get(aid) is not None
    assert uid is not None
    assert make_repos().tenants is not repos.tenants
