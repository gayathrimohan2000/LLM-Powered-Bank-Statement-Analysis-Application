from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_access_token(user_id: str, version: int = 0) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": user_id, "ver": version, "iat": now, "exp": now + timedelta(minutes=s.access_token_expire_minutes)}
    return jwt.encode(payload, s.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> tuple[str, int] | None:
    """(user id, token version), or None for an invalid, expired or malformed token."""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM], options={"require": ["sub", "exp", "iat"]})
    except jwt.PyJWTError:
        return None
    ver = payload.get("ver", 0)
    if not isinstance(payload.get("sub"), str) or not isinstance(ver, int):
        return None
    return payload["sub"], ver


def token_for(user) -> str:
    return create_access_token(str(user.user_id), user.token_version or 0)
