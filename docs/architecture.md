# Architecture and tenant isolation

TenantDocs runs three services in Docker Compose: the Streamlit **UI**, the FastAPI **API**
and **PostgreSQL** with pgvector. The UI holds no data and has no special access: it is just
a client that sends the user's token, so every rule is enforced in the API and the database.

## The five isolation layers

One question from an Acme user, and where each layer sits on the request path:

```mermaid
flowchart TD
    U["Acme user asks a question<br/>POST /projects/1/query + Bearer token"] --> L1
    L1{"1. Authentication<br/>valid, unexpired JWT?<br/>user exists and is active?"}
    L1 -- "no" --> R401["401 Unauthorized"]
    L1 -- "yes" --> L2
    L2{"2. Membership + role<br/>member of project 1<br/>(read from the DB, not the token)?"}
    L2 -- "no" --> R403["403 Forbidden"]
    L2 -- "yes" --> T["tenant_session(1):<br/>set_config('app.project_id', '1', true)<br/>= SET LOCAL, ends with the transaction"]
    T --> L3["3. Scoped data access<br/>every query requires project_id<br/>WHERE project_id = 1 AND id = ..."]
    L3 --> L4[("4. PostgreSQL row-level security<br/>FORCE RLS on documents + chunks<br/>API role: no superuser, no BYPASSRLS")]
    L4 --> OK["Only project 1 rows come back"]
    L5["5. Tests in CI<br/>cross-tenant attacks on every push"] -.-> L1
    L5 -.-> L2
    L5 -.-> L3
    L5 -.-> L4
```

| # | Layer | Where it lives | What it stops | Proven by |
|---|-------|----------------|---------------|-----------|
| 1 | Authentication | `app/security.py`, `app/deps.py` `get_current_user` | Anonymous, expired, forged or deactivated-user requests (401) | `tests/test_auth.py` |
| 2 | Membership + role | `app/deps.py` `require_role`, `tenant_db` | Non-members and under-privileged members (403) | `tests/test_rbac.py` |
| 3 | Scoped data access | `app/rag/retrieval.py`, `app/routers/documents.py` | Cross-project reads/deletes by id (IDOR gives 404); no function searches "everything" | `tests/test_ingest.py`, `tests/test_query.py` |
| 4 | Row-level security | `migrations/versions/0002_*.py`, `app/db.py` | A forgotten filter in application code | `tests/test_isolation.py` |
| 5 | Automated attacks | `scripts/demo_isolation.py`, GitHub Actions | Regressions in any of the above | `tests/test_demo.py`, CI |

Layers 3 and 4 are independent on purpose: layer 3 is the application doing the right thing,
layer 4 is the database refusing to do the wrong thing even if layer 3 has a bug.

## Why the database layer holds

- **Separate role.** The API connects as `tenantdocs_app` (not a superuser, no `BYPASSRLS`).
  Superusers and `BYPASSRLS` roles always skip RLS, and table owners skip it unless the table
  is `FORCE`d, so the owner connection is used only for migrations and tests.
- **`FORCE ROW LEVEL SECURITY`** on `documents` and `chunks`, with one policy:
  `project_id = NULLIF(current_setting('app.project_id', true), '')::int`, used for reads
  and, as `WITH CHECK`, for writes. No tenant set means `NULL`, so no row matches
  (default deny, not an error).
- **`SET LOCAL` semantics.** `tenant_session()` sets the tenant with `set_config(..., true)`
  at the start of every transaction, so it can never stay attached to a pooled connection. It
  re-applies after a mid-session `commit()`.
- **Composite foreign key** `chunks(document_id, project_id) -> documents(id, project_id)`:
  the database rejects a chunk whose project differs from its document's.
- Users, projects and memberships are **not** under RLS, because login and permission checks
  must read them before a tenant is known. They are reachable only through the auth code.

## The ingestion path

```mermaid
sequenceDiagram
    participant A as Admin (Acme)
    participant API as FastAPI
    participant FS as storage/<project_id>/<document_id>
    participant BG as Background job
    participant DB as PostgreSQL (RLS)
    A->>API: POST /projects/1/documents (file + token)
    API->>API: 1. valid token  2. admin of project 1  3. .pdf/.md/.txt, <= 10 MB
    API->>FS: save under generated name (never the client's file name)
    API->>DB: documents row, status = processing (tenant session 1)
    API-->>A: 202 Accepted + document id
    BG->>DB: opens its OWN tenant_session(1) from the document row
    BG->>BG: load, chunk (heading-aware), embed (local ONNX model)
    BG->>DB: insert chunks tagged project_id = 1 (RLS also checks inserts)
    BG->>DB: status = ready (or failed + error)
```

Because RLS checks inserts too, a chunk cannot be written into another project even by a
buggy job.

## Querying

`POST /projects/{id}/query` runs layers 1-2, then a project-scoped hybrid search (pgvector
cosine + PostgreSQL full-text, fused with Reciprocal Rank Fusion). If the best vector match
is below `MIN_SIMILARITY`, the API returns the fixed fallback **without calling the LLM**.
Otherwise the retrieved chunks go to Claude inside XML tags, as data, with a prompt that says
to answer only from them, cite `[n]`, or reply with the fallback. The project always comes
from the URL and the membership check, never from the request body.

## Trade-offs worth knowing

- **Pool model** (shared tables tagged with `project_id`): lowest cost, scales to many tenants,
  and only as safe as its filters, hence the layers. A silo (database per tenant) isolates
  more strongly but costs far more to run and migrate.
- **pgvector instead of a dedicated vector DB**: same transaction, same backup, same RLS. At
  millions of vectors a dedicated store such as Qdrant becomes attractive, but isolation there
  is application-enforced, so layers 2, 3 and 5 matter even more.
- **BackgroundTasks** is enough for a demo; a job queue (Celery, RQ, Arq) is the next step.
