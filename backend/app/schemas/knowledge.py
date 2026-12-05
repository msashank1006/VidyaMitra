from typing import List, Optional
from pydantic import BaseModel, Field


class KnowledgeIngestResponse(BaseModel):
    indexed_files: int
    skipped_unchanged_files: int
    total_chunks: int


class KnowledgeDocumentSummary(BaseModel):
    source_name: str
    source_path: str
    category: str
    chunks: int


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    top_k: int = Field(default=4, ge=1, le=10)
    category: Optional[str] = None


class RetrievedChunkItem(BaseModel):
    content: str
    source_name: str
    source_path: str
    category: str
    chunk_index: int
    similarity: float
