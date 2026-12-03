"""
CLI script to ingest PDF, DOCX, and PPTX documents from the data/raw directory,
chunk them, generate embeddings, and store them in OpenSearch.

Usage:
    python scripts/ingest_documents.py
    python scripts/ingest_documents.py --pdf-dir data/raw/pdf --docx-dir data/raw/docx --pptx-dir data/raw/pptx
    python scripts/ingest_documents.py --clear  # Wipe index before ingesting
"""

import argparse
import sys
import os
from pathlib import Path

# Allow running from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ngoab.ingestion.pdf_loader import PDFLoader
from ngoab.ingestion.docx_loader import DocxLoader
from ngoab.ingestion.debug_export import save_grouped_document_chunks_debug_json
from ngoab.ingestion.pptx_loader import PPTXLoader
from ngoab.ingestion.cleaner import TextCleaner
from ngoab.chunking.text_chunker import TextChunker
from ngoab.embeddings.embedding_model import EmbeddingModel
from ngoab.vectordb.opensearch_store import OpenSearchStore
from ngoab.utils.logger import logger

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_args():
    parser = argparse.ArgumentParser(description="Ingest documents into the knowledge base.")
    parser.add_argument("--pdf-dir", default="data/raw/pdf", help="Directory containing PDF files.")
    parser.add_argument("--docx-dir", default="data/raw/docx", help="Directory containing DOCX files.")
    parser.add_argument("--pptx-dir", default="data/raw/pptx", help="Directory containing PPTX files.")
    parser.add_argument("--clear", action="store_true", help="Clear the existing index before ingesting.")
    return parser.parse_args()


def _resolve_input_dir(path_value: str) -> Path:
    path = Path(path_value).expanduser()
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    return path


def main():
    args = parse_args()
    logger.info("=== Document Ingestion Pipeline Started ===")
    pdf_dir = _resolve_input_dir(args.pdf_dir)
    docx_dir = _resolve_input_dir(args.docx_dir)
    pptx_dir = _resolve_input_dir(args.pptx_dir)
    logger.info(
        "Ingestion source directories: "
        f"pdf='{pdf_dir}' docx='{docx_dir}' pptx='{pptx_dir}'"
    )
    for label, path in (("pdf", pdf_dir), ("docx", docx_dir), ("pptx", pptx_dir)):
        if not path.exists():
            logger.warning(f"Ingestion {label} directory does not exist: {path}")

    # ── Discover files ────────────────────────────────────────────────────────
    import fnmatch
    ignore_patterns = ["*_test.*", "dummy_*", "sample_*"]
    
    def should_ignore(path: Path) -> bool:
        return any(fnmatch.fnmatch(path.name, pat) for pat in ignore_patterns)
        
    all_files = []
    for label, d, ext in [("pdf", pdf_dir, "*.pdf"), ("docx", docx_dir, "*.docx"), ("pptx", pptx_dir, "*.pptx")]:
        all_files.extend([(f, label) for f in d.rglob(ext)])
        
    stats = {"found": 0, "succeeded": 0, "skipped": 0, "failed": 0, "total_chunks": 0}
    loaders = {"pdf": PDFLoader(), "docx": DocxLoader(), "pptx": PPTXLoader()}
    
    cleaner = TextCleaner()
    chunker = TextChunker()
    all_chunks = []
    
    # ── Load, Clean, Chunk (Per File) ─────────────────────────────────────────
    for filepath, label in all_files:
        stats["found"] += 1
        if should_ignore(filepath):
            logger.info(f"SKIPPED {filepath.name} (matches ignore pattern)")
            stats["skipped"] += 1
            continue
            
        try:
            loader = loaders[label]
            docs = loader.load(str(filepath))
            if not docs:
                logger.info(f"SKIPPED {filepath.name} (no content extracted)")
                stats["skipped"] += 1
                continue
                
            clean_docs = cleaner.clean(docs)
            file_chunks = chunker.chunk(clean_docs)
            
            if not file_chunks:
                logger.info(f"SKIPPED {filepath.name} (0 chunks after cleaning)")
                stats["skipped"] += 1
                continue
                
            all_chunks.extend(file_chunks)
            logger.info(f"SUCCESS {filepath.name}: produced {len(file_chunks)} chunk(s)")
            stats["succeeded"] += 1
            stats["total_chunks"] += len(file_chunks)
        except Exception as e:
            logger.error(f"FAILED {filepath.name}: {e}")
            stats["failed"] += 1

    if not all_chunks:
        logger.warning(
            "No chunks generated after processing all files. "
            f"Summary: {stats}"
        )
        return

    # ── Embed ─────────────────────────────────────────────────────────────────
    embedder = EmbeddingModel()
    texts = [c["text"] for c in all_chunks]
    embeddings = embedder.embed(texts)

    # ── Store ─────────────────────────────────────────────────────────────────
    store = OpenSearchStore(dimension=embedder.dimension)
    if args.clear:
        logger.info("Clearing existing OpenSearch index.")
        store.clear()
    else:
        store.load()  # Append to existing index if present

    # Strip the 'text' field from metadata to keep index lean (text is in chunks)
    metadata = [
        {k: v for k, v in c.items()} for c in all_chunks
    ]
    store.add(embeddings, metadata)
    store.save()

    logger.info(
        f"=== Ingestion Complete: {len(all_chunks)} chunk(s) stored. ==="
    )
    logger.info(
        f"Summary: Found={stats['found']}, Succeeded={stats['succeeded']}, "
        f"Skipped={stats['skipped']}, Failed={stats['failed']}. "
        f"Total vectors in index: {store.total_vectors}"
    )


if __name__ == "__main__":
    main()
