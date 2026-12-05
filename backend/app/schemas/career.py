from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class CareerRoadmapRequest(BaseModel):
    target_role: str = Field(..., min_length=2, max_length=120)
    timeframe: str = Field(default="3-months", max_length=40)


class WeeklyMilestoneSchema(BaseModel):
    week: int = Field(..., ge=1, le=52)
    title: str
    description: str = ""
    milestone_type: Literal["weekly", "monthly", "project", "placement"] = "weekly"
    estimated_hours: int = Field(default=6, ge=1, le=100)
    resources: List[str] = Field(default_factory=list)


class CareerRoadmapPayload(BaseModel):
    recommended_role: str
    reason: str = ""
    development_areas: List[str] = Field(default_factory=list)
    weekly_milestones: List[WeeklyMilestoneSchema] = Field(default_factory=list)
    suggested_projects: List[str] = Field(default_factory=list)
    dsa_schedule: List[str] = Field(default_factory=list)
    interview_prep: List[str] = Field(default_factory=list)
    placement_tasks: List[str] = Field(default_factory=list)


class LearningTaskItem(BaseModel):
    id: int
    plan_id: int
    title: str
    description: str
    milestone_type: str
    milestone_order: int
    is_completed: bool
    completed_at: Optional[str] = None
    created_at: str


class TaskStatusUpdateRequest(BaseModel):
    is_completed: bool


class CareerPlanRecord(BaseModel):
    id: int
    recommended_role: str
    timeframe: str
    reason: str
    model_used: str
    created_at: str
    updated_at: str
    completion_percentage: int
    roadmap: CareerRoadmapPayload
    tasks: List[LearningTaskItem] = Field(default_factory=list)
