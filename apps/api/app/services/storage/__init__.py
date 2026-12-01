"""Where uploaded files are kept. Callers use `get_storage()` and the `Storage` interface only, so another backend
(an S3-compatible bucket, for example) can be added later without changing them.

The local backend keeps files in a private folder (HK_MEDIA_ROOT) outside the web root; they are only ever served
through the API, which checks who may see them."""

import os
import secrets
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class Storage(Protocol):
    def new_key(self) -> str: ...
    def put(self, key: str, data: bytes) -> None: ...
    def path(self, key: str) -> Path: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def new_key(self) -> str:
        token = secrets.token_hex(16)
        return f"{token[:2]}/{token}"

    def path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("storage key outside the media folder")
        return p

    def put(self, key: str, data: bytes) -> None:
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".up-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.chmod(tmp, 0o640)
            os.replace(tmp, p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def exists(self, key: str) -> bool:
        return self.path(key).is_file()

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "local":
        return LocalStorage(s.media_root)
    raise RuntimeError(f"Unknown HK_STORAGE_BACKEND {s.storage_backend!r}")
