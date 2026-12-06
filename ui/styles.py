"""Look and feel for the Streamlit UI: one stylesheet plus small HTML helpers.

The CSS is a fixed string (no user data). Anything user-supplied that ends up inside HTML
(emails, company names, file names) goes through `esc()` first, so a name like
`<script>` is shown as text, never run.
"""
import html

import streamlit as st

CSS = """
<style>
:root { --primary:#4F46E5; --accent:#7C3AED; --ink:#0F172A; --muted:#64748B;
        --line:#E2E8F0; --card:#FFFFFF; }

/* page frame */
.block-container { max-width: 1100px; padding-top: 2.2rem; padding-bottom: 4rem; }
#MainMenu, footer, .stAppDeployButton { display: none !important; }
header[data-testid="stHeader"] { background: transparent; }

/* brand */
.brand { display:flex; align-items:center; gap:.6rem; font-weight:800; font-size:1.35rem;
         color:var(--ink); letter-spacing:-.02em; }
.brand-logo { width:34px; height:34px; border-radius:10px; display:grid; place-items:center;
              background:linear-gradient(135deg,var(--primary),var(--accent)); color:#fff;
              font-size:1.05rem; box-shadow:0 4px 12px rgba(79,70,229,.35); }

/* login hero */
.hero { background:linear-gradient(135deg,#4F46E5 0%,#7C3AED 100%); color:#fff;
        border-radius:20px; padding:2.4rem 2.2rem; min-height:430px;
        box-shadow:0 20px 40px rgba(79,70,229,.25); }
.hero h1 { color:#fff; font-size:2.1rem; line-height:1.15; margin:.9rem 0 .6rem;
           letter-spacing:-.03em; padding:0; }
.hero p { color:rgba(255,255,255,.88); font-size:1.02rem; margin:0 0 1.4rem; }
.hero .brand { color:#fff; }
.hero .brand-logo { background:rgba(255,255,255,.2); box-shadow:none; }
.hero ul { list-style:none; padding:0; margin:0; }
.hero li { display:flex; gap:.7rem; align-items:flex-start; margin:.85rem 0;
           color:rgba(255,255,255,.95); font-size:.97rem; }
.hero li span.ic { background:rgba(255,255,255,.18); border-radius:8px; padding:.15rem .45rem; }

/* pills and avatars */
.pill { display:inline-block; padding:.12rem .6rem; border-radius:999px; font-size:.74rem;
        font-weight:700; letter-spacing:.02em; }
.pill-admin { background:#EDE9FE; color:#5B21B6; }
.pill-member { background:#F1F5F9; color:#475569; }
.pill-ready { background:#DCFCE7; color:#166534; }
.pill-processing { background:#FEF3C7; color:#92400E; }
.pill-failed { background:#FEE2E2; color:#991B1B; }
.avatar { width:36px; height:36px; border-radius:50%; display:inline-grid; place-items:center;
          background:linear-gradient(135deg,var(--primary),var(--accent)); color:#fff;
          font-weight:700; font-size:.85rem; flex:none; }
.who { display:flex; align-items:center; gap:.65rem; margin:.4rem 0 .9rem; }
.who .mail { font-weight:600; color:var(--ink); font-size:.9rem; word-break:break-all; }

/* page header */
.page-title { display:flex; align-items:center; gap:.8rem; margin-bottom:.4rem; }
.page-title h2 { margin:0; padding:0; font-size:1.8rem; letter-spacing:-.02em; }

/* rows (documents, users) */
.row { display:flex; align-items:center; gap:.9rem; background:var(--card);
       border:1px solid var(--line); border-radius:12px; padding:.7rem 1rem; margin:.45rem 0; }
.row .grow { flex:1; min-width:0; }
.row .name { font-weight:600; color:var(--ink); overflow:hidden; text-overflow:ellipsis;
             white-space:nowrap; }
.row .sub { color:var(--muted); font-size:.8rem; }

/* empty state */
.empty { text-align:center; padding:2.6rem 1rem 1rem; }
.empty .icon { font-size:2.4rem; }
.empty h3 { margin:.5rem 0 .3rem; letter-spacing:-.02em; }
.empty p { color:var(--muted); margin:0 0 1rem; }

/* streamlit widgets */
div[data-testid="stMetric"] { background:var(--card); border:1px solid var(--line);
        border-radius:12px; padding:.8rem 1rem; }
div[data-testid="stMetricLabel"] { color:var(--muted); }
button[kind="primary"], button[kind="secondary"] { border-radius:10px; font-weight:600; }
div[data-testid="stChatMessage"] { border-radius:14px; border:1px solid var(--line);
        background:var(--card); padding:.9rem 1rem; }
button[role="tab"] { font-weight:600; }
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius:16px; }
section[data-testid="stSidebar"] { border-right:1px solid var(--line); }
</style>
"""


def esc(value: object) -> str:
    """HTML-escape anything that came from a user or the database."""
    return html.escape(str(value), quote=True)


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def brand() -> str:
    return '<div class="brand"><div class="brand-logo">📄</div>TenantDocs</div>'


def pill(text: str, kind: str) -> str:
    """kind: admin | member | ready | processing | failed (anything else renders neutral)."""
    safe_kind = kind if kind in {"admin", "member", "ready", "processing", "failed"} else "member"
    return f'<span class="pill pill-{safe_kind}">{esc(text)}</span>'


def initials(email: str) -> str:
    name = email.split("@")[0]
    parts = [p for p in name.replace(".", " ").replace("_", " ").replace("-", " ").split() if p]
    letters = "".join(p[0] for p in parts[:2]) or name[:1] or "?"
    return letters.upper()


def avatar(email: str) -> str:
    return f'<div class="avatar">{esc(initials(email))}</div>'


def user_chip(email: str, role: str | None = None) -> str:
    badge = f"<div>{pill(role, role)}</div>" if role else ""
    return (f'<div class="who">{avatar(email)}<div><div class="mail">{esc(email)}</div>'
            f"{badge}</div></div>")


def row(title: str, sub: str = "", left: str = "", right: str = "") -> str:
    """A card row. `left`/`right` must already be safe HTML (avatar(), pill()...)."""
    sub_html = f'<div class="sub">{esc(sub)}</div>' if sub else ""
    return (f'<div class="row">{left}<div class="grow"><div class="name">{esc(title)}</div>'
            f"{sub_html}</div>{right}</div>")
