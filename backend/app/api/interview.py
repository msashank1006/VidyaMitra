from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError

from app.ai.groq_client import AIProviderError, get_ai_client
from app.ai.prompts import INTERVIEW_EVALUATION_SYSTEM_PROMPT, INTERVIEW_GENERATION_SYSTEM_PROMPT
from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.interview_repository import (
    create_interview_with_questions,
    get_interview_question_row,
    get_interview_session_detail,
    list_interview_sessions_for_user,
    save_interview_answer_evaluation,
)
from app.schemas.interview import (
    AnswerEvaluationResult,
    InterviewAnswerSubmitRequest,
    InterviewSessionDetail,
    InterviewStartRequest,
)

router = APIRouter(prefix="/interview", tags=["Interview Trainer"])


@router.post("/start", response_model=InterviewSessionDetail, status_code=status.HTTP_201_CREATED, summary="Start Mock Interview")
async def start_interview(
    payload: InterviewStartRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    prompt = (
        f"Job Role: {payload.job_role.strip()}\n"
        f"Interview Category: {payload.interview_type}\n"
        f"Difficulty: {payload.difficulty}\n"
        f"Number of Questions: {payload.num_questions}"
    )
    try:
        ai_client = get_ai_client(settings)
        raw = await ai_client.generate_json(INTERVIEW_GENERATION_SYSTEM_PROMPT, prompt, temperature=0.4)
        q_items = raw.get("questions") or []
        questions = [str(item["question_text"]).strip() for item in q_items if item.get("question_text")]
        if not questions:
            raise ValueError("No questions generated.")
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid interview questions from AI.") from exc

    session = create_interview_with_questions(
        user_id=user_id,
        job_role=payload.job_role.strip(),
        interview_type=payload.interview_type,
        difficulty=payload.difficulty,
        questions=questions[: payload.num_questions],
    )
    return InterviewSessionDetail(**session)


@router.post("/answer", response_model=InterviewSessionDetail, summary="Submit and Evaluate Answer")
async def submit_answer(
    payload: InterviewAnswerSubmitRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    q_row = get_interview_question_row(payload.session_id, payload.question_number, user_id)
    if q_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview question not found.")
    if q_row["user_answer"]:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This question has already been answered.")

    prompt = (
        f"Job Role: {q_row['job_role']}\n"
        f"Difficulty: {q_row['difficulty']}\n"
        f"Question: {q_row['question_text']}\n"
        f"Candidate Answer: {payload.user_answer.strip()}"
    )
    try:
        ai_client = get_ai_client(settings)
        raw = await ai_client.generate_json(INTERVIEW_EVALUATION_SYSTEM_PROMPT, prompt, temperature=0.2)
        validated = AnswerEvaluationResult(**raw)
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid evaluation schema from AI.") from exc

    try:
        updated = save_interview_answer_evaluation(
            session_id=payload.session_id,
            question_number=payload.question_number,
            user_id=user_id,
            user_answer=payload.user_answer.strip(),
            score=validated.score,
            evaluation_payload=validated.model_dump(),
            model_used=settings.GROQ_MODEL_ID,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return InterviewSessionDetail(**updated)


@router.get("/history", response_model=List[InterviewSessionDetail], summary="List Interview History")
def get_interview_history(current_user: Dict[str, Any] = Depends(get_current_user)) -> List[InterviewSessionDetail]:
    sessions = list_interview_sessions_for_user(int(current_user["id"]))
    return [InterviewSessionDetail(**s) for s in sessions if s]


@router.get("/sessions/{session_id}", response_model=InterviewSessionDetail, summary="Get Interview Session")
def get_session(session_id: int, current_user: Dict[str, Any] = Depends(get_current_user)) -> InterviewSessionDetail:
    sess = get_interview_session_detail(session_id, int(current_user["id"]))
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    return InterviewSessionDetail(**sess)
