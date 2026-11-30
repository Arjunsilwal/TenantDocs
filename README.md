# TenantDocs

Multi-tenant RAG document Q&A service: many organizations (projects) share one
app, but can never see each other's documents. Built with FastAPI, PostgreSQL +
pgvector (row-level security), Claude and Streamlit.

## Status
Phase 0 (skeleton) done. The build follows a 9-phase plan (security and tenancy
come before RAG).

## Run
```bash
cp .env.example .env
docker compose up --build
curl localhost:8000/health   # {"status":"ok"}
```

## Develop
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check . && pytest
```
