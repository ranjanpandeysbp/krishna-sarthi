"""Sign-in by mobile number. The password is the number reversed, so this identifies visitors but does not protect them."""
import hashlib
import hmac
import re
import time

COOKIE = "session"
MAX_AGE = 30 * 24 * 3600


def clean_mobile(raw: str) -> str | None:
    """A 10-digit Indian mobile number, with or without +91 or 0 in front."""
    m = re.fullmatch(r"(?:\+?91|0)?([6-9][0-9]{9})", re.sub(r"[\s()-]", "", raw))
    return m[1] if m else None


def password_ok(mobile: str, password: str) -> bool:
    return password.strip() == mobile[::-1]


def _sign(value: str, key: bytes) -> str:
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def make_session(mobile: str, key: bytes) -> str:
    value = f"{mobile}.{int(time.time()) + MAX_AGE}"
    return f"{value}.{_sign(value, key)}"


def read_session(cookie: str | None, key: bytes) -> str | None:
    """The signed-in mobile number, or None if the cookie is missing, altered or expired."""
    value, _, signature = (cookie or "").rpartition(".")
    if not value or not hmac.compare_digest(signature.encode(), _sign(value, key).encode()):
        return None
    mobile, _, expires = value.partition(".")
    return mobile if int(expires) > time.time() else None
