#!/usr/bin/env python3
"""
C-2 Reindex Migration Script
=============================
Rebuilds the OpenSearch index with Unicode NFC normalization applied to all
Bangla text fields (text, section_title, section_heading).

IMPORTANT: OpenSearch mapping changes are NOT retroactive — existing documents
retain their original (non-NFC-normalized) text in the index.  This script
performs a full reindex by:
  1. Deleting the existing index.
  2. Re-creating it with the new (unchanged) mapping.
  3. Re-running document ingestion with NFC normalization now active in
     OpenSearchStore.add() (C-2 fix).

Prerequisites
-------------
  - The NGOAB backend must be configured (backend/.env).
  - Source documents (DOCX/PDF/etc.) must be accessible at their original paths
    OR a pre-built JSON dump of chunks must be available (see --chunks-file).
  - The OpenSearch cluster must be running.

Usage
-----
  # Full reindex from source documents (calls ingest_documents.py internally):
  python scripts/c2_reindex_migration.py

  # Reindex from a pre-built JSON chunk dump (faster; skips document parsing):
  python scripts/c2_reindex_migration.py --chunks-file /path/to/chunks.json

  # Dry-run: validate NFC normalization without touching the index:
  python scripts/c2_reindex_migration.py --dry-run

Steps to run
------------
  1. cd backend
  2. Activate your virtualenv: .\\venv\\Scripts\\Activate  (Windows)
  3. python scripts/c2_reindex_migration.py [--dry-run]
  4. Monitor logs for any errors.
  5. After completion, verify with: python scripts/verify_opensearch.py
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Bootstrap path so this script can be run from the backend/ directory.
# ---------------------------------------------------------------------------
BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from ngoab.config.settings import settings  # noqa: E402
from ngoab.utils.logger import logger  # noqa: E402


def nfc(text: str) -> str:
    """Apply NFC normalization — mirrors OpenSearchStore._nfc()."""
    if not isinstance(text, str):
        return str(text)
    return unicodedata.normalize("NFC", text)


def validate_nfc(chunks: list[dict[str, Any]]) -> tuple[int, int]:
    """Scan chunks and report how many have non-NFC text fields.

    Returns (total_chunks, non_nfc_chunks).
    """
    non_nfc = 0
    for chunk in chunks:
        for field in ("text", "section_title", "section_heading"):
            val = chunk.get(field, "")
            if val and val != nfc(val):
                non_nfc += 1
                break
    return len(chunks), non_nfc


def clear_index(dry_run: bool) -> None:
    """Drop the existing OpenSearch index."""
    if dry_run:
        logger.info("[Migration][dry-run] Would delete index: %s", settings.opensearch_index_name)
        return

    from ngoab.vectordb.opensearch_store import OpenSearchStore
    from ngoab.embeddings.embedding_model import EmbeddingModel

    logger.info("[Migration] Detecting embedding dimension from model...")
    model = EmbeddingModel()
    dim = model.dimension
    logger.info("[Migration] Embedding dimension: %d", dim)

    store = OpenSearchStore(dimension=dim)
    logger.info("[Migration] Clearing index: %s", settings.opensearch_index_name)
    store.clear()
    store.close()
    logger.info("[Migration] Index cleared and recreated.")


def reindex_from_script(dry_run: bool) -> None:
    """Trigger a full document ingestion via ingest_documents.py."""
    ingest_script = BACKEND_ROOT / "scripts" / "ingest_documents.py"
    if not ingest_script.exists():
        logger.error("[Migration] ingest_documents.py not found at %s", ingest_script)
        sys.exit(1)

    if dry_run:
        logger.info("[Migration][dry-run] Would run: python %s", ingest_script)
        return

    import subprocess
    logger.info("[Migration] Starting full document ingestion...")
    result = subprocess.run(
        [sys.executable, str(ingest_script)],
        cwd=str(BACKEND_ROOT),
        check=False,
    )
    if result.returncode != 0:
        logger.error("[Migration] Ingestion failed with exit code %d.", result.returncode)
        sys.exit(result.returncode)
    logger.info("[Migration] Ingestion complete.")


def reindex_from_chunks_file(chunks_file: Path, dry_run: bool) -> None:
    """Load pre-built chunks from a JSON file and push them to OpenSearch."""
    logger.info("[Migration] Loading chunks from: %s", chunks_file)
    chunks: list[dict[str, Any]] = json.loads(chunks_file.read_text(encoding="utf-8"))
    total, non_nfc = validate_nfc(chunks)
    logger.info(
        "[Migration] Chunk scan: total=%d non_nfc_before=%d (%.1f%%)",
        total, non_nfc, 100 * non_nfc / max(1, total),
    )

    if dry_run:
        logger.info("[Migration][dry-run] Would push %d NFC-normalized chunks.", total)
        return

    import numpy as np
    from ngoab.embeddings.embedding_model import EmbeddingModel
    from ngoab.vectordb.opensearch_store import OpenSearchStore

    model = EmbeddingModel()
    store = OpenSearchStore(dimension=model.dimension)

    # NFC-normalize each chunk's text fields before embedding.
    logger.info("[Migration] NFC-normalizing chunk fields...")
    for chunk in chunks:
        for field in ("text", "section_title", "section_heading"):
            if chunk.get(field):
                chunk[field] = nfc(chunk[field])

    # Embed in batches.
    batch_size = settings.embedding_batch_size or 16
    texts = [str(c.get("text", "")) for c in chunks]
    logger.info("[Migration] Embedding %d chunks (batch_size=%d)...", len(chunks), batch_size)
    embeddings = model.embed_batch(texts, batch_size=batch_size)

    logger.info("[Migration] Pushing chunks to OpenSearch...")
    store.add(np.array(embeddings, dtype="float32"), chunks)
    store.close()
    logger.info("[Migration] Reindex from chunks file complete.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="C-2 reindex migration: NFC-normalizes Bangla text in OpenSearch."
    )
    parser.add_argument(
        "--chunks-file",
        type=Path,
        default=None,
        help="Path to a pre-built JSON chunk dump (skips document parsing).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate NFC coverage without modifying the index.",
    )
    args = parser.parse_args()

    logger.info("[Migration] C-2 OpenSearch NFC reindex migration starting.")
    logger.info("[Migration] dry_run=%s index=%s", args.dry_run, settings.opensearch_index_name)

    clear_index(dry_run=args.dry_run)

    if args.chunks_file:
        reindex_from_chunks_file(args.chunks_file, dry_run=args.dry_run)
    else:
        reindex_from_script(dry_run=args.dry_run)

    logger.info("[Migration] C-2 reindex migration finished.")


if __name__ == "__main__":
    main()
