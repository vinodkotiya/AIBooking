import pytest
from hypothesis import HealthCheck, settings

from app.db import CONTAINER_NAMES, Repositories, get_repos
from tests.fakes.fake_container import make_fake_container

settings.register_profile(
    "default",
    max_examples=100,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    deadline=None,
)
settings.load_profile("default")


def make_repos() -> Repositories:
    """Fresh Repositories over empty Fake_Containers (usable inside hypothesis tests)."""
    return Repositories(**{name: make_fake_container(name) for name in CONTAINER_NAMES})


def make_client(repos: Repositories):
    """TestClient on a new app whose get_repos dependency returns ``repos``."""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.ratelimit import default_limiter

    default_limiter.reset()
    app = create_app()
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


@pytest.fixture
def fake_repos() -> Repositories:
    return make_repos()


@pytest.fixture
def client(fake_repos):
    return make_client(fake_repos)
