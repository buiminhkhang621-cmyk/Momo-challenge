from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class EvidenceResponse(BaseModel):
    evidence_id: str
    case_id: str
    task_id: Optional[str] = None
    uploaded_by: str
    note: Optional[str] = None
    file_url: str
    created_at: Optional[datetime] = None