"""User-controlled text must never become live HTML in the UI."""
from ui import styles


def test_user_text_is_escaped_everywhere():
    evil = '<script>alert(1)</script>"><img src=x onerror=alert(2)>'
    for html_out in (
        styles.user_chip(evil + "@x.dev", "admin"),
        styles.row(evil, sub=evil, left=styles.avatar(evil + "@x.dev"),
                   right=styles.pill(evil, "admin")),
        styles.avatar(evil + "@x.dev"),
    ):
        assert "<script>" not in html_out and "<img" not in html_out
        assert "&lt;script&gt;" in html_out or "&lt;" in html_out


def test_pill_unknown_kind_falls_back_to_neutral_class():
    out = styles.pill("x", 'admin" onclick="bad')
    assert 'onclick' not in out.split(">")[0] and "pill-member" in out


def test_initials():
    assert styles.initials("alice@acme.dev") == "A"
    assert styles.initials("jane.doe@x.dev") == "JD"
    assert styles.initials("@weird") == "?"
