"""Stateless wait prediction: the backend describes the queue, nothing is remembered here."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .ml.queue_features import QueueSnapshot
from .ml.wait_model import WaitModel
from .services.auth import require_scope

router = APIRouter()
MODULE_ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def wait_model() -> WaitModel:
    return WaitModel(os.getenv("WAIT_MODEL_DIR") or MODULE_ROOT / "artifacts")


class SnapshotIn(BaseModel):
    snapshot_id: str = Field(min_length=1, max_length=200)
    people_ahead: int = Field(ge=0, le=1000, description="Patients who will be called before this one")
    in_service: int = Field(default=0, ge=0, le=200)
    servers: int = Field(default=1, ge=1, le=200, description="Doctors or machines serving this queue")
    slot_minutes: float = Field(gt=0, le=240, description="Average service minutes divided by servers")
    starts_last_30m: int = Field(default=0, ge=0)
    starts_last_60m: int = Field(default=0, ge=0)
    arrivals_last_30m: int = Field(default=0, ge=0)
    arrivals_last_60m: int = Field(default=0, ge=0)
    minutes_since_last_start: float | None = Field(default=None, ge=0)
    recent_waits_minutes: list[float] = Field(default_factory=list, max_length=10, description="Newest first")
    overtaking_per_hour: float = Field(default=0.0, ge=0, le=200, description="Arrivals per hour that go first")
    hour: float = Field(ge=0, lt=24, description="Local hour of the day")


class WaitRequest(BaseModel):
    snapshots: list[SnapshotIn] = Field(min_length=1, max_length=60)


class WaitEstimate(BaseModel):
    snapshot_id: str
    p50_minutes: float
    p80_minutes: float
    p90_minutes: float


class WaitResponse(BaseModel):
    model_version: str
    trained: bool
    estimates: list[WaitEstimate]


@router.post("/api/v1/wait-time/predict", response_model=WaitResponse)
def predict(request: WaitRequest, _=Depends(require_scope("wait.read"))) -> WaitResponse:
    model = wait_model()
    estimates = []
    for item in request.snapshots:
        snapshot = QueueSnapshot(
            people_ahead=item.people_ahead, in_service=item.in_service, servers=item.servers, slot_minutes=item.slot_minutes,
            starts_last_30m=item.starts_last_30m, starts_last_60m=item.starts_last_60m,
            arrivals_last_30m=item.arrivals_last_30m, arrivals_last_60m=item.arrivals_last_60m,
            minutes_since_last_start=item.minutes_since_last_start, recent_waits=tuple(item.recent_waits_minutes), hour=item.hour,
        )
        wait = model.predict(snapshot, item.overtaking_per_hour)
        estimates.append(WaitEstimate(snapshot_id=item.snapshot_id, p50_minutes=wait["p50"], p80_minutes=wait["p80"], p90_minutes=wait["p90"]))
    return WaitResponse(model_version=model.version, trained=model.trained, estimates=estimates)
