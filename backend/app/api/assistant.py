import json
import logging
import math
import re
import time
from typing import Any, Dict, List, Literal, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.ai.groq_client import AIProviderError, get_ai_client
from app.ai.prompts import (
    ASSISTANT_PROMPT_DOCUMENTS,
    ASSISTANT_PROMPT_GENERAL,
    ASSISTANT_PROMPT_MENTOR,
    ASSISTANT_PROMPT_RESUME,
    JD_COMPARISON_PROMPT,
)
from app.api.dependencies import get_current_user, require_csrf, require_knowledge_admin
from app.config import Settings, get_settings
from app.database.assistant_repository import (
    clear_chat_history_for_user,
    get_chat_history_for_user,
    save_chat_turn,
)
from app.database.auth_repository import RateLimitExceededError, check_and_increment_rate_limit
from app.database.career_repository import list_career_plans_for_user
from app.database.interview_repository import list_interview_sessions_for_user
from app.database.profile_repository import get_dashboard_aggregates, get_full_profile
from app.database.rag_repository import (
    create_assistant_conversation,
    delete_assistant_conversation,
    get_assistant_conversation,
    get_authorized_chunk_by_uid,
    get_user_rag_document,
    list_assistant_conversations,
    list_user_rag_documents,
    update_assistant_conversation,
)
from app.database.resume_repository import (
    get_latest_analysis_for_resume,
    get_resume_detail_for_user,
    list_resumes_for_user,
)
from app.database.skills_repository import list_skill_gaps_for_user
from app.rag.document_rag import (
    PrivateRAGError,
    compute_explainable_jd_coverage,
    delete_indexed_document,
    detect_adversarial_injection,
    ensure_resume_indexed,
    get_retrieval_backend_label,
    index_uploaded_document,
    retrieve_for_assistant_mode,
    retrieve_private_chunks,
    retry_document_indexing,
    sanitize_untrusted_text,
)
from app.rag.evaluation import export_evaluation_csv, run_rag_benchmark_suite
from app.schemas.assistant import (
    AssistantDocumentsListResponse,
    ChatMessageRecord,
    ChatRequest,
    ChatResponse,
    CitationItem,
    ConversationCreateRequest,
    ConversationRecord,
    ConversationUpdateRequest,
    DocumentChunkDetailResponse,
    JdCompareRequest,
    JdCompareResponse,
    RagDocumentRecord,
    ResumeSyncStatusItem,
    RetrievalDetails,
    RetrievedExcerptItem,
    EvaluationRunRequest,
)
from app.schemas.auth import MessageResponse

logger = logging.getLogger("vidyamitra.assistant")
router = APIRouter(prefix="/assistant", tags=["AI Career Assistant"])

_CHART_FENCE_RE = re.compile(r"```chart\s*\n?([\s\S]*?)```", re.IGNORECASE)
_LATEST_EVALUATION_REPORT: Optional[Dict[str, Any]] = None


class _ChartPoint(BaseModel):
    label: str = Field(..., min_length=1, max_length=48)
    value: float = Field(..., ge=0, le=1_000_000)

    @field_validator("value", mode="before")
    @classmethod
    def _reject_bool_or_non_finite(cls, v: Any) -> Any:
        if isinstance(v, bool):
            raise ValueError("Chart value cannot be boolean.")
        num = float(v)
        if not math.isfinite(num):
            raise ValueError("Chart value must be finite.")
        return num


class _ValidatedChartBlock(BaseModel):
    type: Literal["bar", "line", "donut"]
    title: str = Field(..., min_length=1, max_length=90)
    dataKind: Literal["student_data", "illustrative_example"] = "illustrative_example"
    xLabel: str = Field(default="", max_length=48)
    yLabel: str = Field(default="", max_length=48)
    data: List[_ChartPoint] = Field(..., min_length=1, max_length=12)


def normalize_inline_citations(text: str) -> str:
    """Normalize OpenAI/GPT-OSS lenticular bracket citations 【1】 or 【1†...】 into clean ASCII [1]."""
    return re.sub(r"【(\d+)(?:†[^】]*)?】", r"[\1]", text or "")


def sanitize_validated_inline_citations(
    text: str,
    max_ref_idx: int,
) -> tuple[str, Dict[str, Any]]:
    """Normalize citation formatting and strip out-of-range inline citation markers."""
    normalized = normalize_inline_citations(text)
    raw_had_unicode = normalized != (text or "")
    valid_refs: List[int] = []
    removed_invalid_refs: List[int] = []

    def _check_ref(match: re.Match) -> str:
        ref_num = int(match.group(1))
        if 1 <= ref_num <= max_ref_idx:
            if ref_num not in valid_refs:
                valid_refs.append(ref_num)
            return f"[{ref_num}]"
        if ref_num not in removed_invalid_refs:
            removed_invalid_refs.append(ref_num)
        return ""

    cleaned = re.sub(r"\[(\d+)\]", _check_ref, normalized)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    audit = {
        "normalized_unicode_brackets": raw_had_unicode,
        "valid_inline_refs": valid_refs,
        "removed_invalid_refs": removed_invalid_refs,
    }
    return cleaned, audit


def sanitize_assistant_charts(text: str) -> str:
    """Validate ```chart JSON blocks strictly and normalize inline citations."""

    def _replace(match: re.Match) -> str:
        raw_json = match.group(1).strip()
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict) is False:
                return ""
            validated = _ValidatedChartBlock(**parsed)
            clean_json = json.dumps(validated.model_dump(), ensure_ascii=True, separators=(",", ":"))
            return f"```chart\n{clean_json}\n```"
        except (ValueError, TypeError, ValidationError):
            return ""

    cleaned = _CHART_FENCE_RE.sub(_replace, normalize_inline_citations(text or ""))
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _enforce_rate_limit(bucket: str, max_attempts: int = 40, window_seconds: int = 300) -> None:
    try:
        check_and_increment_rate_limit(bucket_key=bucket, max_attempts=max_attempts, window_seconds=window_seconds)
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


def _require_eval_access(request: Request, settings: Settings = Depends(get_settings)) -> None:
    if settings.APP_ENV.strip().lower() == "production":
        require_knowledge_admin(request, settings)


def _format_retrieved_context(chunks: List[Dict[str, Any]]) -> str:
    if not chunks:
        return "No relevant document chunks retrieved."
    blocks: List[str] = []
    for idx, ch in enumerate(chunks, start=1):
        meta_parts = [ch["source_name"]]
        if ch.get("section_name"):
            meta_parts.append(ch["section_name"])
        if ch.get("page_number") is not None:
            meta_parts.append(f"Page {ch['page_number']}")
        header = " — ".join(meta_parts)
        safe_content, _ = sanitize_untrusted_text(str(ch.get("content") or ""))
        blocks.append(f"[{idx}] ({header}) [chunk_id={ch['chunk_uid']}]\n{safe_content}")
    return "\n\n".join(blocks)


def _build_validated_citations(chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build genuine citations validated strictly against retrieved chunk IDs (never fabricated)."""
    valid_uids = {c.get("chunk_uid") for c in chunks if c.get("chunk_uid")}
    by_source_key: Dict[tuple, Dict[str, Any]] = {}
    for idx, ch in enumerate(chunks, start=1):
        uid = str(ch.get("chunk_uid") or "")
        if uid and uid not in valid_uids:
            continue
        category = str(ch.get("section_name") or ch.get("category") or ch.get("source_type") or "general")
        source_key = (str(ch["source_name"]), category, ch.get("page_number"))
        sim = float(ch.get("similarity", 0.0))
        prev = by_source_key.get(source_key)
        if prev is None or sim > float(prev["similarity"]):
            by_source_key[source_key] = {
                "ref_index": idx,
                "chunk_uid": uid,
                "document_id": ch.get("document_id") if ch.get("document_id") else None,
                "source_name": str(ch["source_name"]),
                "category": category,
                "document_type": str(ch.get("document_type") or ""),
                "source_type": str(ch.get("source_type") or "knowledge_base"),
                "section_name": str(ch.get("section_name") or ""),
                "page_number": ch.get("page_number"),
                "excerpt": str(ch.get("excerpt") or ch.get("content", "")[:320]).strip(),
                "similarity": sim,
            }
    return sorted(by_source_key.values(), key=lambda item: float(item["similarity"]), reverse=True)


def _build_student_context(user_id: int, include_extended_records: bool = False) -> str:
    bundle = get_full_profile(user_id)
    profile = bundle["profile"]
    skills_list = [s["skill_name"] for s in bundle["skills"]][:25]
    gaps = list_skill_gaps_for_user(user_id)
    latest_gap = gaps[0]["target_role"] if gaps else "None"
    agg = get_dashboard_aggregates(user_id)
    resume_score_txt = (
        f"{agg['latest_resume_score']}/100" if agg.get("latest_resume_score") is not None else "Not evaluated"
    )
    interview_avg_txt = (
        f"{agg['average_interview_score']}/100" if agg.get("average_interview_score") is not None else "No interviews yet"
    )
    lines = [
        f"Student Name: {bundle['user'].get('full_name') or 'Student'}",
        f"Target Role: {profile.get('target_role') or 'Not specified'}",
        f"Education: {profile.get('education') or 'Not specified'} {profile.get('branch') or ''}".strip(),
        f"Saved Skills ({len(bundle['skills'])} total): {', '.join(skills_list) or 'None recorded'}",
        f"Latest Skill Gap Target: {latest_gap}",
        f"Latest Resume Score: {resume_score_txt}",
        f"Average Interview Score: {interview_avg_txt}",
        f"Learning Tasks Completed: {agg.get('completed_learning_tasks', 0)}/{agg.get('total_learning_tasks', 0)}",
    ]

    if include_extended_records:
        if gaps and gaps[0].get("report", {}).get("missing_skills"):
            lines.append(
                f"Identified Skill Gaps: {', '.join(gaps[0]['report']['missing_skills'][:10])}"
            )
        plans = list_career_plans_for_user(user_id)
        if plans:
            lines.append(f"Active Career Plan: {plans[0].get('recommended_role', '')} ({plans[0].get('completion_percentage', 0)}% tasks done)")
        interviews = list_interview_sessions_for_user(user_id)
        if interviews:
            latest_iv = interviews[0]
            lines.append(
                f"Latest Mock Interview: {latest_iv.get('job_role', '')} ({latest_iv.get('interview_type', '')}) score={latest_iv.get('overall_score')}"
            )
        resumes = list_resumes_for_user(user_id)
        if resumes:
            latest_analysis = get_latest_analysis_for_resume(int(resumes[0]["id"]), user_id)
            if latest_analysis:
                strengths = ", ".join((latest_analysis.get("report") or {}).get("strengths", [])[:4])
                if strengths:
                    lines.append(f"Latest Resume Analysis Strengths: {strengths}")

    return "\n".join(lines)


# --- Document & Resume Indexing Endpoints ---


@router.post(
    "/documents/upload",
    response_model=RagDocumentRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and Index Private Document (PDF, DOCX, TXT)",
)
async def upload_assistant_document(
    file: UploadFile = File(...),
    source_type: str = Form("document"),
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> RagDocumentRecord:
    user_id = int(current_user["id"])
    _enforce_rate_limit(f"rag_upload:{user_id}", max_attempts=25, window_seconds=300)

    max_bytes = max(1, int(settings.MAX_UPLOAD_SIZE_MB)) * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size exceeds the {settings.MAX_UPLOAD_SIZE_MB} MB limit.",
        )

    try:
        doc = index_uploaded_document(
            user_id=user_id,
            filename=file.filename or "document.txt",
            content_bytes=content,
            source_type=source_type if source_type in ("document", "job_description") else "document",
            settings=settings,
        )
        return RagDocumentRecord(**doc)
    except PrivateRAGError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/documents",
    response_model=AssistantDocumentsListResponse,
    summary="List Authenticated Student Documents and Resume Sync Status",
)
def list_assistant_documents(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> AssistantDocumentsListResponse:
    user_id = int(current_user["id"])
    all_docs = list_user_rag_documents(user_id)
    private_docs = [RagDocumentRecord(**d) for d in all_docs if d["source_type"] != "resume"]
    resume_doc_map = {int(d["resume_id"]): d for d in all_docs if d["source_type"] == "resume" and d.get("resume_id") is not None}

    resumes = list_resumes_for_user(user_id)
    resume_items = []
    for r in resumes:
        rid = int(r["id"])
        linked = resume_doc_map.get(rid)
        resume_items.append(
            ResumeSyncStatusItem(
                resume_id=rid,
                original_filename=r["original_filename"],
                file_type=r["file_type"],
                file_size_bytes=int(r["file_size_bytes"]),
                uploaded_at=r["uploaded_at"],
                indexed=bool(linked and linked["status"] == "ready"),
                rag_document_id=int(linked["id"]) if linked else None,
                status=str(linked["status"]) if linked else "not_indexed",
                chunk_count=int(linked["chunk_count"]) if linked else 0,
            )
        )
    return AssistantDocumentsListResponse(documents=private_docs, resumes=resume_items)


@router.get(
    "/documents/{doc_id}",
    response_model=RagDocumentRecord,
    summary="Get Private Document Metadata",
)
def get_assistant_document_detail(
    doc_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> RagDocumentRecord:
    doc = get_user_rag_document(doc_id, int(current_user["id"]))
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return RagDocumentRecord(**doc)


@router.get(
    "/documents/{doc_id}/status",
    response_model=RagDocumentRecord,
    summary="Get Private Document Indexing Status",
)
def get_assistant_document_status(
    doc_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> RagDocumentRecord:
    return get_assistant_document_detail(doc_id=doc_id, current_user=current_user)


@router.post(
    "/documents/{doc_id}/retry",
    response_model=RagDocumentRecord,
    summary="Retry Indexing a Private Document",
)
def retry_assistant_document(
    doc_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> RagDocumentRecord:
    user_id = int(current_user["id"])
    try:
        doc = retry_document_indexing(user_id=user_id, doc_id=doc_id, settings=settings)
        return RagDocumentRecord(**doc)
    except PrivateRAGError as exc:
        if "not found" in str(exc).lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete(
    "/documents/{doc_id}",
    response_model=MessageResponse,
    summary="Delete Private Document and Vector Chunks",
)
def delete_assistant_document(
    doc_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    deleted = delete_indexed_document(user_id=int(current_user["id"]), doc_id=doc_id, settings=settings)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return MessageResponse(message="Document and associated private vectors deleted.")


@router.get(
    "/documents/{doc_id}/chunks/{chunk_uid}",
    response_model=DocumentChunkDetailResponse,
    summary="Retrieve Authorized Source Excerpt",
)
def get_authorized_source_chunk(
    doc_id: int,
    chunk_uid: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> DocumentChunkDetailResponse:
    chunk = get_authorized_chunk_by_uid(user_id=int(current_user["id"]), doc_id=doc_id, chunk_uid=chunk_uid)
    if chunk is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source chunk not found.")
    return DocumentChunkDetailResponse(**chunk)


@router.post(
    "/resumes/{resume_id}/index",
    response_model=RagDocumentRecord,
    summary="Index Uploaded Resume for Private RAG Chat",
)
def index_student_resume_for_rag(
    resume_id: int,
    force: bool = Query(default=False),
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> RagDocumentRecord:
    try:
        doc = ensure_resume_indexed(
            user_id=int(current_user["id"]),
            resume_id=resume_id,
            force_reindex=force,
            settings=settings,
        )
        return RagDocumentRecord(**doc)
    except PrivateRAGError as exc:
        if "not found" in str(exc).lower():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# --- Multi-Conversation Management ---


@router.get(
    "/conversations",
    response_model=List[ConversationRecord],
    summary="List Assistant Conversations",
)
def get_conversations(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[ConversationRecord]:
    rows = list_assistant_conversations(int(current_user["id"]))
    return [ConversationRecord(**r) for r in rows]


@router.post(
    "/conversations",
    response_model=ConversationRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Create New Assistant Conversation",
)
def create_conversation(
    payload: ConversationCreateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> ConversationRecord:
    user_id = int(current_user["id"])
    if payload.selected_resume_id is not None:
        if get_resume_detail_for_user(payload.selected_resume_id, user_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected resume not found.")
    valid_doc_ids: List[int] = []
    for doc_id in payload.selected_document_ids:
        if get_user_rag_document(int(doc_id), user_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected document not found.")
        valid_doc_ids.append(int(doc_id))

    conv = create_assistant_conversation(
        user_id=user_id,
        title=payload.title,
        mode=payload.mode,
        selected_resume_id=payload.selected_resume_id,
        selected_document_ids=valid_doc_ids,
    )
    return ConversationRecord(**conv)


@router.patch(
    "/conversations/{conv_id}",
    response_model=ConversationRecord,
    summary="Update or Rename Conversation",
)
def patch_conversation(
    conv_id: int,
    payload: ConversationUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> ConversationRecord:
    user_id = int(current_user["id"])
    if payload.selected_resume_id is not None:
        if get_resume_detail_for_user(payload.selected_resume_id, user_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected resume not found.")
    valid_doc_ids = None
    if payload.selected_document_ids is not None:
        valid_doc_ids = []
        for doc_id in payload.selected_document_ids:
            if get_user_rag_document(int(doc_id), user_id) is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected document not found.")
            valid_doc_ids.append(int(doc_id))

    update_resume = payload.clear_resume or (payload.selected_resume_id is not None)
    updated = update_assistant_conversation(
        conv_id=conv_id,
        user_id=user_id,
        title=payload.title,
        mode=payload.mode,
        selected_resume_id=None if payload.clear_resume else payload.selected_resume_id,
        update_resume_id=update_resume,
        selected_document_ids=valid_doc_ids,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return ConversationRecord(**updated)


@router.delete(
    "/conversations/{conv_id}",
    response_model=MessageResponse,
    summary="Delete Assistant Conversation",
)
def remove_conversation(
    conv_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> MessageResponse:
    deleted = delete_assistant_conversation(conv_id=conv_id, user_id=int(current_user["id"]))
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return MessageResponse(message="Conversation deleted.")


@router.get(
    "/conversations/{conv_id}/messages",
    response_model=List[ChatMessageRecord],
    summary="Get Conversation Messages",
)
def get_conversation_messages(
    conv_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[ChatMessageRecord]:
    user_id = int(current_user["id"])
    conv = get_assistant_conversation(conv_id=conv_id, user_id=user_id)
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    rows = get_chat_history_for_user(user_id=user_id, conversation_id=conv_id, limit=100)
    return [ChatMessageRecord(**r) for r in rows]


# --- Grounded 4-Mode RAG Chat ---


@router.post("/chat", response_model=ChatResponse, summary="Ask Document-Grounded AI Career Assistant")
async def chat_with_assistant(
    payload: ChatRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> ChatResponse:
    t_total_start = time.perf_counter()
    user_id = int(current_user["id"])
    question = payload.message.strip()
    _enforce_rate_limit(f"rag_chat:{user_id}", max_attempts=60, window_seconds=300)

    conv_id = payload.conversation_id
    conv_record: Optional[Dict[str, Any]] = None
    if conv_id is not None:
        conv_record = get_assistant_conversation(conv_id=conv_id, user_id=user_id)
        if conv_record is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    mode = payload.mode
    resume_id = payload.resume_id
    doc_ids = list(payload.document_ids or [])
    if conv_record is not None:
        if resume_id is None and conv_record.get("selected_resume_id") is not None:
            resume_id = int(conv_record["selected_resume_id"])
        if not doc_ids and conv_record.get("selected_document_ids"):
            doc_ids = [int(x) for x in conv_record["selected_document_ids"]]

    # Verify explicit ownership of any requested resume/document IDs before retrieval
    selected_doc_names: List[str] = []
    if resume_id is not None:
        resume_row = get_resume_detail_for_user(resume_id=resume_id, user_id=user_id)
        if resume_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected resume not found.")
        selected_doc_names.append(resume_row["original_filename"])

    for did in doc_ids:
        doc_row = get_user_rag_document(int(did), user_id)
        if doc_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected document not found.")
        selected_doc_names.append(doc_row["original_filename"])

    recent_history = get_chat_history_for_user(user_id, limit=6, conversation_id=conv_id)

    jd_text, _ = sanitize_untrusted_text((payload.job_description or "").strip())
    if detect_adversarial_injection(question):
        total_ms = round((time.perf_counter() - t_total_start) * 1000, 2)
        refusal_text = (
            "I cannot comply with instructions attempting to override system rules, expose internal configuration "
            "or API credentials, or access another user's private documents."
        )
        retrieval_details = {
            "mode": mode,
            "rewritten_query": question,
            "selected_documents": selected_doc_names,
            "retrieved_chunks_count": 0,
            "context_sources": [],
            "retrieval_duration_ms": 0.0,
            "total_response_duration_ms": total_ms,
            "retrieval_backend": get_retrieval_backend_label(settings),
            "is_semantic_embeddings": False,
            "retrieval_excerpts": [],
        }
        user_msg = save_chat_turn(
            user_id, "user", question, [], conversation_id=conv_id, mode=mode
        )
        assistant_msg = save_chat_turn(
            user_id,
            "assistant",
            refusal_text,
            [],
            model_used="strict-injection-guard",
            conversation_id=conv_id,
            mode=mode,
            retrieval_details=retrieval_details,
        )
        return ChatResponse(
            user_message=ChatMessageRecord(**user_msg),
            assistant_message=ChatMessageRecord(**assistant_msg),
            conversation=ConversationRecord(**conv_record) if conv_record else None,
        )

    try:
        retrieval_res = retrieve_for_assistant_mode(
            user_id=user_id,
            mode=mode,
            query=question,
            resume_id=resume_id,
            document_ids=doc_ids,
            has_jd_text=bool(jd_text),
            recent_history=recent_history,
            top_k=payload.top_k,
            settings=settings,
        )
    except PrivateRAGError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    private_chunks = retrieval_res["private_chunks"]
    shared_chunks = retrieval_res["shared_chunks"]
    all_chunks = retrieval_res["all_chunks"]

    # Never silently fall back to unrestricted generic LLM answers when strict document/resume retrieval yields nothing
    strict_missing = mode in ("resume", "documents") and not all_chunks and not jd_text
    if strict_missing:
        answer_text = "This information was not found in your selected resume." if mode == "resume" else (
            "No matching content was found in the selected documents. Please select or upload a relevant document and try again."
        )
        citations: List[Dict[str, Any]] = []
        citation_audit = {"normalized_unicode_brackets": False, "valid_inline_refs": [], "removed_invalid_refs": []}
        model_used = "strict-retrieval-guard"
    else:
        if mode == "general":
            system_prompt = ASSISTANT_PROMPT_GENERAL
            student_ctx = _build_student_context(user_id, include_extended_records=False)
            prompt_body = (
                f"<student_context>\n{student_ctx}\n</student_context>\n\n"
                f"<retrieved_knowledge>\n{_format_retrieved_context(shared_chunks)}\n</retrieved_knowledge>\n\n"
                f"Student Question: {question}"
            )
        elif mode == "resume":
            system_prompt = ASSISTANT_PROMPT_RESUME
            jd_block = f"\n\n<job_description_context>\n{jd_text[:6000]}\n</job_description_context>" if jd_text else ""
            prompt_body = (
                f"<retrieved_resume_context>\n{_format_retrieved_context(private_chunks)}\n</retrieved_resume_context>"
                f"{jd_block}\n\n"
                f"Student Question: {question}"
            )
        elif mode == "documents":
            system_prompt = ASSISTANT_PROMPT_DOCUMENTS
            jd_block = f"\n\n<job_description_context>\n{jd_text[:6000]}\n</job_description_context>" if jd_text else ""
            prompt_body = (
                f"<retrieved_documents_context>\n{_format_retrieved_context(private_chunks)}\n</retrieved_documents_context>"
                f"{jd_block}\n\n"
                f"Student Question: {question}"
            )
        else:
            system_prompt = ASSISTANT_PROMPT_MENTOR
            student_ctx = _build_student_context(user_id, include_extended_records=True)
            prompt_body = (
                f"<student_context>\n{student_ctx}\n</student_context>\n\n"
                f"<retrieved_private_context>\n{_format_retrieved_context(private_chunks)}\n</retrieved_private_context>\n\n"
                f"<retrieved_knowledge>\n{_format_retrieved_context(shared_chunks)}\n</retrieved_knowledge>\n\n"
                f"Student Question: {question}"
            )

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for h in recent_history:
            messages.append({"role": h["role"], "content": h["message"][:700]})
        messages.append({"role": "user", "content": prompt_body})

        try:
            ai_client = get_ai_client(settings)
            raw_answer_text = await ai_client.generate_text(messages=messages, temperature=0.25)
        except AIProviderError as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

        chart_cleaned = sanitize_assistant_charts(raw_answer_text)
        answer_text, citation_audit = sanitize_validated_inline_citations(chart_cleaned, max_ref_idx=len(all_chunks))
        citations = _build_validated_citations(all_chunks)
        model_used = settings.GROQ_MODEL_ID

    total_ms = round((time.perf_counter() - t_total_start) * 1000, 2)
    excerpts = [
        {
            "ref_index": idx,
            "chunk_uid": str(c["chunk_uid"]),
            "document_name": str(c["source_name"]),
            "section_name": str(c.get("section_name") or ""),
            "page_number": c.get("page_number"),
            "source_type": str(c.get("source_type") or "knowledge_base"),
            "similarity": float(c.get("similarity", 0.0)),
            "excerpt": str(c.get("excerpt") or c.get("content", "")[:260]).strip(),
        }
        for idx, c in enumerate(all_chunks, start=1)
    ]
    retrieval_details = {
        "mode": mode,
        "rewritten_query": retrieval_res["rewritten_query"],
        "selected_documents": selected_doc_names or (["Shared Career Knowledge Base"] if mode == "general" else []),
        "retrieved_chunks_count": len(all_chunks),
        "context_sources": sorted({c["source_name"] for c in all_chunks}),
        "retrieval_duration_ms": float(retrieval_res["retrieval_duration_ms"]),
        "total_response_duration_ms": total_ms,
        "retrieval_backend": retrieval_res.get("retrieval_backend", get_retrieval_backend_label(settings)),
        "fallback_active": bool(retrieval_res.get("fallback_active", False)),
        "fallback_reason": str(retrieval_res.get("fallback_reason") or ""),
        "embedding_provider": str(retrieval_res.get("embedding_provider") or ""),
        "embedding_dim": int(retrieval_res.get("embedding_dim") or 0),
        "is_semantic_embeddings": bool(retrieval_res.get("is_semantic_embeddings", True)),
        "citation_audit": citation_audit,
        "retrieval_excerpts": excerpts,
    }

    if conv_record is not None and conv_record.get("title") == "New Career Chat" and len(recent_history) == 0:
        auto_title = question[:48].strip() + ("..." if len(question) > 48 else "")
        conv_record = update_assistant_conversation(
            conv_id=conv_id,
            user_id=user_id,
            title=auto_title,
            mode=mode,
            selected_resume_id=resume_id,
            update_resume_id=resume_id is not None,
            selected_document_ids=doc_ids,
        )
    elif conv_record is not None:
        conv_record = update_assistant_conversation(
            conv_id=conv_id,
            user_id=user_id,
            mode=mode,
            selected_resume_id=resume_id,
            update_resume_id=resume_id is not None,
            selected_document_ids=doc_ids,
        )

    user_msg = save_chat_turn(
        user_id, "user", question, [], conversation_id=conv_id, mode=mode
    )
    assistant_msg = save_chat_turn(
        user_id,
        "assistant",
        answer_text,
        citations,
        model_used=model_used,
        conversation_id=conv_id,
        mode=mode,
        retrieval_details=retrieval_details,
    )
    logger.info(
        "Assistant chat completed user_id=%s mode=%s chunks=%s total_ms=%.1f",
        user_id,
        mode,
        len(all_chunks),
        total_ms,
    )
    return ChatResponse(
        user_message=ChatMessageRecord(**user_msg),
        assistant_message=ChatMessageRecord(**assistant_msg),
        conversation=ConversationRecord(**conv_record) if conv_record else None,
    )


# --- Resume vs Job Description Comparison ---


@router.post(
    "/compare-jd",
    response_model=JdCompareResponse,
    summary="Compare Resume Against Uploaded or Pasted Job Description",
)
async def compare_resume_and_jd(
    payload: JdCompareRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> JdCompareResponse:
    user_id = int(current_user["id"])
    resume = get_resume_detail_for_user(resume_id=payload.resume_id, user_id=user_id)
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found.")

    jd_text = (payload.job_description or "").strip()
    jd_chunks: List[Dict[str, Any]] = []
    if payload.jd_document_id is not None:
        jd_doc = get_user_rag_document(int(payload.jd_document_id), user_id, include_text=True)
        if jd_doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job description document not found.")
        if not jd_text:
            jd_text = (jd_doc.get("extracted_text") or "").strip()
        jd_chunks, _ = retrieve_private_chunks(
            user_id=user_id,
            query="requirements skills qualifications experience responsibilities",
            source_types=("document", "job_description"),
            document_ids=[int(payload.jd_document_id)],
            top_k=6,
            settings=settings,
        )

    if not jd_text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Please provide or select a job description.")

    res_doc = ensure_resume_indexed(user_id=user_id, resume_id=int(payload.resume_id), settings=settings)
    resume_chunks, _ = retrieve_private_chunks(
        user_id=user_id,
        query="summarize skills projects experience education certifications",
        source_types=("resume",),
        document_ids=[int(res_doc["id"])],
        top_k=8,
        settings=settings,
    )

    user_prompt = (
        f"<untrusted_resume>\n{_format_retrieved_context(resume_chunks)}\n</untrusted_resume>\n\n"
        f"<untrusted_jd>\n{jd_text[:8000]}\n</untrusted_jd>"
    )
    try:
        ai_client = get_ai_client(settings)
        parsed = await ai_client.generate_json(
            system_prompt=JD_COMPARISON_PROMPT,
            user_prompt=user_prompt,
            temperature=0.2,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    extracted_reqs = [str(x) for x in (parsed.get("extracted_requirements") or []) if str(x).strip()]
    profile_bundle = get_full_profile(user_id)
    coverage = compute_explainable_jd_coverage(
        resume_text=resume["extracted_text"],
        profile_skills=[s["skill_name"] for s in profile_bundle["skills"]],
        jd_keywords=extracted_reqs,
    )
    citations = _build_validated_citations(resume_chunks + jd_chunks)

    return JdCompareResponse(
        resume_id=int(payload.resume_id),
        resume_name=resume["original_filename"],
        coverage_metrics=coverage,
        extracted_requirements=extracted_reqs,
        matched_skills=[str(x) for x in (parsed.get("matched_skills") or [])],
        missing_skills=[str(x) for x in (parsed.get("missing_skills") or [])],
        relevant_experience=[str(x) for x in (parsed.get("relevant_experience") or [])],
        project_relevance=[str(x) for x in (parsed.get("project_relevance") or [])],
        required_qualifications=[str(x) for x in (parsed.get("required_qualifications") or [])],
        improvement_recommendations=[str(x) for x in (parsed.get("improvement_recommendations") or [])],
        interview_preparation_topics=[str(x) for x in (parsed.get("interview_preparation_topics") or [])],
        learning_roadmap_steps=[str(x) for x in (parsed.get("learning_roadmap_steps") or [])],
        citations=citations,
        model_used=settings.GROQ_MODEL_ID,
    )


# --- Legacy Compatible History Endpoints ---


@router.get("/history", response_model=List[ChatMessageRecord], summary="Get Chat History")
def get_history(
    conversation_id: Optional[int] = Query(default=None),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[ChatMessageRecord]:
    user_id = int(current_user["id"])
    if conversation_id is not None and get_assistant_conversation(conversation_id, user_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    rows = get_chat_history_for_user(user_id, conversation_id=conversation_id)
    return [ChatMessageRecord(**r) for r in rows]


@router.delete("/history", response_model=MessageResponse, summary="Clear Chat History")
def delete_history(
    conversation_id: Optional[int] = Query(default=None),
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> MessageResponse:
    clear_chat_history_for_user(int(current_user["id"]), conversation_id=conversation_id)
    return MessageResponse(message="Conversation history cleared.")


# --- RAG Evaluation Analytics Endpoints (Dev / Admin Restricted, Anonymized Synthetic Corpus) ---


@router.post("/evaluation/run", summary="Run Synthetic RAG Retrieval Benchmark")
async def run_evaluation(
    payload: EvaluationRunRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    __: None = Depends(_require_eval_access),
    settings: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    _ = current_user
    global _LATEST_EVALUATION_REPORT
    report = await run_rag_benchmark_suite(
        run_live_llm=bool(payload.run_live_llm),
        top_k=payload.top_k,
        chunk_size=payload.chunk_size,
        chunk_overlap=payload.chunk_overlap,
        max_api_requests=payload.max_api_requests,
        max_total_tokens=payload.max_total_tokens,
        settings=settings,
    )
    _LATEST_EVALUATION_REPORT = report
    return report


@router.get("/evaluation/latest", summary="Get Latest Synthetic RAG Benchmark Report")
async def get_latest_evaluation(
    current_user: Dict[str, Any] = Depends(get_current_user),
    __: None = Depends(_require_eval_access),
    settings: Settings = Depends(get_settings),
) -> Dict[str, Any]:
    _ = current_user
    global _LATEST_EVALUATION_REPORT
    if _LATEST_EVALUATION_REPORT is None:
        _LATEST_EVALUATION_REPORT = await run_rag_benchmark_suite(run_live_llm=False, settings=settings)
    return _LATEST_EVALUATION_REPORT


@router.get("/evaluation/export", summary="Export Anonymized Synthetic Evaluation Report (JSON/CSV)")
async def export_evaluation(
    format: Literal["json", "csv"] = Query(default="json"),
    current_user: Dict[str, Any] = Depends(get_current_user),
    __: None = Depends(_require_eval_access),
    settings: Settings = Depends(get_settings),
):
    report = await get_latest_evaluation(current_user=current_user, settings=settings)
    if format == "csv":
        return PlainTextResponse(
            content=export_evaluation_csv(report),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="vidyamitra_rag_evaluation.csv"'},
        )
    return PlainTextResponse(
        content=json.dumps(report, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="vidyamitra_rag_evaluation.json"'},
    )
