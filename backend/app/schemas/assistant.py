from typing import List
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=2, max_length=1500)


class CitationItem(BaseModel):
    source_name: str
    category: str
    similarity: float


class ChatMessageRecord(BaseModel):
    id: int
    role: str
    message: str
    citations: List[CitationItem] = Field(default_factory=list)
    model_used: str = ""
    created_at: str


class ChatResponse(BaseModel):
    user_message: ChatMessageRecord
    assistant_message: ChatMessageRecord
