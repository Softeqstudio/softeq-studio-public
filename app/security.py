"""Security primitives that need only the standard library.

Password hashing (scrypt), password policy, CSRF token helpers, login
lock-out arithmetic, safe redirect targets and CSV-injection protection.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
from typing import Iterable, List

_N, _R, _P = 2**14, 8, 1
_MAXMEM = 64 * 1024 * 1024


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32, maxmem=_MAXMEM
    )
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
            maxmem=_MAXMEM,
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


_dummy_hash = None


def dummy_hash() -> str:
    """A valid hash used to keep login timing similar for unknown usernames."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_urlsafe(16))
    return _dummy_hash


_COMMON = {
    "password", "password1", "password123", "1234567890", "qwertyuiop",
    "admin12345", "letmein123", "welcome123", "iloveyou123", "softeq123",
}


def password_problems(password: str) -> List[str]:
    problems = []
    if len(password) < 10:
        problems.append("Use at least 10 characters.")
    if not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        problems.append("Include both letters and numbers.")
    if password.lower() in _COMMON:
        problems.append("That password is too common.")
    return problems


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def tokens_match(expected: str, supplied: str) -> bool:
    if not expected or not supplied:
        return False
    return hmac.compare_digest(expected.encode(), supplied.encode())


def lockout_remaining(
    failure_times: Iterable[float], now: float, max_failures: int, window: int
) -> int:
    """Seconds until another login attempt is allowed (0 means allowed now)."""
    recent = sorted(t for t in failure_times if now - t < window)
    if len(recent) < max_failures:
        return 0
    pivot = recent[-max_failures]
    return max(0, int(pivot + window - now) + 1)


def safe_next(url: str, default: str = "/admin") -> str:
    """Only allow redirects to paths inside /admin."""
    if (
        not url
        or not url.startswith("/admin")
        or url.startswith("//")
        or "\\" in url
        or "://" in url
        or "\n" in url
        or "\r" in url
    ):
        return default
    return url


def csv_safe(value) -> str:
    """Neutralise spreadsheet formula injection in exported CSV cells."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text
