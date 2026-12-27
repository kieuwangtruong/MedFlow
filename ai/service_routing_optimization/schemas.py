from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .optimization import MAX_TASKS


class RoomOptionIn(BaseModel):
    room_id: str = Field(min_length=1)
    wait_p50: float = Field(ge=0, le=1440)
    wait_p80: float = Field(ge=0, le=1440)
    load: float = Field(default=1.0, ge=0, le=20)
    service_minutes: float = Field(default=10.0, gt=0, le=480)


class TaskIn(BaseModel):
    task_id: str = Field(min_length=1)
    options: list[RoomOptionIn] = Field(default_factory=list, max_length=20)
    after: list[str] = Field(default_factory=list, max_length=MAX_TASKS)
    result_minutes: float = Field(default=0.0, ge=0, le=1440)


class CorridorIn(BaseModel):
    from_room_id: str
    to_room_id: str
    minutes: float = Field(ge=0, le=120)


class RouteRequest(BaseModel):
    start_room_id: str = "reception"
    clinical_priority: Literal["EMERGENCY", "URGENT", "NORMAL", "NON_URGENT"] = "NORMAL"
    tasks: list[TaskIn] = Field(max_length=MAX_TASKS)
    corridors: list[CorridorIn] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def unique_tasks(self) -> RouteRequest:
        if len({task.task_id for task in self.tasks}) != len(self.tasks):
            raise ValueError("task_id must be unique")
        return self


class StopOut(BaseModel):
    sequence_order: int
    task_id: str
    room_id: str
    walk_minutes: float
    arrive_in_minutes: float
    wait_minutes: float
    start_in_minutes: float
    finish_in_minutes: float


class RouteResponse(BaseModel):
    stops: list[StopOut]
    blocked_task_ids: list[str]
    total_minutes: float
    walk_minutes: float
    minutes_saved: float
    reordered: bool
