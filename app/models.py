from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field

class JobState(str, Enum):
    queued = "queued"
    analyzing = "analyzing"
    arranging = "arranging"
    rendering = "rendering"
    mixing = "mixing"
    completed = "completed"
    failed = "failed"

class JobCreateResponse(BaseModel):
    job_id: str
    state: JobState

class JobStatus(BaseModel):
    job_id: str
    state: JobState
    progress: int = Field(ge=0, le=100)
    message: str = ""
    analysis: dict | None = None
    results: dict | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
