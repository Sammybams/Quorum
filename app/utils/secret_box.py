"""Encrypt third-party credentials (e.g. a workspace's Fireflies API key) before storing them.

The key is derived from APP_SECRET, so rotating APP_SECRET makes stored credentials unreadable;
affected workspaces simply reconnect the integration.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from ..security import APP_SECRET

_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"quorum-integration-secrets:{APP_SECRET}".encode()).digest()))


def encrypt_secret(value: str) -> str:
    return _fernet.encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet.decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None
