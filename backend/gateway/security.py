"""Authorization for the unified platform.

Authentication is NGOAB's existing bearer-token system (ngoab.auth): one login, one token store. This
module adds the missing piece for a multi-capability platform: roles -> permissions, enforced centrally by
FastAPI dependencies so no route or agent has to re-implement it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request, status

from gateway.platform_db import DEFAULT_TENANT_ID
from ngoab.auth.dependencies import auth_service   # the single AuthService instance

ROLE_ADMIN = "admin"
ROLE_ANALYST = "analyst"
ROLE_USER = "user"
ROLES = (ROLE_ADMIN, ROLE_ANALYST, ROLE_USER)
TENANT_ROLES = ("owner", "admin", "analyst", "member")
# The knowledge index and the reporting database are not partitioned by tenant yet: they hold the
# default organization's data, so no other organization may reach them.
DEFAULT_TENANT_ONLY = frozenset({"knowledge:query", "knowledge:manage", "analytics:report"})

# Permission strings are "<capability>:<action>".
PERMISSIONS: dict[str, frozenset[str]] = {
    ROLE_ADMIN: frozenset({
        "ai:chat", "knowledge:query", "knowledge:manage", "analytics:report", "web:search", "weather:read",
        "agents:manage", "users:manage", "system:read",
    }),
    # analyst: can use every agent and see analytics, cannot change the knowledge base or platform setup
    ROLE_ANALYST: frozenset({"ai:chat", "knowledge:query", "analytics:report", "web:search", "weather:read", "system:read"}),
    # user: assistant + knowledge + web research; no access to database-backed analytics
    ROLE_USER: frozenset({"ai:chat", "knowledge:query", "web:search", "weather:read"}),
}
# A token whose username is not in the users table (only possible via tests / manual DB edits) gets
# the least-privileged role, never admin.
FALLBACK_ROLE = ROLE_USER


@dataclass(frozen=True)
class Principal:
    username: str
    role: str
    permissions: frozenset[str] = field(default_factory=frozenset)
    tenant_id: int = 1
    tenant_role: str = "member"

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def principal_for(username: str, tenant_id: int = DEFAULT_TENANT_ID, tenant_role: str = "member") -> Principal:
    role = auth_service.db.get_role(username) or FALLBACK_ROLE
    if role not in PERMISSIONS:
        role = FALLBACK_ROLE
    permissions = PERMISSIONS[role] if tenant_id == DEFAULT_TENANT_ID else PERMISSIONS[role] - DEFAULT_TENANT_ONLY
    return Principal(username=username, role=role, permissions=permissions, tenant_id=tenant_id, tenant_role=tenant_role)


async def get_identity(authorization: str | None = Header(default=None, alias="Authorization")) -> str:
    """Authentication only (who is this?). Use get_principal for anything that touches organization data."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid Authorization header. Use: Bearer <token>",
                            headers={"WWW-Authenticate": "Bearer"})
    username = auth_service.validate_token(authorization.split(" ", 1)[1].strip())
    if not username:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    return username


async def get_principal(request: Request, username: str = Depends(get_identity)) -> Principal:
    # The tenant comes from server-side state keyed by the token's user. X-Tenant-ID and body fields are ignored.
    db = request.app.state.services.db
    member = db.resolve_membership(username, auth_service.db.get_role(username) or FALLBACK_ROLE)
    if member is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account has no active organization membership")
    return principal_for(username, int(member["id"]), str(member["membership_role"]))


def require(permission: str) -> Callable[..., Principal]:
    """Dependency factory: `Depends(require("analytics:report"))` -> 401 if anonymous, 403 if not allowed."""
    async def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Your role '{principal.role}' is not allowed to use '{permission}'")
        return principal
    return _dep


def require_tenant_role(*roles: str) -> Callable[..., Principal]:
    """Authorize mutable SaaS administration from the server-resolved membership.

    This intentionally does not inspect a header or request body.  Legacy global RBAC stays in
    place for pre-existing endpoints; new tenant resources additionally use this boundary.
    """
    allowed = frozenset(roles)
    async def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.tenant_role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your tenant role is not allowed to perform this action")
        return principal
    return _dep
