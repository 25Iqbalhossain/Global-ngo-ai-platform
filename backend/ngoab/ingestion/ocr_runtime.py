from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from ngoab.config.settings import settings
from ngoab.utils.logger import logger

_reader: Any | None = None
_reader_key: tuple[tuple[str, ...], str] | None = None
_reader_lock = threading.Lock()

_semaphore_lock = threading.Lock()
_semaphore_limit: int | None = None
_semaphore: threading.BoundedSemaphore | None = None


def _reader_config_key() -> tuple[tuple[str, ...], str]:
    return tuple(settings.ocr_languages), str(Path(settings.easyocr_model_dir))


def get_ocr_reader() -> Any:
    """Return the shared EasyOCR reader for this process."""
    global _reader, _reader_key

    key = _reader_config_key()
    if _reader is not None and _reader_key == key:
        return _reader

    with _reader_lock:
        if _reader is not None and _reader_key == key:
            return _reader

        import easyocr  # type: ignore[import-not-found]

        model_dir = Path(settings.easyocr_model_dir)
        model_dir.mkdir(parents=True, exist_ok=True)
        logger.info(
            "Loading EasyOCR model once for languages={} model_dir={} gpu=False quantize=True",
            list(key[0]),
            str(model_dir),
        )
        _reader = easyocr.Reader(
            list(key[0]),
            gpu=False,
            model_storage_directory=str(model_dir),
            user_network_directory=str(model_dir),
            quantize=True,
            verbose=False,
        )
        _reader_key = key
        return _reader


def get_ocr_semaphore() -> threading.BoundedSemaphore:
    """Return the process-wide OCR concurrency gate."""
    global _semaphore, _semaphore_limit

    limit = max(1, int(settings.ocr_max_concurrency))
    if _semaphore is not None and _semaphore_limit == limit:
        return _semaphore

    with _semaphore_lock:
        if _semaphore is None or _semaphore_limit != limit:
            _semaphore = threading.BoundedSemaphore(limit)
            _semaphore_limit = limit
            logger.info("OCR concurrency limit configured: {}", limit)
        return _semaphore


def reset_ocr_runtime_for_tests() -> None:
    """Clear process-level OCR state. Intended for unit tests only."""
    global _reader, _reader_key, _semaphore, _semaphore_limit
    with _reader_lock:
        _reader = None
        _reader_key = None
    with _semaphore_lock:
        _semaphore = None
        _semaphore_limit = None
