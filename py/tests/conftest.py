import pytest

from spike import http


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Unit tests never touch the network."""
    def boom(*a, **k):
        raise AssertionError("network access in a unit test")
    monkeypatch.setattr(http, "_transport", boom)
    yield
