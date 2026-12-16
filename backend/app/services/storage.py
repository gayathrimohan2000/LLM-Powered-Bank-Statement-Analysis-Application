"""Uploaded files are stored encrypted at rest (Fernet) under a non-guessable path."""
import os
import uuid
from pathlib import Path

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key.encode())


def save(workspace_id: uuid.UUID, file_id: uuid.UUID, data: bytes) -> str:
    base = Path(get_settings().storage_dir) / str(workspace_id)
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{file_id}.enc"
    path.write_bytes(_fernet().encrypt(data))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return str(path.relative_to(get_settings().storage_dir))


def read(relative_path: str) -> bytes:
    root = Path(get_settings().storage_dir).resolve()
    path = (root / relative_path).resolve()
    if root not in path.parents:
        raise PermissionError("Invalid storage path")
    return _fernet().decrypt(path.read_bytes())


def delete(relative_path: str) -> None:
    root = Path(get_settings().storage_dir).resolve()
    path = (root / relative_path).resolve()
    if root in path.parents and path.exists():
        path.unlink()
