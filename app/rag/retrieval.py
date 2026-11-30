"""Project-scoped hybrid search: pgvector similarity + PostgreSQL full-text, fused with RRF.

Every function REQUIRES a project_id and filters on it; there is no function that searches
"everything". The session is also tenant-scoped, so row-level security backs this up.
"""
import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.rag import embeddings

CANDIDATES = 20  # per search method, before fusion
RRF_K = 60


@dataclass
class Retrieved:
    chunk_id: int
    document_id: int
    filename: str
    page: int | None
    section: str | None
    text: str


@dataclass
class SearchResult:
    chunks: list[Retrieved]
    best_similarity: float  # cosine similarity of the closest chunk (0 if the project is empty)


def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[int]:
    """Reciprocal Rank Fusion: score(id) = sum over lists of 1 / (k + rank)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda i: (-scores[i], i))


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vec) + "]"


def vector_search(db: Session, project_id: int, query_vec: list[float], limit: int):
    # Iterative scans keep scanning the HNSW index until enough rows pass the project filter.
    db.execute(text("SELECT set_config('hnsw.iterative_scan', 'strict_order', true)"))
    rows = db.execute(
        text(
            "SELECT id, 1 - (embedding <=> CAST(:q AS vector)) AS similarity "
            "FROM chunks WHERE project_id = :pid "
            "ORDER BY embedding <=> CAST(:q AS vector) LIMIT :n"
        ),
        {"q": _vector_literal(query_vec), "pid": project_id, "n": limit},
    ).all()
    return [(r.id, float(r.similarity)) for r in rows]


def keyword_search(db: Session, project_id: int, question: str, limit: int) -> list[int]:
    # OR the words together (natural questions rarely match every word); tokens are plain
    # alphanumerics, so the tsquery string cannot carry operators.
    tokens = re.findall(r"[A-Za-z0-9]+", question)
    if not tokens:
        return []
    rows = db.execute(
        text(
            "SELECT id FROM chunks, to_tsquery('english', :tsq) AS q "
            "WHERE project_id = :pid AND tsv @@ q "
            "ORDER BY ts_rank_cd(tsv, q) DESC, id LIMIT :n"
        ),
        {"tsq": " | ".join(tokens), "pid": project_id, "n": limit},
    ).all()
    return [r.id for r in rows]


def retrieve(db: Session, project_id: int, question: str, top_k: int | None = None) -> SearchResult:
    top_k = top_k or settings.top_k
    query_vec = embeddings.embed([question])[0]

    vec_hits = vector_search(db, project_id, query_vec, CANDIDATES)
    kw_hits = keyword_search(db, project_id, question, CANDIDATES)
    best = vec_hits[0][1] if vec_hits else 0.0
    fused = rrf([[i for i, _ in vec_hits], kw_hits])[:top_k]
    if not fused:
        return SearchResult([], best)

    rows = db.execute(
        text(
            "SELECT c.id, c.document_id, d.filename, c.page, c.section, c.text "
            "FROM chunks c JOIN documents d "
            "  ON d.id = c.document_id AND d.project_id = c.project_id "
            "WHERE c.project_id = :pid AND c.id = ANY(:ids)"
        ),
        {"pid": project_id, "ids": fused},
    ).all()
    by_id = {r.id: r for r in rows}
    chunks = [
        Retrieved(r.id, r.document_id, r.filename, r.page, r.section, r.text)
        for r in (by_id[i] for i in fused if i in by_id)
    ]
    return SearchResult(chunks, best)
