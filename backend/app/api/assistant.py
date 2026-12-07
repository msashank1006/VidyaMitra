import json
import math
import re
from typing import Any, Dict, List, Literal
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.ai.groq_client import AIProviderError, get_ai_client
from app.ai.prompts import RAG_ASSISTANT_SYSTEM_PROMPT
from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.assistant_repository import (
    clear_chat_history_for_user,
    get_chat_history_for_user,
    save_chat_turn,
)
from app.database.profile_repository import get_dashboard_aggregates, get_full_profile
from app.database.skills_repository import list_skill_gaps_for_user
from app.rag.knowledge_rag import KnowledgeBaseError, retrieve_relevant_chunks
from app.schemas.assistant import ChatMessageRecord, ChatRequest, ChatResponse
from app.schemas.auth import MessageResponse

router = APIRouter(prefix="/assistant", tags=["AI Career Assistant"])

_CHART_FENCE_RE = re.compile(r"```chart\s*\n?([\s\S]*?)```", re.IGNORECASE)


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


def sanitize_assistant_charts(text: str) -> str:
    """Validate ```chart JSON blocks strictly; strip malformed or unsupported blocks."""

    def _replace(match: re.Match) -> str:
        raw_json = match.group(1).strip()
        try:
            parsed = json.loads(raw_json)
            if not isinstance(parsed, dict):
                return ""
            validated = _ValidatedChartBlock(**parsed)
            clean_json = json.dumps(validated.model_dump(), ensure_ascii=True, separators=(",", ":"))
            return f"```chart\n{clean_json}\n```"
        except (ValueError, TypeError, ValidationError):
            return ""

    cleaned = _CHART_FENCE_RE.sub(_replace, text or "")
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


@router.post("/chat", response_model=ChatResponse, summary="Ask RAG-Powered Career Assistant")
async def chat_with_assistant(
    payload: ChatRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> ChatResponse:
    user_id = int(current_user["id"])
    question = payload.message.strip()

    # Gather authenticated student's own context
    bundle = get_full_profile(user_id)
    profile = bundle["profile"]
    skills_list = [s["skill_name"] for s in bundle["skills"]][:20]
    gaps = list_skill_gaps_for_user(user_id)
    latest_gap = gaps[0]["target_role"] if gaps else "None"
    agg = get_dashboard_aggregates(user_id)
    resume_score_txt = (
        f"{agg['latest_resume_score']}/100" if agg.get("latest_resume_score") is not None else "Not evaluated"
    )
    interview_avg_txt = (
        f"{agg['average_interview_score']}/100" if agg.get("average_interview_score") is not None else "No interviews yet"
    )

    # Retrieve relevant knowledge base chunks
    retrieved: List[Dict[str, Any]] = []
    try:
        retrieved = retrieve_relevant_chunks(question, top_k=settings.RAG_TOP_K)
    except KnowledgeBaseError:
        retrieved = []

    context_blocks = [
        f"[{c['source_name']} | {c['category']}] {c['content']}" for c in retrieved
    ]
    context_text = "\n\n".join(context_blocks) if context_blocks else "No knowledge base documents retrieved."

    student_context = (
        f"Student Target Role: {profile.get('target_role') or 'Not specified'}\n"
        f"Education: {profile.get('education') or 'Not specified'} {profile.get('branch') or ''}\n"
        f"Verified Skills ({len(bundle['skills'])} total): {', '.join(skills_list) or 'None recorded'}\n"
        f"Latest Skill Gap Target: {latest_gap}\n"
        f"Latest Resume Score: {resume_score_txt}\n"
        f"Average Interview Score: {interview_avg_txt}\n"
        f"Learning Tasks Completed: {agg.get('completed_learning_tasks', 0)}/{agg.get('total_learning_tasks', 0)}"
    )

    recent_history = get_chat_history_for_user(user_id, limit=6)
    messages = [{"role": "system", "content": RAG_ASSISTANT_SYSTEM_PROMPT}]
    for h in recent_history:
        messages.append({"role": h["role"], "content": h["message"][:800]})

    user_prompt = (
        f"<student_context>\n{student_context}\n</student_context>\n\n"
        f"<retrieved_context>\n{context_text}\n</retrieved_context>\n\n"
        f"Student Question: {question}"
    )
    messages.append({"role": "user", "content": user_prompt})

    try:
        ai_client = get_ai_client(settings)
        raw_answer_text = await ai_client.generate_text(messages=messages, temperature=0.3)
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    answer_text = sanitize_assistant_charts(raw_answer_text)

    unique_citations: Dict[tuple, Dict[str, Any]] = {}
    for c in retrieved:
        key = (str(c["source_name"]), str(c["category"]))
        sim = float(c["similarity"])
        if key not in unique_citations or sim > float(unique_citations[key]["similarity"]):
            unique_citations[key] = {
                "source_name": c["source_name"],
                "category": c["category"],
                "similarity": sim,
            }
    citations = sorted(
        unique_citations.values(),
        key=lambda item: float(item["similarity"]),
        reverse=True,
    )

    user_msg = save_chat_turn(user_id, "user", question, [])
    assistant_msg = save_chat_turn(
        user_id, "assistant", answer_text, citations, model_used=settings.GROQ_MODEL_ID
    )
    return ChatResponse(
        user_message=ChatMessageRecord(**user_msg),
        assistant_message=ChatMessageRecord(**assistant_msg),
    )


@router.get("/history", response_model=List[ChatMessageRecord], summary="Get Chat History")
def get_history(current_user: Dict[str, Any] = Depends(get_current_user)) -> List[ChatMessageRecord]:
    rows = get_chat_history_for_user(int(current_user["id"]))
    return [ChatMessageRecord(**r) for r in rows]


@router.delete("/history", response_model=MessageResponse, summary="Clear Chat History")
def delete_history(
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> MessageResponse:
    clear_chat_history_for_user(int(current_user["id"]))
    return MessageResponse(message="Conversation history cleared.")
