from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class SkillItem(BaseModel):
    id: int
    skill_name: str
    normalized_name: str
    category: str
    source: str
    created_at: str


class SkillCreateRequest(BaseModel):
    skill_name: str = Field(..., min_length=1, max_length=60)
    category: Literal["technical", "soft", "domain", "tool", "other"] = "technical"


class ProfileCompletionResponse(BaseModel):
    percentage: int
    completed_fields: int
    total_fields: int
    missing_suggestions: List[str]


class ProfileResponse(BaseModel):
    full_name: str
    email: str
    mobile_masked: str
    is_mobile_verified: bool
    location: str
    bio: str
    college: str
    education: str
    branch: str
    current_year: str
    graduation_year: Optional[int] = None
    academic_score: Optional[float] = None
    score_scale: str
    target_role: str
    preferred_industry: str
    career_interests: str
    experience_level: str
    preferred_work_location: str
    available_hours_per_week: int
    github_url: str
    linkedin_url: str
    portfolio_url: str
    avatar_url: str = ""
    avatar_updated_at: Optional[str] = None
    skills: List[SkillItem]
    completion: ProfileCompletionResponse
    updated_at: str


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    location: Optional[str] = Field(default=None, max_length=120)
    bio: Optional[str] = Field(default=None, max_length=1000)
    college: Optional[str] = Field(default=None, max_length=160)
    education: Optional[str] = Field(default=None, max_length=120)
    branch: Optional[str] = Field(default=None, max_length=120)
    current_year: Optional[str] = Field(default=None, max_length=40)
    graduation_year: Optional[int] = Field(default=None, ge=1990, le=2040)
    academic_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    score_scale: Optional[Literal["cgpa_10", "percentage_100", "gpa_4"]] = None
    target_role: Optional[str] = Field(default=None, max_length=120)
    preferred_industry: Optional[str] = Field(default=None, max_length=120)
    career_interests: Optional[str] = Field(default=None, max_length=600)
    experience_level: Optional[
        Literal["", "fresher", "student", "0-1_years", "1-3_years", "3+_years"]
    ] = None
    preferred_work_location: Optional[str] = Field(default=None, max_length=120)
    available_hours_per_week: Optional[int] = Field(default=None, ge=0, le=168)
    github_url: Optional[str] = Field(default=None, max_length=300)
    linkedin_url: Optional[str] = Field(default=None, max_length=300)
    portfolio_url: Optional[str] = Field(default=None, max_length=300)


class ActivityItem(BaseModel):
    type: str
    description: str
    timestamp: str


class DashboardResponse(BaseModel):
    welcome_name: str
    target_role: str
    avatar_url: str = ""
    profile_completion: ProfileCompletionResponse
    resumes_count: int
    analyses_count: int
    latest_resume_score: Optional[int] = None
    latest_resume_role: str
    skills_count: int
    technical_skills_count: int
    soft_skills_count: int
    skill_gaps_count: int
    interview_sessions_count: int
    completed_interviews_count: int
    average_interview_score: Optional[float] = None
    career_plans_count: int
    total_learning_tasks: int
    completed_learning_tasks: int
    recent_activity: List[ActivityItem]
