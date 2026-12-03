from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DiagnosisHistoryCreateRequest(BaseModel):
    crop_name: str = Field(..., min_length=1, max_length=80)
    disease_name: str = Field(..., min_length=1, max_length=160)
    disease_vi: str = Field(..., min_length=1, max_length=200)
    raw_label: str = Field("", max_length=160)
    confidence: float = Field(0.0, ge=0.0, le=1.0)
    severity_percentage: float = Field(0.0, ge=0.0, le=100.0)
    severity_level: str = Field("", max_length=80)
    active_treatment_source: str = Field("", max_length=160)
    user_notes: str = Field("", max_length=500)
    mask_overlay_base64: Optional[str] = None
    offline_treatment: Optional[Dict[str, Any]] = None
    online_rag_treatment: Optional[Dict[str, Any]] = None


class DiagnosisHistoryItem(BaseModel):
    id: str
    owner_id: str
    crop_name: str
    disease_name: str
    disease_vi: str
    raw_label: str
    confidence: float
    severity_percentage: float
    severity_level: str
    active_treatment_source: str
    user_notes: str
    mask_overlay_base64: Optional[str] = None
    offline_treatment: Optional[Dict[str, Any]] = None
    online_rag_treatment: Optional[Dict[str, Any]] = None
    created_at: str


class DiagnosisHistoryListResponse(BaseModel):
    total: int
    records: List[DiagnosisHistoryItem] = Field(default_factory=list)
