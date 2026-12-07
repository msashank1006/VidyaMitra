import re
import sys
from pathlib import Path
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.groq_client import BaseAIClient, set_ai_client_override  # noqa: E402
from app.ai.groq_stt import (  # noqa: E402
    AudioValidationError,
    BaseSTTClient,
    TranscriptionResult,
    set_stt_client_override,
    validate_audio_upload,
)
from app.config import get_settings  # noqa: E402
from app.database.migrations import initialize_database  # noqa: E402
from app.main import app  # noqa: E402
from app.rag.embeddings import BaseEmbeddingProvider, set_embedding_provider_override  # noqa: E402
from app.services.interview_evaluator import (  # noqa: E402
    analyze_code_statically,
    analyze_transcript_integrity,
    normalize_answer_format,
)
from app.services.sms_service import FakeSMSProvider, set_sms_provider_override  # noqa: E402
from app.services.speech_analytics import compute_speech_metrics  # noqa: E402


class _MockEmbeddingProvider(BaseEmbeddingProvider):
    model_name = "mock-all-MiniLM-L6-v2"

    def embed_texts(self, texts):
        vecs = []
        for t in texts:
            low = t.lower()
            vecs.append([
                1.0 if "idempoten" in low or "put" in low or "same" in low else 0.1,
                1.0 if "sql" in low or "index" in low or "select" in low else 0.1,
                1.0 if "hash" in low or "algorithm" in low or "complexity" in low else 0.1,
            ])
        return vecs


class _MockInterviewAI(BaseAIClient):
    async def generate_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.2):
        if "focus_area" in system_prompt and "questions" in system_prompt:
            return {
                "questions": [
                    {"question_number": 1, "question_text": "Explain REST API idempotency.", "focus_area": "APIs"},
                    {"question_number": 2, "question_text": "How do database indexes improve queries?", "focus_area": "SQL"},
                ]
            }
        if "ONE concise, relevant follow-up question" in system_prompt:
            return {"question_text": "When can adding an index slow down writes?", "focus_area": "SQL"}
        return {
            "score": 85,
            "technical_score": 86,
            "relevance_score": 88,
            "completeness_score": 82,
            "structure_score": 84,
            "rubric": {"correctness": 86, "relevance": 88, "clarity": 84, "completeness": 82},
            "correct_concepts": ["Idempotent HTTP PUT/DELETE"],
            "missing_or_incorrect_concepts": ["Idempotency-Key header for POST"],
            "strengths": ["Clear explanation"],
            "improvements": ["Mention POST retry safety"],
            "suggested_answer": "An idempotent operation yields the same server state across retries.",
            "recommended_topics": ["HTTP Idempotency", "SQL B-Tree Indexes"],
            "evaluation_limitations": "Evaluated from machine transcript.",
        }

    async def generate_text(self, messages, temperature: float = 0.3):
        return "Mocked text."


class _MockSTTClient(BaseSTTClient):
    async def transcribe(self, raw_bytes: bytes, filename: str, content_type: str, language: str = "en"):
        validate_audio_upload(filename, content_type, raw_bytes, max_size_mb=15)
        return TranscriptionResult(
            text="REST idempotency means um repeating the same PUT request produces the the same result.",
            language=language,
            duration_seconds=12.0,
            segments=[
                {"start": 0.0, "end": 4.0, "text": "REST idempotency means um"},
                {"start": 6.0, "end": 12.0, "text": "repeating the same PUT request produces the the same result."},
            ],
            model_used="whisper-large-v3-turbo",
            provider="groq_whisper",
        )


def _setup_env(monkeypatch, tmp_path):
    db_file = str(tmp_path / "test_video_voice.db")
    temp_audio_dir = str(tmp_path / "temp_audio")
    monkeypatch.setenv("DATABASE_PATH", db_file)
    monkeypatch.setenv("SMS_PROVIDER", "test_local")
    monkeypatch.setenv("DEV_SMS_OUTBOX_ENABLED", "False")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_mock_key_1234567890")
    monkeypatch.setenv("INTERVIEW_TEMP_AUDIO_DIR", temp_audio_dir)

    get_settings.cache_clear()
    initialize_database(db_file)
    return Path(temp_audio_dir)


def _register_and_login(client: TestClient, sms: FakeSMSProvider, email: str, mobile: str):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Voice Candidate", "email": email, "mobile_number": mobile, "password": "StrongPassword!2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert reg.status_code == 201
    otp = re.search(r"\b(\d{6})\b", sms.sent_messages[-1]["message"]).group(1)
    ver = client.post(
        "/api/auth/verify-otp",
        json={"challenge_id": reg.json()["challenge_id"], "otp": otp, "purpose": "registration"},
        headers={"X-CSRF-Token": csrf},
    )
    assert ver.status_code == 200
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword!2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login.status_code == 200
    return client.get("/api/auth/csrf").json()["csrf_token"]


def test_video_voice_interview_lifecycle_stt_monitoring_report_and_isolation(monkeypatch, tmp_path):
    temp_audio_dir = _setup_env(monkeypatch, tmp_path)
    sms = FakeSMSProvider()
    set_sms_provider_override(sms)
    set_ai_client_override(_MockInterviewAI())
    set_stt_client_override(_MockSTTClient())
    set_embedding_provider_override(_MockEmbeddingProvider())

    try:
        with TestClient(app) as client1, TestClient(app) as client2:
            csrf1 = _register_and_login(client1, sms, "v1@example.com", "+919876543210")
            csrf2 = _register_and_login(client2, sms, "v2@example.com", "+919876543211")

            # 1. Capabilities check
            caps = client1.get("/api/interview/capabilities")
            assert caps.status_code == 200
            assert caps.json()["stt_configured"] is True
            assert "webm" in caps.json()["supported_formats"]

            # 2. Start Proctored Video session
            start_resp = client1.post(
                "/api/interview/start",
                json={
                    "job_role": "Backend Engineer",
                    "interview_type": "mixed",
                    "difficulty": "intermediate",
                    "num_questions": 2,
                    "interview_mode": "proctored_video",
                    "duration_minutes": 15,
                    "language": "en",
                    "enable_followup": True,
                },
                headers={"X-CSRF-Token": csrf1},
            )
            assert start_resp.status_code == 201
            sess = start_resp.json()
            sid = sess["id"]
            assert sess["interview_mode"] == "proctored_video"
            assert sess["lifecycle_status"] == "created"

            # 3. Cannot begin before consent
            no_consent = client1.post(f"/api/interview/sessions/{sid}/begin", headers={"X-CSRF-Token": csrf1})
            assert no_consent.status_code == 400

            # 4. Consent validation
            bad_consent = client1.post(
                f"/api/interview/sessions/{sid}/consent",
                json={"microphone_audio_consented": True, "external_transcription_consented": True, "camera_monitoring_consented": False, "browser_monitoring_consented": False},
                headers={"X-CSRF-Token": csrf1},
            )
            assert bad_consent.status_code == 400

            ok_consent = client1.post(
                f"/api/interview/sessions/{sid}/consent",
                json={"microphone_audio_consented": True, "external_transcription_consented": True, "camera_monitoring_consented": True, "browser_monitoring_consented": True},
                headers={"X-CSRF-Token": csrf1},
            )
            assert ok_consent.status_code == 200
            assert ok_consent.json()["lifecycle_status"] == "pre_check"

            # 5. System check & begin
            sys_resp = client1.post(
                f"/api/interview/sessions/{sid}/system-check",
                json={"checks": {"camera": {"state": "passed"}, "microphone": {"state": "passed"}}, "room_check_status": "completed", "mandatory_passed": True},
                headers={"X-CSRF-Token": csrf1},
            )
            assert sys_resp.status_code == 200
            assert sys_resp.json()["lifecycle_status"] == "ready"

            beg_resp = client1.post(f"/api/interview/sessions/{sid}/begin", headers={"X-CSRF-Token": csrf1})
            assert beg_resp.status_code == 200
            assert beg_resp.json()["lifecycle_status"] == "in_progress"

            # 6. Cross-user isolation check
            assert client2.get(f"/api/interview/sessions/{sid}").status_code == 404
            assert client2.delete(f"/api/interview/sessions/{sid}", headers={"X-CSRF-Token": csrf2}).status_code == 404

            # 7. Audio upload validation rejects non-audio & invalid header
            bad_file = client1.post(
                f"/api/interview/sessions/{sid}/transcribe",
                data={"question_number": "1"},
                files={"audio": ("bad.txt", b"not audio content at all 1234567890", "text/plain")},
                headers={"X-CSRF-Token": csrf1},
            )
            assert bad_file.status_code == 400

            # 8. Valid WebM magic header transcription & temp file cleanup
            fake_webm = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
            stt_resp = client1.post(
                f"/api/interview/sessions/{sid}/transcribe",
                data={"question_number": "1"},
                files={"audio": ("q1.webm", fake_webm, "audio/webm")},
                headers={"X-CSRF-Token": csrf1},
            )
            assert stt_resp.status_code == 200
            stt_data = stt_resp.json()
            assert "REST idempotency" in stt_data["transcript"]
            assert list(temp_audio_dir.glob("*")) == []

            # 9. Spoken answer submission & idempotency
            ans_resp = client1.post(
                f"/api/interview/sessions/{sid}/spoken-answer",
                json={
                    "question_number": 1,
                    "transcript": stt_data["transcript"],
                    "recorded_duration_seconds": stt_data["duration_seconds"],
                    "segments": stt_data["segments"],
                },
                headers={"X-CSRF-Token": csrf1},
            )
            assert ans_resp.status_code == 200
            q1 = ans_resp.json()["questions"][0]
            assert q1["score"] == 85
            assert q1["speech_metrics"]["extended_pauses_count"] == 1
            assert q1["speech_metrics"]["repeated_words_count"] == 1
            assert q1["speech_metrics"]["filler_words_count"] >= 1

            dup_resp = client1.post(
                f"/api/interview/sessions/{sid}/spoken-answer",
                json={"question_number": 1, "transcript": "Duplicate try", "recorded_duration_seconds": 5.0},
                headers={"X-CSRF-Token": csrf1},
            )
            assert dup_resp.status_code == 409

            # 10. Skip question 2 & record debounced monitoring events
            skip_resp = client1.post(
                f"/api/interview/sessions/{sid}/skip",
                json={"question_number": 2},
                headers={"X-CSRF-Token": csrf1},
            )
            assert skip_resp.status_code == 200
            assert skip_resp.json()["questions"][1]["is_skipped"] is True

            evt_payload = {
                "events": [
                    {"event_uid": "evt_unique_1", "event_type": "tab_switch", "severity": "warning", "question_number": 1, "occurred_at": "2026-12-07T12:00:00Z"},
                    {"event_uid": "evt_unique_1", "event_type": "tab_switch", "severity": "warning", "question_number": 1, "occurred_at": "2026-12-07T12:00:00Z"},
                ]
            }
            evt_resp = client1.post(f"/api/interview/sessions/{sid}/events", json=evt_payload, headers={"X-CSRF-Token": csrf1})
            assert evt_resp.status_code == 200
            assert evt_resp.json()["recorded"] == 1

            # 11. Complete interview & verify report keeps monitoring separate from score
            comp_resp = client1.post(f"/api/interview/sessions/{sid}/complete", headers={"X-CSRF-Token": csrf1})
            assert comp_resp.status_code == 200
            final_rep = comp_resp.json()["final_report"]
            assert final_rep["overall_performance"]["overall_score"] == 85
            assert final_rep["monitoring_summary"]["counts"]["tab_switches"] == 1
            assert "cheating_probability" not in final_rep["monitoring_summary"]

            # 12. Post-interview reassessment preserves original_transcript & appends reassessment_history
            reassess_resp = client1.post(
                f"/api/interview/sessions/{sid}/reassess",
                json={"question_number": 1, "corrected_transcript": "REST idempotency means repeating PUT produces the same state."},
                headers={"X-CSRF-Token": csrf1},
            )
            assert reassess_resp.status_code == 200
            q1_reassessed = reassess_resp.json()["questions"][0]
            assert q1_reassessed["reassessment_requested"] is True
            assert "um repeating" in q1_reassessed["original_transcript"]
            assert "repeating PUT" in q1_reassessed["transcript_text"]
            assert len(q1_reassessed["reassessment_history"]) == 1

            # 13. Delete interview record
            del_resp = client1.delete(f"/api/interview/sessions/{sid}", headers={"X-CSRF-Token": csrf1})
            assert del_resp.status_code == 200
            assert client1.get(f"/api/interview/sessions/{sid}").status_code == 404
    finally:
        set_sms_provider_override(None)
        set_ai_client_override(None)
        set_stt_client_override(None)
        set_embedding_provider_override(None)
        get_settings.cache_clear()


class _SemanticAndHybridAI(BaseAIClient):
    async def generate_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.2):
        if "preferred_language" in system_prompt and "questions" in system_prompt:
            return {
                "questions": [
                    {
                        "question_number": 1,
                        "question_text": "Describe a conflict you resolved in a team.",
                        "focus_area": "Teamwork",
                        "answer_format": "code_or_algorithm",  # Should be forced to voice/typed for HR!
                        "preferred_language": "python",
                    },
                    {
                        "question_number": 2,
                        "question_text": "Write a function to detect duplicates in a list and explain time complexity.",
                        "focus_area": "DSA",
                        "answer_format": "voice_with_code",
                        "preferred_language": "python",
                    },
                    {
                        "question_number": 3,
                        "question_text": "Write an SQL query to find top 3 earners per department.",
                        "focus_area": "SQL",
                        "answer_format": "sql_query_with_explanation",
                        "preferred_language": "sql",
                    },
                ]
            }

        # Distinguish semantic scenarios cleanly for test assertions
        if "Question Answer Format: code_or_algorithm" in user_prompt or "voice_with_code" in user_prompt:
            return {
                "score": 88,
                "technical_score": 90,
                "relevance_score": 90,
                "completeness_score": 84,
                "structure_score": 86,
                "rubric": {"correctness": 90, "relevance": 90, "clarity": 86, "completeness": 84},
                "correct_concepts": ["Hash-based O(n) lookup avoids quadratic nested loops"],
                "partially_correct_concepts": ["Mentioned space trade-off briefly"],
                "incorrect_concepts": [],
                "missing_concepts": ["Empty list edge case check"],
                "missing_or_incorrect_concepts": ["Empty list edge case check"],
                "alternative_valid_approaches": ["Sorting first uses O(n log n) time and O(1) extra space"],
                "communication_feedback": "Clear explanation aligned well with submitted Python code.",
                "strengths": ["Optimal linear-time algorithm"],
                "improvements": ["Handle empty input cleanly"],
                "suggested_answer": "Track seen values in a set to detect duplicates in O(n) time.",
                "suggested_answer_detailed": "Using a hash set keeps lookup O(1) average per element.",
                "recommended_topics": ["Hash Tables", "Space-Time Tradeoffs"],
                "evaluation_limitations": "Static review only.",
                "code_evaluation": {
                    "execution_status": "reviewed_not_executed",
                    "code_review_score": 89,
                    "algorithm_correctness": "Correct linear-time algorithm using set lookup.",
                    "approach_assessment": "Optimal O(n) time vs O(n log n) sorting alternative.",
                    "time_complexity": "O(n)",
                    "space_complexity": "O(n)",
                    "bugs_identified": [],
                    "missing_edge_cases": ["Empty input / None guard"],
                    "voice_code_consistency": "Spoken explanation matches set-based Python code.",
                    "improvement_suggestions": ["Add explicit type hints or docstring"],
                    "improved_implementation": "def has_dup(nums): return len(nums) != len(set(nums))",
                },
            }

        if "sql_query_with_explanation" in user_prompt:
            return {
                "score": 82,
                "technical_score": 84,
                "relevance_score": 85,
                "completeness_score": 78,
                "structure_score": 80,
                "rubric": {"correctness": 84, "relevance": 85, "clarity": 80, "completeness": 78},
                "correct_concepts": ["DENSE_RANK window function partitioned by department"],
                "partially_correct_concepts": [],
                "incorrect_concepts": [],
                "missing_concepts": ["Ties handling note"],
                "missing_or_incorrect_concepts": ["Ties handling note"],
                "alternative_valid_approaches": ["Correlated subquery with COUNT(DISTINCT salary)"],
                "communication_feedback": "Clear SQL explanation.",
                "strengths": ["Uses clean window ranking"],
                "improvements": ["Specify behavior when two employees share the same salary"],
                "suggested_answer": "Use DENSE_RANK() OVER (PARTITION BY dept_id ORDER BY salary DESC) and filter rank <= 3.",
                "suggested_answer_detailed": "",
                "recommended_topics": ["SQL Window Functions"],
                "evaluation_limitations": "SQL not executed.",
                "code_evaluation": {
                    "execution_status": "reviewed_not_executed",
                    "code_review_score": 84,
                    "algorithm_correctness": "Logically sound SQL query.",
                    "approach_assessment": "Standard CTE + DENSE_RANK window pattern.",
                    "time_complexity": "O(n log n) sort per partition",
                    "space_complexity": "O(n)",
                    "bugs_identified": [],
                    "missing_edge_cases": ["NULL salaries"],
                    "voice_code_consistency": "Consistent.",
                    "improvement_suggestions": ["Filter NULL salaries explicitly"],
                    "improved_implementation": "SELECT * FROM (SELECT *, DENSE_RANK() OVER (PARTITION BY dept_id ORDER BY salary DESC) r FROM emp) t WHERE r <= 3;",
                },
            }

        return {
            "score": 76,
            "technical_score": 78,
            "relevance_score": 80,
            "completeness_score": 72,
            "structure_score": 75,
            "rubric": {"correctness": 78, "relevance": 80, "clarity": 75, "completeness": 72},
            "correct_concepts": ["Core concept explained with alternative phrasing"],
            "partially_correct_concepts": ["Mentioned partial transaction aspect"],
            "incorrect_concepts": [],
            "missing_concepts": [],
            "missing_or_incorrect_concepts": [],
            "alternative_valid_approaches": [],
            "communication_feedback": "Good conversational delivery.",
            "strengths": ["Solid understanding"],
            "improvements": ["Add an explicit concrete example"],
            "suggested_answer": "Clear concise concept summary.",
            "suggested_answer_detailed": "Extended conceptual walkthrough.",
            "recommended_topics": ["Database Transactions"],
            "evaluation_limitations": "",
        }

    async def generate_text(self, messages, temperature: float = 0.3):
        return "Mocked"


def test_semantic_hybrid_coding_question_repetition_and_safety(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    sms = FakeSMSProvider()
    set_sms_provider_override(sms)
    set_ai_client_override(_SemanticAndHybridAI())
    set_stt_client_override(_MockSTTClient())
    set_embedding_provider_override(_MockEmbeddingProvider())

    try:
        # 1. Pure unit checks on answer_format HR guardrail, static analyzer & repetition detection
        assert normalize_answer_format("code_or_algorithm", "hr", "voice", "Tell me about teamwork") == "voice_explanation"
        assert normalize_answer_format("voice_with_code", "dsa", "proctored_video", "Find duplicates") == "voice_with_code"

        rep_flags = analyze_transcript_integrity(
            "Write a function to detect duplicates in a list and explain time complexity.",
            "Write a function to detect duplicates in a list and explain time complexity.",
        )
        assert rep_flags["repetition_detected"] is True
        assert rep_flags["needs_review"] is True

        # Static analyzer never executes malicious Python or SQL!
        dangerous_py = analyze_code_statically("import os; os.system('echo PWNED')", "python")
        assert dangerous_py["execution_status"] == "reviewed_not_executed"
        dangerous_sql = analyze_code_statically("DROP TABLE users; SELECT 1;", "sql")
        assert dangerous_sql["execution_status"] == "reviewed_not_executed"

        with TestClient(app) as client, TestClient(app) as other_client:
            csrf1 = _register_and_login(client, sms, "hybrid@example.com", "+919876543220")
            csrf2 = _register_and_login(other_client, sms, "otherh@example.com", "+919876543221")

            # Verify capabilities advertise hybrid formats & reviewed_not_executed mode
            caps = client.get("/api/interview/capabilities").json()
            assert caps["code_execution_mode"] == "reviewed_not_executed"
            assert "voice_with_code" in caps["supported_answer_formats"]
            assert "pseudocode" in caps["supported_programming_languages"]

            start_resp = client.post(
                "/api/interview/start",
                json={
                    "job_role": "Software Engineer",
                    "interview_type": "mixed",
                    "difficulty": "intermediate",
                    "num_questions": 3,
                    "interview_mode": "voice",
                },
                headers={"X-CSRF-Token": csrf1},
            )
            assert start_resp.status_code == 201
            sess = start_resp.json()
            sid = sess["id"]
            assert sess["questions"][1]["answer_format"] == "voice_with_code"
            assert sess["questions"][2]["answer_format"] == "sql_query_with_explanation"

            # Consent & begin
            client.post(
                f"/api/interview/sessions/{sid}/consent",
                json={"microphone_audio_consented": True, "external_transcription_consented": True},
                headers={"X-CSRF-Token": csrf1},
            )
            client.post(
                f"/api/interview/sessions/{sid}/system-check",
                json={"checks": {"microphone": {"state": "passed"}}, "room_check_status": "not_started", "mandatory_passed": True},
                headers={"X-CSRF-Token": csrf1},
            )
            client.post(f"/api/interview/sessions/{sid}/begin", headers={"X-CSRF-Token": csrf1})

            # Q1: Repeated interviewer question without new content -> score strictly capped <= 15 & flagged
            q1_resp = client.post(
                f"/api/interview/sessions/{sid}/hybrid-answer",
                json={
                    "question_number": 1,
                    "transcript": "Describe a conflict you resolved in a team.",
                    "recorded_duration_seconds": 3.0,
                },
                headers={"X-CSRF-Token": csrf1},
            )
            assert q1_resp.status_code == 200
            q1 = q1_resp.json()["questions"][0]
            assert q1["score"] <= 15
            assert q1["transcription_quality_flags"]["repetition_detected"] is True
            assert q1["transcription_quality_flags"]["needs_review"] is True

            # Q2: Hybrid voice + Python code submission
            q2_resp = client.post(
                f"/api/interview/sessions/{sid}/hybrid-answer",
                json={
                    "question_number": 2,
                    "transcript": "I keep seen numbers in a hash set so duplicate check runs in linear time.",
                    "submitted_code": "def has_dup(nums):\n    seen = set()\n    for n in nums:\n        if n in seen:\n            return True\n        seen.add(n)\n    return False",
                    "programming_language": "python",
                    "answer_format": "voice_with_code",
                    "recorded_duration_seconds": 9.0,
                },
                headers={"X-CSRF-Token": csrf1},
            )
            assert q2_resp.status_code == 200
            q2 = q2_resp.json()["questions"][1]
            assert q2["score"] >= 80
            assert q2["code_evaluation"]["execution_status"] == "reviewed_not_executed"
            assert q2["code_evaluation"]["time_complexity"] == "O(n)"
            assert "seen = set()" in q2["submitted_code"]

            # Q3: Dangerous SQL query submitted safely as untrusted text (app DB remains completely untouched!)
            q3_resp = client.post(
                f"/api/interview/sessions/{sid}/hybrid-answer",
                json={
                    "question_number": 3,
                    "transcript": "Using DENSE_RANK window function partitioned by department.",
                    "submitted_code": "DROP TABLE users; SELECT dept_id, salary FROM employees;",
                    "programming_language": "sql",
                    "answer_format": "sql_query_with_explanation",
                },
                headers={"X-CSRF-Token": csrf1},
            )
            assert q3_resp.status_code == 200
            assert client.get("/api/auth/me").status_code == 200  # users table intact!

            # Complete report & check cross-user isolation
            assert other_client.post(f"/api/interview/sessions/{sid}/hybrid-answer", json={"question_number": 1, "transcript": "hijack"}, headers={"X-CSRF-Token": csrf2}).status_code == 404
            rep_resp = client.post(f"/api/interview/sessions/{sid}/complete", headers={"X-CSRF-Token": csrf1})
            assert rep_resp.status_code == 200
            rep = rep_resp.json()["final_report"]
            assert rep["question_reviews"][1]["code_evaluation"]["execution_status"] == "reviewed_not_executed"
            assert rep["question_reviews"][0]["transcription_quality_flags"]["repetition_detected"] is True
    finally:
        set_sms_provider_override(None)
        set_ai_client_override(None)
        set_stt_client_override(None)
        set_embedding_provider_override(None)
        get_settings.cache_clear()


def test_speech_metrics_and_audio_validation_edge_cases():
    metrics = compute_speech_metrics(
        transcript="Hello world.",
        recorded_duration_seconds=6.0,
        segments=None,
        local_speaking_seconds=4.0,
    )
    assert metrics["word_count"] == 2
    assert metrics["timing_source"] == "browser_audio_activity"
    assert metrics["filler_words_approximate"] is True

    try:
        validate_audio_upload("bad.wav", "audio/wav", b"NOT_A_WAV_FILE_HEADER_1234567890123456")
        assert False, "Expected AudioValidationError"
    except AudioValidationError:
        pass
