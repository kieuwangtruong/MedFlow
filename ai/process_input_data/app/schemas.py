from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


Gender = Literal["MALE", "FEMALE", "OTHER", "UNKNOWN"]
PregnancyStatus = Literal["YES", "NO", "NA", "UNKNOWN"]
Onset = Literal["", "today", "1-3-days", "week", "longer"]


class RoutingRequest(BaseModel):
    symptom_text: str = Field(min_length=2, max_length=2000)
    age: int | None = Field(default=None, ge=0, le=120)
    gender: Gender = "UNKNOWN"
    pregnancy_status: PregnancyStatus = "NA"
    common_symptoms: list[str] = Field(default_factory=list, max_length=20)
    onset: Onset = ""
    pain_level: int | None = Field(default=None, ge=0, le=10)
    top_k: int = Field(default=3, ge=2, le=3)
    available_department_codes: list[str] | None = None

    @field_validator("symptom_text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Nội dung triệu chứng không được để trống")
        return value.strip()


class DepartmentPrediction(BaseModel):
    rank: int
    department_code: str
    department_name: str
    clinic_room: str
    confidence: float
    eligible: bool = True


class RedFlagInfo(BaseModel):
    code: str
    label: str
    probability: float
    matched_terms: list[str] = Field(default_factory=list)


class RoutingResponse(BaseModel):
    normalized_text: str
    is_red_flag: bool
    is_urgent: bool
    urgent_probability: float
    priority: str
    action: str
    recommendations: list[DepartmentPrediction]
    confidence_low: bool
    requires_human_review: bool
    red_flag: RedFlagInfo | None = None
    message: str
    model_version: str
    source: str = "MODEL"
    disclaimer: str = "Kết quả chỉ hỗ trợ phân loại khoa tiếp nhận, không phải chẩn đoán y khoa."
