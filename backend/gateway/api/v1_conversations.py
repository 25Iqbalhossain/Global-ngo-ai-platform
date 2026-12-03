from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from gateway.api.deps import get_services
from gateway.errors import ConversationNotFound, PermissionDenied
from gateway.schemas import ConversationPatch
from gateway.security import Principal, get_principal
from gateway.services import Services

router = APIRouter(tags=["Conversations"])


def _own(services: Services, conv_id: str, principal: Principal, *, write: bool = False) -> dict:
    conv = services.db.get_conversation(conv_id, principal.tenant_id)
    if conv is None:
        raise ConversationNotFound("conversation not found")
    if conv["username"] != principal.username:
        if principal.role != "admin":
            raise ConversationNotFound("conversation not found")       # don't reveal other users' ids
        if write:
            raise PermissionDenied("administrators can read, but not modify, other users' conversations")
    return conv


@router.get("/conversations", summary="Your conversation history (admins: ?all=true for everyone)")
async def list_conversations(q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                             all: bool = False, principal: Principal = Depends(get_principal), services: Services = Depends(get_services)):
    user = None if (all and principal.role == "admin") else principal.username
    return {"conversations": services.db.list_conversations(user, limit=limit, offset=offset, search=q, tenant_id=principal.tenant_id)}


@router.get("/conversations/{conv_id}", summary="One conversation with all messages")
async def get_conversation(conv_id: str, principal: Principal = Depends(get_principal), services: Services = Depends(get_services)):
    conv = _own(services, conv_id, principal)
    return {**conv, "messages": services.db.get_messages(conv_id, tenant_id=principal.tenant_id)}


@router.patch("/conversations/{conv_id}", summary="Rename a conversation")
async def rename_conversation(conv_id: str, body: ConversationPatch, principal: Principal = Depends(get_principal),
                              services: Services = Depends(get_services)):
    _own(services, conv_id, principal, write=True)
    services.db.rename_conversation(conv_id, body.title, principal.tenant_id)
    return services.db.get_conversation(conv_id, principal.tenant_id)


@router.delete("/conversations/{conv_id}", summary="Delete a conversation")
async def delete_conversation(conv_id: str, principal: Principal = Depends(get_principal), services: Services = Depends(get_services)):
    _own(services, conv_id, principal, write=True)
    services.db.delete_conversation(conv_id, principal.tenant_id)
    return {"status": "deleted"}
