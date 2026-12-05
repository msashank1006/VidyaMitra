from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class SkillAnalyzeRequest(BaseModel):
    target_role: str = Field(..., min_length=2, max_length=120)
    resume_id: Optional[int] = None


class PriorityGapItem(BaseModel):
    skill: str
    priority: Literal["high", "medium", "low"]
    reason: str


class SkillGapReport(BaseModel):
    required_technical_skills: List[str] = Field(default_factory=list)
    required_soft_skills: List[str] = Field(default_factory=list)
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    uncertain_skills: List[str] = Field(default_factory=list)
    priority_gaps: List[PriorityGapItem] = Field(default_factory=list)
    learning_recommendations: List[str] = Field(default_factory=list)
    suggested_projects: List[str] = Field(default_factory=list)


class SkillGapRecord(BaseModel):
    id: int
    target_role: str
    match_percentage: int
    verified_skills: List[str]
    model_used: str
    created_at: str
    report: SkillGapReport
