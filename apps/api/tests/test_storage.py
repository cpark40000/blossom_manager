from pathlib import Path

import pytest

from app.storage import LocalPhotoStorage


def test_local_photo_storage_writes_inside_configured_root(tmp_path: Path) -> None:
    storage = LocalPhotoStorage(tmp_path)
    storage.put("event/photo.jpg", b"image", "image/jpeg")
    saved = storage.local_path("event/photo.jpg")
    assert saved is not None
    assert saved.read_bytes() == b"image"
    storage.delete("event/photo.jpg")
    assert storage.local_path("event/photo.jpg") is None


def test_local_photo_storage_rejects_path_traversal(tmp_path: Path) -> None:
    storage = LocalPhotoStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.put("../secret.jpg", b"image", "image/jpeg")
