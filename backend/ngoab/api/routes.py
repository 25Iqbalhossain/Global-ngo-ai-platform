import json
import uuid
import asyncio

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from ngoab.api.chatbot_controller import ChatbotController, get_controller
from ngoab.auth.dependencies import get_current_user
from ngoab.uploads.exceptions import UploadProcessingError
from ngoab.uploads.service import UploadService, get_upload_service
from ngoab.utils.logger import logger
from ngoab.utils.response_sanitizer import sanitize_chat_response

security = HTTPBearer()

router = APIRouter()


def _http_exception_for_chat_error(exc: Exception) -> HTTPException:
    message = str(exc)
    status_code = getattr(exc, "status_code", None)
    lowered = message.lower()

    if status_code == 429 or "rate_limit_exceeded" in lowered or "rate limit" in lowered:
        return HTTPException(
            status_code=429,
            detail="The assistant is temporarily rate-limited. Please retry in a few seconds.",
        )

    return HTTPException(status_code=500, detail=message)


def _chat_error_message(exc: Exception, query: str) -> str:
    """Localized (Bangla / English / Banglish) user-facing message for a failed chat call."""
    from ngoab.llm.exceptions import (
        AllProvidersExhaustedError,
        QuotaExceededError,
        RateLimitError,
        TemporaryProviderError,
    )
    from ngoab.utils.language_detector import detect_language, get_fallback_message

    lang = detect_language(query)
    lowered = str(exc).lower()
    busy = (
        isinstance(exc, (AllProvidersExhaustedError, RateLimitError, QuotaExceededError, TemporaryProviderError))
        or getattr(exc, "status_code", None) == 429
        or "rate limit" in lowered
        or "timed out" in lowered
        or "timeout" in lowered
    )
    return get_fallback_message(lang, "providers_busy" if busy else "error")


async def _resolve_user(credentials: HTTPAuthorizationCredentials) -> str:
    return await get_current_user(authorization=f"Bearer {credentials.credentials}")


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=128)


class ChatResponse(BaseModel):
    answer: str
    sources: list[str]
    context_chunks: int
    session_id: str


class HealthResponse(BaseModel):
    status: str
    total_vectors: int


# ──────────────────────────────────────────────────────────────────────────────
# Health
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/health", response_model=HealthResponse, tags=["System"])
def health_check(controller: ChatbotController = Depends(get_controller)):
    return HealthResponse(status="ok", total_vectors=controller.total_vectors)


# ──────────────────────────────────────────────────────────────────────────────
# Chat
# ──────────────────────────────────────────────────────────────────────────────

@router.post("/chat", response_model=ChatResponse, tags=["Chat"])
async def chat(
    payload: ChatRequest,
    controller: ChatbotController = Depends(get_controller),
):
    """
    Submit a question to the agentic knowledge base chatbot.
    Returns a grounded answer with source references.
    """
    session_id = payload.session_id or str(uuid.uuid4())
    logger.info(f"[POST /chat] query='{payload.query[:80]}' session_id='{session_id}'")
    try:
        result = await controller.handle(payload.query, session_id=session_id)
        result["answer"] = sanitize_chat_response(str(result.get("answer", "")))
        result["session_id"] = session_id
        return ChatResponse(**result)

    except Exception as e:
        logger.opt(exception=True).error(f"[POST /chat] Error: {e}")
        answer = _chat_error_message(e, payload.query)

        return ChatResponse(
            answer=answer,
            sources=[],
            context_chunks=0,
            session_id=session_id,
        )


@router.post("/chat/stream", tags=["Chat"])
async def chat_stream(
    payload: ChatRequest,
    controller: ChatbotController = Depends(get_controller),
):
    """
    Same pipeline as /chat, but the answer is streamed as newline-delimited
    JSON so the first words appear as soon as the model starts writing:
      {"type": "chunk", "text": "..."}
      {"type": "done", "sources": [...], "context_chunks": N, "session_id": "..."}
      {"type": "error", "text": "..."}
    """
    session_id = payload.session_id or str(uuid.uuid4())
    logger.info(f"[POST /chat/stream] query='{payload.query[:80]}' session_id='{session_id}'")

    def _line(event: dict) -> str:
        return json.dumps(event, ensure_ascii=False) + "\n"

    async def event_stream():
        try:
            async for event in controller.handle_stream(payload.query, session_id=session_id):
                if event.get("type") == "done":
                    event = {**event, "session_id": session_id}
                yield _line(event)
        except Exception as e:
            logger.opt(exception=True).error(f"[POST /chat/stream] Error: {e}")
            yield _line({"type": "error", "text": _chat_error_message(e, payload.query)})

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # stop nginx from buffering the stream
        },
    )


# ──────────────────────────────────────────────────────────────────────────────
# Document Upload
# ──────────────────────────────────────────────────────────────────────────────

@router.post("/upload", tags=["Documents"])
async def upload_document(
    file: UploadFile = File(...),
    force_update: bool = False,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    upload_service: UploadService = Depends(get_upload_service),
    controller: ChatbotController = Depends(get_controller),
):
    """Upload and ingest a document (PDF, DOCX, PPTX, or image) into the knowledge base."""
    current_user = await _resolve_user(credentials)
    logger.info(f"[POST /upload] File={file.filename} User={current_user} force_update={force_update}")

    try:
        content = await file.read()
        result = await asyncio.to_thread(
            upload_service.process_upload,
            file_name=file.filename,
            content=content,
            force_update=force_update,
            current_user=current_user,
            controller=controller,
        )
        return result
    except UploadProcessingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    except Exception as exc:
        logger.error(f"[POST /upload] Error by {current_user}: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/documents", tags=["Documents"])
async def list_documents(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    upload_service: UploadService = Depends(get_upload_service),
):
    """List all uploaded documents."""
    await _resolve_user(credentials)
    return upload_service.list_documents()


@router.delete("/documents/{doc_id}", tags=["Documents"])
async def delete_document(
    doc_id: str,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    upload_service: UploadService = Depends(get_upload_service),
    controller: ChatbotController = Depends(get_controller),
):
    """Delete a document from the knowledge base."""
    current_user = await _resolve_user(credentials)
    logger.info(f"[DELETE /documents/{doc_id}] User={current_user}")
    try:
        result = await asyncio.to_thread(
            upload_service.delete_document, doc_id, controller
        )
        return result
    except Exception as exc:
        logger.error(f"[DELETE /documents/{doc_id}] Error by {current_user}: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))
