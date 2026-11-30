"""Seed the demo: a super admin, two tenants (Acme, Globex) each with an admin and a user,
and sample documents.

    python scripts/seed.py

Safe to run again: anything that already exists is skipped. Everything except the first
super admin goes through the real API, so seeding exercises the same rules as production.
Environment: API_URL (default http://localhost:8000), SEED_PASSWORD (demo password for all
seeded accounts; for local demos only).
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import Project, User  # noqa: E402
from app.security import hash_password  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = os.environ.get("SEED_PASSWORD", "demo-password-1")
SUPERADMIN = "root@tenantdocs.dev"
TENANTS = {
    "Acme": {"dir": "acme", "admin": "alice@acme.dev", "member": "bob@acme.dev"},
    "Globex": {"dir": "globex", "admin": "gina@globex.dev", "member": "gus@globex.dev"},
}


def ensure_superadmin() -> None:
    """The one thing the API cannot do for itself: create the first super admin."""
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == SUPERADMIN)) is None:
            db.add(User(email=SUPERADMIN, password_hash=hash_password(PASSWORD),
                        is_superadmin=True))
            db.commit()


def project_id(name: str) -> int:
    with SessionLocal() as db:
        return db.scalar(select(Project.id).where(Project.name == name))


def login(client: httpx.Client, email: str) -> dict[str, str]:
    r = client.post("/auth/login", data={"username": email, "password": PASSWORD})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _ok(response: httpx.Response, *allowed: int) -> None:
    if response.status_code not in allowed:
        raise SystemExit(f"{response.request.method} {response.request.url} -> "
                         f"{response.status_code}: {response.text}")


def seed(client: httpx.Client, sample_dir: Path = ROOT / "sample_data",
         wait_seconds: int = 300, log=print) -> dict[str, int]:
    ensure_superadmin()
    root = login(client, SUPERADMIN)
    ids: dict[str, int] = {}

    for name, t in TENANTS.items():
        _ok(client.post("/admin/projects", json={"name": name}, headers=root), 201, 409)
        ids[name] = project_id(name)
        log(f"project {name} (id {ids[name]})")
        for role in ("admin", "member"):
            email = t[role]
            _ok(client.post("/admin/users", json={"email": email, "password": PASSWORD},
                            headers=root), 201, 409)
            # 409 = already a member; only a super admin may grant the admin role.
            _ok(client.post(f"/projects/{ids[name]}/members",
                            json={"email": email, "role": role}, headers=root), 201, 409)
            log(f"  {role:<6} {email}")

    for name, t in TENANTS.items():
        admin = login(client, t["admin"])
        existing = {d["filename"] for d in client.get(
            f"/projects/{ids[name]}/documents", headers=admin).json()}
        for path in sorted((sample_dir / t["dir"]).iterdir()):
            if path.name in existing:
                log(f"  {name}/{path.name} already uploaded")
                continue
            _ok(client.post(f"/projects/{ids[name]}/documents",
                            files={"file": (path.name, path.read_bytes())}, headers=admin), 202)
            log(f"  uploaded {name}/{path.name}")

    deadline = time.time() + wait_seconds  # the first run downloads the embedding model
    for name, t in TENANTS.items():
        admin = login(client, t["admin"])
        while True:
            docs = client.get(f"/projects/{ids[name]}/documents", headers=admin).json()
            if all(d["status"] != "processing" for d in docs) or time.time() > deadline:
                break
            time.sleep(2)
        log(f"{name}: " + ", ".join(f"{d['filename']}={d['status']}" for d in docs))
    return ids


if __name__ == "__main__":
    api = httpx.Client(base_url=os.environ.get("API_URL", "http://localhost:8000"), timeout=60)
    seed(api)
    print(f"\nDone. Log in with any seeded email and password '{PASSWORD}':")
    print(f"  super admin {SUPERADMIN}; " + "; ".join(
        f"{n}: {t['admin']} (admin), {t['member']} (user)" for n, t in TENANTS.items()))
