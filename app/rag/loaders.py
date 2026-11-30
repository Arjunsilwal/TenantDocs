"""Turn an uploaded file into (page, text) pieces. PDFs are read page by page so chunks
can cite page numbers; Markdown and plain text have no pages."""
import io
from dataclasses import dataclass

from pypdf import PdfReader

ALLOWED_EXTENSIONS = {".pdf", ".md", ".txt"}
CONTENT_TYPES = {".pdf": "application/pdf", ".md": "text/markdown", ".txt": "text/plain"}


@dataclass
class Page:
    page: int | None  # 1-based for PDFs, None otherwise
    text: str


def load_bytes(data: bytes, extension: str) -> list[Page]:
    if extension == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        pages = [Page(i, (p.extract_text() or "")) for i, p in enumerate(reader.pages, start=1)]
    elif extension in (".md", ".txt"):
        pages = [Page(None, data.decode("utf-8", errors="replace"))]
    else:
        raise ValueError(f"unsupported file type: {extension}")
    return [p for p in pages if p.text.strip()]
