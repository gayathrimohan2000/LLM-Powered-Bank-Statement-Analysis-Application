"""Field encryption, keyed fingerprints and masking for sensitive identifiers."""
import hashlib
import hmac
import re
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
MASK_CHARS = re.compile(r"[Xx*•#]")


@lru_cache
def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key.encode())


def encrypt(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def fingerprint(kind: str, workspace_id, value: str) -> str:
    key = get_settings().fingerprint_key.encode()
    msg = f"{kind}:{workspace_id}:{value}".encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def global_hash(*parts: str) -> str:
    """Keyed hash for non-workspace keys (transaction fingerprints, cache keys)."""
    key = get_settings().fingerprint_key.encode()
    return hmac.new(key, "|".join(parts).encode(), hashlib.sha256).hexdigest()


def normalize_account_number(value: str | None) -> str | None:
    if not value:
        return None
    v = re.sub(r"[\s\-./]", "", str(value)).upper()
    return v or None


def is_masked_account(value: str | None) -> bool:
    """A masked or too-short number is never a complete identifier."""
    v = normalize_account_number(value)
    if not v:
        return True
    if MASK_CHARS.search(v):
        return True
    digits = re.sub(r"\D", "", v)
    return len(digits) < 6


def account_last4(value: str | None) -> str | None:
    v = normalize_account_number(value)
    if not v:
        return None
    digits = re.sub(r"\D", "", v)
    return digits[-4:] if len(digits) >= 4 else None


def normalize_pan(value: str | None) -> str | None:
    if not value:
        return None
    v = re.sub(r"\s", "", str(value)).upper()
    return v if PAN_RE.match(v) else None


def normalize_ifsc(value: str | None) -> str | None:
    if not value:
        return None
    v = re.sub(r"\s", "", str(value)).upper()
    return v if IFSC_RE.match(v) else None


def mask(value: str | None, visible: int = 4) -> str | None:
    if not value:
        return None
    v = str(value)
    if len(v) <= visible:
        return "X" * len(v)
    return "X" * (len(v) - visible) + v[-visible:]


def mask_pan(pan: str | None) -> str | None:
    if not pan:
        return None
    return pan[:2] + "XXXXX" + pan[-3:] if len(pan) == 10 else mask(pan)


_LONG_DIGITS = re.compile(r"\d{6,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PAN_INLINE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")


def redact_for_llm(text: str) -> str:
    """Remove identifiers that the LLM does not need for categorisation."""
    text = _EMAIL.sub("[email]", text)
    text = _PAN_INLINE.sub("[pan]", text)
    return _LONG_DIGITS.sub(lambda m: "#" * 4 + m.group(0)[-2:], text)
