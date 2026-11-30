from fastapi import FastAPI

app = FastAPI(title="TenantDocs")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by Docker and CI."""
    return {"status": "ok"}
