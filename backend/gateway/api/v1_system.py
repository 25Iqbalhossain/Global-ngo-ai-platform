"""Health, identity, user administration and platform info."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from gateway import __version__
from gateway.api.deps import get_orchestrator, get_services
from gateway.errors import BadRequest, Conflict, GatewayError
from gateway.schemas import UserCreate, UserPatch
from gateway.security import Principal, get_principal, require
from gateway.services import Services
from ngoab.auth.dependencies import auth_service

router = APIRouter()


async def _safe(coro, timeout: float = 4.0) -> dict:
    try:
        return await asyncio.wait_for(coro, timeout)
    except Exception as exc:
        return {"status": "down", "error": type(exc).__name__}


@router.get("/health/live", tags=["Health"], summary="Liveness probe (process is up)")
async def live():
    return {"status": "ok"}


@router.get("/health", tags=["Health"], summary="Per-subsystem health (public, no secrets)")
async def health(services: Services = Depends(get_services), orch=Depends(get_orchestrator)):
    async def auth_check():
        await asyncio.to_thread(auth_service.db.list_users)
        return {"status": "ok"}

    async def db_check():
        await asyncio.to_thread(services.db.ping)
        return {"status": "ok"}

    async def redis_check():
        c = services.controller
        if c is None:
            return {"status": "down", "error": "knowledge engine not started"}
        r = getattr(c.memory_store, "redis", None)
        if r is None:
            return {"status": "disabled"}
        await r.ping()
        return {"status": "ok"}

    async def opensearch_check():
        c = services.controller
        if c is None:
            return {"status": "down", "error": "knowledge engine not started"}
        ok = await asyncio.to_thread(c.vector_store.client.ping)
        return {"status": "ok" if ok else "down"}

    names = ["auth", "platform_db", "redis", "opensearch"]
    base = await asyncio.gather(_safe(auth_check()), _safe(db_check()), _safe(redis_check()), _safe(opensearch_check()))
    subs: dict = dict(zip(names, base))
    for agent_id in ("knowledge", "analytics", "web"):
        if agent_id in orch.agents:
            subs[agent_id] = await _safe(orch.agents[agent_id].health())
    if not services.settings.knowledge_enabled:
        subs["redis"] = subs["opensearch"] = {"status": "disabled"}
    required = [subs[k]["status"] for k in subs if subs[k]["status"] != "disabled"]
    status = "ok" if all(s == "ok" for s in required) else ("down" if not any(s == "ok" for s in required) else "degraded")
    out = {"status": status, "version": __version__, "subsystems": subs}
    k = subs.get("knowledge", {})
    if "total_vectors" in k:                       # field the original NGOAB /health exposed
        out["total_vectors"] = k["total_vectors"]
    return out


@router.get("/auth/me", tags=["Auth"], summary="Current user, role and permissions")
async def me(principal: Principal = Depends(get_principal)):
    return {"username": principal.username, "role": principal.role, "permissions": sorted(principal.permissions),
            "tenant_id": principal.tenant_id, "tenant_role": principal.tenant_role}


@router.get("/users", tags=["Users"], summary="List users (admin)")
async def list_users(principal: Principal = Depends(require("users:manage"))):
    return {"users": await asyncio.to_thread(auth_service.db.list_users)}


@router.post("/users", tags=["Users"], status_code=201, summary="Create a user (admin)")
async def create_user(body: UserCreate, principal: Principal = Depends(require("users:manage")), services: Services = Depends(get_services)):
    created = await asyncio.to_thread(auth_service.db.create_user_if_absent, body.username,
                                      auth_service.hash_password(body.password), body.role)
    if not created:
        raise Conflict("username already exists", code="user_exists")
    services.db.audit(principal.username, "user.create", {"user": body.username, "role": body.role})
    return {"username": body.username, "role": body.role}


@router.patch("/users/{username}", tags=["Users"], summary="Change role / reset password (admin)")
async def patch_user(username: str, body: UserPatch, principal: Principal = Depends(require("users:manage")),
                     services: Services = Depends(get_services)):
    db = auth_service.db
    current = db.get_role(username)
    if current is None:
        raise GatewayError("user not found", code="user_not_found")
    if body.role and body.role != "admin" and current == "admin" and db.count_users_with_role("admin") <= 1:
        raise BadRequest("cannot demote the last administrator")
    if body.role:
        db.set_role(username, body.role)
    if body.password:
        db.upsert_user(username, auth_service.hash_password(body.password), body.role or current)
        db.revoke_all_tokens(username)          # a password reset signs the user out everywhere
    services.db.audit(principal.username, "user.update", {"user": username, "role": body.role, "password_reset": bool(body.password)})
    return {"username": username, "role": db.get_role(username)}


@router.delete("/users/{username}", tags=["Users"], summary="Delete a user (admin)")
async def delete_user(username: str, principal: Principal = Depends(require("users:manage")), services: Services = Depends(get_services)):
    db = auth_service.db
    role = db.get_role(username)
    if role is None:
        raise GatewayError("user not found", code="user_not_found")
    if username == principal.username:
        raise BadRequest("you cannot delete your own account")
    if role == "admin" and db.count_users_with_role("admin") <= 1:
        raise BadRequest("cannot delete the last administrator")
    db.delete_user(username)
    services.db.purge_identity(username)
    services.db.audit(principal.username, "user.delete", {"user": username})
    return {"status": "deleted"}


@router.get("/system/info", tags=["System"], summary="Non-secret platform configuration for the Settings page")
async def system_info(principal: Principal = Depends(require("system:read")), services: Services = Depends(get_services)):
    s = services.settings
    cs = services.composer_settings
    dialect = getattr(cs, "dialect", None)
    return {
        "platform": s.platform_name, "version": __version__, "environment": s.app_env,
        "features": {"knowledge": s.knowledge_enabled, "analytics": s.analytics_enabled, "web": s.web_agent_enabled,
                     "web_search_provider": s.web_search_provider, "web_fallback": s.web_fallback_enabled,
                     "legacy_composer_requires_auth": s.legacy_composer_requires_auth},
        "analytics": {"dialect": dialect, "max_rows": getattr(cs, "max_rows", None),
                      "llm_fallback_enabled": bool(getattr(cs, "llm_enabled", False))},
        "languages": ["bangla", "english", "banglish"], "roles": ["admin", "analyst", "user"],
    }


@router.get("/audit", tags=["System"], summary="Recent administrative actions (admin)")
async def audit(limit: int = 100, principal: Principal = Depends(require("users:manage")), services: Services = Depends(get_services)):
    return {"events": services.db.recent_audit(min(max(limit, 1), 500), principal.tenant_id)}
