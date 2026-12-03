from pathlib import Path
from typing import Any, Dict, List, Optional

from pptx import Presentation

from ngoab.ingestion.image_loader import ImageLoader
from ngoab.utils.logger import logger
from ngoab.utils.bangla_normalizer import BanglaNormalizer


class PPTXLoader:
    """Loads and extracts text, chart data, and image-derived text from PPTX documents."""

    def __init__(
        self,
        image_loader: Optional[Any] = None,
        image_output_dir: str = "data/raw/images/pptx",
    ):
        self.normalizer = BanglaNormalizer()
        self.image_loader = image_loader or ImageLoader()
        # Kept for backward compatibility; embedded images are now OCR'd in-memory.
        self.image_output_dir = image_output_dir

    def _extract_shape_text(self, shape) -> str:
        """Extract text from a shape, including table cells when present."""
        parts = []

        if hasattr(shape, "text") and shape.text:
            text = shape.text.strip()
            if text:
                parts.append(text)

        if hasattr(shape, "has_table") and shape.has_table:
            for row in shape.table.rows:
                row_cells = []
                for cell in row.cells:
                    cell_text = cell.text.strip()
                    if cell_text:
                        row_cells.append(cell_text)
                if row_cells:
                    parts.append(" | ".join(row_cells))

        return "\n".join(parts).strip()

    def _extract_chart_text(self, shape) -> str:
        """Extract chart categories and series values as plain text."""
        if not (hasattr(shape, "has_chart") and shape.has_chart):
            return ""

        chart = shape.chart
        lines = []

        try:
            lines.append(f"Chart Type: {chart.chart_type}")
        except Exception:
            pass

        categories = []
        try:
            categories = [str(c.label) for c in chart.plots[0].categories]
            if categories:
                lines.append("Categories: " + ", ".join(categories))
        except Exception:
            categories = []

        try:
            for series in chart.series:
                name = str(series.name) if series.name is not None else "Series"
                values = list(series.values) if hasattr(series, "values") else []
                if categories and len(categories) == len(values):
                    pairs = [f"{c}={v}" for c, v in zip(categories, values)]
                    lines.append(f"Series {name}: " + ", ".join(pairs))
                elif values:
                    lines.append(f"Series {name}: " + ", ".join(str(v) for v in values))
        except Exception as e:
            logger.warning(f"Chart extraction issue: {e}")

        return "\n".join(lines).strip()

    def _extract_image_text(self, shape, source_path: str, slide_no: int, shape_no: int) -> str:
        """OCR text from an embedded image shape using in-memory bytes."""
        if not hasattr(shape, "image"):
            return ""

        try:
            image_bytes = shape.image.blob
            if not image_bytes:
                return ""

            image_source = f"{source_path}#slide={slide_no}:image={shape_no}"
            image_docs = self.image_loader.load_bytes(
                image_bytes=image_bytes,
                source=image_source,
            )
        except Exception as e:
            logger.warning(f"Image OCR failed on slide {slide_no}, shape {shape_no}: {e}")
            return ""

        texts: List[str] = []
        for doc in image_docs:
            txt = doc.get("text", "")
            if isinstance(txt, str) and txt.strip():
                texts.append(txt.strip())

        return "\n".join(texts).strip()

    def load(self, file_path: str) -> List[dict]:
        """
        Load a PPTX file and return slide-level chunks.

        Returns:
            List of dicts: [{"slide": int, "text": str, "source": str}, ...]
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"PPTX not found: {file_path}")

        logger.info(f"Loading PPTX: {path.name}")
        slides: List[Dict[str, Any]] = []
        try:
            prs = Presentation(str(path))
            for i, slide in enumerate(prs.slides, start=1):
                slide_parts = []
                chart_count = 0
                image_count = 0

                for j, shape in enumerate(slide.shapes, start=1):
                    shape_text = self._extract_shape_text(shape)
                    if shape_text:
                        slide_parts.append(shape_text)

                    chart_text = self._extract_chart_text(shape)
                    if chart_text:
                        chart_count += 1
                        slide_parts.append(chart_text)

                    if hasattr(shape, "image"):
                        image_count += 1
                        image_text = self._extract_image_text(
                            shape=shape,
                            source_path=str(path),
                            slide_no=i,
                            shape_no=j,
                        )
                        if image_text:
                            slide_parts.append(image_text)

                if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                    notes_text = slide.notes_slide.notes_text_frame.text.strip()
                    if notes_text:
                        slide_parts.append(notes_text)

                raw_text = "\n".join(part for part in slide_parts if part).strip()
                cleaned = self.normalizer.normalize(raw_text)

                if cleaned.strip():
                    slides.append(
                        {
                            "slide": i,
                            "text": cleaned,
                            "source": str(path),
                            "source_type": "pptx",
                            "chart_count": chart_count,
                            "image_count": image_count,
                        }
                    )
        except Exception as e:
            logger.error(f"Error reading PPTX {file_path}: {e}")
            raise

        logger.info(f"Extracted {len(slides)} slides from {path.name}")
        return slides

    def load_directory(self, directory: str) -> List[dict]:
        """Load all PPTX files in a directory."""
        dir_path = Path(directory)
        all_slides = []
        pptx_files = list(dir_path.glob("*.pptx"))
        logger.info(f"Found {len(pptx_files)} PPTX file(s) in {directory}")
        for pptx_file in pptx_files:
            try:
                slides = self.load(str(pptx_file))
                all_slides.extend(slides)
            except Exception as e:
                logger.warning(f"Skipping {pptx_file.name}: {e}")
        return all_slides

