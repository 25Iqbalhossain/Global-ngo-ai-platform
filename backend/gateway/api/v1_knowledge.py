"""Knowledge endpoints. Document management keeps the ORIGINAL paths (/upload, /documents) so the existing
admin dashboard and any integration keep working, now with role checks (knowledge:manage)."""
from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from gateway.api.deps import get_services
from gateway.schemas import KnowledgeAnswer, KnowledgeQuery
from gateway.security import Principal, require
from gateway.services import Services
from ngoab.uploads.exceptions import UploadProcessingError
from ngoab.uploads.service import UploadService, get_upload_service
from ngoab.utils.language_detector import detect_language
from ngoab.utils.logger import logger
from ngoab.utils.response_sanitizer import sanitize_chat_response

router = APIRouter(tags=["Knowledge"])


@router.post("/knowledge/query", response_model=KnowledgeAnswer, summary="Direct, stateless-or-sessioned RAG question")
async def knowledge_query(body: KnowledgeQuery, principal: Principal = Depends(require("knowledge:query")),
                          services: Services = Depends(get_services)):
    from gateway.agents.knowledge import _sources
    controller = await services.get_controller()          # 503 if the knowledge stack is down
    session_id = body.session_id or str(uuid.uuid4())
    raw = await controller.handle(body.query, session_id=session_id)
    return KnowledgeAnswer(
        answer=sanitize_chat_response(str(raw.get("answer", ""))), sources=_sources(raw.get("sources")),
        context_chunks=int(raw.get("context_chunks", 0) or 0), session_id=session_id, language=detect_language(body.query))


@router.post("/upload", summary="Upload and ingest a document (PDF, DOCX, PPTX, image)")
@router.post("/knowledge/upload", include_in_schema=False)
async def upload_document(file: UploadFile = File(...), force_update: bool = False,
                          principal: Principal = Depends(require("knowledge:manage")),
                          upload_service: UploadService = Depends(get_upload_service),
                          services: Services = Depends(get_services)):
    controller = await services.get_controller()
    logger.info(f"[POST /upload] File={file.filename} User={principal.username} force_update={force_update}")
    try:
        content = await file.read()
        result = await asyncio.to_thread(upload_service.process_upload, file_name=file.filename, content=content,
                                         force_update=force_update, current_user=principal.username, controller=controller)
        services.db.audit(principal.username, "knowledge.upload", {"file": file.filename})
        return result
    except UploadProcessingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    except Exception as exc:
        logger.error(f"[POST /upload] Error by {principal.username}: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/documents", summary="List documents in the knowledge base")
@router.get("/knowledge/documents", include_in_schema=False)
async def list_documents(principal: Principal = Depends(require("knowledge:query")),
                         upload_service: UploadService = Depends(get_upload_service)):
    return upload_service.list_documents()


@router.delete("/documents/{doc_id}", summary="Delete a document from the knowledge base")
@router.delete("/knowledge/documents/{doc_id}", include_in_schema=False)
async def delete_document(doc_id: str, principal: Principal = Depends(require("knowledge:manage")),
                          upload_service: UploadService = Depends(get_upload_service),
                          services: Services = Depends(get_services)):
    controller = await services.get_controller()
    logger.info(f"[DELETE /documents/{doc_id}] User={principal.username}")
    try:
        result = await asyncio.to_thread(upload_service.delete_document, doc_id, controller)
        services.db.audit(principal.username, "knowledge.delete", {"doc_id": doc_id})
        return result
    except Exception as exc:
        logger.error(f"[DELETE /documents/{doc_id}] Error by {principal.username}: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))
