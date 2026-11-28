"""Identify uploaded files by their content (magic bytes / structure), not by name or client-sent MIME type."""

import io
import re
import unicodedata
import zipfile
from pathlib import PurePosixPath, PureWindowsPath

# Document kind → content types accepted for it
KIND_TYPES: dict[str, frozenset[str]] = {
    "drawing_pdf": frozenset({"pdf"}),
    "drawing_image": frozenset({"png", "jpeg", "tiff"}),
    "step_model": frozenset({"step"}),
    "dxf": frozenset({"dxf"}),
    "customer_standard": frozenset({"pdf", "docx", "xlsx"}),
    "supporting": frozenset({"pdf", "docx", "xlsx", "png", "jpeg"}),
}
# Content type → allowed file extensions and the Content-Type we serve it with
TYPE_EXTENSIONS: dict[str, tuple[frozenset[str], str]] = {
    "pdf": (frozenset({"pdf"}), "application/pdf"),
    "png": (frozenset({"png"}), "image/png"),
    "jpeg": (frozenset({"jpg", "jpeg"}), "image/jpeg"),
    "tiff": (frozenset({"tif", "tiff"}), "image/tiff"),
    "step": (frozenset({"step", "stp"}), "model/step"),
    "dxf": (frozenset({"dxf"}), "image/vnd.dxf"),
    "docx": (frozenset({"docx"}), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "xlsx": (frozenset({"xlsx"}), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
}


def detect_type(data: bytes) -> str | None:
    """Return the detected content type, or None if it isn't a supported format."""
    head = data[:2048]
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if text.startswith(b"ISO-10303-21;"):
        return "step"
    if text.startswith(b"AutoCAD Binary DXF") or _looks_like_ascii_dxf(text):
        return "dxf"
    if head.startswith(b"PK\x03\x04"):
        return _office_type(data)
    return None


def _looks_like_ascii_dxf(text: bytes) -> bool:
    # ASCII DXF is group-code/value pairs: "0\nSECTION\n2\nHEADER|CLASSES|TABLES|BLOCKS|ENTITIES"
    lines = [line.strip() for line in text.decode("latin-1").splitlines()[:6]]
    return (
        len(lines) >= 4
        and lines[0] == "0"
        and lines[1] == "SECTION"
        and lines[2] == "2"
        and lines[3] in {"HEADER", "CLASSES", "TABLES", "BLOCKS", "ENTITIES", "OBJECTS"}
    )


def _office_type(data: bytes) -> str | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, ValueError):
        return None
    if "[Content_Types].xml" not in names:
        return None
    if any(n.startswith("word/") for n in names):
        return "docx"
    if any(n.startswith("xl/") for n in names):
        return "xlsx"
    return None


_UNSAFE = re.compile(r"[\x00-\x1f\x7f<>:\"/\\|?*]")


def safe_filename(name: str | None) -> str:
    """Display name only (storage keys are generated, never derived from it): strip any path, control and
    reserved characters, normalise Unicode, keep the extension, cap the length."""
    raw = unicodedata.normalize("NFC", name or "")
    base = PureWindowsPath(PurePosixPath(raw).name).name  # drop "../", "C:\\..." etc.
    cleaned = _UNSAFE.sub("_", base).strip(" .")
    if not cleaned:
        cleaned = "document"
    if len(cleaned) > 200:
        stem, dot, ext = cleaned.rpartition(".")
        cleaned = (stem[: 200 - len(ext) - 1] + dot + ext) if dot and len(ext) <= 10 else cleaned[:200]
    return cleaned


def extension(name: str) -> str:
    return name.rpartition(".")[2].lower() if "." in name else ""
