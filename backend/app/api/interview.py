from typing import Any, Dict, List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import ValidationError

from app.ai.groq_client import AIProviderError, get_ai_client
from app.ai.groq_stt import (
    SUPPORTED_AUDIO_EXTENSIONS,
    SUPPORTED_LANGUAGES,
    AudioValidationError,
    get_stt_client,
)
from app.ai.prompts import (
    INTERVIEW_FOLLOWUP_SYSTEM_PROMPT,
    INTERVIEW_GENERATION_SYSTEM_PROMPT,
)
from app.api.dependencies import get_current_user, require_csrf
from app.config import Settings, get_settings
from app.database.career_repository import list_career_plans_for_user
from app.database.interview_repository import (
    append_followup_question,
    begin_interview_session,
    complete_interview_with_report,
    create_interview_with_questions,
    delete_interview_session,
    get_interview_question_row,
    get_interview_session_detail,
    list_interview_sessions_for_user,
    list_monitoring_events,
    mark_question_skipped,
    record_monitoring_events_batch,
    save_interview_answer_evaluation,
    save_interview_consent,
    save_reassessed_answer,
    save_system_check_result,
    update_session_lifecycle,
)
from app.database.profile_repository import list_user_skills
from app.database.resume_repository import list_resumes_for_user
from app.schemas.interview import (
    ConsentSubmitRequest,
    InterviewAnswerSubmitRequest,
    InterviewCapabilitiesResponse,
    InterviewSessionDetail,
    InterviewStartRequest,
    MonitoringEventsBatchRequest,
    ReassessTranscriptRequest,
    SkipQuestionRequest,
    SpokenAnswerSubmitRequest,
    SystemCheckSubmitRequest,
    TranscriptionResponse,
)
from app.services.interview_evaluator import (
    SUPPORTED_ANSWER_FORMATS,
    SUPPORTED_PROGRAMMING_LANGUAGES,
    analyze_transcript_integrity,
    evaluate_interview_submission,
    normalize_answer_format,
    normalize_programming_language,
)
from app.services.interview_report import build_final_interview_report
from app.services.speech_analytics import compute_speech_metrics

router = APIRouter(prefix="/interview", tags=["Interview Trainer"])


@router.get("/capabilities", response_model=InterviewCapabilitiesResponse, summary="Get Interview Audio & STT Capabilities")
def get_interview_capabilities(
    current_user: Dict[str, Any] = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> InterviewCapabilitiesResponse:
    _ = current_user
    api_key = settings.GROQ_API_KEY.strip()
    stt_configured = bool(api_key and "your_groq" not in api_key.lower())
    return InterviewCapabilitiesResponse(
        stt_configured=stt_configured,
        stt_provider="groq_whisper",
        stt_model=settings.GROQ_STT_MODEL_ID.strip() or "whisper-large-v3-turbo",
        max_audio_mb=settings.MAX_AUDIO_UPLOAD_SIZE_MB,
        max_answer_seconds=settings.MAX_VOICE_ANSWER_DURATION_SECONDS,
        supported_formats=[ext.lstrip(".") for ext in SUPPORTED_AUDIO_EXTENSIONS],
        supported_languages=list(SUPPORTED_LANGUAGES),
        supported_answer_formats=list(SUPPORTED_ANSWER_FORMATS),
        supported_programming_languages=list(SUPPORTED_PROGRAMMING_LANGUAGES),
        code_execution_mode="reviewed_not_executed",
        rubric_version=settings.INTERVIEW_RUBRIC_VERSION,
    )


@router.post("/start", response_model=InterviewSessionDetail, status_code=status.HTTP_201_CREATED, summary="Start Mock Interview")
async def start_interview(
    payload: InterviewStartRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    prompt_parts = [
        f"Job Role: {payload.job_role.strip()}",
        f"Interview Category: {payload.interview_type}",
        f"Difficulty: {payload.difficulty}",
        f"Number of Questions: {payload.num_questions}",
        f"Interview Mode: {payload.interview_mode}",
    ]
    if payload.use_resume:
        resumes = list_resumes_for_user(user_id)
        if resumes:
            snippet = (resumes[0].get("extracted_text") or "")[:1800]
            if snippet:
                prompt_parts.append(f"<untrusted_resume>\n{snippet}\n</untrusted_resume>")
    if payload.job_description.strip():
        prompt_parts.append(
            f"<untrusted_job_description>\n{payload.job_description.strip()[:1800]}\n</untrusted_job_description>"
        )

    prompt = "\n".join(prompt_parts)
    try:
        ai_client = get_ai_client(settings)
        raw = await ai_client.generate_json(INTERVIEW_GENERATION_SYSTEM_PROMPT, prompt, temperature=0.4)
        q_items = raw.get("questions") or []
        questions = []
        for item in q_items:
            q_text = str(item.get("question_text") or "").strip()
            if not q_text:
                continue
            fmt = normalize_answer_format(
                item.get("answer_format"),
                interview_type=payload.interview_type,
                interview_mode=payload.interview_mode,
                question_text=q_text,
            )
            p_lang = normalize_programming_language(item.get("preferred_language"), fmt)
            questions.append(
                {
                    "question_text": q_text,
                    "answer_format": fmt,
                    "programming_language": p_lang,
                }
            )
        if not questions:
            raise ValueError("No questions generated.")
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid interview questions from AI.") from exc

    config_payload = {
        "base_num_questions": payload.num_questions,
        "enable_followup": payload.enable_followup,
        "followups_added": 0,
        "max_followups": 2 if payload.enable_followup else 0,
    }
    session = create_interview_with_questions(
        user_id=user_id,
        job_role=payload.job_role.strip(),
        interview_type=payload.interview_type,
        difficulty=payload.difficulty,
        questions=questions[: payload.num_questions],
        interview_mode=payload.interview_mode,
        duration_minutes=payload.duration_minutes,
        language=payload.language.strip().lower(),
        use_resume=payload.use_resume,
        job_description=payload.job_description.strip(),
        config_payload=config_payload,
        rubric_version=settings.INTERVIEW_RUBRIC_VERSION,
    )
    return InterviewSessionDetail(**session)


@router.post("/sessions/{session_id}/consent", response_model=InterviewSessionDetail, summary="Record Interview Consent")
def submit_consent(
    session_id: int,
    payload: ConsentSubmitRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    existing = get_interview_session_detail(session_id, user_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")

    mode = existing.get("interview_mode", "text")
    if mode in ("voice", "proctored_video") and (
        not payload.microphone_audio_consented or not payload.external_transcription_consented
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Microphone audio and external transcription consent are required for voice/video interviews.",
        )
    if mode == "proctored_video" and (
        not payload.camera_monitoring_consented or not payload.browser_monitoring_consented
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Camera and browser monitoring consent are required for proctored video interviews.",
        )

    try:
        updated = save_interview_consent(session_id, user_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return InterviewSessionDetail(**updated)


@router.post("/sessions/{session_id}/system-check", response_model=InterviewSessionDetail, summary="Save Pre-Interview System Check")
def submit_system_check(
    session_id: int,
    payload: SystemCheckSubmitRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    try:
        updated = save_system_check_result(
            session_id=session_id,
            user_id=user_id,
            checks_payload=payload.checks,
            room_check_status=payload.room_check_status,
            mandatory_passed=payload.mandatory_passed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    return InterviewSessionDetail(**updated)


@router.post("/sessions/{session_id}/begin", response_model=InterviewSessionDetail, summary="Begin Voice or Proctored Video Interview")
def begin_session(
    session_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    try:
        updated = begin_interview_session(session_id, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    return InterviewSessionDetail(**updated)


@router.post("/sessions/{session_id}/transcribe", response_model=TranscriptionResponse, summary="Transcribe Spoken Answer Audio")
async def transcribe_answer_audio(
    session_id: int,
    question_number: int = Form(..., ge=1),
    audio: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> TranscriptionResponse:
    user_id = int(current_user["id"])
    sess = get_interview_session_detail(session_id, user_id)
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    if sess.get("lifecycle_status") != "in_progress":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Interview session is not currently in progress.")
    q_row = get_interview_question_row(session_id, question_number, user_id)
    if q_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview question not found.")
    if q_row["user_answer"] or q_row.get("is_skipped"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This question has already been submitted.")

    max_bytes = max(1, settings.MAX_AUDIO_UPLOAD_SIZE_MB) * 1024 * 1024
    raw_bytes = await audio.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Audio file exceeds {settings.MAX_AUDIO_UPLOAD_SIZE_MB} MB limit.",
        )

    stt_client = get_stt_client(settings)
    try:
        res = await stt_client.transcribe(
            raw_bytes=raw_bytes,
            filename=audio.filename or "answer.webm",
            content_type=audio.content_type or "audio/webm",
            language=sess.get("language") or "en",
        )
    except AudioValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    quality_flags = analyze_transcript_integrity(
        question_text=q_row["question_text"],
        transcript=res.text,
        recorded_duration_seconds=res.duration_seconds,
    )

    return TranscriptionResponse(
        transcript=res.text,
        language=res.language,
        duration_seconds=res.duration_seconds,
        segments=res.segments,
        model_used=res.model_used,
        provider=res.provider,
        is_empty=len(res.text.strip()) == 0,
        quality_flags=quality_flags,
    )


async def _handle_spoken_or_hybrid_submission(
    session_id: int,
    payload: SpokenAnswerSubmitRequest,
    user_id: int,
    settings: Settings,
) -> InterviewSessionDetail:
    q_row = get_interview_question_row(session_id, payload.question_number, user_id)
    if q_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview question not found.")
    if q_row["user_answer"] or q_row.get("is_skipped"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This question has already been answered or skipped.")

    clean_transcript = payload.transcript.strip()
    clean_typed = payload.typed_answer.strip()
    clean_code = payload.submitted_code.strip()

    if len(clean_transcript) < 3 and len(clean_typed) < 3 and len(clean_code) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No spoken answer, typed explanation, or code was detected. Please retry or skip this question.",
        )

    effective_format = normalize_answer_format(
        payload.answer_format or q_row.get("answer_format"),
        interview_type=q_row.get("category_label") or q_row["interview_type"],
        interview_mode=q_row.get("interview_mode") or "voice",
        question_text=q_row["question_text"],
    )
    effective_lang = normalize_programming_language(
        payload.programming_language or q_row.get("programming_language"),
        effective_format,
    )

    try:
        reconciled, quality_flags, _static = await evaluate_interview_submission(
            settings=settings,
            job_role=q_row["job_role"],
            category_label=q_row.get("category_label") or q_row["interview_type"],
            difficulty=q_row["difficulty"],
            question_text=q_row["question_text"],
            answer_format=effective_format,
            spoken_transcript=clean_transcript,
            typed_answer=clean_typed,
            submitted_code=clean_code,
            programming_language=effective_lang,
            recorded_duration_seconds=payload.recorded_duration_seconds,
            audio_metadata=payload.audio_metadata,
            is_spoken_mode=bool(clean_transcript),
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid evaluation schema from AI.") from exc

    speech_metrics = (
        compute_speech_metrics(
            transcript=clean_transcript,
            recorded_duration_seconds=payload.recorded_duration_seconds,
            segments=payload.segments,
            local_speaking_seconds=payload.local_speaking_seconds,
            structure_score=reconciled.structure_score or reconciled.rubric.clarity,
        )
        if clean_transcript
        else {}
    )

    combined_parts = []
    if clean_transcript:
        combined_parts.append(clean_transcript)
    if clean_typed:
        combined_parts.append(clean_typed)
    if clean_code:
        combined_parts.append(f"[{effective_lang or 'code'}]\n{clean_code}")
    combined_answer = "\n\n".join(combined_parts)

    try:
        updated = save_interview_answer_evaluation(
            session_id=session_id,
            question_number=payload.question_number,
            user_id=user_id,
            user_answer=combined_answer,
            transcript_text=clean_transcript,
            original_transcript=clean_transcript,
            answer_format=effective_format,
            typed_answer=clean_typed,
            submitted_code=clean_code,
            programming_language=effective_lang,
            code_evaluation_payload=reconciled.code_evaluation.model_dump() if reconciled.code_evaluation else {},
            transcription_quality_flags=quality_flags,
            scoring_rubric_version=settings.INTERVIEW_RUBRIC_VERSION,
            audio_metadata=payload.audio_metadata,
            speech_metrics=speech_metrics,
            score=reconciled.score,
            evaluation_payload=reconciled.model_dump(),
            model_used=settings.GROQ_MODEL_ID,
            auto_complete_session=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    cfg = updated.get("config") or {}
    if (
        cfg.get("enable_followup")
        and len(updated.get("questions") or []) == payload.question_number
        and int(cfg.get("followups_added", 0)) < int(cfg.get("max_followups", 0))
    ):
        try:
            ai_client = get_ai_client(settings)
            f_prompt = (
                f"Job Role: {q_row['job_role']}\n"
                f"Previous Question: {q_row['question_text']}\n"
                f"<untrusted_transcript>\n{(clean_transcript or clean_typed or clean_code)[:1500]}\n</untrusted_transcript>"
            )
            f_raw = await ai_client.generate_json(INTERVIEW_FOLLOWUP_SYSTEM_PROMPT, f_prompt, temperature=0.4)
            f_text = str(f_raw.get("question_text") or "").strip()
            if f_text:
                append_followup_question(session_id, user_id, f_text, answer_format="voice_explanation")
                updated = get_interview_session_detail(session_id, user_id)
        except Exception:
            pass

    return InterviewSessionDetail(**updated)


@router.post("/sessions/{session_id}/spoken-answer", response_model=InterviewSessionDetail, summary="Submit Spoken Transcript & Evaluate")
async def submit_spoken_answer(
    session_id: int,
    payload: SpokenAnswerSubmitRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> InterviewSessionDetail:
    return await _handle_spoken_or_hybrid_submission(session_id, payload, int(current_user["id"]), settings)


@router.post("/sessions/{session_id}/hybrid-answer", response_model=InterviewSessionDetail, summary="Submit Hybrid Voice, Typed, or Code Answer")
async def submit_hybrid_answer(
    session_id: int,
    payload: SpokenAnswerSubmitRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> InterviewSessionDetail:
    return await _handle_spoken_or_hybrid_submission(session_id, payload, int(current_user["id"]), settings)


@router.post("/sessions/{session_id}/skip", response_model=InterviewSessionDetail, summary="Skip Interview Question")
def skip_question(
    session_id: int,
    payload: SkipQuestionRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    try:
        updated = mark_question_skipped(session_id, payload.question_number, user_id, reason=payload.reason)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    return InterviewSessionDetail(**updated)


@router.post("/sessions/{session_id}/events", summary="Record Debounced Monitoring Events")
def record_events(
    session_id: int,
    payload: MonitoringEventsBatchRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> Dict[str, Any]:
    user_id = int(current_user["id"])
    try:
        inserted = record_monitoring_events_batch(
            session_id=session_id,
            user_id=user_id,
            events=[evt.model_dump() for evt in payload.events],
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"recorded": inserted}


@router.post("/sessions/{session_id}/complete", response_model=InterviewSessionDetail, summary="Complete Interview & Generate Final Report")
def complete_interview(
    session_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    sess = get_interview_session_detail(session_id, user_id)
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")

    events = list_monitoring_events(session_id, user_id)
    skills = [s.get("skill_name", "") for s in list_user_skills(user_id)]
    plans = list_career_plans_for_user(user_id)
    tasks: List[Dict[str, Any]] = []
    for p in plans[:2]:
        tasks.extend(p.get("tasks") or [])

    report = build_final_interview_report(
        session=sess,
        events=events,
        user_skills=skills,
        roadmap_tasks=tasks,
    )
    overall = report["overall_performance"]["overall_score"]
    updated = complete_interview_with_report(
        session_id=session_id,
        user_id=user_id,
        overall_score=overall,
        report_payload=report,
    )
    return InterviewSessionDetail(**updated)


@router.post("/sessions/{session_id}/cancel", response_model=InterviewSessionDetail, summary="Cancel Interview Session")
def cancel_interview(
    session_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    try:
        updated = update_session_lifecycle(session_id, user_id, "cancelled")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    return InterviewSessionDetail(**updated)


@router.post("/sessions/{session_id}/reassess", response_model=InterviewSessionDetail, summary="Post-Interview Transcript Reassessment")
async def reassess_transcript(
    session_id: int,
    payload: ReassessTranscriptRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
) -> InterviewSessionDetail:
    user_id = int(current_user["id"])
    sess = get_interview_session_detail(session_id, user_id)
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    if sess.get("lifecycle_status") != "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transcript review and reassessment are available only after completing the interview.",
        )

    q_row = get_interview_question_row(session_id, payload.question_number, user_id)
    if q_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview question not found.")

    effective_format = normalize_answer_format(
        q_row.get("answer_format"),
        interview_type=q_row.get("category_label") or q_row["interview_type"],
        interview_mode=q_row.get("interview_mode") or "voice",
        question_text=q_row["question_text"],
    )
    effective_code = payload.submitted_code if payload.submitted_code is not None else (q_row.get("submitted_code") or "")
    effective_lang = payload.programming_language if payload.programming_language is not None else (q_row.get("programming_language") or "")

    try:
        reconciled, quality_flags, _static = await evaluate_interview_submission(
            settings=settings,
            job_role=q_row["job_role"],
            category_label=q_row.get("category_label") or q_row["interview_type"],
            difficulty=q_row["difficulty"],
            question_text=q_row["question_text"],
            answer_format=effective_format,
            spoken_transcript=payload.corrected_transcript.strip(),
            submitted_code=effective_code,
            programming_language=effective_lang,
            is_spoken_mode=True,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid evaluation schema from AI.") from exc

    save_reassessed_answer(
        session_id=session_id,
        question_number=payload.question_number,
        user_id=user_id,
        corrected_transcript=payload.corrected_transcript.strip(),
        submitted_code=effective_code,
        programming_language=effective_lang,
        score=reconciled.score,
        evaluation_payload=reconciled.model_dump(),
        transcription_quality_flags=quality_flags,
        note=payload.note,
        model_used=settings.GROQ_MODEL_ID,
    )

    refreshed = get_interview_session_detail(session_id, user_id)
    events = list_monitoring_events(session_id, user_id)
    skills = [s.get("skill_name", "") for s in list_user_skills(user_id)]
    plans = list_career_plans_for_user(user_id)
    tasks: List[Dict[str, Any]] = []
    for p in plans[:2]:
        tasks.extend(p.get("tasks") or [])

    report = build_final_interview_report(refreshed, events, user_skills=skills, roadmap_tasks=tasks)
    final_sess = complete_interview_with_report(
        session_id=session_id,
        user_id=user_id,
        overall_score=report["overall_performance"]["overall_score"],
        report_payload=report,
    )
    return InterviewSessionDetail(**final_sess)


@router.get("/sessions/{session_id}/report", summary="Get Final Interview Report")
def get_interview_report(
    session_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    user_id = int(current_user["id"])
    sess = get_interview_session_detail(session_id, user_id)
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    if sess.get("final_report"):
        return sess["final_report"]
    events = list_monitoring_events(session_id, user_id)
    return build_final_interview_report(sess, events)


@router.delete("/sessions/{session_id}", summary="Delete Interview Record")
def remove_interview_session(
    session_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
    _: None = Depends(require_csrf),
) -> Dict[str, Any]:
    deleted = delete_interview_session(session_id, int(current_user["id"]))
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found.")
    return {"deleted": True, "session_id": session_id}


@router.post("/answer", response_model=InterviewSessionDetail, summary="Submit and Evaluate Text Answer")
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

    clean_typed = (payload.typed_answer or payload.user_answer or "").strip()
    clean_code = (payload.submitted_code or "").strip()
    if len(clean_typed) < 5 and len(clean_code) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a written answer or code solution (at least 5 characters).",
        )

    effective_format = normalize_answer_format(
        payload.answer_format or q_row.get("answer_format"),
        interview_type=q_row.get("category_label") or q_row["interview_type"],
        interview_mode=q_row.get("interview_mode") or "text",
        question_text=q_row["question_text"],
    )
    effective_lang = normalize_programming_language(
        payload.programming_language or q_row.get("programming_language"),
        effective_format,
    )

    try:
        reconciled, quality_flags, _static = await evaluate_interview_submission(
            settings=settings,
            job_role=q_row["job_role"],
            category_label=q_row.get("category_label") or q_row["interview_type"],
            difficulty=q_row["difficulty"],
            question_text=q_row["question_text"],
            answer_format=effective_format,
            typed_answer=clean_typed,
            submitted_code=clean_code,
            programming_language=effective_lang,
            is_spoken_mode=False,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Invalid evaluation schema from AI.") from exc

    combined_answer = "\n\n".join(
        p for p in (clean_typed, f"[{effective_lang or 'code'}]\n{clean_code}" if clean_code else "") if p
    )
    try:
        updated = save_interview_answer_evaluation(
            session_id=payload.session_id,
            question_number=payload.question_number,
            user_id=user_id,
            user_answer=combined_answer,
            answer_format=effective_format,
            typed_answer=clean_typed,
            submitted_code=clean_code,
            programming_language=effective_lang,
            code_evaluation_payload=reconciled.code_evaluation.model_dump() if reconciled.code_evaluation else {},
            transcription_quality_flags=quality_flags,
            scoring_rubric_version=settings.INTERVIEW_RUBRIC_VERSION,
            score=reconciled.score,
            evaluation_payload=reconciled.model_dump(),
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
