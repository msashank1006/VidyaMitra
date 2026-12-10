from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

AssistantMode = Literal["general", "resume", "documents", "mentor"]


class RagDocumentRecord(BaseModel):
    id: int
    source_type: str
    resume_id: Optional[int] = None
    original_filename: str
    file_type: str
    file_size_bytes: int
    content_hash: str = ""
    doc_version: int = 1
    status: str
    error_message: str = ""
    chunk_count: int = 0
    embedding_model: str = ""
    chunk_size_chars: int = 0
    chunk_overlap_chars: int = 0
    chroma_collection: str = ""
    created_at: str
    updated_at: str
    indexed_at: Optional[str] = None
    deduplicated: bool = False


class ResumeSyncStatusItem(BaseModel):
    resume_id: int
    original_filename: str
    file_type: str
    file_size_bytes: int
    uploaded_at: str
    indexed: bool = False
    rag_document_id: Optional[int] = None
    status: str = "not_indexed"
    chunk_count: int = 0


class AssistantDocumentsListResponse(BaseModel):
    documents: List[RagDocumentRecord] = Field(default_factory=list)
    resumes: List[ResumeSyncStatusItem] = Field(default_factory=list)


class DocumentChunkDetailResponse(BaseModel):
    chunk_uid: str
    document_id: int
    original_filename: str
    source_type: str
    section_name: str = ""
    page_number: Optional[int] = None
    chunk_index: int
    content: str


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New Career Chat", min_length=1, max_length=120)
    mode: AssistantMode = "general"
    selected_resume_id: Optional[int] = None
    selected_document_ids: List[int] = Field(default_factory=list)


class ConversationUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    mode: Optional[AssistantMode] = None
    selected_resume_id: Optional[int] = None
    clear_resume: bool = False
    selected_document_ids: Optional[List[int]] = None


class ConversationRecord(BaseModel):
    id: int
    title: str
    mode: AssistantMode = "general"
    selected_resume_id: Optional[int] = None
    selected_document_ids: List[int] = Field(default_factory=list)
    created_at: str
    updated_at: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=2, max_length=3000)
    mode: AssistantMode = "general"
    conversation_id: Optional[int] = None
    resume_id: Optional[int] = None
    document_ids: List[int] = Field(default_factory=list)
    job_description: str = Field(default="", max_length=10000)
    top_k: Optional[int] = Field(default=None, ge=1, le=12)


class CitationItem(BaseModel):
    ref_index: Optional[int] = None
    chunk_uid: str = ""
    document_id: Optional[int] = None
    source_name: str
    category: str = ""
    document_type: str = ""
    source_type: str = "knowledge_base"
    section_name: str = ""
    page_number: Optional[int] = None
    excerpt: str = ""
    similarity: float = 0.0


class RetrievedExcerptItem(BaseModel):
    ref_index: int
    chunk_uid: str
    document_name: str
    section_name: str = ""
    page_number: Optional[int] = None
    source_type: str
    similarity: float
    excerpt: str


class RetrievalDetails(BaseModel):
    mode: str
    rewritten_query: str = ""
    selected_documents: List[str] = Field(default_factory=list)
    retrieved_chunks_count: int = 0
    context_sources: List[str] = Field(default_factory=list)
    retrieval_duration_ms: float = 0.0
    total_response_duration_ms: float = 0.0
    retrieval_backend: str = ""
    fallback_active: bool = False
    fallback_reason: str = ""
    embedding_provider: str = ""
    embedding_dim: int = 0
    is_semantic_embeddings: bool = True
    citation_audit: Dict[str, Any] = Field(default_factory=dict)
    retrieval_excerpts: List[RetrievedExcerptItem] = Field(default_factory=list)


class ChatMessageRecord(BaseModel):
    id: int
    role: str
    message: str
    citations: List[CitationItem] = Field(default_factory=list)
    model_used: str = ""
    created_at: str
    conversation_id: Optional[int] = None
    mode: str = "general"
    retrieval_details: Optional[RetrievalDetails] = None


class ChatResponse(BaseModel):
    user_message: ChatMessageRecord
    assistant_message: ChatMessageRecord
    conversation: Optional[ConversationRecord] = None


class JdCompareRequest(BaseModel):
    resume_id: int
    job_description: str = Field(default="", max_length=12000)
    jd_document_id: Optional[int] = None


class JdCompareResponse(BaseModel):
    resume_id: int
    resume_name: str
    coverage_metrics: Dict[str, Any]
    extracted_requirements: List[str] = Field(default_factory=list)
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    relevant_experience: List[str] = Field(default_factory=list)
    project_relevance: List[str] = Field(default_factory=list)
    required_qualifications: List[str] = Field(default_factory=list)
    improvement_recommendations: List[str] = Field(default_factory=list)
    interview_preparation_topics: List[str] = Field(default_factory=list)
    learning_roadmap_steps: List[str] = Field(default_factory=list)
    citations: List[CitationItem] = Field(default_factory=list)
    model_used: str = ""


class EvaluationRunRequest(BaseModel):
    run_live_llm: bool = False
    top_k: int = Field(default=4, ge=1, le=12)
    chunk_size: int = Field(default=650, ge=250, le=1800)
    chunk_overlap: int = Field(default=100, ge=0, le=400)
    max_api_requests: int = Field(default=130, ge=1, le=500)
    max_total_tokens: int = Field(default=95000, ge=1000, le=500000)
