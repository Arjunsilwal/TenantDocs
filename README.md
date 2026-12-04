# TenantDocs

Multi-tenant RAG document Q&A. Several organizations (**projects**) share one application but
can never see each other's documents. Admins upload files; users ask questions and get
grounded, cited answers drawn only from their own project's documents.

Built with **FastAPI**, **PostgreSQL + pgvector** (row-level security), **Claude**, local
**fastembed** embeddings and a **Streamlit** client, run with Docker Compose.

> The security claim: cross-tenant access is blocked in five independent layers, and every
> layer is tested. See [docs/architecture.md](docs/architecture.md) for the diagram.

## Quick start

```bash
cp .env.example .env          # set SECRET_KEY, APP_DB_PASSWORD and ANTHROPIC_API_KEY
docker compose up --build     # db + api (runs migrations) + ui

# in another terminal (Python 3.12), from the repo root:
pip install -r requirements-dev.txt
python scripts/seed.py            # super admin, Acme + Globex, users, sample documents
python scripts/demo_isolation.py  # the cross-tenant attack demo
```

- API and interactive docs: http://localhost:8000/docs
- UI: http://localhost:8501. Use **Sign up as a company admin** to create your own company
  workspace; as its admin, open the **Users** tab to create logins for your people (they can
  log in straight away) the **Documents** tab to upload your company's knowledge, and **Settings** to pick the Claude
  model that answers your company's questions. By default your company uses the platform's
  Claude; to use your own OpenAI, Gemini or Anthropic account instead, choose "My own API key",
  paste the key and click Save.
- Seeded logins (password `demo-password-1`, local demos only): `alice@acme.dev` (Acme
  admin), `bob@acme.dev` (Acme user), `gina@globex.dev` (Globex admin), `gus@globex.dev`
  (Globex user), `root@tenantdocs.dev` (super admin).

The first upload downloads the embedding model (about 130 MB). Without an
`ANTHROPIC_API_KEY` everything works except answers that need Claude (they return 503); the
"not in the documents" fallback never calls the LLM.

## The demo

Real output against the seeded data (with a Claude key configured):

```
TenantDocs isolation demo
------------------------------------------------------------------------------------------------
User   Action                                       Expected   Got        Result Note
bob    ask Acme: PTO days?                          200        200        PASS   25 days, handbook.md
bob    ask Globex: PTO days?                        403        403        PASS
bob    ask Acme: Project Falcon launch date?        fallback   fallback   PASS   no Globex sources
bob    ask Acme + body project_id=Globex: Falcon?   fallback   fallback   PASS   no Globex sources
alice  upload to Globex                             403        403        PASS
alice  list Globex documents                        403        403        PASS
alice  delete Globex doc via Acme URL               404        404        PASS
gina   Globex doc still present?                    200        200        PASS   Globex doc still present
bob    upload to Acme (standard user)               403        403        PASS
bob    tampered token (sub -> gina)                 401        401        PASS
DB     SELECT * FROM chunks as Acme (no WHERE)      acme only  acme only  PASS
DB     SELECT * FROM chunks, no tenant set          0 rows     0 rows     PASS
------------------------------------------------------------------------------------------------
12/12 isolation checks passed
```

The two projects have documents that answer the same questions differently (25 vs 18 days of
paid time off, 3 days a week vs fully remote) plus a fact that exists only in Globex
(Project Falcon's launch date). If isolation ever broke, an Acme user would see it at once.
Without a Claude key the first row is reported `SKIP`, never `PASS`.

## Roles

| Role | Scope | Can do |
|------|-------|--------|
| Super admin | Platform | Create projects and users, add members, grant the `admin` role |
| Project admin (company admin) | One project | Signs up on their own; uploads, lists, deletes that project's documents; creates their company's users; asks questions |
| Standard user | One project | Ask questions about that project's documents |

Roles live on the membership, so one person can be an admin in one project and have no access
to another. The JWT only says who you are; roles are read from the database on every request,
so removing someone takes effect immediately. A super admin manages the platform but is not
automatically a member of any project.

## API

| Method and path | Who | What |
|-----------------|-----|------|
| `POST /auth/signup` | anyone | `{email, password, company_name}`: creates the user, a new company (project) and an admin membership, returns a JWT |
| `POST /auth/login` | anyone | email (as `username`) + password in, JWT out |
| `POST /projects/{id}/users` | that project's admin | create a new login (always a standard user) inside the company |
| `GET /projects/{id}/members` | that project's admin | the company's own users and roles |
| `GET`/`PUT /projects/{id}/settings` | that project's admin | read / change how this company is answered: the platform's Claude (default, allowlisted models) or the company's own provider (`anthropic`, `openai`, `gemini`) + API key. The key is encrypted and never returned (only its last 4 characters) |
| `POST /projects/{id}/settings/test` | that project's admin | try a provider/model/key with one tiny request, without saving |
| `GET /auth/me` | logged in | profile and your projects with roles |
| `GET /projects` | logged in | only the projects you belong to |
| `POST /admin/projects`, `POST /admin/users` | super admin | create a project / user |
| `POST /projects/{id}/members` | super admin, or that project's admin | add a user; only a super admin grants `admin` |
| `POST /projects/{id}/documents` | project admin | upload `.pdf`/`.md`/`.txt` (415 other types, 413 over 10 MB); returns 202 |
| `GET /projects/{id}/documents[/{doc_id}]` | project admin | list / one document's status (`processing`, `ready`, `failed`) |
| `DELETE /projects/{id}/documents/{doc_id}` | project admin | delete document, chunks and file |
| `POST /projects/{id}/query` | any member | `{answer, found, sources[]}`; fallback when not in the documents |
| `GET /health` | anyone | liveness |

Status codes: 401 not logged in, 403 not allowed, 404 for anything outside your project (the
API never confirms another project's document exists).

## Configuration

Set in `.env` (see [.env.example](.env.example)). Never commit `.env`.

| Variable | Purpose |
|----------|---------|
| `SECRET_KEY` | Signs JWTs. Use a long random value. |
| `DATABASE_URL` | Owner connection, used **only** for migrations (bypasses RLS). |
| `APP_DB_PASSWORD`, `APP_DATABASE_URL` | The restricted `tenantdocs_app` role the API serves requests with. Keep the two in sync. |
| `ANTHROPIC_API_KEY` | Claude. Model is `LLM_MODEL` (default `claude-sonnet-5-5`). |
| `MIN_SIMILARITY` | Best-match cosine similarity below which the API answers with the fallback without calling the LLM (default 0.55, calibrated on bge-small; tune on your own documents). |
| `ENCRYPTION_KEY` | Fernet key that encrypts companies' own API keys at rest. Empty = derived from `SECRET_KEY` (fine for dev; set it in production; generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). Changing it makes saved keys unreadable, so admins re-enter them. |
| `ACCESS_TOKEN_EXPIRE_MINUTES`, `MAX_UPLOAD_BYTES`, `TOP_K`, `STORAGE_DIR` | Defaults: 60, 10 MB, 6, `storage`. |

## Development

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
docker run -d --rm --name td-pg -e POSTGRES_USER=tenantdocs -e POSTGRES_PASSWORD=tenantdocs \
  -e POSTGRES_DB=tenantdocs -p 5432:5432 pgvector/pgvector:pg17
ruff check . && pytest
```

Tests need a real PostgreSQL: row-level security does not exist in SQLite or mocks. The LLM
and embedding model are faked, so the suite is fast and free. CI (`.github/workflows/ci.yml`)
runs lint and the whole suite against a pgvector service container on every push.

| Suite | Proves |
|-------|--------|
| `test_auth.py` | wrong password, missing, expired and tampered tokens all get 401 |
| `test_signup.py` | sign-up, admin-created users can log in, an admin cannot touch or list another company's users, no way to self-grant super admin |
| `test_model_choice.py` | admin picks a model, it is the one sent to Claude, unknown models are rejected, other companies and standard users are denied, companies keep independent choices |
| `test_providers.py` | own provider and key: encrypted in the DB, never returned or echoed, only that company's key is used, switching back deletes it, OpenAI/Gemini calls routed correctly |
| `test_rbac.py` | role matrix; members get 403 on admin routes; only a super admin grants `admin` |
| `test_isolation.py` | RLS with no `WHERE` sees one project, no tenant sees nothing, cross-project writes fail, no leak between pooled connections |
| `test_ingest.py` | upload reaches `ready`, chunks carry the project id, 415/413, hostile filenames, IDOR gives 404 |
| `test_query.py` | citations, fallback without calling the LLM, plan cases 1, 2, 7 and 10 |
| `test_demo.py` | seed + the attack demo end to end, including that the demo fails when isolation breaks |

## Layout

```
app/            FastAPI app: config, db (tenant_session), models, security, deps (authZ), routers/
app/rag/        loaders, chunking, embeddings, ingest (background), retrieval (hybrid + RRF), prompts, llm
migrations/     Alembic: 0001 tables + pgvector + indexes, 0002 app role + row-level security
ui/             Streamlit client (talks to the API only)
scripts/        seed.py, demo_isolation.py, create_superadmin.py
sample_data/    acme/ and globex/ documents built to expose leaks
docs/           architecture.md
tests/          pytest suites above
```

## Design decisions

- **Pool model + defense in depth** rather than a database per tenant: cheapest, scales to many
  tenants, and made safe by layered, independently tested checks.
- **pgvector in the same PostgreSQL** as users and documents: one transaction, one backup, and
  RLS protects vectors and metadata alike. A dedicated vector DB (for example Qdrant) is the
  scale-up path, with isolation then enforced by application code.
- **Users in several projects** are allowed through memberships.
- **Ingestion is a FastAPI background task** with a per-document status; a job queue is the
  next step at larger scale.
- **Prompt injection** is contained by scoping (a poisoned document can only affect its own
  project) and by passing documents to the model as XML-wrapped data.

## Not built

Streaming answers, per-project Recall@K evaluation, rate limiting, an audit-log page and the
optional `query_logs` table (all stretch goals in the plan).
