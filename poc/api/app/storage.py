"""Evidence storage.

LocalEncryptedStorage keeps files on the server's disk, encrypted with Fernet.
A SharePointStorage (Microsoft Graph) adapter can implement the same three methods later.
"""

import re
from pathlib import Path
from typing import Protocol

from cryptography.fernet import Fernet

_KEY_RE = re.compile(r"^[a-f0-9-]{36}/[a-f0-9-]{36}\.jpg$")


class EvidenceStorage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalEncryptedStorage:
    def __init__(self, root: str, fernet_key: str):
        if not fernet_key:
            raise RuntimeError("EVIDENCE_KEY is not set (see .env.example)")
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._fernet = Fernet(fernet_key.encode())

    def _path(self, key: str) -> Path:
        if not _KEY_RE.match(key):
            raise ValueError(f"Invalid storage key: {key!r}")
        return self.root / key

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self._fernet.encrypt(data))

    def get(self, key: str) -> bytes:
        return self._fernet.decrypt(self._path(key).read_bytes())

    def delete(self, key: str) -> None:
        path = self._path(key)
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()  # remove the session folder once empty
        except OSError:
            pass


class FieldCipher:
    """Encrypts the extracted-fields JSON stored in the database."""

    def __init__(self, fernet_key: str):
        self._fernet = Fernet(fernet_key.encode())

    def encrypt(self, text: str) -> bytes:
        return self._fernet.encrypt(text.encode("utf-8"))

    def decrypt(self, blob: bytes) -> str:
        return self._fernet.decrypt(blob).decode("utf-8")
