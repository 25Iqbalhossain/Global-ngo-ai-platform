import sqlite3
from datetime import datetime
from pathlib import Path
from ngoab.utils.logger import logger

class DocumentRecordManager:
    def __init__(self):
        self.db_path = Path("data/uploads/upload_records.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_name TEXT NOT NULL UNIQUE,
                    file_size INTEGER NOT NULL,
                    extension TEXT NOT NULL,
                    upload_time TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    source_type TEXT NOT NULL DEFAULT 'upload'
                )
            """)
            conn.commit()

    def check(self, file_name: str, file_size: int, extension: str, force_update: bool = False):
        """Check based on file_name + file_size + extension"""
        ext = extension.lower().lstrip(".")

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT file_size, chunk_count FROM documents WHERE file_name = ?",
                (file_name,)
            ).fetchone()

        if row:
            old_size, old_chunks = row
            if old_size == file_size and not force_update:
                return {
                    "status": "identical",
                    "message": "Document already exists with same name, size and extension. No change needed.",
                    "old_chunk_count": old_chunks,
                }
            else:
                return {
                    "status": "update_detected",
                    "message": (
                        f"Updated version detected (size changed from {old_size} to {file_size} bytes). "
                        f"Re-upload with ?force_update=true to replace previous version."
                    ),
                    "old_chunk_count": old_chunks,
                }

        return {"status": "proceed", "message": "New document. Proceeding..."}

    def record_document(
        self,
        *,
        file_name: str,
        file_size: int,
        extension: str,
        chunk_count: int,
        source_type: str = "upload",
    ):
        """Save or update a document record after successful indexing."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO documents
                (file_name, file_size, extension, upload_time, chunk_count, source_type)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                file_name,
                file_size,
                extension.lower().lstrip("."),
                datetime.utcnow().isoformat(),
                chunk_count,
                source_type,
            ))
            conn.commit()

        logger.info(
            f"[DocumentRecordManager] Recorded {file_name} | {chunk_count} chunks | "
            f"size: {file_size} | source_type: {source_type}"
        )

    def record_success(self, file_name: str, file_size: int, extension: str, chunk_count: int):
        self.record_document(
            file_name=file_name,
            file_size=file_size,
            extension=extension,
            chunk_count=chunk_count,
            source_type="upload",
        )

    def list_documents(self):
        """Return all uploaded documents in dashboard-friendly format."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT file_name, file_size, extension, upload_time, chunk_count, source_type
                FROM documents
                ORDER BY datetime(upload_time) DESC
            """).fetchall()

        documents = []
        for row in rows:
            documents.append({
                "fileName": row["file_name"],
                "size": row["file_size"],
                "extension": row["extension"],
                "uploadedAt": row["upload_time"],
                "chunks": row["chunk_count"],
                "sourceType": row["source_type"],
            })

        return documents

    def delete_document(self, file_name: str) -> bool:
        """Delete a document record from the database."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM documents WHERE file_name = ?", (file_name,))
            conn.commit()
            return cursor.rowcount > 0
