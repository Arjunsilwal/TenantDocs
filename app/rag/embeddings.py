"""Local ONNX embeddings (fastembed, no PyTorch). Tests replace `embed` with a fake."""
from functools import lru_cache

from app.config import settings


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding  # imported lazily: heavy, downloads the model once

    return TextEmbedding(model_name=settings.embedding_model)


def embed(texts: list[str]) -> list[list[float]]:
    return [vec.tolist() for vec in _model().embed(texts)]
