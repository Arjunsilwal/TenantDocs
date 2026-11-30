from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.config import settings

ALGORITHM = "HS256"
_password_hash = PasswordHash.recommended()  # Argon2
# Verified against when the email is unknown, so timing doesn't reveal which emails exist.
_DUMMY_HASH = _password_hash.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    return _password_hash.verify(password, stored_hash or _DUMMY_HASH) and stored_hash is not None


def create_access_token(user_id: int, expires_delta: timedelta | None = None) -> str:
    """The token says only who you are (sub). Roles are looked up in the DB per request."""
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    return jwt.encode({"sub": str(user_id), "exp": expire}, settings.secret_key, ALGORITHM)


def decode_access_token(token: str) -> int | None:
    """Return the user id, or None if the token is expired, tampered with or malformed."""
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
