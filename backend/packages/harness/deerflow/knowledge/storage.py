"""File storage backends for knowledge base documents."""

from __future__ import annotations

import abc
from pathlib import Path


class StorageBackend(abc.ABC):
    """Abstract file storage backend. Swap for OSS/S3 later."""

    @abc.abstractmethod
    def save(self, base_id: str, doc_id: str, filename: str, data: bytes) -> Path:
        ...

    @abc.abstractmethod
    def delete(self, base_id: str, doc_id: str, filename: str) -> None:
        ...

    @abc.abstractmethod
    def get_path(self, base_id: str, doc_id: str, filename: str) -> Path | None:
        ...


class LocalStorageBackend(StorageBackend):
    """Store files on local disk."""

    def __init__(self, base_path: Path | None = None):
        if base_path is None:
            base_path = Path("backend/.deer-flow/knowledge")
        self._base = base_path

    def _file_path(self, base_id: str, doc_id: str, filename: str) -> Path:
        return self._base / base_id / doc_id / filename

    def save(self, base_id: str, doc_id: str, filename: str, data: bytes) -> Path:
        path = self._file_path(base_id, doc_id, filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def delete(self, base_id: str, doc_id: str, filename: str) -> None:
        path = self._file_path(base_id, doc_id, filename)
        if path.exists():
            path.unlink()

    def get_path(self, base_id: str, doc_id: str, filename: str) -> Path | None:
        path = self._file_path(base_id, doc_id, filename)
        return path if path.exists() else None
