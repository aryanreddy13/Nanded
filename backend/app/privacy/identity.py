"""Pseudonymous identities. Phone numbers are stored only as HMAC-SHA256 (spec 5.5)."""
import hashlib
import hmac
import re
import secrets

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def normalise_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value.translate(_DEVANAGARI_DIGITS))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):  # trunk prefix
        digits = digits[1:]
    return digits


def hmac_identity(value: str, secret: str) -> str:
    return hmac.new(secret.encode(), normalise_phone(value).encode(), hashlib.sha256).hexdigest()


def new_case_token() -> tuple[str, str]:
    """A random token for the citizen; only its SHA-256 is ever stored (Shield Mode)."""
    token = secrets.token_urlsafe(16)
    return token, hashlib.sha256(token.encode()).hexdigest()
