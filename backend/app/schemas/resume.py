from pydantic import BaseModel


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
