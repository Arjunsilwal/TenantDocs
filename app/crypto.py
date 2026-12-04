"""Encrypt company API keys at rest (Fernet = AES + integrity check).

The key comes from ENCRYPTION_KEY (a Fernet key). If unset, one is derived from SECRET_KEY so
local development works; in production set ENCRYPTION_KEY explicitly. Changing it makes
stored keys undecryptable (admins re-enter them), which is the safe failure.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


class KeyUnreadable(Exception):
    """A stored API key could not be decrypted (encryption key changed or data corrupt)."""


def _fernet() -> Fernet:
    key = settings.encryption_key
    if not key:
        digest = hashlib.sha256(settings.secret_key.encode()).digest()
        key = base64.urlsafe_b64encode(digest).decode()
    return Fernet(key.encode())


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise KeyUnreadable from exc


def key_hint(plain: str) -> str:
    """What the UI may show: only the last four characters."""
    return "…" + plain[-4:]
