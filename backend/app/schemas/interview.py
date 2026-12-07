from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

InterviewMode = Literal["text", "voice", "proctored_video"]
InterviewCategory = Literal["technical", "hr", "behavioral", "dsa", "mixed"]
AnswerFormat = Literal[
    "voice_explanation",
    "typed_explanation",
    "code_or_algorithm",
    "voice_with_code",
    "sql_query_with_explanation",
    "pseudocode_with_explanation",
]
ProgrammingLanguage = Literal[
    "python",
    "java",
    "c",
    "cpp",
    "javascript",
    "sql",
    "pseudocode",
    "plaintext",
    "",
]
LifecycleStatus = Literal[
    "created",
    "pre_check",
    "ready",
    "in_progress",
    "processing",
    "completed",
    "interrupted",
    "cancelled",
    "failed",
]


class InterviewStartRequest(BaseModel):
    job_role: str = Field(..., min_length=2, max_length=120)
    interview_type: InterviewCategory = "technical"
    difficulty: Literal["beginner", "intermediate", "advanced"] = "intermediate"
    num_questions: int = Field(default=3, ge=1, le=8)
    interview_mode: InterviewMode = "text"
    duration_minutes: int = Field(default=15, ge=5, le=60)
    language: str = Field(default="en", min_length=2, max_length=12)
    use_resume: bool = False
    job_description: str = Field(default="", max_length=3000)
    enable_followup: bool = False


class InterviewAnswerSubmitRequest(BaseModel):
    session_id: int
    question_number: int = Field(..., ge=1)
    user_answer: str = Field(default="", max_length=10000)
    answer_format: Optional[AnswerFormat] = None
    typed_answer: str = Field(default="", max_length=10000)
    submitted_code: str = Field(default="", max_length=25000)
    programming_language: ProgrammingLanguage = ""


class SpokenAnswerSubmitRequest(BaseModel):
    question_number: int = Field(..., ge=1)
    transcript: str = Field(default="", max_length=8000)
    typed_answer: str = Field(default="", max_length=10000)
    submitted_code: str = Field(default="", max_length=25000)
    programming_language: ProgrammingLanguage = ""
    answer_format: Optional[AnswerFormat] = None
    recorded_duration_seconds: float = Field(default=0.0, ge=0.0, le=600.0)
    local_speaking_seconds: Optional[float] = Field(default=None, ge=0.0, le=600.0)
    segments: List[Dict[str, Any]] = Field(default_factory=list)
    audio_metadata: Dict[str, Any] = Field(default_factory=dict)


class SkipQuestionRequest(BaseModel):
    question_number: int = Field(..., ge=1)
    reason: str = Field(default="skipped_by_candidate", max_length=200)


class ConsentSubmitRequest(BaseModel):
    camera_monitoring_consented: bool = False
    microphone_audio_consented: bool = True
    external_transcription_consented: bool = True
    browser_monitoring_consented: bool = False
    consent_version: str = Field(default="v1", max_length=20)


class SystemCheckSubmitRequest(BaseModel):
    checks: Dict[str, Any] = Field(default_factory=dict)
    room_check_status: Literal["not_started", "completed", "partially_completed", "unavailable"] = "not_started"
    mandatory_passed: bool = False


class MonitoringEventItemRequest(BaseModel):
    event_uid: str = Field(..., min_length=4, max_length=80)
    event_type: Literal[
        "tab_switch",
        "window_blur",
        "window_focus",
        "fullscreen_enter",
        "fullscreen_exit",
        "camera_interrupted",
        "camera_ended",
        "camera_obstructed",
        "mic_interrupted",
        "mic_ended",
        "face_absent",
        "face_off_center",
        "multiple_faces",
        "low_lighting",
        "low_clarity",
        "network_offline",
        "network_online",
        "copy",
        "paste",
        "cut",
        "context_menu",
        "session_interrupted",
        "session_timeout",
        "page_unload",
    ]
    severity: Literal["info", "warning"] = "info"
    question_number: Optional[int] = Field(default=None, ge=1, le=20)
    duration_ms: Optional[int] = Field(default=None, ge=0, le=3600000)
    occurred_at: str = Field(..., min_length=8, max_length=64)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class MonitoringEventsBatchRequest(BaseModel):
    events: List[MonitoringEventItemRequest] = Field(..., min_length=1, max_length=50)


class ReassessTranscriptRequest(BaseModel):
    question_number: int = Field(..., ge=1)
    corrected_transcript: str = Field(..., min_length=3, max_length=8000)
    submitted_code: Optional[str] = Field(default=None, max_length=25000)
    programming_language: Optional[ProgrammingLanguage] = None
    note: str = Field(default="Post-interview transcription correction", max_length=400)


class AnswerRubric(BaseModel):
    correctness: int = Field(..., ge=0, le=100)
    relevance: int = Field(..., ge=0, le=100)
    clarity: int = Field(..., ge=0, le=100)
    completeness: int = Field(..., ge=0, le=100)


class CodeEvaluationResult(BaseModel):
    execution_status: str = "reviewed_not_executed"
    code_review_score: int = Field(default=0, ge=0, le=100)
    algorithm_correctness: str = ""
    approach_assessment: str = ""
    time_complexity: str = "Not specified"
    space_complexity: str = "Not specified"
    bugs_identified: List[str] = Field(default_factory=list)
    missing_edge_cases: List[str] = Field(default_factory=list)
    voice_code_consistency: str = ""
    improvement_suggestions: List[str] = Field(default_factory=list)
    improved_implementation: str = ""


class AnswerEvaluationResult(BaseModel):
    score: int = Field(..., ge=0, le=100)
    rubric: AnswerRubric
    technical_score: Optional[int] = Field(default=None, ge=0, le=100)
    relevance_score: Optional[int] = Field(default=None, ge=0, le=100)
    completeness_score: Optional[int] = Field(default=None, ge=0, le=100)
    structure_score: Optional[int] = Field(default=None, ge=0, le=100)
    correct_concepts: List[str] = Field(default_factory=list)
    partially_correct_concepts: List[str] = Field(default_factory=list)
    incorrect_concepts: List[str] = Field(default_factory=list)
    missing_concepts: List[str] = Field(default_factory=list)
    missing_or_incorrect_concepts: List[str] = Field(default_factory=list)
    alternative_valid_approaches: List[str] = Field(default_factory=list)
    communication_feedback: str = ""
    strengths: List[str] = Field(default_factory=list)
    improvements: List[str] = Field(default_factory=list)
    suggested_answer: str = ""
    suggested_answer_detailed: str = ""
    recommended_topics: List[str] = Field(default_factory=list)
    evaluation_limitations: str = ""
    semantic_similarity_signal: Optional[float] = None
    scoring_weights: Dict[str, float] = Field(default_factory=dict)
    code_evaluation: Optional[CodeEvaluationResult] = None


class InterviewQuestionItem(BaseModel):
    id: int
    question_number: int
    question_text: str
    answer_format: str = "voice_explanation"
    typed_answer: str = ""
    submitted_code: str = ""
    programming_language: str = ""
    user_answer: str = ""
    transcript_text: str = ""
    original_transcript: str = ""
    score: Optional[int] = None
    evaluation: Optional[AnswerEvaluationResult] = None
    code_evaluation: Optional[CodeEvaluationResult] = None
    speech_metrics: Optional[Dict[str, Any]] = None
    audio_metadata: Optional[Dict[str, Any]] = None
    transcription_quality_flags: Optional[Dict[str, Any]] = None
    reassessment_history: List[Dict[str, Any]] = Field(default_factory=list)
    scoring_rubric_version: str = "v3-semantic-hybrid"
    is_skipped: bool = False
    reassessment_requested: bool = False
    answered_at: Optional[str] = None
    created_at: str


class InterviewSessionDetail(BaseModel):
    id: int
    job_role: str
    interview_type: str
    category_label: str = "technical"
    difficulty: str
    status: str
    lifecycle_status: str = "in_progress"
    interview_mode: str = "text"
    duration_minutes: int = 15
    language: str = "en"
    use_resume: bool = False
    room_check_status: str = "not_started"
    evaluation_status: str = "pending"
    rubric_version: str = "v3-semantic-hybrid"
    overall_score: Optional[int] = None
    consent_accepted_at: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None
    config: Dict[str, Any] = Field(default_factory=dict)
    system_check: Dict[str, Any] = Field(default_factory=dict)
    questions: List[InterviewQuestionItem] = Field(default_factory=list)
    monitoring_events_count: int = 0
    final_report: Optional[Dict[str, Any]] = None


class TranscriptionResponse(BaseModel):
    transcript: str
    language: str
    duration_seconds: float
    segments: List[Dict[str, Any]] = Field(default_factory=list)
    model_used: str
    provider: str
    is_empty: bool = False
    quality_flags: Dict[str, Any] = Field(default_factory=dict)


class InterviewCapabilitiesResponse(BaseModel):
    stt_configured: bool
    stt_provider: str
    stt_model: str
    max_audio_mb: int
    max_answer_seconds: int
    supported_formats: List[str]
    supported_languages: List[str]
    supported_answer_formats: List[str] = Field(default_factory=list)
    supported_programming_languages: List[str] = Field(default_factory=list)
    code_execution_mode: str = "reviewed_not_executed"
    rubric_version: str
