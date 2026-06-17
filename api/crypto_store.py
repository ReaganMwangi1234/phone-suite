"""Encrypted on-disk store for the external database connection string.

The connection config is written to `appinfo.log` encrypted with Fernet
(AES-128-CBC + HMAC). The key is derived from `APP_SECRET`, so the file alone
is not readable without that secret. Set a strong `APP_SECRET` in production.
"""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from core.config import settings

# Overridable in tests so we don't write a real appinfo.log in the repo.
APPINFO_PATH = Path("appinfo.log")


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.app_secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def save_appinfo(data: dict[str, Any]) -> None:
    token = _fernet().encrypt(json.dumps(data).encode("utf-8"))
    APPINFO_PATH.write_bytes(token)


def load_appinfo() -> dict[str, Any] | None:
    if not APPINFO_PATH.exists():
        return None
    try:
        decrypted = _fernet().decrypt(APPINFO_PATH.read_bytes())
        data = json.loads(decrypted.decode("utf-8"))
    except (InvalidToken, ValueError, OSError):
        return None
    return data if isinstance(data, dict) else None


def clear_appinfo() -> None:
    APPINFO_PATH.unlink(missing_ok=True)
