"""Shared fixtures. Every test uses throwaway databases and dummy accounts."""
from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

# Must be set before any ngoab import: the auth service is a module-level singleton.
_TMP = Path(tempfile.mkdtemp(prefix="ngo-tests-"))
os.environ.update(AUTH_DB_PATH=str(_TMP / "auth.db"), OPENAI_API_KEY="", APP_ENV="development")

import pytest
from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.config import PlatformSettings
from ngoab.auth.auth_service import AuthService
from ngoab.auth.dependencies import auth_service
from ngoab.auth.routes import reset_login_throttle

PASSWORD = "Test#Password-123"
_HASH = AuthService().hash_password(PASSWORD)


class Env:
    def __init__(self, client: TestClient, tmp: Path):
        self.client, self.tmp = client, tmp
        self.services = client.app.state.services
        self.db = self.services.db

    def user(self, name: str, role: str = "user") -> dict:
        auth_service.db.upsert_user(name, _HASH, role)
        return self.login(name)

    def login(self, name: str) -> dict:
        r = self.client.post("/api/v1/auth/login", json={"username": name, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def sqlite_source(self, tenant_id: int = 1, name: str = "src.sqlite") -> str:
        folder = self.tmp / "tenant_sources" / str(tenant_id)
        folder.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(folder / name) as c:
            c.executescript(
                "CREATE TABLE projects(name TEXT); INSERT INTO projects VALUES ('water'),('health');"
                "CREATE TABLE salaries(amount INT); INSERT INTO salaries VALUES (1);"
                "CREATE VIEW salary_view AS SELECT amount FROM salaries;")
        return name

    def agent(self, headers: dict, database: str, tables: list[str], **extra) -> tuple[str, str]:
        r = self.client.post("/api/v1/connections", headers=headers,
                             json={"name": "c", "type": "sqlite", "database_name": database, "secret": "x"})
        assert r.status_code == 201, r.text
        cid = r.json()["id"]
        body = {"name": "a", "type": "database", "connection_ids": [cid], "selected_tables": {cid: tables}, **extra}
        r = self.client.post("/api/v1/agents/custom", headers=headers, json=body)
        assert r.status_code == 201, r.text
        aid = r.json()["id"]
        assert self.client.post(f"/api/v1/agents/custom/{aid}/publish", headers=headers).status_code == 200
        return aid, cid


@pytest.fixture
def settings(tmp_path):
    return PlatformSettings(
        agent_builder_enabled=True,
        _env_file=None, DEFAULT_ADMIN_USERNAME="admin", DEFAULT_ADMIN_PASSWORD=PASSWORD,
        PLATFORM_DB_PATH=str(tmp_path / "platform.db"), TENANT_SQLITE_DIR=str(tmp_path / "tenant_sources"),
        KNOWLEDGE_ENABLED=False)


@pytest.fixture
def env(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYTICS_DATABASE_URL", f"sqlite:///{Path(__file__).parents[1] / 'data' / 'demo.sqlite'}")
    with sqlite3.connect(os.environ["AUTH_DB_PATH"]) as c:
        c.execute("DELETE FROM users"); c.execute("DELETE FROM tokens")
    reset_login_throttle()
    with TestClient(create_app(settings)) as client:
        yield Env(client, tmp_path)
