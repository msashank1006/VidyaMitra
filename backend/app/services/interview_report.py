from typing import Any, Dict, List, Optional


def build_final_interview_report(
    session: Dict[str, Any],
    events: List[Dict[str, Any]],
    user_skills: List[str] | None = None,
    roadmap_tasks: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """
    Generate a transparent, documented final interview report.
    Monitoring observations are stored separately and NEVER reduce technical or communication scores.
    """
    questions = session.get("questions") or []
    total_questions = len(questions)
    attempted = [q for q in questions if (q.get("user_answer") or "").strip() and not q.get("is_skipped")]
    completed_evaluated = [q for q in attempted if isinstance(q.get("evaluation"), dict)]

    tech_scores: List[int] = []
    rel_scores: List[int] = []
    comp_scores: List[int] = []
    struct_scores: List[int] = []
    clarity_scores: List[int] = []
    overall_scores: List[int] = []

    strengths_pool: List[str] = []
    improvements_pool: List[str] = []
    topics_pool: List[str] = []
    comm_exercises: List[str] = []

    total_duration_sec = 0.0
    wpm_values: List[float] = []
    total_pauses = 0
    total_fillers = 0

    question_reviews: List[Dict[str, Any]] = []
    for q in questions:
        ev = q.get("evaluation") if isinstance(q.get("evaluation"), dict) else None
        sm = q.get("speech_metrics") if isinstance(q.get("speech_metrics"), dict) else {}
        if sm:
            total_duration_sec += float(sm.get("total_duration_seconds") or 0.0)
            if float(sm.get("words_per_minute") or 0.0) > 0:
                wpm_values.append(float(sm["words_per_minute"]))
            total_pauses += int(sm.get("extended_pauses_count") or 0)
            total_fillers += int(sm.get("filler_words_count") or 0)

        if ev:
            rub = ev.get("rubric") or {}
            t_sc = int(ev.get("technical_score", rub.get("correctness", q.get("score") or 0)))
            r_sc = int(ev.get("relevance_score", rub.get("relevance", q.get("score") or 0)))
            c_sc = int(ev.get("completeness_score", rub.get("completeness", q.get("score") or 0)))
            s_sc = int(ev.get("structure_score", rub.get("clarity", q.get("score") or 0)))
            cl_sc = int(rub.get("clarity", s_sc))
            ov_sc = int(ev.get("score", q.get("score") or 0))

            tech_scores.append(t_sc)
            rel_scores.append(r_sc)
            comp_scores.append(c_sc)
            struct_scores.append(s_sc)
            clarity_scores.append(cl_sc)
            overall_scores.append(ov_sc)

            for item in ev.get("strengths") or []:
                if item and item not in strengths_pool:
                    strengths_pool.append(str(item))
            for item in ev.get("improvements") or []:
                if item and item not in improvements_pool:
                    improvements_pool.append(str(item))
            for item in ev.get("recommended_topics") or []:
                if item and item not in topics_pool:
                    topics_pool.append(str(item))

        for fb in sm.get("communication_feedback") or []:
            if fb and fb not in comm_exercises:
                comm_exercises.append(str(fb))

        question_reviews.append(
            {
                "question_number": q.get("question_number"),
                "question_text": q.get("question_text"),
                "answer_format": q.get("answer_format") or "voice_explanation",
                "typed_answer": q.get("typed_answer") or "",
                "submitted_code": q.get("submitted_code") or "",
                "programming_language": q.get("programming_language") or "",
                "original_transcript": q.get("original_transcript") or q.get("transcript_text") or q.get("user_answer") or "",
                "transcript": q.get("transcript_text") or q.get("user_answer") or "",
                "is_skipped": bool(q.get("is_skipped")),
                "reassessment_requested": bool(q.get("reassessment_requested")),
                "reassessment_history": q.get("reassessment_history") or [],
                "transcription_quality_flags": q.get("transcription_quality_flags") or {},
                "scoring_rubric_version": q.get("scoring_rubric_version") or session.get("rubric_version") or "v3-semantic-hybrid",
                "score": q.get("score"),
                "evaluation": ev,
                "code_evaluation": q.get("code_evaluation") or (ev.get("code_evaluation") if isinstance(ev, dict) else None),
                "speech_metrics": sm,
            }
        )

    def _avg(vals: List[int]) -> Optional[int]:
        return int(round(sum(vals) / len(vals))) if vals else None

    overall_score = _avg(overall_scores)
    technical_score = _avg(tech_scores)
    relevance_score = _avg(rel_scores)
    completeness_score = _avg(comp_scores)
    structure_score = _avg(struct_scores)
    communication_clarity_score = _avg(clarity_scores)

    # Monitoring Summary (strictly separate observations, never cheating probabilities)
    counts = {
        "tab_switches": 0,
        "fullscreen_exits": 0,
        "focus_losses": 0,
        "camera_interruptions": 0,
        "microphone_interruptions": 0,
        "face_visibility_observations": 0,
        "multiple_face_observations": 0,
        "network_interruptions": 0,
        "clipboard_or_context_events": 0,
    }
    for evt in events:
        etype = str(evt.get("event_type") or "").lower()
        if etype == "tab_switch":
            counts["tab_switches"] += 1
        elif etype == "fullscreen_exit":
            counts["fullscreen_exits"] += 1
        elif etype == "window_blur":
            counts["focus_losses"] += 1
        elif etype in ("camera_interrupted", "camera_ended", "camera_obstructed"):
            counts["camera_interruptions"] += 1
        elif etype in ("mic_interrupted", "mic_ended"):
            counts["microphone_interruptions"] += 1
        elif etype in ("face_absent", "face_off_center", "low_lighting"):
            counts["face_visibility_observations"] += 1
        elif etype == "multiple_faces":
            counts["multiple_face_observations"] += 1
        elif etype in ("network_offline", "network_interrupted"):
            counts["network_interruptions"] += 1
        elif etype in ("copy", "paste", "cut", "context_menu"):
            counts["clipboard_or_context_events"] += 1

    scoring_limitations = []
    if len(completed_evaluated) < total_questions:
        scoring_limitations.append(
            f"{total_questions - len(completed_evaluated)} of {total_questions} question(s) were skipped or not evaluated; overall score reflects only evaluated answers."
        )
    if not overall_scores:
        scoring_limitations.append("No evaluated answers were recorded, so an overall performance score cannot be calculated.")

    avg_wpm = round(sum(wpm_values) / len(wpm_values), 1) if wpm_values else 0.0
    role = session.get("job_role") or "Target Role"
    pending_tasks = [
        t for t in (roadmap_tasks or []) if not t.get("is_completed")
    ][:4]

    return {
        "rubric_version": session.get("rubric_version") or "v3-semantic-hybrid",
        "scoring_formula": (
            "Weighted semantic, conceptual, and non-executing code review score per question type "
            "(Voice: 45% Technical, 20% Relevance, 20% Completeness, 15% Communication; "
            "Code/Hybrid: 35% Concept Explanation, 45% Code/Query Quality, 20% Consistency & Clarity; no double-counting). "
            "Hugging Face embeddings provide supplementary similarity context only. Monitoring observations are excluded from scoring."
        ),
        "scoring_limitations": scoring_limitations,
        "overall_performance": {
            "overall_score": overall_score,
            "technical_knowledge_score": technical_score,
            "answer_relevance_score": relevance_score,
            "answer_completeness_score": completeness_score,
            "communication_clarity_score": communication_clarity_score,
            "answer_structure_score": structure_score,
            "questions_total": total_questions,
            "questions_attempted": len(attempted),
            "questions_completed": len(completed_evaluated),
            "total_answer_duration_seconds": round(total_duration_sec, 1),
            "average_wpm": avg_wpm,
            "total_extended_pauses": total_pauses,
            "total_filler_words_approx": total_fillers,
        },
        "question_reviews": question_reviews,
        "monitoring_summary": {
            "label": "Session Monitoring Observations (Informational Only — Not Misconduct Verdict)",
            "room_check_status": session.get("room_check_status") or "not_started",
            "total_events": len(events),
            "counts": counts,
            "timeline": events,
        },
        "improvement_plan": {
            "top_strengths": strengths_pool[:5],
            "top_improvements": improvements_pool[:5],
            "technical_topics_to_revise": topics_pool[:6],
            "communication_exercises": comm_exercises[:5],
            "suggested_next_interview": f"{role} ({session.get('category_label') or session.get('interview_type')}, {session.get('difficulty')})",
            "relevant_roadmap_tasks": [
                {"id": t.get("id"), "title": t.get("title"), "milestone_type": t.get("milestone_type")}
                for t in pending_tasks
            ],
            "verified_skills_count": len(user_skills or []),
        },
    }
