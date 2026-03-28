"""Tests for knowledge base file storage."""

import tempfile
from pathlib import Path

from deerflow.knowledge.storage import LocalStorageBackend


def test_save_and_load():
    with tempfile.TemporaryDirectory() as tmpdir:
        backend = LocalStorageBackend(base_path=Path(tmpdir))
        data = b"hello world"
        path = backend.save("base-1", "doc-1", "test.pdf", data)
        assert path.exists()
        assert path.read_bytes() == data


def test_delete():
    with tempfile.TemporaryDirectory() as tmpdir:
        backend = LocalStorageBackend(base_path=Path(tmpdir))
        backend.save("base-1", "doc-1", "test.pdf", b"data")
        backend.delete("base-1", "doc-1", "test.pdf")
        assert not (Path(tmpdir) / "base-1" / "doc-1" / "test.pdf").exists()


def test_get_path():
    with tempfile.TemporaryDirectory() as tmpdir:
        backend = LocalStorageBackend(base_path=Path(tmpdir))
        backend.save("base-1", "doc-1", "test.pdf", b"data")
        path = backend.get_path("base-1", "doc-1", "test.pdf")
        assert path is not None
        assert path.read_bytes() == b"data"


def test_get_path_missing():
    with tempfile.TemporaryDirectory() as tmpdir:
        backend = LocalStorageBackend(base_path=Path(tmpdir))
        path = backend.get_path("base-1", "doc-1", "missing.pdf")
        assert path is None
