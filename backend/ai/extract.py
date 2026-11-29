"""Read text with positions from drawings: PDF text layer, OCR for scans/images, DXF text entities."""

import io
import logging
from functools import lru_cache

import cv2
import numpy as np
import pymupdf
from PIL import Image

from ai.types import TextSpan

logger = logging.getLogger(__name__)

OCR_DPI = 300
MIN_TEXT_CHARS = 20  # a PDF page with less text than this is treated as a scan and OCR'd
MAX_PAGES = 20
# A small file can declare an enormous canvas. These bound memory before anything is decoded or rendered.
MAX_IMAGE_PIXELS = 100_000_000  # uploaded raster drawings above this are refused (about A1 at 300 dpi and more)
MAX_RENDER_PIXELS = 40_000_000  # PDF pages and OCR input are scaled down to at most this


def safe_dpi(page: pymupdf.Page, dpi: int) -> int:
    """The requested dpi, lowered if the page would render larger than MAX_RENDER_PIXELS."""
    square_inches = (page.rect.width / 72) * (page.rect.height / 72)
    if square_inches <= 0:
        raise ValueError("The PDF page has no size")
    limit = int((MAX_RENDER_PIXELS / square_inches) ** 0.5)
    if limit < 1:
        raise ValueError("The PDF page is too large to render")
    return min(dpi, limit)


def decode_image(data: bytes) -> np.ndarray:
    """Check the declared size from the header, then decode and scale to at most MAX_RENDER_PIXELS."""
    try:
        with Image.open(io.BytesIO(data)) as header:
            width, height = header.size
    except Image.DecompressionBombError as exc:
        raise ValueError("The image dimensions are too large") from exc
    except (OSError, SyntaxError) as exc:
        raise ValueError("The image could not be decoded") from exc
    if width * height > MAX_IMAGE_PIXELS:
        raise ValueError(f"The image is {width} x {height} pixels; the limit is {MAX_IMAGE_PIXELS:,} pixels")
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("The image could not be decoded")
    pixels = image.shape[0] * image.shape[1]
    if pixels > MAX_RENDER_PIXELS:
        scale = (MAX_RENDER_PIXELS / pixels) ** 0.5
        # Explicit sizes rounded down: OpenCV's own rounding can land just above the limit.
        size = (max(1, int(image.shape[1] * scale)), max(1, int(image.shape[0] * scale)))
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    return image


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr import RapidOCR  # heavy import (ONNX models); only when OCR is needed

    return RapidOCR()


def _norm_bbox(x0: float, y0: float, x1: float, y1: float, w: float, h: float) -> tuple[float, float, float, float]:
    clamp = lambda v: round(min(1.0, max(0.0, v)), 4)  # noqa: E731
    return clamp(x0 / w), clamp(y0 / h), clamp(x1 / w), clamp(y1 / h)


def preprocess(image: np.ndarray) -> np.ndarray:
    """Grayscale + light denoise + contrast normalisation. (No binarisation: the OCR model prefers grey levels.)"""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    gray = cv2.fastNlMeansDenoising(gray, h=10)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return cv2.cvtColor(clahe.apply(gray), cv2.COLOR_GRAY2BGR)


def ocr_image(image: np.ndarray, page: int) -> list[TextSpan]:
    h, w = image.shape[:2]
    result = _ocr_engine()(preprocess(image))
    spans: list[TextSpan] = []
    if result.boxes is None:
        return spans
    for box, text, score in zip(result.boxes, result.txts, result.scores, strict=False):
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        if text.strip():
            spans.append(
                TextSpan(
                    text.strip(),
                    page,
                    _norm_bbox(min(xs), min(ys), max(xs), max(ys), w, h),
                    round(float(score), 3),
                    "ocr",
                )
            )
    return spans


def _page_lines(page: pymupdf.Page, number: int) -> list[TextSpan]:
    """Text layer, one span per line, with the line's bounding box."""
    w, h = page.rect.width, page.rect.height
    spans = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if text:
                x0, y0, x1, y1 = line["bbox"]
                spans.append(TextSpan(text, number, _norm_bbox(x0, y0, x1, y1, w, h), 1.0, "pdf_text"))
    return spans


def extract_pdf(data: bytes) -> tuple[list[TextSpan], int, list[str], list[str]]:
    spans: list[TextSpan] = []
    methods: set[str] = set()
    warnings: list[str] = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("The PDF is password-protected")
        pages = doc.page_count
        if pages > MAX_PAGES:
            warnings.append(f"Only the first {MAX_PAGES} of {pages} pages were analysed")
        for index in range(min(pages, MAX_PAGES)):
            page = doc[index]
            lines = _page_lines(page, index + 1)
            if sum(len(s.text) for s in lines) >= MIN_TEXT_CHARS:
                spans.extend(lines)
                methods.add("PDF text layer")
                continue
            # Scanned page: render and OCR
            dpi = safe_dpi(page, OCR_DPI)
            if dpi < OCR_DPI:
                warnings.append(f"Page {index + 1} is very large: read at {dpi} dpi, so small text may be missed")
            pix = page.get_pixmap(dpi=dpi)
            image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            image = cv2.cvtColor(image, cv2.COLOR_RGBA2BGR if pix.n == 4 else cv2.COLOR_RGB2BGR)
            spans.extend(ocr_image(image, index + 1))
            methods.add("OCR (scanned page)")
    return spans, pages, sorted(methods), warnings


def extract_image(data: bytes) -> tuple[list[TextSpan], int, list[str], list[str]]:
    return ocr_image(decode_image(data), 1), 1, ["OCR (image)"], []


def extract_dxf(data: bytes) -> tuple[list[TextSpan], int, list[str], list[str]]:
    import ezdxf
    from ezdxf import recover

    doc, auditor = recover.read(io.BytesIO(data))
    warnings = ["The DXF needed repairs while reading"] if auditor.has_errors else []
    items: list[tuple[str, float, float, str]] = []
    for entity in doc.modelspace().query("TEXT MTEXT DIMENSION"):
        try:
            if entity.dxftype() == "TEXT":
                items.append((entity.dxf.text, entity.dxf.insert.x, entity.dxf.insert.y, "text"))
            elif entity.dxftype() == "MTEXT":
                items.append((entity.plain_text(), entity.dxf.insert.x, entity.dxf.insert.y, "text"))
            else:  # DIMENSION: the written override if present, else the measured value as displayed
                text = entity.dxf.get("text", "")
                measured = entity.get_measurement()
                value = text.replace("<>", f"{measured:g}") if text and text not in ("<>", " ") else f"{measured:g}"
                point = entity.dxf.get("text_midpoint") or entity.dxf.defpoint
                kind = "dimension" if not text or text in ("<>", " ") else "text"
                items.append((value, point.x, point.y, kind))
        except (ezdxf.DXFError, AttributeError, TypeError):
            continue
    if not items:
        return [], 1, ["DXF entities"], warnings
    xs, ys = [i[1] for i in items], [i[2] for i in items]
    w, h = (max(xs) - min(xs)) or 1.0, (max(ys) - min(ys)) or 1.0
    spans = []
    for text, x, y, kind in items:
        nx, ny = (x - min(xs)) / w, 1 - (y - min(ys)) / h  # DXF y grows upwards
        for line in str(text).splitlines():
            if line.strip():
                spans.append(
                    TextSpan(
                        line.strip(),
                        1,
                        _norm_bbox(nx * 0.9, ny * 0.9, nx * 0.9 + 0.1, ny * 0.9 + 0.03, 1, 1),
                        1.0,
                        "dxf",
                        kind,
                    )
                )
    return spans, 1, ["DXF entities"], warnings


def extract(detected_type: str, data: bytes) -> tuple[list[TextSpan], int, list[str], list[str]]:
    if detected_type == "pdf":
        return extract_pdf(data)
    if detected_type in ("png", "jpeg", "tiff"):
        return extract_image(data)
    if detected_type == "dxf":
        return extract_dxf(data)
    raise ValueError(f"Analysis of {detected_type.upper()} files is not supported yet")


def render_page_png(detected_type: str, data: bytes, page: int, dpi: int = 110) -> bytes:
    """Preview image for the review screen (PDF page or the image itself, re-encoded as PNG)."""
    if detected_type == "pdf":
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if not 1 <= page <= doc.page_count:
                raise IndexError("Page out of range")
            return doc[page - 1].get_pixmap(dpi=safe_dpi(doc[page - 1], dpi)).tobytes("png")
    if detected_type in ("png", "jpeg", "tiff") and page == 1:
        image = decode_image(data)
        scale = min(1.0, 1600 / max(image.shape[:2]))
        if scale < 1.0:
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".png", image)
        if not ok:
            raise ValueError("Preview encoding failed")
        return buf.tobytes()
    raise ValueError("No preview available for this document")
