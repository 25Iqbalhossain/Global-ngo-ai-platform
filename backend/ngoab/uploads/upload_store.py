"""Shared JSON store for uploaded file records.

All three public functions operate on a single canonical on-disk shape:

    {"files": [ {"fileName": str, "content": str, ...}, ... ]}

For backward compatibility, the reader also accepts a bare top-level list
(an older shape some code paths wrote). Every read/write goes through one
locked, UTF-8, atomic helper so concurrent uploads cannot interleave and a
single corrupt write cannot wedge all future uploads.
"""

import json
import os
from pathlib import Path
from typing import Dict, List

import portalocker

from ngoab.config.settings import settings
from ngoab.utils.logger import logger


def _store_path() -> Path:
    return Path(settings.upload_store_path)


def _coerce_records(data: object) -> List[Dict]:
    """Normalize either store shape into a list of record dicts."""
    if isinstance(data, dict):
        data = data.get("files", [])
    if not isinstance(data, list):
        logger.warning("[UploadStore] Unexpected store format; treating as empty.")
        return []
    return [r for r in data if isinstance(r, dict) and isinstance(r.get("fileName"), str)]


def _read_locked(handle) -> List[Dict]:
    """Read+parse records from an already-locked, seeked-to-0 file handle.

    Never raises on malformed content: a corrupt store is logged and treated
    as empty so a single bad write does not block every future upload.
    """
    handle.seek(0)
    content = handle.read()
    if not content.strip():
        return []
    try:
        return _coerce_records(json.loads(content))
    except json.JSONDecodeError as exc:
        logger.warning(f"[UploadStore] Corrupt store at {_store_path()}, resetting: {exc}")
        return []


def _write_locked(handle, records: List[Dict]) -> None:
    """Overwrite an already-locked file handle with the canonical shape."""
    handle.seek(0)
    handle.truncate()
    # ensure_ascii=False keeps non-Latin-1 text (curly quotes \u201f, Bangla,
    # emoji) intact; the file handle must therefore be opened as UTF-8.
    json.dump({"files": records}, handle, ensure_ascii=False, indent=2)
    handle.flush()


def load_uploaded_files() -> List[Dict[str, str]]:
    """Load uploaded files from the shared JSON store.

    Returns a list of dicts each containing at least ``fileName`` and
    ``content``. Records missing a string ``content`` are dropped.
    """
    path = _store_path()
    if not os.path.exists(path):
        return []

    try:
        with open(path, "r", encoding="utf-8") as handle:
            portalocker.lock(handle, portalocker.LOCK_SH)
            records = _read_locked(handle)
    except Exception as exc:
        logger.warning(f"[UploadStore] Failed to read store: {exc}")
        return []

    cleaned: List[Dict[str, str]] = []
    for item in records:
        file_name = item.get("fileName")
        content = item.get("content")
        if isinstance(file_name, str) and isinstance(content, str) and content.strip():
            cleaned.append(item)
    return cleaned


def save_uploaded_files(files: List[Dict[str, str]]) -> None:
    """Replace the entire store with ``files`` (canonical shape)."""
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    records = [r for r in files if isinstance(r, dict) and isinstance(r.get("fileName"), str)]
    try:
        with open(path, "w", encoding="utf-8") as handle:
            portalocker.lock(handle, portalocker.LOCK_EX)
            _write_locked(handle, records)
    except Exception as exc:
        logger.error(f"[UploadStore] Failed to write store: {exc}")
        raise


def upsert_uploaded_files(records: list[dict]) -> None:
    """Merge ``records`` into the store by ``fileName`` (last write wins).

    Performs a single locked read-modify-write so concurrent uploads cannot
    clobber each other.
    """
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    incoming = [r for r in records if isinstance(r, dict) and isinstance(r.get("fileName"), str)]
    if not incoming:
        return

    # "a+" so the file is created if absent yet existing content is readable.
    with open(path, "a+", encoding="utf-8") as handle:
        portalocker.lock(handle, portalocker.LOCK_EX)
        existing = _read_locked(handle)

        merged = {r["fileName"]: r for r in existing}
        for rec in incoming:
            merged[rec["fileName"]] = rec

        _write_locked(handle, list(merged.values()))
