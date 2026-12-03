from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from ngoab.uploads.document_manager import DocumentRecordManager
from ngoab.uploads.exceptions import UploadConflictError, UploadValidationError
from ngoab.uploads.extractors import extract_uploaded_document
from ngoab.utils.logger import logger

if TYPE_CHECKING:
    from ngoab.api.chatbot_controller import ChatbotController


class UploadService:
    def __init__(self, document_manager: DocumentRecordManager | None = None):
        self.document_manager = document_manager or DocumentRecordManager()

    def process_upload(
        self,
        *,
        file_name: str,
        content: bytes,
        force_update: bool = False,
        current_user: str,
        controller: ChatbotController | None = None,
    ) -> dict:
        if not file_name:
            raise UploadValidationError("No file name provided")

        if controller is None:
            raise UploadValidationError(
                "No controller available for upload processing. "
                "process_upload() must be called with a valid ChatbotController."
            )
        active_controller = controller
        
        file_size = len(content)
        extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""

        check_result = self.document_manager.check(
            file_name=file_name,
            file_size=file_size,
            extension=extension,
            force_update=force_update,
        )

        if check_result["status"] == "identical":
            return {"status": "success", "message": check_result["message"], "filename": file_name}

        if check_result["status"] == "update_detected" and not force_update:
            raise UploadConflictError(check_result["message"])

        if check_result.get("old_chunk_count", 0) > 0:
            try:
                removed = active_controller.vector_store.remove_by_source(file_name)
                logger.info(f"Removed {removed} old vectors by user {current_user}")
            except Exception as exc:
                logger.warning(f"Could not remove old vectors: {exc}")

        extracted = extract_uploaded_document(file_name=file_name, content=content)
        if not extracted.text.strip():
            raise UploadValidationError("No text could be extracted")

        added_chunks = active_controller.add_documents(
            [
                {
                    "file_name": file_name,
                    "content": extracted.text,
                    "source_type": extracted.source_type,
                    "segments": extracted.segments,
                }
            ]
        )

        self.document_manager.record_success(file_name, file_size, extension, added_chunks)

        return {
            "status": "success",
            "message": f"File '{file_name}' uploaded and indexed successfully.",
            "chunk_count": added_chunks,
            "filename": file_name,
        }

    def list_documents(self) -> list[dict]:
        """Return all uploaded documents in dashboard-friendly format."""
        return self.document_manager.list_documents()


@lru_cache(maxsize=1)
def get_upload_service() -> UploadService:
    return UploadService()