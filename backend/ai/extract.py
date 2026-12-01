"""Read text with positions from drawings: PDF text layer, OCR for scans/images, DXF text entities."""

import io
import logging
import re
from dataclasses import dataclass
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


# CAD symbol fonts draw a symbol where the stored character is an ordinary one. Only characters confirmed on real
# files are listed, and they are translated only inside text set in that font.
SYMBOL_FONTS = {"AIGDT": str.maketrans({"n": "\u00d8", "`": "\u00b1"})}


def decode_symbols(text: str, font: str) -> str:
    name = font.rsplit("+", 1)[-1].upper()  # embedded subsets are named like "ABCDEF+AIGDT"
    table = SYMBOL_FONTS.get(name)
    return text.translate(table) if table else text


@dataclass(frozen=True)
class Line:
    text: str
    bbox: tuple[float, float, float, float]
    direction: tuple[float, float]  # unit vector along which the text reads
    kind: str = "text"  # text | joined_symbol | stacked_tolerance


_NUMBER = r"\d+(?:[.,]\d+)?"
# nominal with the upper limit: "35 0.0"
_UPPER_LINE = re.compile(_NUMBER + r"\s+(?:\+\s?" + _NUMBER + r"|0(?:[.,]0+)?)")
_LOWER_LINE = re.compile(r"-\s?" + _NUMBER)
# the other arrangement: nominal with the lower limit, "35- 0,0", and "+" / "0,1" as two pieces beside it
_NOMINAL_LOWER = re.compile(r"(?P<nom>" + _NUMBER + r")\s*(?P<lo>-\s?" + _NUMBER + r")")
_PLAIN_NUMBER = re.compile(_NUMBER)
_SIZE = re.compile(_NUMBER + r"(?:\s?[A-Za-z]{1,2}\d{1,2})?")  # a size, optionally with its fit code
DIAMETER_SIGN = "\u00d8"


class _Frame:
    """A box measured along the reading direction and across it."""

    def __init__(self, line: Line):
        dx, dy = (round(v) for v in line.direction)
        x0, y0, x1, y1 = line.bbox
        horizontal = abs(dx) >= abs(dy)
        sign = (dx if horizontal else dy) or 1
        low, high = (x0, x1) if horizontal else (y0, y1)
        self.direction = (dx, dy)
        self.start, self.end = (low, high) if sign > 0 else (-high, -low)
        self.near, self.far = (y0, y1) if horizontal else (x0, x1)
        self.length, self.thickness = self.end - self.start, self.far - self.near
        self.centre = (self.near + self.far) / 2


def _shared_across(a: _Frame, b: _Frame) -> float:
    return min(a.far, b.far) - max(a.near, b.near)


def _follows(first: Line, second: Line, max_gap: float) -> bool:
    """`second` starts where `first` ends, on the same baseline."""
    a, b = _Frame(first), _Frame(second)
    if a.direction != b.direction or b.thickness <= 0:
        return False
    gap = b.start - a.end
    return -0.25 * b.thickness <= gap <= max_gap * b.thickness and _shared_across(a, b) >= 0.7 * min(
        a.thickness, b.thickness
    )


def _beside(main: _Frame, other: _Frame) -> bool:
    """`other` sits next to `main` across the reading direction, as a stacked limit does."""
    gap = max(main.near, other.near) - min(main.far, other.far)
    return (
        main.direction == other.direction
        and other.thickness > 0
        and gap <= 0.3 * other.thickness
        and abs(main.centre - other.centre) >= 0.4 * other.thickness
    )


def _stacked_under(upper: Line, lower: Line) -> bool:
    a, b = _Frame(upper), _Frame(lower)
    shared = min(a.end, b.end) - max(a.start, b.start)
    return b.length > 0 and shared >= 0.8 * b.length and _beside(a, b)


def _union(*lines: Line) -> tuple[float, float, float, float]:
    return (
        min(ln.bbox[0] for ln in lines),
        min(ln.bbox[1] for ln in lines),
        max(ln.bbox[2] for ln in lines),
        max(ln.bbox[3] for ln in lines),
    )


def _unique_pairs(options: dict[int, list[tuple[int, ...]]]) -> dict[int, tuple[int, ...]]:
    """Keep only matches that are the single choice for their line and share no piece with another match."""
    claims = [piece for found in options.values() for match in found for piece in match]
    return {
        key: found[0]
        for key, found in options.items()
        if len(found) == 1 and all(claims.count(piece) == 1 for piece in found[0])
    }


def _merge(lines: list[Line], pairs: dict[int, tuple[int, ...]], make) -> list[Line]:
    used = {piece for match in pairs.values() for piece in match}
    return [
        make(line, [lines[j] for j in pairs[i]]) if i in pairs else line
        for i, line in enumerate(lines)
        if i not in used
    ]


def join_lone_symbols(lines: list[Line]) -> list[Line]:
    """CAD programs often place the diameter sign and its number as separate pieces of text."""
    options = {
        i: [(j,) for j, other in enumerate(lines) if _SIZE.fullmatch(other.text) and _follows(line, other, 0.3)]
        for i, line in enumerate(lines)
        if line.text == DIAMETER_SIGN
    }
    return _merge(
        lines,
        _unique_pairs(options),
        lambda sign, rest: Line(sign.text + rest[0].text, _union(sign, rest[0]), sign.direction, "joined_symbol"),
    )


def join_stacked_tolerances(lines: list[Line]) -> list[Line]:
    """Join tolerance limits set on two levels. Nothing is joined when more than one arrangement is possible."""
    simple = {
        i: [(j,) for j, w in enumerate(lines) if _LOWER_LINE.fullmatch(w.text) and _stacked_under(line, w)]
        for i, line in enumerate(lines)
        if _UPPER_LINE.fullmatch(line.text)
    }
    lines = _merge(
        lines,
        _unique_pairs(simple),
        lambda up, rest: Line(f"{up.text} / {rest[0].text}", _union(up, rest[0]), up.direction, "stacked_tolerance"),
    )

    split: dict[int, list[tuple[int, ...]]] = {}
    pluses = [j for j, ln in enumerate(lines) if ln.text == "+"]
    numbers = [j for j, ln in enumerate(lines) if _PLAIN_NUMBER.fullmatch(ln.text)]
    for i, line in enumerate(lines):
        if line.kind != "text" or not _NOMINAL_LOWER.fullmatch(line.text):
            continue
        main = _Frame(line)
        found = []
        for p in pluses:
            for n in numbers:
                sign, value = _Frame(lines[p]), _Frame(lines[n])
                within = sign.start >= main.start - 3 and value.end <= main.end + 3
                if within and _follows(lines[p], lines[n], 0.5) and _beside(main, value):
                    found.append((p, n))
        split[i] = found

    def combine(line: Line, rest: list[Line]) -> Line:
        m = _NOMINAL_LOWER.fullmatch(line.text)
        assert m
        text = f"{m.group('nom')} +{rest[1].text} / {m.group('lo')}"
        return Line(text, _union(line, *rest), line.direction, "stacked_tolerance")

    return _merge(lines, _unique_pairs(split), combine)


def _page_lines(page: pymupdf.Page, number: int) -> list[TextSpan]:
    """Text layer, one span per line, with the line's bounding box."""
    w, h = page.rect.width, page.rect.height
    lines = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(decode_symbols(s["text"], s.get("font", "")) for s in line["spans"]).strip()
            if text:
                lines.append(Line(text, tuple(line["bbox"]), tuple(line.get("dir", (1.0, 0.0)))))
    return [
        TextSpan(line.text, number, _norm_bbox(*line.bbox, w, h), 1.0, "pdf_text", line.kind)
        for line in join_stacked_tolerances(join_lone_symbols(lines))
    ]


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
