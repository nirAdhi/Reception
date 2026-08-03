import types

import pytest
from fastapi import HTTPException

from app import config
from app.ratelimit import _hits, rate_limit


def _req(ip="9.9.9.9"):
    return types.SimpleNamespace(headers={}, client=types.SimpleNamespace(host=ip))


def test_rate_limit_enforced_in_production(monkeypatch):
    monkeypatch.setattr(config.settings, "environment", "production")
    _hits.clear()
    dep = rate_limit("unit", 3, 60)
    for _ in range(3):
        dep(_req())  # within limit
    with pytest.raises(HTTPException) as exc:
        dep(_req())  # 4th trips
    assert exc.value.status_code == 429


def test_rate_limit_skipped_in_dev(monkeypatch):
    monkeypatch.setattr(config.settings, "environment", "development")
    _hits.clear()
    dep = rate_limit("unit2", 1, 60)
    dep(_req())
    dep(_req())  # no raise in dev
