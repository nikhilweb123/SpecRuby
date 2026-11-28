import io
import os
import zipfile

import pytest

from app.core.storage import EncryptedStorage, LocalStorage, StorageError
from app.modules.documents.demo_files import synthetic_dxf, synthetic_pdf, synthetic_step
from app.modules.documents.sniff import detect_type, safe_filename


def _zip(*names: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in ("[Content_Types].xml", *names):
            z.writestr(n, "<x/>")
    return buf.getvalue()


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (synthetic_pdf("t", []), "pdf"),
        (b"\x89PNG\r\n\x1a\n" + b"\0" * 20, "png"),
        (b"\xff\xd8\xff\xe0" + b"\0" * 20, "jpeg"),
        (b"II*\x00" + b"\0" * 20, "tiff"),
        (synthetic_step("a.step"), "step"),
        (b"\xef\xbb\xbf  ISO-10303-21;\nHEADER;", "step"),
        (synthetic_dxf("a"), "dxf"),
        (_zip("word/document.xml"), "docx"),
        (_zip("xl/workbook.xml"), "xlsx"),
        (b"MZ\x90\x00 this is a windows executable", None),
        (b"<html><script>alert(1)</script>", None),
        (b"PK\x03\x04 broken zip", None),
        (_zip("other/file.xml"), None),
        (b"0\nSECTION\n2\nNOTDXF\n", None),
    ],
)
def test_detect_type_uses_content(data, expected):
    assert detect_type(data) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\x\\drawing.pdf", "drawing.pdf"),
        ("evil\x00name.pdf", "evil_name.pdf"),
        ('a<b>:"c|d?*.pdf', "a_b___c_d__.pdf"),
        ("   ", "document"),
        (None, "document"),
        ("x" * 300 + ".pdf", "x" * 196 + ".pdf"),
    ],
)
def test_safe_filename(raw, expected):
    assert safe_filename(raw) == expected


def test_encryption_round_trip_and_ciphertext_on_disk(tmp_path):
    inner = LocalStorage(tmp_path)
    store = EncryptedStorage(inner, os.urandom(32))
    store.put("org/1/doc", b"%PDF-secret drawing")
    assert store.get("org/1/doc") == b"%PDF-secret drawing"
    assert b"secret" not in inner.get("org/1/doc")


def test_tampering_or_moving_a_blob_is_detected(tmp_path):
    inner = LocalStorage(tmp_path)
    store = EncryptedStorage(inner, os.urandom(32))
    store.put("org/1/doc", b"data")
    blob = bytearray(inner.get("org/1/doc"))
    blob[-1] ^= 1
    inner.put("org/1/doc", bytes(blob))
    with pytest.raises(StorageError, match="integrity"):
        store.get("org/1/doc")
    store.put("org/1/a", b"tenant one")
    inner.put("org/2/a", inner.get("org/1/a"))  # copy ciphertext to another tenant's path
    with pytest.raises(StorageError, match="integrity"):
        store.get("org/2/a")


def test_wrong_key_cannot_read(tmp_path):
    inner = LocalStorage(tmp_path)
    EncryptedStorage(inner, os.urandom(32)).put("k", b"data")
    with pytest.raises(StorageError):
        EncryptedStorage(inner, os.urandom(32)).get("k")
