from typing import List, Optional
from pydantic import BaseModel, Field


class ResumeSummary(BaseModel):
    id: int
    original_filename: str
    file_type: str
    file_size_bytes: int
    text_length: int
    is_active: bool
    uploaded_at: str


class ResumeDetail(BaseModel):
    id: int
    original_filename: str
    file_type: str
    file_size_bytes: int
    extracted_text: str
    is_active: bool
    uploaded_at: str


class ResumeAnalyzeRequest(BaseModel):
    target_role: str = Field(default="", max_length=120)


class RubricBreakdown(BaseModel):
    completeness: int = Field(..., ge=0, le=100)
    skills_relevance: int = Field(..., ge=0, le=100)
    projects: int = Field(..., ge=0, le=100)
    experience: int = Field(..., ge=0, le=100)
    education: int = Field(..., ge=0, le=100)
    clarity_and_readability: int = Field(..., ge=0, le=100)
    structure_and_organization: int = Field(..., ge=0, le=100)
    target_role_alignment: int = Field(..., ge=0, le=100)


class ResumeAnalysisReport(BaseModel):
    overall_score: int = Field(..., ge=0, le=100)
    rubric_breakdown: RubricBreakdown
    ats_compatibility_estimate: str
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)
    technical_skills: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    formatting_recommendations: List[str] = Field(default_factory=list)
    grammar_and_clarity: List[str] = Field(default_factory=list)
    improvement_suggestions: List[str] = Field(default_factory=list)
    target_role_alignment: str = ""
    suggested_summary: str = ""
    recommended_actions: List[str] = Field(default_factory=list)


class ResumeAnalysisRecord(BaseModel):
    id: int
    resume_id: int
    original_filename: str = ""
    target_role: str
    overall_score: int
    model_used: str
    created_at: str
    report: ResumeAnalysisReport
