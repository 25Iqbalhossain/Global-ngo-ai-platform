"""
Guidelines:
1. Input should be image files (JPG/JPEG/PNG/BMP/TIFF/WEBP).
2. Keep one shared ImageLoader instance in your app to avoid reloading OCR weights.
3. Use load() for page-wise extraction into RAG records.
4. Use extract_image_method_a() when markdown export is required.

Dependencies:
    pip install easyocr
    pip install opencv-python-headless
"""

from pathlib import Path
import gc
import io
import tempfile
import time
from statistics import mean
from typing import Any, List, Optional, Sequence

import numpy as np
from PIL import Image, ImageOps
try:
    import cv2  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional runtime dependency fallback
    cv2 = None

from ngoab.config.settings import settings
from ngoab.ingestion.ocr_runtime import get_ocr_reader, get_ocr_semaphore
from ngoab.utils.bangla_normalizer import BanglaNormalizer
from ngoab.utils.logger import logger


class ImageLoader:
    """Loads and extracts text from image documents using EasyOCR."""

    SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
    DEFAULT_MAG_RATIO = 1.0
    # Sweep winner on current benchmark: keep fallback disabled by default.
    DEFAULT_FALLBACK_MAG_RATIOS: tuple[float, ...] = ()
    DEFAULT_MIN_ACCEPTABLE_CONFIDENCE = 0.62

    def __init__(
        self,
        mag_ratio: float = DEFAULT_MAG_RATIO,
        fallback_mag_ratios: Optional[Sequence[float]] = None,
        min_acceptable_confidence: float = DEFAULT_MIN_ACCEPTABLE_CONFIDENCE,
        use_otsu_binarization: bool = True,
    ):
        self.languages: Optional[List[str]] = settings.ocr_languages
        self.use_gpu = False
        self.use_otsu_binarization = use_otsu_binarization
        self.mag_ratio = max(0.1, float(mag_ratio))
        self.fallback_mag_ratios = [
            max(0.1, float(ratio))
            for ratio in (fallback_mag_ratios or self.DEFAULT_FALLBACK_MAG_RATIOS)
            if ratio is not None
        ]
        self.min_acceptable_confidence = max(0.0, min(1.0, float(min_acceptable_confidence)))
        self.normalizer = BanglaNormalizer()

        if self.use_otsu_binarization and cv2 is None:
            logger.warning(
                "OpenCV not available. Otsu binarization is disabled; "
                "install opencv-python-headless to enable it."
            )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def _prepare_otsu_image(self, image_input: np.ndarray) -> np.ndarray | None:
        """
        Preprocess an image before OCR.

        If OpenCV is available and enabled, apply Otsu binarization to improve
        weak Bangla strokes (e.g., virama) by forcing stronger foreground contrast.
        """
        if not self.use_otsu_binarization or cv2 is None:
            return None

        try:
            gray = cv2.cvtColor(image_input, cv2.COLOR_RGB2GRAY)
            _threshold, binary = cv2.threshold(
                gray,
                0,
                255,
                cv2.THRESH_BINARY + cv2.THRESH_OTSU,
            )
            return binary
        except Exception as exc:
            logger.warning(f"Otsu preprocessing failed: {exc}")
            return None

    def _prepare_image_array(self, image_input: str | bytes) -> tuple[np.ndarray, tuple[int, int], tuple[int, int]]:
        image_source = (
            Image.open(io.BytesIO(image_input))
            if isinstance(image_input, bytes)
            else Image.open(image_input)
        )
        with image_source as opened:
            corrected = ImageOps.exif_transpose(opened)
            try:
                rgb_image = corrected.convert("RGB")
                original_size = rgb_image.size
                max_side = max(1, int(settings.ocr_max_image_side))
                if max(original_size) > max_side:
                    rgb_image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                resized_size = rgb_image.size
                array = np.asarray(rgb_image)
                if not array.flags.c_contiguous:
                    array = np.ascontiguousarray(array)
                logger.info(
                    "Prepared OCR image dimensions original={}x{} resized={}x{}",
                    original_size[0],
                    original_size[1],
                    resized_size[0],
                    resized_size[1],
                )
                return array, original_size, resized_size
            finally:
                if corrected is not opened:
                    corrected.close()
                if "rgb_image" in locals() and rgb_image is not corrected:
                    rgb_image.close()

    def _readtext_with_limits(self, image_input: np.ndarray, mag_ratio: float) -> list[Any]:
        reader = get_ocr_reader()
        semaphore = get_ocr_semaphore()
        ratio = max(0.1, float(mag_ratio))
        waited = False
        start_wait = time.monotonic()

        if not semaphore.acquire(blocking=False):
            waited = True
            logger.info("OCR concurrency limit reached; waiting for an available slot")
            semaphore.acquire()

        wait_seconds = time.monotonic() - start_wait
        start = time.monotonic()
        try:
            result = reader.readtext(
                image_input,
                detail=0,
                paragraph=True,
                batch_size=1,
                workers=0,
                canvas_size=max(1, int(settings.ocr_canvas_size)),
                mag_ratio=ratio,
            )
            duration = time.monotonic() - start
            char_count = sum(len(str(item)) for item in result if str(item).strip())
            logger.info(
                "OCR completed duration={:.2f}s waited={:.2f}s waited_for_slot={} chars={}",
                duration,
                wait_seconds,
                waited,
                char_count,
            )
            return result
        finally:
            semaphore.release()

    def _run_readtext(self, image_input: np.ndarray, mag_ratio: float) -> List[Any]:
        """
        Run EasyOCR with an explicit magnification ratio.

        If Otsu preprocessing is enabled, compare raw-vs-Otsu OCR and keep the
        better result to avoid regressions on already high-contrast images.
        """
        raw_result = self._readtext_with_limits(image_input, mag_ratio)

        # PERF FIX: previously every image was OCR'd twice (raw + Otsu). OCR is
        # by far the slowest part of ingestion, so only pay for the second pass
        # when the raw pass looks weak (same threshold used for mag fallback).
        otsu_mode = str(getattr(settings, "ocr_otsu_mode", "smart")).lower()
        if otsu_mode == "never":
            return raw_result
        if otsu_mode == "smart":
            raw_conf, raw_chars, _ = self._ocr_result_quality(raw_result)
            if not self._should_try_fallback(raw_conf, raw_chars):
                return raw_result

        otsu_input = self._prepare_otsu_image(image_input)
        if otsu_input is None:
            return raw_result

        try:
            otsu_result = self._readtext_with_limits(otsu_input, mag_ratio)
        finally:
            del otsu_input

        raw_avg_conf, raw_char_count, raw_score = self._ocr_result_quality(raw_result)
        otsu_avg_conf, otsu_char_count, otsu_score = self._ocr_result_quality(otsu_result)

        if otsu_score > raw_score or (
            otsu_score == raw_score
            and (otsu_avg_conf > raw_avg_conf or otsu_char_count > raw_char_count)
        ):
            logger.debug(f"Using Otsu-preprocessed OCR result at mag_ratio={mag_ratio:.2f}")
            return otsu_result

        logger.debug(f"Using raw OCR result at mag_ratio={mag_ratio:.2f}")
        return raw_result

    def _ocr_result_quality(self, result: List[Any]) -> tuple[float, float, float]:
        """Return quality metrics: average confidence, text character count, and score."""
        valid_rows: List[tuple[str, float]] = []
        for row in result:
            if isinstance(row, str):
                text = row
                confidence = 1.0
            elif isinstance(row, (tuple, list)) and len(row) >= 3:
                _bbox, text, confidence = row[:3]
            else:
                text = str(row)
                confidence = 1.0
            cleaned_text = str(text).strip()
            if not cleaned_text:
                continue
            valid_rows.append((cleaned_text, float(confidence)))

        if not valid_rows:
            return 0.0, 0.0, 0.0

        avg_confidence = mean(conf for _, conf in valid_rows)
        char_count = float(sum(len(text) for text, _ in valid_rows))
        # Balance confidence and coverage to avoid preferring over-segmented outputs.
        score = (avg_confidence * 0.7) + (min(char_count / 200.0, 1.0) * 0.3)
        return avg_confidence, char_count, score

    def _should_try_fallback(self, avg_confidence: float, char_count: float) -> bool:
        """Decide if we should try higher magnifications for tiny/complex script details."""
        return avg_confidence < self.min_acceptable_confidence or char_count < 20

    def _readtext_best_effort(self, image_input: np.ndarray) -> tuple[List[Any], float]:
        """
        OCR an image with base magnification and optionally fallback magnifications.

        This is tuned for Bangla where small diacritics and virama strokes can be
        missed when scale is too low or inconsistent.
        """
        best_ratio = self.mag_ratio
        best_result = self._run_readtext(image_input, self.mag_ratio)
        best_avg_conf, best_char_count, best_score = self._ocr_result_quality(best_result)

        if not self.fallback_mag_ratios:
            return best_result, best_ratio

        if not self._should_try_fallback(best_avg_conf, best_char_count):
            return best_result, best_ratio

        for ratio in self.fallback_mag_ratios:
            candidate = self._run_readtext(image_input, ratio)
            cand_avg_conf, cand_char_count, cand_score = self._ocr_result_quality(candidate)

            # Prefer higher overall quality, with tie-breakers for confidence and coverage.
            if cand_score > best_score or (
                cand_score == best_score
                and (cand_avg_conf > best_avg_conf or cand_char_count > best_char_count)
            ):
                best_result = candidate
                best_ratio = ratio
                best_avg_conf = cand_avg_conf
                best_char_count = cand_char_count
                best_score = cand_score

        return best_result, best_ratio

    def _ocr_and_normalize(self, image_input: str | bytes) -> tuple[str, int]:
        """Run OCR on an image path and return normalized text with extracted line count."""
        image_array: np.ndarray | None = None
        try:
            image_array, _original_size, _resized_size = self._prepare_image_array(image_input)
            result, used_mag_ratio = self._readtext_best_effort(image_array)

            extracted_lines = self._result_to_lines(result)
            logger.debug(
                f"OCR completed with mag_ratio={used_mag_ratio:.2f}, lines={len(extracted_lines)}"
            )

            joined = "\n".join(extracted_lines)
            cleaned = self.normalizer.normalize(joined)
            cleaned = self._normalize_text(cleaned)
            logger.info(f"OCR extracted chars={len(cleaned)} lines={len(extracted_lines)}")
            return cleaned, len(extracted_lines)
        finally:
            if image_array is not None:
                del image_array
            gc.collect()

    def load(self, file_path: str) -> List[dict]:
        """
        Extract OCR text from one image file.

        Returns:
            [{"page": int, "text": str, "source": str}, ...]
        """
        image_file = Path(file_path)
        if not image_file.exists():
            raise FileNotFoundError(f"File not found: {image_file}")
        if not self._is_supported_image(image_file):
            raise ValueError(
                f"Only image files are supported: {sorted(self.SUPPORTED_EXTENSIONS)}, "
                f"got: {image_file.suffix}"
            )

        logger.info(f"Loading image: {image_file.name}")

        try:
            cleaned, line_count = self._ocr_and_normalize(str(image_file))
        except Exception as exc:
            logger.error(f"Error reading image {file_path}: {exc}")
            raise

        if not cleaned.strip():
            logger.warning(f"No OCR text extracted from {image_file.name}")
            return []

        logger.info(f"Extracted {line_count} OCR line(s) from {image_file.name}")

        return [
            {
                "page": 1,
                "text": cleaned,
                "source": str(image_file),
                "source_type": "image",
            }
        ]

    def load_bytes(self, image_bytes: bytes, source: str = "embedded_image") -> List[dict]:
        """OCR an image from bytes and return the same shape as `load`."""
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
            tmp.write(image_bytes)
            temp_path = tmp.name

        try:
            pages = self.load(temp_path)
            for page in pages:
                page["source"] = source
            return pages
        finally:
            try:
                Path(temp_path).unlink(missing_ok=True)
            except Exception as exc:
                logger.warning(f"Failed to delete temporary OCR image: {exc}")

    def load_directory(self, directory: str) -> List[dict]:
        """Extract text from all supported image files in a directory."""
        root = Path(directory)
        if not root.exists() or not root.is_dir():
            raise NotADirectoryError(f"Invalid directory: {root}")

        all_text: List[dict] = []
        image_files = [
            path for path in sorted(root.iterdir())
            if path.is_file() and self._is_supported_image(path)
        ]

        logger.info(f"Found {len(image_files)} image file(s) in {directory}")

        for image_file in image_files:
            try:
                all_text.extend(self.load(str(image_file)))
            except Exception as exc:
                logger.warning(f"Skipping {image_file.name}: {exc}")
        return all_text

    def extract_image_method_a(
        self, image_path: str, output_dir: str = "ocr_output"
    ) -> str:
        """Extract OCR text from one image and save to a Markdown file."""
        image_file = Path(image_path)
        if not image_file.exists():
            raise FileNotFoundError(f"File not found: {image_file}")
        if not self._is_supported_image(image_file):
            raise ValueError(
                f"Only image files are supported: {sorted(self.SUPPORTED_EXTENSIONS)}, "
                f"got: {image_file.suffix}"
            )

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        page_text, _line_count = self._ocr_and_normalize(str(image_file))
        final_md_path = output_path / f"{image_file.stem}_extracted_method_a.md"
        final_md_path.write_text(
            f"## Image OCR\n\n{page_text}",
            encoding="utf-8"
        )
        return str(final_md_path)

    def extract_scanned_pdf_method_a(
        self, pdf_path: str, output_dir: str = "ocr_output"
    ) -> str:
        """Backward-compatible alias that now processes image files only."""
        return self.extract_image_method_a(pdf_path, output_dir)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _extract_page_text(self, result: List) -> str:
        """
        Parse EasyOCR readtext() output into readable plain text.

        EasyOCR result structure:
            [ (bbox, text, confidence), ... ]
            bbox → [[x1,y1],[x2,y1],[x2,y2],[x1,y2]]

        Sort by top-left Y then X to preserve natural reading order.
        Group lines within 15 px vertical proximity into paragraphs.
        """
        if not result:
            return ""

        if all(isinstance(row, str) for row in result):
            return "\n\n".join(str(row).strip() for row in result if str(row).strip())

        # Build (y_top, x_left, text) tuples
        blocks: List[tuple] = []
        for bbox, text, _confidence in result:
            text = text.strip()
            if not text:
                continue
            y_top = int(bbox[0][1])   # top-left Y
            x_left = int(bbox[0][0])  # top-left X
            blocks.append((y_top, x_left, text))

        if not blocks:
            return ""

        blocks.sort(key=lambda b: (b[0], b[1]))

        paragraphs: List[str] = []
        current_y = blocks[0][0]
        current_line: List[str] = []

        for y_top, _, text in blocks:
            if abs(y_top - current_y) > 15:
                if current_line:
                    paragraphs.append(" ".join(current_line))
                    current_line = []
                current_y = y_top
            current_line.append(text)

        if current_line:
            paragraphs.append(" ".join(current_line))

        return "\n\n".join(paragraphs)

    def _result_to_lines(self, result: List[Any]) -> List[str]:
        if all(isinstance(row, str) for row in result):
            return [row.strip() for row in result if row.strip()]

        lines: List[str] = []
        for row in result:
            if isinstance(row, (tuple, list)) and len(row) >= 2:
                text = str(row[1]).strip()
            else:
                text = str(row).strip()
            if text:
                lines.append(text)
        return lines

    def _is_supported_image(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in self.SUPPORTED_EXTENSIONS

    def _normalize_text(self, text: str) -> str:
        """Minimal normalisation to stabilise chunking and embedding."""
        return "\n".join(line.rstrip() for line in text.splitlines()).strip()
