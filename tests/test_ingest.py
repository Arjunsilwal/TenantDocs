import pytest
from sqlalchemy import text

from app.config import settings
from app.db import OwnerSessionLocal
from app.rag.chunking import chunk_pages
from app.rag.loaders import Page


def make_pdf(pages: list[str]) -> bytes:
    """A minimal valid PDF with one line of text per page."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")
    font_id = 3 + 2 * len(pages)
    for i, line in enumerate(pages):
        stream = f"BT /F1 12 Tf 50 700 Td ({line}) Tj ET"
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        )
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode()


def upload(world, who, project, name, data, content_type="application/octet-stream"):
    return world.client.post(
        f"/projects/{world.ids[project]}/documents",
        files={"file": (name, data, content_type)},
        headers=world.headers(who),
    )


def chunks_of(doc_id):
    with OwnerSessionLocal() as db:
        return db.execute(
            text("SELECT project_id, page, section, text FROM chunks "
                 "WHERE document_id = :d ORDER BY chunk_index"), {"d": doc_id}).all()


# ---- upload, status, chunk tagging ----

def test_txt_upload_goes_to_ready_and_chunks_carry_project_id(world):
    r = upload(world, "alice", "Acme", "handbook.txt", b"Employees get 25 days of paid time off.")
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "processing" and body["filename"] == "handbook.txt"
    # TestClient runs background tasks before returning; poll like a real client would.
    doc = world.client.get(f"/projects/{world.ids['Acme']}/documents/{body['id']}",
                           headers=world.headers("alice")).json()
    assert doc["status"] == "ready" and doc["num_chunks"] >= 1 and doc["error"] is None
    rows = chunks_of(body["id"])
    assert len(rows) == doc["num_chunks"]
    assert {r.project_id for r in rows} == {world.ids["Acme"]}


def test_pdf_chunks_know_their_page(world):
    r = upload(world, "alice", "Acme", "policy.pdf",
               make_pdf(["Page one says hello", "Page two says goodbye"]))
    rows = chunks_of(r.json()["id"])
    assert [(row.page, row.text) for row in rows] == [
        (1, "Page one says hello"), (2, "Page two says goodbye")]


def test_markdown_chunks_keep_heading_path():
    md = (
        "# Leave\n\nIntro text.\n\n## Paid Time Off\n\n25 days per year.\n\n"
        "# Remote\n\nUp to 3 days."
    )
    chunks = chunk_pages([Page(None, md)])
    assert [(c.section, c.text) for c in chunks] == [
        ("Leave", "Intro text."),
        ("Leave > Paid Time Off", "25 days per year."),
        ("Remote", "Up to 3 days."),
    ]


def test_long_text_is_split_with_overlap():
    para = ". ".join(f"Sentence number {i} about leave policy" for i in range(120))
    chunks = chunk_pages([Page(None, para)], max_chars=500, overlap=80)
    assert len(chunks) > 3
    assert all(len(c.text) <= 500 + 80 for c in chunks)
    assert chunks[1].text[:40] in chunks[0].text  # overlap carried the tail forward


def test_unreadable_file_ends_failed_with_error(world):
    r = upload(world, "alice", "Acme", "empty.txt", b"   \n  ")
    doc = world.client.get(f"/projects/{world.ids['Acme']}/documents/{r.json()['id']}",
                           headers=world.headers("alice")).json()
    assert doc["status"] == "failed" and "No extractable text" in doc["error"]
    assert chunks_of(doc["id"]) == []


def test_corrupt_pdf_ends_failed(world):
    r = upload(world, "alice", "Acme", "bad.pdf", b"this is not a pdf")
    doc = world.client.get(f"/projects/{world.ids['Acme']}/documents/{r.json()['id']}",
                           headers=world.headers("alice")).json()
    assert doc["status"] == "failed"


# ---- limits ----

@pytest.mark.parametrize("name", ["virus.exe", "notes", "page.html", "archive.pdf.zip"])
def test_bad_file_types_are_415(world, name):
    assert upload(world, "alice", "Acme", name, b"x").status_code == 415


def test_oversized_file_is_413(world, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_bytes", 1024)
    assert upload(world, "alice", "Acme", "big.txt", b"a" * 1025).status_code == 413
    assert upload(world, "alice", "Acme", "ok.txt", b"a" * 1024).status_code == 202


# ---- storage safety ----

def test_hostile_filename_never_touches_the_path(world, tmp_storage):
    r = upload(world, "alice", "Acme", "../../etc/passwd.txt", b"harmless text")
    assert r.status_code == 202
    assert r.json()["filename"] == "passwd.txt"
    pid, did = world.ids["Acme"], r.json()["id"]
    assert (tmp_storage / str(pid) / str(did)).read_bytes() == b"harmless text"
    assert [p.name for p in (tmp_storage / str(pid)).iterdir()] == [str(did)]


# ---- permissions ----

def test_only_project_admin_can_manage_documents(world):
    base = f"/projects/{world.ids['Acme']}/documents"
    for who, expected in (("bob", 403), ("gina", 403), ("carol", 403), ("root", 403)):
        h = world.headers(who)
        assert upload(world, who, "Acme", "a.txt", b"hello").status_code == expected
        assert world.client.get(base, headers=h).status_code == expected
        assert world.client.delete(f"{base}/1", headers=h).status_code == expected
    assert world.client.get(base).status_code == 401


# ---- IDOR and listing ----

def test_delete_other_projects_document_through_my_url_is_404(world):
    globex_doc = upload(world, "gina", "Globex", "secret.txt", b"Project Falcon is March 14").json()
    r = world.client.delete(f"/projects/{world.ids['Acme']}/documents/{globex_doc['id']}",
                            headers=world.headers("alice"))
    assert r.status_code == 404
    still = world.client.get(f"/projects/{world.ids['Globex']}/documents/{globex_doc['id']}",
                             headers=world.headers("gina"))
    assert still.status_code == 200 and still.json()["status"] == "ready"
    # and reading it through Acme's URL is 404 too
    assert world.client.get(f"/projects/{world.ids['Acme']}/documents/{globex_doc['id']}",
                            headers=world.headers("alice")).status_code == 404


def test_list_shows_only_this_projects_documents(world):
    upload(world, "alice", "Acme", "a.txt", b"acme text")
    upload(world, "gina", "Globex", "g.txt", b"globex text")
    names = lambda who, proj: [d["filename"] for d in world.client.get(  # noqa: E731
        f"/projects/{world.ids[proj]}/documents", headers=world.headers(who)).json()]
    assert names("alice", "Acme") == ["a.txt"]
    assert names("gina", "Globex") == ["g.txt"]


# ---- delete ----

def test_delete_removes_file_document_and_chunks(world, tmp_storage):
    doc = upload(world, "alice", "Acme", "gone.txt", b"to be deleted").json()
    pid = world.ids["Acme"]
    assert (tmp_storage / str(pid) / str(doc["id"])).exists() and chunks_of(doc["id"])
    r = world.client.delete(f"/projects/{pid}/documents/{doc['id']}",
                            headers=world.headers("alice"))
    assert r.status_code == 204
    assert not (tmp_storage / str(pid) / str(doc["id"])).exists()
    assert chunks_of(doc["id"]) == []
    assert world.client.get(f"/projects/{pid}/documents/{doc['id']}",
                            headers=world.headers("alice")).status_code == 404


def test_ingest_job_for_deleted_document_is_a_noop(world):
    from app.rag.ingest import ingest_document

    ingest_document(world.ids["Acme"], 424242)  # must not raise
