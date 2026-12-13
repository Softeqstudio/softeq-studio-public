from app.security import (
    csv_safe, hash_password, lockout_remaining, new_csrf_token, password_problems,
    safe_next, tokens_match, verify_password,
)
from app.utils import clean, fmt_ugx, paragraphs, slugify, to_int


def test_password_hash_roundtrip_and_salting():
    h1, h2 = hash_password("Correct-Horse-9"), hash_password("Correct-Horse-9")
    assert h1 != h2  # unique salt
    assert h1.startswith("scrypt$")
    assert verify_password("Correct-Horse-9", h1)
    assert not verify_password("wrong", h1)
    assert not verify_password("x", "not-a-hash")


def test_password_policy():
    assert password_problems("short1")
    assert password_problems("onlyletterslong")
    assert password_problems("password123")
    assert password_problems("Sturdy-Pass-42") == []


def test_csrf_tokens():
    a, b = new_csrf_token(), new_csrf_token()
    assert a != b and len(a) >= 32
    assert tokens_match(a, a)
    assert not tokens_match(a, b)
    assert not tokens_match("", "")
    assert not tokens_match(a, "")


def test_login_lockout_window():
    now = 10_000.0
    assert lockout_remaining([], now, 5, 900) == 0
    assert lockout_remaining([now - i for i in range(4)], now, 5, 900) == 0
    locked = lockout_remaining([now - i for i in range(5)], now, 5, 900)
    assert 800 < locked <= 901
    # old failures expire
    assert lockout_remaining([now - 2000 - i for i in range(10)], now, 5, 900) == 0


def test_safe_next_blocks_open_redirects():
    assert safe_next("/admin/portfolio") == "/admin/portfolio"
    for bad in ["https://evil.com", "//evil.com", "/other", "", "/admin\\evil", "/admin/x://y"]:
        assert safe_next(bad) == "/admin"


def test_csv_injection_is_neutralised():
    assert csv_safe("=HYPERLINK(\"x\")").startswith("'")
    assert csv_safe("+1") .startswith("'")
    assert csv_safe("@sum").startswith("'")
    assert csv_safe("normal") == "normal"
    assert csv_safe(None) == ""


def test_utils():
    assert slugify("Hello, Wörld & Co!") == "hello-world-co"
    assert slugify("!!!") == "item"
    assert to_int("1,000") == 1000 and to_int("abc") is None
    assert fmt_ugx(100000) == "UGX 100,000" and fmt_ugx(None) == ""
    assert clean("  a   b  ", 10) == "a b"
    html = str(paragraphs("one\ntwo\n\n<script>x</script>"))
    assert "<br>" in html and "<script>" not in html and "&lt;script&gt;" in html
