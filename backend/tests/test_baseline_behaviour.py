"""Existing behaviour that must keep working."""
from __future__ import annotations

import pytest

from composer.db.sqlguard import UnsafeSQL, check
from ngoab.utils.url_safety import is_public_url


def test_liveness(env):
    assert env.client.get("/api/v1/health/live").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/api/v1/analytics/report", "/api/report"])
def test_default_tenant_analytics_report(env, path):
    r = env.client.post(path, headers=env.login("admin"), json={"text": "foreign experts by country", "lang": "en"})
    assert r.status_code == 200 and r.json().get("kpis")


def test_auto_routed_chat_and_history(env):
    h = env.login("admin")
    r = env.client.post("/api/v1/ai/chat", headers=h, json={"message": "foreign experts by country"})
    assert r.status_code == 200 and r.json()["agent_id"] == "analytics"
    assert len(env.client.get("/api/v1/conversations", headers=h).json()["conversations"]) >= 1


def test_plain_user_has_no_analytics(env):
    r = env.client.post("/api/v1/analytics/report", headers=env.user("u1"), json={"text": "x"})
    assert r.status_code == 403


def test_anonymous_is_rejected(env):
    assert env.client.get("/api/v1/auth/me").status_code == 401


def test_login_throttle(env):
    codes = [env.client.post("/api/v1/auth/login", json={"username": "admin", "password": "nope"}).status_code for _ in range(6)]
    assert codes[-1] == 429


def test_cross_tenant_conversation_is_invisible(env):
    cid = env.db.create_conversation("admin", "secret", tenant_id=env.db.create_tenant("O", "o", "x")["id"])
    assert env.client.get(f"/api/v1/conversations/{cid}", headers=env.login("admin")).status_code == 404


@pytest.mark.parametrize("sql", ["DELETE FROM t", "SELECT 1; SELECT 2", "ATTACH 'x' AS y", "PRAGMA table_info(t)"])
def test_sql_guard(sql):
    with pytest.raises(UnsafeSQL):
        check(sql, "sqlite")


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://169.254.169.254/", "file:///etc/passwd", "http://localhost/"])
def test_ssrf_guard(url):
    assert not is_public_url(url)
