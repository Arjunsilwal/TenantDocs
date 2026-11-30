from fastapi import FastAPI

from app.routers import admin, auth, projects

app = FastAPI(title="TenantDocs")
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(projects.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by Docker and CI."""
    return {"status": "ok"}
