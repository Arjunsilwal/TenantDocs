from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import crypto
from app.config import settings
from app.deps import tenant_db
from app.models import Project
from app.rag import llm, prompts
from app.rag.retrieval import retrieve
from app.schemas import QueryRequest, QueryResponse, Source

router = APIRouter(prefix="/projects/{project_id}", tags=["query"])
MemberDB = Annotated[Session, Depends(tenant_db("member"))]  # admins pass member checks too

NOT_FOUND = QueryResponse(answer=prompts.FALLBACK, found=False, sources=[])


@router.post("/query", response_model=QueryResponse)
def query(project_id: int, body: QueryRequest, db: MemberDB) -> QueryResponse:
    result = retrieve(db, project_id, body.question)

    # Nothing relevant in THIS project: fallback, and the LLM is never called.
    if not result.chunks or result.best_similarity < settings.min_similarity:
        return NOT_FOUND

    project = db.get(Project, project_id)
    model = project.llm_model if project else None
    provider = project.llm_provider if project else None
    api_key = None
    if project and project.llm_api_key_encrypted:
        try:
            api_key = crypto.decrypt(project.llm_api_key_encrypted)
        except crypto.KeyUnreadable:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "This company's saved API key cannot be read. An admin must re-enter it.",
            ) from None
    try:
        answer = llm.generate(
            prompts.SYSTEM_PROMPT,
            prompts.build_user_message(body.question, result.chunks),
            model=model,
            provider=provider,
            api_key=api_key,
        )
    except llm.LLMUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc

    if answer.strip() == prompts.FALLBACK:
        return NOT_FOUND

    cited = prompts.cited_indexes(answer, len(result.chunks)) or range(1, len(result.chunks) + 1)
    sources = [
        Source(index=i, filename=c.filename, page=c.page, section=c.section,
               document_id=c.document_id)
        for i in cited
        for c in [result.chunks[i - 1]]
    ]
    return QueryResponse(answer=answer, found=True, sources=sources)
