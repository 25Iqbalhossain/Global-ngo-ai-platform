"""Platform database: conversations, messages, agent settings, audit log.

Deliberately SEPARATE from the other stores (see docs/DATABASE_ARCHITECTURE.md):
  * users/tokens        -> NGOAB auth SQLite (ngoab.auth.database), unchanged schema
  * vectors             -> OpenSearch;  chat memory summaries -> Redis   (both untouched)
  * analytics data      -> the NGO MySQL/SQLite reporting DB, READ-ONLY, never written by the platform
  * this file           -> the only store the gateway itself writes to
Plain sqlite3, one short-lived connection per call (thread-safe, no pool needed at this scale).
"""
from __future__ import annotations

import json
import hashlib
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    username    TEXT NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    agent_id    TEXT NOT NULL DEFAULT 'ngo',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_conv_user ON conversations(username, updated_at DESC);
CREATE TABLE IF NOT EXISTS messages (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,              -- user | assistant
    content         TEXT NOT NULL,
    agent_id        TEXT,
    language        TEXT,
    payload         TEXT,                       -- JSON: routing, sources, analytics, web ...
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_msg_conv ON messages(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS agent_settings (
    agent_id    TEXT PRIMARY KEY,
    enabled     INTEGER NOT NULL DEFAULT 1,
    updated_by  TEXT,
    updated_at  TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,
    actor   TEXT NOT NULL,
    action  TEXT NOT NULL,
    detail  TEXT
);
CREATE TABLE IF NOT EXISTS tenants (
    id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT 'free', status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE, username TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('owner','admin','analyst','member')),
    created_at TEXT NOT NULL, PRIMARY KEY (tenant_id, username)
);
CREATE INDEX IF NOT EXISTS ix_membership_user ON memberships(username);
CREATE TABLE IF NOT EXISTS connections (
    id TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name TEXT NOT NULL, type TEXT NOT NULL CHECK(type IN ('mysql','postgres','sqlite')),
    host TEXT NOT NULL, port INTEGER, database_name TEXT NOT NULL, username TEXT,
    encrypted_secret TEXT NOT NULL, options TEXT NOT NULL DEFAULT '{}', created_by TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_connections_tenant ON connections(tenant_id);
CREATE TABLE IF NOT EXISTS tenant_agents (
    id TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', type TEXT NOT NULL,
    connection_ids TEXT NOT NULL DEFAULT '[]', collection_ids TEXT NOT NULL DEFAULT '[]',
    instructions TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT 'en', allowed_roles TEXT NOT NULL DEFAULT '[]',
    enabled INTEGER NOT NULL DEFAULT 0, examples TEXT NOT NULL DEFAULT '[]', version INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tenant_agents_tenant ON tenant_agents(tenant_id);
CREATE TABLE IF NOT EXISTS semantic_layers (
    id TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL, connection_id TEXT NOT NULL, version INTEGER NOT NULL,
    yaml TEXT NOT NULL, approved_by TEXT, approved_at TEXT, created_at TEXT NOT NULL,
    UNIQUE(tenant_id, connection_id, version)
);
CREATE TABLE IF NOT EXISTS usage_metering (
    tenant_id INTEGER NOT NULL, period TEXT NOT NULL, metric TEXT NOT NULL, value INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(tenant_id, period, metric)
);
CREATE TABLE IF NOT EXISTS invites (
    id TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL, email TEXT NOT NULL, role TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE, expires_at TEXT NOT NULL, accepted_at TEXT, invited_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS operational_records (
 id TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, name TEXT NOT NULL, data TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_operational_tenant ON operational_records(tenant_id,kind,created_at);
CREATE TABLE IF NOT EXISTS workflow_runs (
 id TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
 workflow_id TEXT NOT NULL REFERENCES operational_records(id), actor TEXT NOT NULL, trace TEXT NOT NULL, created_at TEXT NOT NULL
);
-- Remembers that an account has been placed in an organization once, so that removing it is final.
CREATE TABLE IF NOT EXISTS identity_provisioning (
    username TEXT PRIMARY KEY, auto_default INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
-- Server-side organization selection. Only ever honoured while a matching membership exists.
CREATE TABLE IF NOT EXISTS active_tenant (username TEXT PRIMARY KEY, tenant_id INTEGER NOT NULL);
"""

_MAX_PAYLOAD_BYTES = 1_000_000
DEFAULT_TENANT_ID = 1
# Platform-wide (legacy) role -> membership role used when an account is first placed in the default tenant.
_DEFAULT_MEMBERSHIP = {"admin": "owner", "analyst": "analyst"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class PlatformDB:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._mem: sqlite3.Connection | None = None
        if str(path) == ":memory:":                       # tests: one shared in-memory connection
            self._mem = sqlite3.connect(":memory:", check_same_thread=False)
        with self._conn() as c:
            c.executescript(_SCHEMA)
            # SQLite ADD COLUMN is deliberately used instead of a destructive rebuild.
            for table in ("conversations", "messages", "agent_settings", "audit_log"):
                cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
                if "tenant_id" not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN tenant_id INTEGER NOT NULL DEFAULT 1")
            # Additive configuration payload for advanced builder drafts. Existing agents retain
            # an empty object and keep their old connection_ids fields as the compatibility API.
            agent_cols = {r[1] for r in c.execute("PRAGMA table_info(tenant_agents)")}
            if "config" not in agent_cols:
                c.execute("ALTER TABLE tenant_agents ADD COLUMN config TEXT NOT NULL DEFAULT '{}'")
            c.execute("INSERT OR IGNORE INTO tenants(id,slug,name,plan,status,created_at) VALUES (1,'default','Default tenant','free','active',?)", (_now(),))
            # Persist explicit defaults; missing rows must never imply "always on".
            for agent_id in ("ngo", "knowledge", "web", "analytics", "weather"):
                c.execute("INSERT OR IGNORE INTO agent_settings(agent_id, enabled, updated_by, updated_at) VALUES (?,?,?,?)",
                          (agent_id, 1, "system", _now()))
            # Upgrade path: memberships written by earlier releases count as already provisioned.
            c.execute("INSERT OR IGNORE INTO identity_provisioning(username,auto_default,created_at) SELECT DISTINCT username,0,? FROM memberships", (_now(),))

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        if self._mem is not None:
            with self._lock:
                self._mem.execute("PRAGMA foreign_keys=ON")
                try:
                    yield self._mem
                    self._mem.commit()
                except BaseException:
                    self._mem.rollback()
                    raise
            return
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _rows(cur: sqlite3.Cursor) -> list[dict[str, Any]]:
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def ping(self) -> bool:
        with self._conn() as c:
            c.execute("SELECT 1").fetchone()
        return True

    # ------------------------------------------------------------------ conversations
    def create_conversation(self, username: str, title: str = "", agent_id: str = "ngo", conv_id: str | None = None, tenant_id: int = 1) -> str:
        cid = conv_id or str(uuid.uuid4())
        now = _now()
        with self._conn() as c:
            c.execute("INSERT INTO conversations (id, username, title, agent_id, created_at, updated_at, tenant_id) VALUES (?,?,?,?,?,?,?)",
                      (cid, username, title[:120], agent_id, now, now, tenant_id))
        return cid

    def get_conversation(self, conv_id: str, tenant_id: int = 1) -> dict | None:
        with self._conn() as c:
            cur = c.execute("SELECT * FROM conversations WHERE id = ? AND tenant_id = ?", (conv_id, tenant_id))
            rows = self._rows(cur)
        return rows[0] if rows else None

    def list_conversations(self, username: str | None, limit: int = 50, offset: int = 0, search: str | None = None, tenant_id: int = 1) -> list[dict]:
        q = ("SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id AND m.tenant_id=c.tenant_id) AS message_count "
             "FROM conversations c WHERE c.tenant_id = ?")
        args: list[Any] = [tenant_id]
        if username is not None:
            q += " AND c.username = ?"; args.append(username)
        if search:
            q += " AND (c.title LIKE ? OR EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id AND m.content LIKE ?))"
            like = f"%{search}%"; args += [like, like]
        q += " ORDER BY c.updated_at DESC LIMIT ? OFFSET ?"; args += [limit, offset]
        with self._conn() as c:
            return self._rows(c.execute(q, args))

    def rename_conversation(self, conv_id: str, title: str, tenant_id: int = 1) -> None:
        with self._conn() as c:
            c.execute("UPDATE conversations SET title = ? WHERE id = ? AND tenant_id = ?", (title[:120], conv_id, tenant_id))

    def delete_conversation(self, conv_id: str, tenant_id: int = 1) -> bool:
        with self._conn() as c:
            cur = c.execute("DELETE FROM conversations WHERE id = ? AND tenant_id = ?", (conv_id, tenant_id))
            return cur.rowcount > 0

    # ------------------------------------------------------------------ messages
    def add_message(self, conv_id: str, role: str, content: str, agent_id: str | None = None,
                    language: str | None = None, payload: dict | None = None, tenant_id: int = 1) -> str:
        mid = str(uuid.uuid4())
        blob = None
        if payload is not None:
            blob = json.dumps(payload, ensure_ascii=False, default=str)
            if len(blob.encode("utf-8")) > _MAX_PAYLOAD_BYTES:     # keep history light: drop the bulky report body
                slim = json.loads(blob)
                (slim.get("analytics") or {}).pop("report", None)
                slim["truncated"] = True
                blob = json.dumps(slim, ensure_ascii=False, default=str)
        now = _now()
        with self._conn() as c:
            c.execute("INSERT INTO messages (id, conversation_id, role, content, agent_id, language, payload, created_at, tenant_id) "
                      "VALUES (?,?,?,?,?,?,?,?,?)", (mid, conv_id, role, content, agent_id, language, blob, now, tenant_id))
            c.execute("UPDATE conversations SET updated_at = ?, agent_id = COALESCE(?, agent_id) WHERE id = ? AND tenant_id=?", (now, agent_id, conv_id, tenant_id))
        return mid

    def get_messages(self, conv_id: str, limit: int | None = None, tenant_id: int = 1) -> list[dict]:
        with self._conn() as c:
            if limit:
                cur = c.execute("SELECT * FROM (SELECT * FROM messages WHERE conversation_id = ? AND tenant_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?) "
                                "ORDER BY created_at ASC", (conv_id, tenant_id, limit))
            else:
                cur = c.execute("SELECT * FROM messages WHERE conversation_id = ? AND tenant_id=? ORDER BY created_at ASC, rowid ASC", (conv_id, tenant_id))
            rows = self._rows(cur)
        for r in rows:
            r["payload"] = json.loads(r["payload"]) if r.get("payload") else None
        return rows

    # ------------------------------------------------------------------ agent settings
    def agent_enabled_map(self) -> dict[str, bool]:
        with self._conn() as c:
            return {r[0]: bool(r[1]) for r in c.execute("SELECT agent_id, enabled FROM agent_settings").fetchall()}

    def set_agent_enabled(self, agent_id: str, enabled: bool, actor: str) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO agent_settings (agent_id, enabled, updated_by, updated_at) VALUES (?,?,?,?) "
                      "ON CONFLICT(agent_id) DO UPDATE SET enabled=excluded.enabled, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                      (agent_id, int(enabled), actor, _now()))

    # ------------------------------------------------------------------ audit
    def audit(self, actor: str, action: str, detail: dict | str | None = None, tenant_id: int = 1) -> None:
        d = detail if isinstance(detail, str) or detail is None else json.dumps(detail, ensure_ascii=False, default=str)
        with self._conn() as c:
            c.execute("INSERT INTO audit_log (ts, actor, action, detail, tenant_id) VALUES (?,?,?,?,?)", (_now(), actor, action, d, tenant_id))

    def recent_audit(self, limit: int = 100, tenant_id: int = 1) -> list[dict]:
        with self._conn() as c:
            return self._rows(c.execute("SELECT * FROM audit_log WHERE tenant_id=? ORDER BY id DESC LIMIT ?", (tenant_id, limit)))

    # ------------------------------------------------------------------ tenancy (all public resource helpers take tenant_id)
    @staticmethod
    def _mark_provisioned(c: sqlite3.Connection, username: str, auto_default: bool = False) -> None:
        c.execute("INSERT OR IGNORE INTO identity_provisioning(username,auto_default,created_at) VALUES (?,?,?)",
                  (username, int(auto_default), _now()))

    def ensure_member(self, username: str, tenant_id: int = DEFAULT_TENANT_ID, role: str = "member", *, auto: bool = False) -> dict:
        """Add a membership if absent (an existing one is never changed)."""
        with self._conn() as c:
            c.execute("INSERT OR IGNORE INTO memberships(tenant_id,username,role,created_at) VALUES (?,?,?,?)",
                      (tenant_id, username, role, _now()))
            self._mark_provisioned(c, username, auto)
            return self._rows(c.execute("SELECT t.*,m.role AS membership_role FROM tenants t JOIN memberships m ON m.tenant_id=t.id WHERE t.id=? AND m.username=?", (tenant_id, username)))[0]

    def create_tenant(self, name: str, slug: str, owner: str, plan: str = "free") -> dict:
        with self._conn() as c:
            c.execute("INSERT INTO tenants(slug,name,plan,status,created_at) VALUES (?,?,?,?,?)", (slug, name, plan, "active", _now()))
            tid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            c.execute("INSERT INTO memberships(tenant_id,username,role,created_at) VALUES (?,?,?,?)", (tid, owner, "owner", _now()))
            self._mark_provisioned(c, owner)
            return self._rows(c.execute("SELECT *, 'owner' AS membership_role FROM tenants WHERE id=?", (tid,)))[0]

    def user_tenants(self, username: str) -> list[dict]:
        with self._conn() as c:
            return self._rows(c.execute("SELECT t.*,m.role AS membership_role FROM memberships m JOIN tenants t ON t.id=m.tenant_id WHERE m.username=? AND t.status='active' ORDER BY t.id", (username,)))

    def member_tenant(self, username: str) -> dict | None:
        """The caller's active organization, from server-side state only. Never creates a membership."""
        rows = self.user_tenants(username)
        if not rows:
            return None
        with self._conn() as c:
            pref = c.execute("SELECT tenant_id FROM active_tenant WHERE username=?", (username,)).fetchone()
        return next((r for r in rows if pref and r["id"] == pref[0]), rows[0])

    def resolve_membership(self, username: str, global_role: str) -> dict | None:
        """Membership for an authenticated account.

        An account that has never been placed anywhere joins the default tenant with a role derived from its
        platform role (legacy single-organization behaviour). An account that was removed stays removed.
        """
        row = self.member_tenant(username)
        if row is None:
            with self._conn() as c:
                if c.execute("SELECT 1 FROM identity_provisioning WHERE username=?", (username,)).fetchone():
                    return None
            row = self.ensure_member(username, DEFAULT_TENANT_ID, _DEFAULT_MEMBERSHIP.get(global_role, "member"), auto=True)
        if row["id"] == DEFAULT_TENANT_ID and row["membership_role"] == "owner" and global_role != "admin":
            row["membership_role"] = self.repair_default_owner(username, global_role)
        return row

    def repair_default_owner(self, username: str, global_role: str) -> str:
        """Earlier releases made every account 'owner' of the default tenant. Only platform admins may be."""
        role = _DEFAULT_MEMBERSHIP.get(global_role, "member")
        if role != "owner":
            with self._conn() as c:
                changed = c.execute("UPDATE memberships SET role=? WHERE tenant_id=? AND username=? AND role='owner'",
                                    (role, DEFAULT_TENANT_ID, username)).rowcount
            if changed:
                self.audit("system", "membership.repair", {"username": username, "role": role}, DEFAULT_TENANT_ID)
        return role

    def set_active_tenant(self, username: str, tenant_id: int) -> bool:
        """Select an organization; refused unless the caller is a member of it."""
        if not any(t["id"] == tenant_id for t in self.user_tenants(username)):
            return False
        with self._conn() as c:
            c.execute("INSERT INTO active_tenant(username,tenant_id) VALUES (?,?) ON CONFLICT(username) DO UPDATE SET tenant_id=excluded.tenant_id", (username, tenant_id))
        return True

    def get_member_role(self, tenant_id: int, username: str) -> str | None:
        with self._conn() as c:
            row = c.execute("SELECT role FROM memberships WHERE tenant_id=? AND username=?", (tenant_id, username)).fetchone()
        return row[0] if row else None

    def purge_identity(self, username: str) -> None:
        """Account deletion: a later account with the same name must not inherit access."""
        with self._conn() as c:
            c.execute("DELETE FROM memberships WHERE username=?", (username,))
            c.execute("DELETE FROM identity_provisioning WHERE username=?", (username,))
            c.execute("DELETE FROM active_tenant WHERE username=?", (username,))
            c.execute("DELETE FROM invites WHERE email=? AND accepted_at IS NULL", (username.lower(),))

    def list_members(self, tenant_id: int) -> list[dict]:
        with self._conn() as c:
            return self._rows(c.execute("SELECT username,role,created_at FROM memberships WHERE tenant_id=? ORDER BY username", (tenant_id,)))

    def set_member_role(self, tenant_id: int, username: str, role: str) -> bool:
        with self._conn() as c:
            return c.execute("UPDATE memberships SET role=? WHERE tenant_id=? AND username=?", (role, tenant_id, username)).rowcount > 0

    def remove_member(self, tenant_id: int, username: str) -> bool:
        with self._conn() as c:
            return c.execute("DELETE FROM memberships WHERE tenant_id=? AND username=?", (tenant_id, username)).rowcount > 0

    def create_invite(self, tenant_id: int, email: str, role: str, token: str, expires_at: str, actor: str) -> dict:
        """Persist only a digest; the bearer invitation is returned exactly once by the API."""
        invite_id = str(uuid.uuid4())
        with self._conn() as c:
            c.execute("INSERT INTO invites(id,tenant_id,email,role,token_hash,expires_at,invited_by,created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (invite_id, tenant_id, email.lower(), role, hashlib.sha256(token.encode()).hexdigest(), expires_at, actor, _now()))
        return {"id": invite_id, "email": email.lower(), "role": role, "expires_at": expires_at}

    def list_invites(self, tenant_id: int) -> list[dict]:
        with self._conn() as c:
            return self._rows(c.execute("SELECT id,email,role,expires_at,accepted_at,invited_by,created_at FROM invites WHERE tenant_id=? ORDER BY created_at DESC", (tenant_id,)))

    def accept_invite(self, token: str, username: str) -> dict | None:
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = _now()
        with self._conn() as c:
            rows = self._rows(c.execute("SELECT * FROM invites WHERE token_hash=? AND accepted_at IS NULL AND expires_at>?", (digest, now)))
            if not rows:
                return None
            invite = rows[0]
            # Invitation addresses are identities, not an untrusted client-selected tenant selector.
            if invite["email"].lower() != username.lower():
                return None
            c.execute("INSERT INTO memberships(tenant_id,username,role,created_at) VALUES (?,?,?,?) "
                      "ON CONFLICT(tenant_id,username) DO UPDATE SET role=excluded.role WHERE memberships.role<>'owner'",
                      (invite["tenant_id"], username, invite["role"], now))
            # Drop a default-tenant membership only if it was created automatically (compatibility bridge):
            # an invited guest must not keep access to the default organization. Explicit memberships stay.
            auto = c.execute("SELECT auto_default FROM identity_provisioning WHERE username=?", (username,)).fetchone()
            if invite["tenant_id"] != DEFAULT_TENANT_ID and auto and auto[0]:
                c.execute("DELETE FROM memberships WHERE tenant_id=? AND username=? AND role<>'owner'", (DEFAULT_TENANT_ID, username))
            self._mark_provisioned(c, username)
            c.execute("UPDATE identity_provisioning SET auto_default=0 WHERE username=?", (username,))
            c.execute("INSERT INTO active_tenant(username,tenant_id) VALUES (?,?) ON CONFLICT(username) DO UPDATE SET tenant_id=excluded.tenant_id",
                      (username, invite["tenant_id"]))
            c.execute("UPDATE invites SET accepted_at=? WHERE id=? AND accepted_at IS NULL", (now, invite["id"]))
            return {"tenant_id": invite["tenant_id"], "role": invite["role"]}

    def save_connection(self, tenant_id: int, data: dict, encrypted_secret: str, actor: str, connection_id: str | None = None) -> dict:
        cid, now = connection_id or str(uuid.uuid4()), _now()
        with self._conn() as c:
            c.execute("INSERT INTO connections(id,tenant_id,name,type,host,port,database_name,username,encrypted_secret,options,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (cid, tenant_id, data['name'], data['type'], data['host'], data.get('port'), data['database_name'], data.get('username'), encrypted_secret, json.dumps(data.get('options', {})), actor, now, now))
        return self.get_connection(tenant_id, cid)  # type: ignore[return-value]

    def get_connection(self, tenant_id: int, connection_id: str) -> dict | None:
        with self._conn() as c:
            rows = self._rows(c.execute("SELECT id,tenant_id,name,type,host,port,database_name,username,options,created_by,created_at,updated_at,encrypted_secret FROM connections WHERE tenant_id=? AND id=?", (tenant_id, connection_id)))
        if rows:
            rows[0]['options'] = json.loads(rows[0]['options'])
        return rows[0] if rows else None

    def list_connections(self, tenant_id: int) -> list[dict]:
        with self._conn() as c:
            rows = self._rows(c.execute("SELECT id,tenant_id,name,type,host,port,database_name,username,options,created_by,created_at,updated_at FROM connections WHERE tenant_id=? ORDER BY created_at DESC", (tenant_id,)))
        for row in rows: row['options'] = json.loads(row['options'])
        return rows

    def delete_connection(self, tenant_id: int, connection_id: str) -> bool:
        with self._conn() as c:
            return c.execute("DELETE FROM connections WHERE tenant_id=? AND id=?", (tenant_id, connection_id)).rowcount > 0

    def save_agent(self, tenant_id: int, data: dict, actor: str, agent_id: str | None = None) -> dict:
        aid, now = agent_id or str(uuid.uuid4()), _now()
        fields = ('connection_ids','collection_ids','allowed_roles','examples')
        vals = {k: json.dumps(data.get(k, [])) for k in fields}
        with self._conn() as c:
            c.execute("INSERT INTO tenant_agents(id,tenant_id,name,description,type,connection_ids,collection_ids,instructions,language,allowed_roles,enabled,examples,version,created_by,created_at,updated_at,config) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (aid,tenant_id,data['name'],data.get('description',''),data['type'],vals['connection_ids'],vals['collection_ids'],data.get('instructions',''),data.get('language','en'),vals['allowed_roles'],int(data.get('enabled',False)),vals['examples'],1,actor,now,now,json.dumps(data.get('config', {}))))
        return self.get_agent(tenant_id, aid)  # type: ignore[return-value]

    def update_agent(self, tenant_id: int, agent_id: str, data: dict) -> dict | None:
        """Version every builder edit; rows remain tenant-scoped in the WHERE clause."""
        fields = ("connection_ids", "collection_ids", "allowed_roles", "examples")
        values = {key: json.dumps(data.get(key, [])) for key in fields}
        with self._conn() as c:
            changed = c.execute("UPDATE tenant_agents SET name=?,description=?,type=?,connection_ids=?,collection_ids=?,instructions=?,language=?,allowed_roles=?,examples=?,config=?,version=version+1,updated_at=? WHERE tenant_id=? AND id=?",
                (data["name"], data.get("description", ""), data["type"], values["connection_ids"], values["collection_ids"], data.get("instructions", ""), data.get("language", "en"), values["allowed_roles"], values["examples"], json.dumps(data.get("config", {})), _now(), tenant_id, agent_id)).rowcount
        return self.get_agent(tenant_id, agent_id) if changed else None

    def get_agent(self, tenant_id: int, agent_id: str) -> dict | None:
        with self._conn() as c: rows = self._rows(c.execute("SELECT * FROM tenant_agents WHERE tenant_id=? AND id=?", (tenant_id,agent_id)))
        if rows:
            for k in ('connection_ids','collection_ids','allowed_roles','examples'): rows[0][k] = json.loads(rows[0][k])
            rows[0]["config"] = json.loads(rows[0].get("config") or "{}")
        return rows[0] if rows else None

    def list_tenant_agents(self, tenant_id: int) -> list[dict]:
        with self._conn() as c: rows = self._rows(c.execute("SELECT * FROM tenant_agents WHERE tenant_id=? ORDER BY created_at DESC", (tenant_id,)))
        for row in rows:
            for k in ('connection_ids','collection_ids','allowed_roles','examples'): row[k] = json.loads(row[k])
            row["config"] = json.loads(row.get("config") or "{}")
        return rows

    def set_tenant_agent_enabled(self, tenant_id: int, agent_id: str, enabled: bool) -> bool:
        with self._conn() as c: return c.execute("UPDATE tenant_agents SET enabled=?,version=version+1,updated_at=? WHERE tenant_id=? AND id=?", (int(enabled),_now(),tenant_id,agent_id)).rowcount > 0
