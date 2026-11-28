import pytest

from app.core.storage import LocalStorage, StorageError


def test_put_get_delete_roundtrip(tmp_path):
    storage = LocalStorage(tmp_path)
    storage.put("org/1/rfq/2/file.pdf", b"%PDF")
    assert storage.exists("org/1/rfq/2/file.pdf")
    assert storage.get("org/1/rfq/2/file.pdf") == b"%PDF"
    storage.delete("org/1/rfq/2/file.pdf")
    assert not storage.exists("org/1/rfq/2/file.pdf")


@pytest.mark.parametrize("key", ["../escape", "a/../../escape", "/abs", "", "a\\b", "C:/x"])
def test_path_traversal_rejected(tmp_path, key):
    with pytest.raises(StorageError):
        LocalStorage(tmp_path).put(key, b"x")


def test_check_leaves_no_files(tmp_path):
    LocalStorage(tmp_path).check()
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
