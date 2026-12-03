"""Regression tests for the authorization defects found in the Phase 0 audit."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.platform_db import PlatformDB
from ngoab.auth.dependencies import auth_service


# --------------------------------------------------------------------- membership provisioning
@pytest.mark.parametrize("global_role,tenant_role", [("user", "member"), ("analyst", "analyst"), ("admin", "owner")])
def test_auto_provisioned_role_follows_global_role(env, global_role, tenant_role):
    h = env.user("person", global_role)
    assert env.client.get("/api/v1/tenants/me", headers=h).json()["role"] == tenant_role


def test_low_privilege_user_cannot_administer_default_tenant(env):
    h = env.user("lowuser")
    body = {"name": "x", "type": "sqlite", "database_name": "x.sqlite", "secret": "x"}
    assert env.client.post("/api/v1/connections", headers=h, json=body).status_code == 403
    assert env.client.post("/api/v1/invites", headers=h, json={"email": "a@b.org"}).status_code == 403


def test_wrongly_persisted_owner_is_repaired(env):
    """Databases written by the previous release contain 'owner' rows for ordinary users."""
    h = env.user("olduser")
    env.db.ensure_member("olduser", 1, "owner")
    assert env.client.get("/api/v1/tenants/me", headers=h).json()["role"] == "member"
    assert {m["username"]: m["role"] for m in env.db.list_members(1)}["olduser"] == "member"


def test_owner_rows_are_repaired_at_startup(env, settings):
    env.user("olduser")
    env.db.ensure_member("olduser", 1, "owner")
    with TestClient(create_app(settings)):
        pass
    assert {m["username"]: m["role"] for m in env.db.list_members(1)}["olduser"] == "member"


def test_removed_member_is_not_re_provisioned(env):
    org = env.db.create_tenant("Org B", "org-b", "bowner")
    h = env.user("worker")
    env.db.ensure_member("worker", org["id"], "member")
    assert env.client.get("/api/v1/tenants/me", headers=h).json()["id"] == org["id"]
    env.db.remove_member(org["id"], "worker")
    assert env.client.get("/api/v1/tenants/me", headers=h).status_code == 403


def test_removal_survives_upgrade_backfill(tmp_path):
    db = PlatformDB(tmp_path / "p.db")
    db.ensure_member("u")
    with db._conn() as c:
        c.execute("DELETE FROM identity_provisioning")        # simulate a database from the old release
    db = PlatformDB(tmp_path / "p.db")
    db.remove_member(1, "u")
    assert db.resolve_membership("u", "user") is None


def test_deleted_account_does_not_leave_membership_for_reused_name(env):
    admin = env.login("admin")
    org = env.db.create_tenant("Org B", "org-b", "bowner")
    env.user("temp")
    env.db.ensure_member("temp", org["id"], "admin")
    assert env.client.delete("/api/v1/users/temp", headers=admin).status_code == 200
    h = env.user("temp")
    assert env.client.get("/api/v1/tenants/me", headers=h).json()["id"] == 1


# --------------------------------------------------------------------- owner protection
@pytest.mark.parametrize("method", ["patch", "delete"])
def test_tenant_admin_cannot_modify_owner(env, method):
    org = env.db.create_tenant("Org B", "org-b", "bowner")
    h = env.user("badmin")
    env.db.ensure_member("badmin", org["id"], "admin")
    kwargs = {"json": {"role": "member"}} if method == "patch" else {}
    assert getattr(env.client, method)("/api/v1/members/bowner", headers=h, **kwargs).status_code == 403
    assert {m["username"]: m["role"] for m in env.db.list_members(org["id"])}["bowner"] == "owner"


# --------------------------------------------------------------------- invitations and switching
def test_invitation_cannot_demote_an_owner(env):
    org = env.db.create_tenant("Org B", "org-b", "boss@example.org")
    owner = env.user("boss@example.org")
    token = env.client.post("/api/v1/invites", headers=owner, json={"email": "boss@example.org"}).json()["token"]
    env.client.post("/api/v1/invites/accept", headers=owner, json={"token": token})
    assert env.db.get_member_role(org["id"], "boss@example.org") == "owner"


def test_invite_accept_switches_and_cannot_return_to_auto_default(env):
    org = env.db.create_tenant("Org B", "org-b", "bowner")
    owner = env.user("bowner")
    guest = env.user("guest@example.org")
    assert env.client.get("/api/v1/auth/me", headers=guest).status_code == 200      # auto-provisions
    token = env.client.post("/api/v1/invites", headers=owner, json={"email": "guest@example.org"}).json()["token"]
    assert env.client.post("/api/v1/invites/accept", headers=guest, json={"token": token}).status_code == 200
    assert env.client.get("/api/v1/tenants/me", headers=guest).json()["id"] == org["id"]
    assert env.client.post("/api/v1/tenants/switch", headers=guest, json={"tenant_id": 1}).status_code == 404


def test_user_can_switch_only_between_own_organizations(env):
    admin = env.login("admin")
    assert env.client.get("/api/v1/tenants/me", headers=admin).json()["id"] == 1
    mine = env.db.create_tenant("Mine", "mine", "admin")
    other = env.db.create_tenant("Other", "other", "someone")
    listed = env.client.get("/api/v1/tenants/mine", headers=admin).json()["tenants"]
    assert [t["id"] for t in listed] == [1, mine["id"]]
    assert env.client.post("/api/v1/tenants/switch", headers=admin, json={"tenant_id": other["id"]}).status_code == 404
    assert env.client.post("/api/v1/tenants/switch", headers=admin, json={"tenant_id": mine["id"]}).status_code == 200
    assert env.client.get("/api/v1/tenants/me", headers=admin).json()["id"] == mine["id"]


def test_tenant_header_is_ignored(env):
    other = env.db.create_tenant("Other", "other", "someone")
    h = {**env.login("admin"), "X-Tenant-ID": str(other["id"])}
    assert env.client.get("/api/v1/tenants/me", headers=h).json()["id"] == 1


# --------------------------------------------------------------------- shared (default-tenant) data
def test_other_tenant_cannot_reach_shared_knowledge_or_reporting_db(env):
    org = env.db.create_tenant("Org B", "org-b", "bowner")
    h = env.user("analyst_b", "analyst")
    env.db.ensure_member("analyst_b", org["id"], "analyst")
    assert env.client.post("/api/v1/analytics/report", headers=h, json={"text": "foreign experts by country"}).status_code == 403
    assert env.client.post("/api/report", headers=h, json={"text": "foreign experts by country"}).status_code == 403
    assert env.client.get("/api/v1/documents", headers=h).status_code == 403
    assert env.client.post("/api/v1/knowledge/query", headers=h, json={"query": "fees"}).status_code == 403


# --------------------------------------------------------------------- SQLite sources
@pytest.mark.parametrize("target", ["auth", "absolute_outside", "traversal", "other_tenant", "symlink"])
def test_sqlite_source_is_confined_to_tenant_folder(env, target):
    admin = env.login("admin")
    env.sqlite_source(1)
    env.sqlite_source(2, "theirs.sqlite")
    folder = env.tmp / "tenant_sources" / "1"
    (folder / "link.sqlite").symlink_to(env.db.path)
    name = {"auth": str(auth_service.db.db_path), "absolute_outside": str(env.db.path),
            "traversal": "../../platform.db", "other_tenant": "../2/theirs.sqlite", "symlink": "link.sqlite"}[target]
    r = env.client.post("/api/v1/connections", headers=admin,
                        json={"name": "c", "type": "sqlite", "database_name": name, "secret": "x"})
    assert r.status_code == 400


def test_stored_connection_outside_folder_is_refused_at_use(env):
    """Rows saved by the previous release must not remain usable."""
    admin = env.login("admin")
    row = env.db.save_connection(1, {"name": "old", "type": "sqlite", "host": "sqlite", "database_name": str(env.db.path)}, "enc", "admin")
    assert env.client.get(f"/api/v1/connections/{row['id']}/schema", headers=admin).status_code == 400
    assert env.client.post(f"/api/v1/connections/{row['id']}/test", headers=admin).json()["ok"] is False


# --------------------------------------------------------------------- table authorization
def _query(env, headers, aid, cid, sql):
    return env.client.post(f"/api/v1/agents/custom/{aid}/query", headers=headers, json={"connection_id": cid, "sql": sql})


def test_selected_table_is_readable(env):
    admin = env.login("admin")
    aid, cid = env.agent(admin, env.sqlite_source(), ["projects"])
    r = _query(env, admin, aid, cid, "SELECT name FROM projects ORDER BY name")
    assert r.status_code == 200 and [x["name"] for x in r.json()["rows"]] == ["health", "water"]


@pytest.mark.parametrize("sql", [
    "SELECT amount FROM salaries", "SELECT count(*) FROM salaries", "SELECT 1 FROM salaries",
    "SELECT name FROM projects, salaries", "SELECT (SELECT amount FROM salaries) FROM projects",
    "SELECT name FROM projects UNION SELECT amount FROM salaries",
    "WITH projects AS (SELECT * FROM salaries) SELECT * FROM projects",
    "SELECT * FROM salary_view", "SELECT sql FROM sqlite_master", "SELECT * FROM pragma_table_info('salaries')",
])
def test_unselected_table_is_denied(env, sql):
    admin = env.login("admin")
    aid, cid = env.agent(admin, env.sqlite_source(), ["projects"])
    r = _query(env, admin, aid, cid, sql)
    assert r.status_code in (400, 403), r.text
    assert "rows" not in r.json()


def test_no_selected_tables_means_no_table_access(env):
    admin = env.login("admin")
    aid, cid = env.agent(admin, env.sqlite_source(), [])
    assert _query(env, admin, aid, cid, "SELECT name FROM projects").status_code == 403
    assert _query(env, admin, aid, cid, "SELECT 1 AS one").status_code == 200


def test_saved_template_obeys_table_selection(env):
    admin = env.login("admin")
    aid, _ = env.agent(admin, env.sqlite_source(), ["projects"], query_templates=[{"name": "pay", "sql": "SELECT amount FROM salaries"}],)
    cid = env.db.get_agent(1, aid)["connection_ids"][0]
    env.db.update_agent(1, aid, {**env.db.get_agent(1, aid), "config": {"default_connection_id": cid, "selected_tables": {cid: ["projects"]},
                                  "query_templates": [{"name": "pay", "sql": "SELECT amount FROM salaries"}]}})
    r = env.client.post(f"/api/v1/agents/custom/{aid}/analytics", headers=admin,
                        json={"question": "q", "template_names": ["pay"], "use_llm_summary": False})
    assert r.status_code == 403


def test_member_cannot_run_raw_sql(env):
    admin = env.login("admin")
    aid, cid = env.agent(admin, env.sqlite_source(), ["projects"])
    assert _query(env, env.user("m"), aid, cid, "SELECT name FROM projects").status_code == 403


def test_runaway_query_is_interrupted(env):
    env.services.settings.tenant_query_timeout_seconds = 1
    admin = env.login("admin")
    aid, cid = env.agent(admin, env.sqlite_source(), ["projects"])
    sql = "SELECT count(*) FROM " + ", ".join(f"projects p{i}" for i in range(40))      # 2**40 row combinations
    assert _query(env, admin, aid, cid, sql).status_code == 400


def test_recursive_cte_is_refused(env):
    """SQLite reports a recursive CTE as a table read, so the allow-list fails closed on it."""
    admin = env.login("admin")
    aid, cid = env.agent(admin, env.sqlite_source(), ["projects"])
    sql = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n) SELECT count(*) FROM n"
    assert _query(env, admin, aid, cid, sql).status_code == 403


def test_row_limit_is_enforced_even_with_larger_limit(env):
    env.services.settings.tenant_query_rows = 1
    admin = env.login("admin")
    aid, cid = env.agent(admin, env.sqlite_source(), ["projects"])
    assert len(_query(env, admin, aid, cid, "SELECT name FROM projects LIMIT 100").json()["rows"]) == 1


# --------------------------------------------------------------------- configuration
@pytest.mark.parametrize("key", ["", "development-only-change-me"])
def test_production_refuses_missing_or_default_secrets_key(settings, key):
    prod = settings.model_copy(update={"app_env": "production", "secrets_key": key})
    with pytest.raises(RuntimeError, match="SECRETS_KEY"):
        with TestClient(create_app(prod)):
            pass


@pytest.mark.parametrize("host", ["127.0.0.1", "169.254.169.254", "10.0.0.5", "sqlite"])
def test_unsafe_database_host_is_a_client_error(env, host):
    r = env.client.post("/api/v1/connections", headers=env.login("admin"),
                        json={"name": "p", "type": "postgres", "host": host, "database_name": "d", "secret": "s"})
    assert r.status_code == 400
