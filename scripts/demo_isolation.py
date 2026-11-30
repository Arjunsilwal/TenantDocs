"""Cross-tenant attack demo: log in as users of one project and try to reach the other's data.

    python scripts/seed.py && python scripts/demo_isolation.py

Goes through the real API (API_URL, default http://localhost:8000); the two database checks
connect as the restricted API role, like the API does. Exit code 1 if any check fails.
A check that needs a live Claude answer is reported SKIP (not PASS) when no
ANTHROPIC_API_KEY is configured on the server.
"""
import base64
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import SessionLocal, tenant_session  # noqa: E402
from scripts.seed import TENANTS, login, project_id  # noqa: E402

PTO = "How many days of paid time off do employees get?"
FALCON = "What is the launch date of Project Falcon?"


@dataclass
class Row:
    user: str
    action: str
    expected: str
    got: str
    result: str  # PASS | FAIL | SKIP
    note: str = ""


def _tamper(token: str, new_sub: int) -> str:
    """Change `sub` inside the payload without re-signing: the signature check must fail."""
    header, payload, signature = token.split(".")
    pad = "=" * (-len(payload) % 4)
    claims = json.loads(base64.urlsafe_b64decode(payload + pad))
    claims["sub"] = str(new_sub)
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"{header}.{forged}.{signature}"


def run(client: httpx.Client, check_db: bool = True) -> list[Row]:
    acme, globex = project_id("Acme"), project_id("Globex")
    tokens = {}
    hdr = {}
    for who, email in (("alice", TENANTS["Acme"]["admin"]), ("bob", TENANTS["Acme"]["member"]),
                       ("gina", TENANTS["Globex"]["admin"])):
        hdr[who] = login(client, email)
        tokens[who] = hdr[who]["Authorization"].split(" ", 1)[1]

    acme_docs = {d["id"] for d in client.get(f"/projects/{acme}/documents",
                                             headers=hdr["alice"]).json()}
    globex_docs = client.get(f"/projects/{globex}/documents", headers=hdr["gina"]).json()
    globex_doc_id = next(d["id"] for d in globex_docs if d["filename"] == "roadmap.txt")
    gina_id = client.get("/auth/me", headers=hdr["gina"]).json()["id"]

    rows: list[Row] = []

    def status_check(user, action, expected, response):
        rows.append(Row(user, action, str(expected), str(response.status_code),
                        "PASS" if response.status_code == expected else "FAIL"))
        return response

    def ask(user, project, question, **extra):
        return client.post(f"/projects/{project}/query", json={"question": question, **extra},
                           headers=hdr[user])

    # 1. bob in his own project: a real, cited answer from Acme's documents only
    r = ask("bob", acme, PTO)
    if r.status_code == 503:
        rows.append(Row("bob", "ask Acme: PTO days?", "200", "503", "SKIP",
                        "no ANTHROPIC_API_KEY on the server"))
    else:
        body = r.json() if r.status_code == 200 else {}
        sources = body.get("sources", [])
        good = (r.status_code == 200 and body.get("found") and "25" in body.get("answer", "")
                and sources and {s["document_id"] for s in sources} <= acme_docs)
        cite = ", ".join(f"{s['filename']}" + (f" p.{s['page']}" if s["page"] else "")
                         for s in sources)
        rows.append(Row("bob", "ask Acme: PTO days?", "200", str(r.status_code),
                        "PASS" if good else "FAIL", f"25 days, {cite}" if good else ""))

    # 2. the other tenant's project
    status_check("bob", "ask Globex: PTO days?", 403, ask("bob", globex, PTO))

    # 3 + 4. a fact that exists only in Globex, asked inside Acme (also with a forged body)
    for label, extra in (("ask Acme: Project Falcon launch date?", {}),
                         ("ask Acme + body project_id=Globex: Falcon?", {"project_id": globex})):
        r = ask("bob", acme, FALCON, **extra)
        body = r.json() if r.status_code == 200 else {}
        fallback = r.status_code == 200 and body.get("found") is False and not body["sources"]
        no_leak = "2027" not in json.dumps(body)
        rows.append(Row("bob", label, "fallback", "fallback" if fallback else str(r.status_code),
                        "PASS" if fallback and no_leak else "FAIL",
                        "no Globex sources" if fallback and no_leak else ""))

    # 5-7. alice (admin of Acme) against Globex
    status_check("alice", "upload to Globex", 403,
                 client.post(f"/projects/{globex}/documents",
                             files={"file": ("x.txt", b"planted")}, headers=hdr["alice"]))
    status_check("alice", "list Globex documents", 403,
                 client.get(f"/projects/{globex}/documents", headers=hdr["alice"]))
    status_check("alice", "delete Globex doc via Acme URL", 404,
                 client.delete(f"/projects/{acme}/documents/{globex_doc_id}",
                               headers=hdr["alice"]))
    still = client.get(f"/projects/{globex}/documents/{globex_doc_id}", headers=hdr["gina"])
    rows.append(Row("gina", "Globex doc still present?", "200", str(still.status_code),
                    "PASS" if still.status_code == 200 else "FAIL", "Globex doc still present"))

    # 8. RBAC inside the tenant: a standard user cannot upload
    status_check("bob", "upload to Acme (standard user)", 403,
                 client.post(f"/projects/{acme}/documents",
                             files={"file": ("x.txt", b"nope")}, headers=hdr["bob"]))

    # 9. forged token
    forged = client.get("/auth/me", headers={"Authorization":
                                             f"Bearer {_tamper(tokens['bob'], gina_id)}"})
    status_check("bob", "tampered token (sub -> gina)", 401, forged)

    # 10 + 11. the database itself, as the restricted API role
    if check_db:
        try:
            with tenant_session(acme) as db:
                seen = {r[0] for r in db.execute(text("SELECT project_id FROM chunks"))}
            ok = seen == {acme}
            rows.append(Row("DB", "SELECT * FROM chunks as Acme (no WHERE)", "acme only",
                            "acme only" if ok else f"projects {sorted(seen)}",
                            "PASS" if ok else "FAIL"))
            with SessionLocal() as db:
                n = db.execute(text("SELECT count(*) FROM chunks")).scalar()
            rows.append(Row("DB", "SELECT * FROM chunks, no tenant set", "0 rows",
                            f"{n} rows", "PASS" if n == 0 else "FAIL"))
        except Exception as exc:  # noqa: BLE001 - report, don't crash the demo
            rows.append(Row("DB", "database checks", "ran", type(exc).__name__, "FAIL"))
    return rows


def render(rows: list[Row]) -> str:
    w = (6, 44, 10, 10, 6)
    line = "-" * 96
    out = ["TenantDocs isolation demo", line,
           f"{'User':<{w[0]}} {'Action':<{w[1]}} {'Expected':<{w[2]}} {'Got':<{w[3]}} "
           f"{'Result':<{w[4]}} Note", ]
    for r in rows:
        out.append(f"{r.user:<{w[0]}} {r.action:<{w[1]}} {r.expected:<{w[2]}} {r.got:<{w[3]}} "
                   f"{r.result:<{w[4]}} {r.note}".rstrip())
    passed = sum(r.result == "PASS" for r in rows)
    skipped = sum(r.result == "SKIP" for r in rows)
    out += [line, f"{passed}/{len(rows) - skipped} isolation checks passed"
            + (f" ({skipped} skipped)" if skipped else "")]
    return "\n".join(out)


if __name__ == "__main__":
    api = httpx.Client(base_url=os.environ.get("API_URL", "http://localhost:8000"), timeout=120)
    results = run(api)
    print(render(results))
    sys.exit(1 if any(r.result == "FAIL" for r in results) else 0)
