from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class InterviewStartRequest(BaseModel):
    job_role: str = Field(..., min_length=2, max_length=120)
    interview_type: Literal["technical", "hr", "behavioral", "dsa"] = "technical"
    difficulty: Literal["beginner", "intermediate", "advanced"] = "intermediate"
    num_questions: int = Field(default=3, ge=1, le=5)


class InterviewAnswerSubmitRequest(BaseModel):
    session_id: int
    question_number: int = Field(..., ge=1)
    user_answer: str = Field(..., min_length=5, max_length=4000)


class AnswerRubric(BaseModel):
    correctness: int = Field(..., ge=0, le=100)
    relevance: int = Field(..., ge=0, le=100)
    clarity: int = Field(..., ge=0, le=100)
    completeness: int = Field(..., ge=0, le=100)


class AnswerEvaluationResult(BaseModel):
    score: int = Field(..., ge=0, le=100)
    rubric: AnswerRubric
    strengths: List[str] = Field(default_factory=list)
    improvements: List[str] = Field(default_factory=list)
    suggested_answer: str = ""


class InterviewQuestionItem(BaseModel):
    id: int
    question_number: int
    question_text: str
    user_answer: str = ""
    score: Optional[int] = None
    evaluation: Optional[AnswerEvaluationResult] = None
    created_at: str


class InterviewSessionDetail(BaseModel):
    id: int
    job_role: str
    interview_type: str
    difficulty: str
    status: str
    overall_score: Optional[int] = None
    created_at: str
    completed_at: Optional[str] = None
    questions: List[InterviewQuestionItem] = Field(default_factory=list)
