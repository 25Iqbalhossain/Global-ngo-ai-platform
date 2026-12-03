import json
import math
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ngoab.utils.logger import logger


DEFAULT_DEBUG_CHUNKS_DIR = Path("data/index_debug/document_chunks")
SUPPORTED_DEBUG_SOURCE_TYPES = {"pdf", "docx"}


def _chunk_text(chunk: Any) -> str:
    if isinstance(chunk, dict):
        text = chunk.get("text", "")
    else:
        text = getattr(chunk, "page_content", "")

    if isinstance(text, str):
        return text
    return str(text)


def _chunk_metadata(chunk: Any) -> dict[str, Any]:
    if isinstance(chunk, dict):
        return {k: v for k, v in chunk.items() if k != "text"}

    metadata = getattr(chunk, "metadata", {}) or {}
    if isinstance(metadata, dict):
        return dict(metadata)
    return {}


def _normalize_debug_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(metadata)
    normalized["links"] = _normalize_list(normalized.get("links"))
    normalized["emails"] = _normalize_list(normalized.get("emails"))
    normalized["urls"] = _normalize_list(normalized.get("urls"))
    normalized["table_like"] = bool(normalized.get("table_like"))
    return normalized


def _normalize_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    return []


def _page_value(metadata: dict[str, Any]) -> int | None:
    raw_page = metadata.get("page", metadata.get("page_number"))
    if raw_page is None:
        return None
    try:
        return int(raw_page)
    except (TypeError, ValueError):
        return None


def _source_name(raw_source: Any, fallback: str) -> str:
    if isinstance(raw_source, str) and raw_source.strip():
        return Path(raw_source).name
    return fallback


def _safe_debug_file_name(source_file: str) -> str:
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source_file).strip("._")
    return f"{safe_name or 'document'}.chunks.json"


def _token_estimate(text: str) -> int:
    stripped = text.strip()
    if not stripped:
        return 0
    return math.ceil(len(stripped) / 4)


def save_document_chunks_debug_json(
    chunks: Iterable[Any],
    *,
    source_file: str,
    source_type: str,
    output_dir: str | Path | None = None,
    indexed_at: str | None = None,
) -> Path:
    debug_dir = Path(output_dir or DEFAULT_DEBUG_CHUNKS_DIR)
    debug_dir.mkdir(parents=True, exist_ok=True)

    normalized_source_file = Path(source_file).name
    normalized_source_type = str(source_type).lower()
    normalized_chunks: list[dict[str, Any]] = []

    for fallback_index, chunk in enumerate(chunks):
        metadata = _normalize_debug_metadata(_chunk_metadata(chunk))
        text = _chunk_text(chunk)
        chunk_index = metadata.get("chunk_index", fallback_index)
        chunk_id = metadata.get("chunk_id")
        normalized_source = _source_name(metadata.get("source"), normalized_source_file)
        metadata["source"] = normalized_source
        metadata["chunk_index"] = chunk_index
        if not isinstance(chunk_id, str) or not chunk_id.strip():
            page = _page_value(metadata) if normalized_source_type == "pdf" else None
            chunk_id = (
                f"{normalized_source_file}::p{page}::c{chunk_index}"
                if page is not None
                else f"{normalized_source_file}::c{chunk_index}"
            )
        metadata["chunk_id"] = chunk_id

        normalized_chunks.append(
            {
                "chunk_id": chunk_id,
                "page": _page_value(metadata) if normalized_source_type == "pdf" else None,
                "text": text,
                "char_count": len(text),
                "token_estimate": _token_estimate(text),
                "metadata": metadata,
            }
        )

    payload = {
        "source_file": normalized_source_file,
        "source_type": normalized_source_type,
        "indexed_at": indexed_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "total_chunks": len(normalized_chunks),
        "non_empty_chunks": sum(1 for item in normalized_chunks if item["text"].strip()),
        "chunks": normalized_chunks,
    }

    output_path = debug_dir / _safe_debug_file_name(normalized_source_file)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    logger.info(
        "[ChunkDebug] Saved document chunk debug JSON. "
        f"source_file={normalized_source_file} source_type={normalized_source_type} "
        f"total_chunks={payload['total_chunks']} non_empty_chunks={payload['non_empty_chunks']} "
        f"output_path={output_path}"
    )
    return output_path


def save_grouped_document_chunks_debug_json(
    chunks: Iterable[Any],
    *,
    source_types: dict[str, str],
    output_dir: str | Path | None = None,
) -> list[Path]:
    grouped_chunks: dict[str, list[Any]] = defaultdict(list)
    for chunk in chunks:
        metadata = _chunk_metadata(chunk)
        source = metadata.get("source")
        if isinstance(source, str) and source.strip():
            grouped_chunks[source].append(chunk)

    output_paths: list[Path] = []
    for source, source_type in source_types.items():
        output_paths.append(
            save_document_chunks_debug_json(
                grouped_chunks.get(source, []),
                source_file=Path(source).name,
                source_type=source_type,
                output_dir=output_dir,
            )
        )
    return output_paths
