from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status

from app.ai.groq_client import AIProviderError, get_ai_client
from app.ai.prompts import RAG_ASSISTANT_SYSTEM_PROMPT
from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.assistant_repository import (
    clear_chat_history_for_user,
    get_chat_history_for_user,
    save_chat_turn,
)
from app.database.profile_repository import get_full_profile
from app.database.skills_repository import list_skill_gaps_for_user
from app.rag.knowledge_rag import KnowledgeBaseError, retrieve_relevant_chunks
from app.schemas.assistant import ChatMessageRecord, ChatRequest, ChatResponse
from app.schemas.auth import MessageResponse

router = APIRouter(prefix="/assistant", tags=["AI Career Assistant"])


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
        f"Verified Skills: {', '.join(skills_list) or 'None recorded'}\n"
        f"Latest Skill Gap Target: {latest_gap}"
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
        answer_text = await ai_client.generate_text(messages=messages, temperature=0.3)
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    citations = [
        {
            "source_name": c["source_name"],
            "category": c["category"],
            "similarity": c["similarity"],
        }
        for c in retrieved
    ]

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
