from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_current_user, require_csrf, require_knowledge_admin
from app.rag.knowledge_rag import (
    KnowledgeBaseError,
    ingest_knowledge_base,
    list_indexed_documents,
    retrieve_relevant_chunks,
)
from app.schemas.knowledge import (
    KnowledgeDocumentSummary,
    KnowledgeIngestResponse,
    KnowledgeSearchRequest,
    RetrievedChunkItem,
)

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base (RAG)"])


@router.post("/index", response_model=KnowledgeIngestResponse, summary="Ingest Career Knowledge Base (Admin/Local Only)")
def index_knowledge_base(
    _: None = Depends(require_knowledge_admin),
) -> KnowledgeIngestResponse:
    """Idempotently ingest trusted career documents into ChromaDB (admin/local workflow only)."""
    try:
        result = ingest_knowledge_base()
        return KnowledgeIngestResponse(**result)
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.get("/documents", response_model=List[KnowledgeDocumentSummary], summary="List Indexed Documents")
def get_knowledge_documents(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[KnowledgeDocumentSummary]:
    try:
        docs = list_indexed_documents()
        return [KnowledgeDocumentSummary(**d) for d in docs]
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.post("/search", response_model=List[RetrievedChunkItem], summary="Semantic Knowledge Search")
def search_knowledge_base(
    payload: KnowledgeSearchRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> List[RetrievedChunkItem]:
    try:
        chunks = retrieve_relevant_chunks(
            query=payload.query,
            top_k=payload.top_k,
            category=payload.category,
        )
        return [RetrievedChunkItem(**c) for c in chunks]
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
