"""Private file store for signatures and generated documents.

Files live under STORAGE_DIR (outside any web root) under random, unguessable keys such as
`signatures/3f9a.../sig.png`. The database holds the key and the SHA-256; clients never see
paths and every download goes through an authorised API route.
"""

import hashlib
import os
import re
import secrets
from pathlib import Path

_KEY_RE = re.compile(r"^(signatures|documents)/[0-9a-f]{32}/[a-z0-9_\-]+\.(png|pdf)$")


class StorageError(Exception):
    pass


class FileStorage:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def new_key(category: str, filename: str) -> str:
        key = f"{category}/{secrets.token_hex(16)}/{filename}"
        if not _KEY_RE.match(key):
            raise StorageError(f"invalid storage key {key!r}")
        return key

    def _path(self, key: str) -> Path:
        if not _KEY_RE.match(key):
            raise StorageError("invalid storage key")
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise StorageError("storage key escapes the storage root")
        return path

    def put(self, category: str, filename: str, data: bytes) -> tuple[str, str]:
        """Write bytes under a fresh random key. Returns (key, sha256)."""
        key = self.new_key(category, filename)
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=False)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
        return key, sha256_hex(data)

    def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise StorageError("stored file is missing") from exc

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        """Only used to undo a write whose database transaction failed."""
        path = self._path(key)
        try:
            path.unlink()
            path.parent.rmdir()
        except OSError:
            pass


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
