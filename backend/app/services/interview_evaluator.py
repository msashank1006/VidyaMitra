import ast
import re
from typing import Any, Dict, List, Optional, Tuple

from app.ai.groq_client import get_ai_client
from app.ai.prompts import (
    INTERVIEW_EVALUATION_SYSTEM_PROMPT,
    SPOKEN_INTERVIEW_EVALUATION_SYSTEM_PROMPT,
)
from app.config import Settings
from app.rag.embeddings import cosine_similarity, get_embedding_provider
from app.schemas.interview import AnswerEvaluationResult, CodeEvaluationResult

SUPPORTED_ANSWER_FORMATS = (
    "voice_explanation",
    "typed_explanation",
    "code_or_algorithm",
    "voice_with_code",
    "sql_query_with_explanation",
    "pseudocode_with_explanation",
)

SUPPORTED_PROGRAMMING_LANGUAGES = (
    "python",
    "java",
    "c",
    "cpp",
    "javascript",
    "sql",
    "pseudocode",
    "plaintext",
)

CODING_FORMATS = {
    "code_or_algorithm",
    "voice_with_code",
    "sql_query_with_explanation",
    "pseudocode_with_explanation",
}

FORMAT_WEIGHTS: Dict[str, Dict[str, float]] = {
    "voice_explanation": {"technical_correctness": 0.45, "relevance": 0.20, "completeness": 0.20, "communication": 0.15},
    "typed_explanation": {"technical_correctness": 0.45, "relevance": 0.20, "completeness": 0.25, "clarity_structure": 0.10},
    "code_or_algorithm": {"code_logic": 0.55, "edge_cases_complexity": 0.25, "readability_explanation": 0.20},
    "voice_with_code": {"conceptual_explanation": 0.35, "code_quality": 0.45, "voice_code_consistency": 0.20},
    "sql_query_with_explanation": {"conceptual_explanation": 0.35, "sql_logic": 0.45, "clarity_consistency": 0.20},
    "pseudocode_with_explanation": {"algorithm_idea": 0.35, "pseudocode_logic": 0.45, "clarity_consistency": 0.20},
}

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "explain", "for", "from", "how", "in", "is", "it", "of", "on", "or",
    "please", "that", "the", "this", "to", "what", "when", "where", "why",
    "with", "would", "you", "your", "could", "tell", "me", "about", "describe",
}


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9_+#]+", (text or "").lower())


def normalize_programming_language(raw_lang: Optional[str], answer_format: str) -> str:
    cleaned = (raw_lang or "").strip().lower()
    if cleaned in SUPPORTED_PROGRAMMING_LANGUAGES:
        return cleaned
    if answer_format == "sql_query_with_explanation":
        return "sql"
    if answer_format == "pseudocode_with_explanation":
        return "pseudocode"
    if answer_format in ("code_or_algorithm", "voice_with_code"):
        return "python"
    return ""


def normalize_answer_format(
    raw_format: Optional[str],
    interview_type: str,
    interview_mode: str,
    question_text: str = "",
) -> str:
    """Validate answer_format and ensure HR/behavioral questions never force code input."""
    candidate = (raw_format or "").strip().lower()
    cat = (interview_type or "").strip().lower()
    mode = (interview_mode or "text").strip().lower()

    if cat in ("hr", "behavioral"):
        return "typed_explanation" if mode == "text" else "voice_explanation"

    if candidate in SUPPORTED_ANSWER_FORMATS:
        if mode == "text" and candidate == "voice_explanation":
            return "typed_explanation"
        if mode != "text" and candidate == "typed_explanation":
            return "voice_explanation"
        return candidate

    lower_q = (question_text or "").lower()
    if any(k in lower_q for k in ("sql", "select ", "join ", "query to", "database table")):
        return "sql_query_with_explanation"
    if "pseudocode" in lower_q:
        return "pseudocode_with_explanation"
    if any(
        k in lower_q
        for k in (
            "write a function",
            "write a program",
            "implement ",
            "write code",
            "coding problem",
            "algorithm to ",
            "solve in python",
            "solve in java",
        )
    ):
        return "code_or_algorithm" if mode == "text" else "voice_with_code"

    return "typed_explanation" if mode == "text" else "voice_explanation"


def compute_supplementary_similarity(
    question_text: str,
    answer_text: str,
    settings: Settings,
) -> Optional[float]:
    """
    Compute supplementary Hugging Face embedding similarity between question + answer.
    Never used alone as correctness score; failures degrade gracefully to None.
    """
    if not (question_text or "").strip() or not (answer_text or "").strip():
        return None
    try:
        provider = get_embedding_provider(settings)
        vectors = provider.embed_texts([question_text.strip(), answer_text.strip()])
        if len(vectors) != 2:
            return None
        sim = cosine_similarity(vectors[0], vectors[1])
        return round(max(-1.0, min(1.0, float(sim))), 3)
    except Exception:
        return None


def analyze_transcript_integrity(
    question_text: str,
    transcript: str,
    recorded_duration_seconds: float = 0.0,
    audio_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Detect question repetition, empty/noise transcripts, or possible speaker bleed
    without overwriting the original transcript.
    """
    meta = audio_metadata or {}
    q_tokens = [t for t in _tokenize(question_text) if t not in _STOPWORDS]
    a_tokens = [t for t in _tokenize(transcript) if t not in _STOPWORDS]

    q_set = set(q_tokens)
    a_set = set(a_tokens)
    novel_tokens = [t for t in a_tokens if t not in q_set]
    shared_with_q = [t for t in a_tokens if t in q_set]

    q_norm = " ".join(_tokenize(question_text))
    a_norm = " ".join(_tokenize(transcript))

    overlap_ratio = round(len(shared_with_q) / max(1, len(a_tokens)), 3) if a_tokens else 0.0
    exact_echo = bool(q_norm and a_norm and (a_norm == q_norm or (a_norm in q_norm and len(a_norm) >= 12)))
    repetition_detected = bool(
        a_tokens
        and (
            exact_echo
            or (overlap_ratio >= 0.72 and len(set(novel_tokens)) <= 4)
            or (len(q_set) >= 3 and len(set(shared_with_q)) >= len(q_set) * 0.8 and len(set(novel_tokens)) <= 3)
        )
    )

    speaker_feedback = bool(meta.get("speaker_feedback_detected"))
    unreliable_capture = bool(
        (recorded_duration_seconds > 0 and recorded_duration_seconds < 0.8)
        or (a_norm and len(a_tokens) < 3)
    )
    contamination_suspected = repetition_detected or speaker_feedback
    needs_review = contamination_suspected or unreliable_capture

    warnings: List[str] = []
    if repetition_detected:
        warnings.append(
            "Transcript mostly repeats the interviewer's question with minimal new explanation; technical credit withheld pending review."
        )
    if speaker_feedback:
        warnings.append(
            "Speaker audio feedback into the microphone was detected during question narration; headphones are recommended."
        )
    if unreliable_capture:
        warnings.append("Spoken recording was very short or contained few content words; retry or transcript review recommended.")

    return {
        "repetition_detected": repetition_detected,
        "speaker_feedback_detected": speaker_feedback,
        "contamination_suspected": contamination_suspected,
        "unreliable_capture": unreliable_capture,
        "needs_review": needs_review,
        "question_overlap_ratio": overlap_ratio,
        "novel_word_count": len(set(novel_tokens)),
        "warnings": warnings,
    }


def analyze_code_statically(code: str, language: str) -> Dict[str, Any]:
    """
    Perform non-executing read-only static observations on untrusted student code or SQL.
    Never compiles to bytecode, executes code, or touches SQLite.
    """
    text = (code or "").strip()
    lang = (language or "plaintext").lower()
    if not text:
        return {
            "execution_status": "reviewed_not_executed",
            "has_code": False,
            "line_count": 0,
            "syntax_notes": ["No code submitted."],
            "bracket_balanced": True,
        }

    notes: List[str] = []
    # Check basic bracket/paren balance outside Python/pseudocode heuristics
    stack: List[str] = []
    pairs = {")": "(", "]": "[", "}": "{"}
    balanced = True
    for ch in text:
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack[-1] != pairs[ch]:
                balanced = False
                break
            stack.pop()
    if stack:
        balanced = False
    if not balanced and lang not in ("plaintext",):
        notes.append("Unbalanced parentheses, brackets, or braces detected.")

    if lang == "python":
        try:
            ast.parse(text, mode="exec")
            notes.append("Python syntax parsed cleanly via read-only AST inspection (not executed).")
        except SyntaxError as exc:
            notes.append(f"Python syntax issue near line {exc.lineno}: {exc.msg}.")
    elif lang == "sql":
        lower_sql = text.lower()
        if not any(kw in lower_sql for kw in ("select", "with", "insert", "update", "delete", "create")):
            notes.append("SQL query does not start with a standard SQL clause (SELECT/WITH/DML).")
        else:
            notes.append("SQL reviewed statically for query semantics only (never executed against application database).")
    elif lang in ("pseudocode", "plaintext"):
        notes.append("Evaluated for algorithmic logic without enforcing strict compiler syntax.")
    else:
        notes.append(f"{lang.upper()} code inspected via non-executing static/AI review only.")

    stripped_code_lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip() and not ln.strip().startswith(("#", "//", "--", "/*", "*"))
    ]
    if not stripped_code_lines:
        notes.append("Submitted block contains only comments or blank lines.")

    return {
        "execution_status": "reviewed_not_executed",
        "has_code": True,
        "line_count": len(text.splitlines()),
        "syntax_notes": notes,
        "bracket_balanced": balanced,
    }


def _reconcile_evaluation(
    validated: AnswerEvaluationResult,
    answer_format: str,
    integrity_flags: Dict[str, Any],
    supplementary_similarity: Optional[float],
    submitted_code: str,
) -> AnswerEvaluationResult:
    """Enforce weighted non-double-counted scoring, question-repetition caps, and merged concept arrays."""
    weights = FORMAT_WEIGHTS.get(answer_format, FORMAT_WEIGHTS["voice_explanation"])

    # Merge specific incorrect + missing lists into missing_or_incorrect_concepts for UI compatibility
    combined_gaps: List[str] = []
    for item in [
        *(validated.incorrect_concepts or []),
        *(validated.missing_concepts or []),
        *(validated.missing_or_incorrect_concepts or []),
    ]:
        clean_item = str(item).strip()
        if clean_item and clean_item not in combined_gaps:
            combined_gaps.append(clean_item)

    tech_sc = int(validated.technical_score if validated.technical_score is not None else validated.rubric.correctness)
    rel_sc = int(validated.relevance_score if validated.relevance_score is not None else validated.rubric.relevance)
    comp_sc = int(validated.completeness_score if validated.completeness_score is not None else validated.rubric.completeness)
    struct_sc = int(validated.structure_score if validated.structure_score is not None else validated.rubric.clarity)

    code_eval = validated.code_evaluation
    if code_eval is not None:
        code_eval.execution_status = "reviewed_not_executed"
        # Compute hybrid weighted score avoiding double-counting conceptual points
        if answer_format in ("voice_with_code", "sql_query_with_explanation", "pseudocode_with_explanation"):
            concept_part = round((tech_sc * 0.65) + (comp_sc * 0.35))
            clarity_part = round((rel_sc * 0.50) + (struct_sc * 0.50))
            weighted = round((concept_part * 0.35) + (code_eval.code_review_score * 0.45) + (clarity_part * 0.20))
        elif answer_format == "code_or_algorithm":
            weighted = round((code_eval.code_review_score * 0.60) + (tech_sc * 0.25) + (struct_sc * 0.15))
        else:
            weighted = round((tech_sc * 0.45) + (rel_sc * 0.20) + (comp_sc * 0.20) + (struct_sc * 0.15))
    elif submitted_code.strip():
        # Fallback if AI returned rubric without optional nested code_evaluation object
        code_eval = CodeEvaluationResult(
            execution_status="reviewed_not_executed",
            code_review_score=tech_sc,
            algorithm_correctness="Reviewed statically without runtime execution.",
            improvement_suggestions=list(validated.improvements or []),
        )
        weighted = int(validated.score)
    else:
        if answer_format == "typed_explanation":
            weighted = round((tech_sc * 0.45) + (rel_sc * 0.20) + (comp_sc * 0.25) + (struct_sc * 0.10))
        else:
            weighted = round((tech_sc * 0.45) + (rel_sc * 0.20) + (comp_sc * 0.20) + (struct_sc * 0.15))

    # Preserve AI's explicit holistic judgment when close, otherwise anchor softly toward documented weights
    final_score = max(0, min(100, int(round((int(validated.score) + weighted) / 2))))

    limitations_parts = [validated.evaluation_limitations.strip()] if validated.evaluation_limitations.strip() else []

    # Guardrail: Never award technical marks solely for repeating/echoing the interviewer question
    if integrity_flags.get("repetition_detected") and not submitted_code.strip():
        final_score = min(final_score, 15)
        tech_sc = min(tech_sc, 10)
        comp_sc = min(comp_sc, 10)
        validated.rubric.correctness = min(validated.rubric.correctness, 10)
        validated.rubric.completeness = min(validated.rubric.completeness, 10)
        gap_note = "Response largely repeated the interviewer's question without explaining the answer."
        if gap_note not in combined_gaps:
            combined_gaps.insert(0, gap_note)
        limitations_parts.append(
            "Possible question echo/audio repetition detected; technical credit withheld. Retry recording or submit transcript reassessment."
        )
    elif integrity_flags.get("speaker_feedback_detected"):
        limitations_parts.append("Speaker feedback onto microphone was flagged during playback; verify transcript accuracy.")

    if code_eval is not None and "not executed" not in " ".join(limitations_parts).lower():
        limitations_parts.append("Code was evaluated via static inspection and AI code review (not runtime-executed).")

    return AnswerEvaluationResult(
        score=final_score,
        rubric=validated.rubric,
        technical_score=tech_sc,
        relevance_score=rel_sc,
        completeness_score=comp_sc,
        structure_score=struct_sc,
        correct_concepts=list(validated.correct_concepts or []),
        partially_correct_concepts=list(validated.partially_correct_concepts or []),
        incorrect_concepts=list(validated.incorrect_concepts or []),
        missing_concepts=list(validated.missing_concepts or []),
        missing_or_incorrect_concepts=combined_gaps,
        alternative_valid_approaches=list(validated.alternative_valid_approaches or []),
        communication_feedback=validated.communication_feedback or "",
        strengths=list(validated.strengths or []),
        improvements=list(validated.improvements or []),
        suggested_answer=validated.suggested_answer or "",
        suggested_answer_detailed=validated.suggested_answer_detailed or "",
        recommended_topics=list(validated.recommended_topics or []),
        evaluation_limitations=" ".join(p for p in limitations_parts if p).strip(),
        semantic_similarity_signal=supplementary_similarity,
        scoring_weights=weights,
        code_evaluation=code_eval,
    )


async def evaluate_interview_submission(
    *,
    settings: Settings,
    job_role: str,
    category_label: str,
    difficulty: str,
    question_text: str,
    answer_format: str,
    spoken_transcript: str = "",
    typed_answer: str = "",
    submitted_code: str = "",
    programming_language: str = "",
    recorded_duration_seconds: float = 0.0,
    audio_metadata: Optional[Dict[str, Any]] = None,
    is_spoken_mode: bool = True,
) -> Tuple[AnswerEvaluationResult, Dict[str, Any], Dict[str, Any]]:
    """
    Run semantic, concept-based, and non-executing code evaluation.
    Returns (validated_evaluation, transcription_quality_flags, static_code_notes).
    """
    primary_text = (spoken_transcript or typed_answer or "").strip()
    integrity_flags = analyze_transcript_integrity(
        question_text=question_text,
        transcript=primary_text if is_spoken_mode or spoken_transcript.strip() else "",
        recorded_duration_seconds=recorded_duration_seconds,
        audio_metadata=audio_metadata,
    )
    # Also detect exact question copying in typed-only mode if no code supplied
    if not is_spoken_mode and not submitted_code.strip() and typed_answer.strip():
        typed_flags = analyze_transcript_integrity(question_text=question_text, transcript=typed_answer)
        if typed_flags.get("repetition_detected"):
            integrity_flags["repetition_detected"] = True
            integrity_flags["needs_review"] = True
            integrity_flags["warnings"] = list(set([*integrity_flags["warnings"], *typed_flags["warnings"]]))

    static_code = analyze_code_statically(submitted_code, programming_language)
    combined_text_for_sim = "\n".join(p for p in (primary_text, submitted_code.strip()) if p)
    supplementary_similarity = compute_supplementary_similarity(question_text, combined_text_for_sim, settings)

    weights = FORMAT_WEIGHTS.get(answer_format, FORMAT_WEIGHTS["voice_explanation"])
    prompt_lines = [
        f"Job Role: {job_role}",
        f"Category: {category_label}",
        f"Difficulty: {difficulty}",
        f"Question Answer Format: {answer_format}",
        f"Documented Scoring Weights: {weights}",
        f"Question: {question_text}",
    ]
    if supplementary_similarity is not None:
        prompt_lines.append(
            f"Supplementary Embedding Similarity (informational signal only, NEVER score from similarity alone): {supplementary_similarity}"
        )
    if integrity_flags.get("repetition_detected"):
        prompt_lines.append(
            "INTEGRITY NOTICE: The answer shows high lexical repetition of the question text. Verify whether any actual solution/explanation was added; award 0-15 technical marks if it merely repeats the question."
        )
    if spoken_transcript.strip():
        prompt_lines.append(f"<untrusted_transcript>\n{spoken_transcript.strip()}\n</untrusted_transcript>")
    if typed_answer.strip():
        prompt_lines.append(f"<untrusted_typed_answer>\n{typed_answer.strip()}\n</untrusted_typed_answer>")
    if submitted_code.strip():
        prompt_lines.append(
            f"Submitted Code Language: {programming_language or 'plaintext'}\n"
            f"Static Review Notes (code NOT executed): {' '.join(static_code.get('syntax_notes') or [])}\n"
            f"<untrusted_code>\n{submitted_code.strip()}\n</untrusted_code>"
        )

    system_prompt = SPOKEN_INTERVIEW_EVALUATION_SYSTEM_PROMPT if (is_spoken_mode or submitted_code.strip()) else INTERVIEW_EVALUATION_SYSTEM_PROMPT
    ai_client = get_ai_client(settings)
    raw = await ai_client.generate_json(system_prompt, "\n".join(prompt_lines), temperature=0.2)
    validated = AnswerEvaluationResult(**raw)
    reconciled = _reconcile_evaluation(
        validated=validated,
        answer_format=answer_format,
        integrity_flags=integrity_flags,
        supplementary_similarity=supplementary_similarity,
        submitted_code=submitted_code,
    )
    return reconciled, integrity_flags, static_code
