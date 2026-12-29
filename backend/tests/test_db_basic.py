import pytest
from bson import ObjectId

from app.db import CONTAINER_NAMES, Repositories, get_repos, set_repositories
from app.repo.booking_service import BookingService
from app.repo.registry import Registry
from tests.fakes.fake_container import make_fake_container


def make_repos():
    return Repositories(**{n: make_fake_container(n) for n in CONTAINER_NAMES})


def test_scoped_uses_named_container():
    repos = make_repos()
    tid = ObjectId()
    r = repos.scoped("services", tid, "service")
    assert r.container is repos.services
    assert r.tenant_id == tid
    assert repos.scoped("availability", tid).container is repos.availability


def test_scoped_unknown_name():
    with pytest.raises(ValueError):
        make_repos().scoped("nope", ObjectId())


def test_helpers():
    repos = make_repos()
    assert isinstance(repos.registry_lookup, Registry)
    assert isinstance(repos.booking_service, BookingService)


def test_get_repos_holder():
    set_repositories(None)
    with pytest.raises(RuntimeError):
        get_repos()
    repos = make_repos()
    set_repositories(repos)
    try:
        assert get_repos() is repos
    finally:
        set_repositories(None)
