from fastapi import FastAPI

from app.routers import auth

app = FastAPI(title="TenantDocs")
app.include_router(auth.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by Docker and CI."""
    return {"status": "ok"}
