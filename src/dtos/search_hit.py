from dataclasses import dataclass, field
from typing import Any


@dataclass
class SearchHit:
    """Result of a search in the document repository."""

    chunk_id: int = 0
    document_id: int = 0
    file_name: str = ""
    title: str = ""
    page_ini: int = 0
    page_end: int = 0
    ordinal: int = 0
    content: str = ""
    word_count: int = 0
    score: float = 0.0
    search_type: str = "hybrid"  # "vector", "keyword", or "hybrid"
    metadata: dict[str, Any] = field(default_factory=dict)
