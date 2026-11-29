"""Regression tests for audit findings: oversized drawings, unsafe production settings, file safety."""

import struct
import zlib

import pymupdf
import pytest

from ai import extract
from app.core.config import Settings
from app.core.storage import EncryptedStorage, LocalStorage, StorageError
from app.modules.documents.sniff import detect_type, safe_filename


def png_header_only(width: int, height: int) -> bytes:
    """A tiny PNG that *declares* a huge canvas (a decompression bomb's header)."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"\x00")) + chunk(b"IEND", b"")


@pytest.mark.parametrize("size", [(12_000, 12_000), (60_000, 60_000)])
def test_huge_images_are_refused_from_the_header_without_decoding(size, monkeypatch):
    monkeypatch.setattr(extract.cv2, "imdecode", lambda *a: pytest.fail("a bomb must not reach the decoder"))
    data = png_header_only(*size)
    assert len(data) < 200
    with pytest.raises(ValueError, match="pixels|too large"):
        extract.extract_image(data)
    with pytest.raises(ValueError):
        extract.render_page_png("png", data, 1)


def test_garbage_image_is_a_clean_error():
    with pytest.raises(ValueError, match="could not be decoded"):
        extract.decode_image(b"\x89PNG\r\n\x1a\nnot really")


def test_large_images_are_scaled_down_before_processing(monkeypatch):
    import cv2
    import numpy as np

    monkeypatch.setattr(extract, "MAX_RENDER_PIXELS", 10_000)
    ok, buffer = cv2.imencode(".png", np.zeros((400, 600, 3), np.uint8))
    assert ok
    image = extract.decode_image(buffer.tobytes())
    assert image.shape[0] * image.shape[1] <= 10_000


def test_huge_pdf_pages_render_within_the_pixel_limit():
    with pymupdf.open() as doc:
        doc.new_page(width=14_400, height=14_400)  # 200 inches square: 60000 x 60000 px at 300 dpi
        data = doc.tobytes()
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        dpi = extract.safe_dpi(doc[0], extract.OCR_DPI)
        pix = doc[0].get_pixmap(dpi=dpi)
    assert dpi < extract.OCR_DPI and pix.width * pix.height <= extract.MAX_RENDER_PIXELS
    preview = extract.render_page_png("pdf", data, 1)
    assert preview.startswith(b"\x89PNG")


def test_normal_pages_keep_full_ocr_resolution():
    with pymupdf.open() as doc:
        page = doc.new_page(width=842, height=595)  # A4 landscape
        assert extract.safe_dpi(page, 300) == 300


def settings(**over):
    values = {
        "environment": "production",
        "secret_key": "k3J9-vQ2mZ8xW5tR7yU1iO4pA6sD0fGhLcXbNnMq",
        "database_url": "postgresql+psycopg://u:Str0ngPass@db/specruby",
        "storage_encryption_key": "A" * 44,
        "public_app_url": "https://app.example.com",
        "cors_origins": ["https://app.example.com"],
        "celery_task_always_eager": False,
        **over,
    }
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"secret_key": "change-me-to-a-long-random-string-of-at-least-32-chars"}, "SECRET_KEY"),
        ({"secret_key": "a" * 48}, "SECRET_KEY"),
        ({"database_url": "postgresql+psycopg://u:change-me@db/x"}, "DATABASE_URL"),
        ({"celery_task_always_eager": True}, "EAGER"),
        ({"cors_origins": ["*"]}, "CORS"),
        ({"public_app_url": "http://app.example.com"}, "https"),
    ],
)
def test_production_refuses_unsafe_settings(over, message):
    with pytest.raises(ValueError, match=message):
        settings(**over)


def test_production_accepts_safe_settings_and_development_stays_lenient():
    assert settings().is_production
    assert not settings(environment="development", public_app_url="http://localhost:5173").is_production


@pytest.mark.parametrize("key", ["../etc/passwd", "a/../../b", "/abs", "C:/x", "a\\..\\b", ""])
def test_storage_refuses_traversal(tmp_path, key):
    with pytest.raises(StorageError):
        LocalStorage(tmp_path).put(key, b"x")


def test_encrypted_blobs_cannot_be_read_tampered_or_moved(tmp_path):
    raw = LocalStorage(tmp_path)
    store = EncryptedStorage(raw, b"k" * 32)
    store.put("org/a/file", b"secret drawing")
    assert b"secret drawing" not in raw.get("org/a/file")
    raw.put("org/b/file", raw.get("org/a/file"))  # copied into another tenant's path
    with pytest.raises(StorageError, match="integrity"):
        store.get("org/b/file")
    blob = bytearray(raw.get("org/a/file"))
    blob[-1] ^= 1
    raw.put("org/a/file", bytes(blob))
    with pytest.raises(StorageError, match="integrity"):
        store.get("org/a/file")


@pytest.mark.parametrize("name", ["../../x.pdf", "C:\\Windows\\x.pdf", "a\r\nSet-Cookie: y.pdf", 'q".pdf'])
def test_filenames_are_neutralised(name):
    cleaned = safe_filename(name)
    assert not set('/\\\r\n"') & set(cleaned) and not cleaned.startswith(".")


def test_content_decides_the_file_type():
    assert detect_type(b"<html><script>alert(1)</script>") is None
    assert detect_type(b"MZ\x90\x00") is None
    assert detect_type(b"%PDF-1.7\n") == "pdf"


@pytest.mark.parametrize(
    ("path", "logged"),
    [
        ("/api/v1/auth/invitations/SeCrEt-token_123", "/api/v1/auth/invitations/[redacted]"),
        ("/api/v1/auth/invitations/accept", "/api/v1/auth/invitations/accept"),
        ("/api/v1/rfqs/1", "/api/v1/rfqs/1"),
    ],
)
def test_invitation_tokens_never_reach_the_request_log(path, logged):
    from app.core.middleware import loggable_path

    assert loggable_path(path) == logged
