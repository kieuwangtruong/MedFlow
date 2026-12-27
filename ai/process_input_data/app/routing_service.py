"""Model reading + hospital policy. The model decides; the policy only says which departments may receive whom."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .features import clean, compose
from .model import IntakeModel
from .schemas import DepartmentPrediction, RedFlagInfo, RoutingRequest, RoutingResponse

EMERGENCY_ROOM = "Phòng cấp cứu tổng hợp"


@dataclass(frozen=True)
class Department:
    code: str
    name: str
    age_min: int
    age_max: int
    gender_scope: str
    is_active: bool


class RoutingService:
    def __init__(self, model: IntakeModel, departments_path) -> None:
        self.model = model
        frame = pd.read_csv(departments_path, encoding="utf-8-sig")
        self.departments = {
            row.department_code: Department(
                code=row.department_code,
                name=row.department_name,
                age_min=int(row.age_min),
                age_max=int(row.age_max),
                gender_scope=str(row.gender_scope).upper(),
                is_active=str(row.is_active).lower() == "true",
            )
            for row in frame.itertuples(index=False)
        }

    def _eligible(self, code: str, request: RoutingRequest) -> bool:
        department = self.departments.get(code)
        if department is None or not department.is_active:
            return False
        if request.age is None:
            if code == "PED":
                return False
        elif not department.age_min <= request.age <= department.age_max:
            return False
        # Only a patient known to be male is kept out of a women's department.
        if department.gender_scope == "FEMALE" and request.gender == "MALE":
            return False
        if request.available_department_codes is not None:
            return code in request.available_department_codes
        return True

    def _prediction(self, rank: int, code: str, confidence: float) -> DepartmentPrediction:
        department = self.departments.get(code)
        name = department.name if department else code
        room = EMERGENCY_ROOM if code == "ER" else "Phòng khám " + name.removeprefix("Khoa ").lower()
        return DepartmentPrediction(rank=rank, department_code=code, department_name=name, clinic_room=room, confidence=round(float(confidence), 4))

    def route(self, request: RoutingRequest) -> RoutingResponse:
        metadata = self.model.metadata or {}
        thresholds = metadata["thresholds"]
        text = compose(
            request.symptom_text, request.age, request.gender, request.pregnancy_status,
            request.common_symptoms, request.onset, request.pain_level,
        )
        reading = self.model.read([text])[0]
        danger = reading.danger_probability
        is_red_flag = dang
