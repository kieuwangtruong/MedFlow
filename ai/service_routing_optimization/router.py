"""Stateless route planning: the backend owns the data and sends what is needed."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from wait_time_module.app.services.auth import require_scope

from .optimization import RoomOption, Task, plan_route
from .schemas import RouteRequest, RouteResponse, StopOut

router = APIRouter()


@router.post("/optimize", response_model=RouteResponse, summary="Order a patient's remaining rooms")
def optimize(request: RouteRequest, _=Depends(require_scope("wait.read"))) -> RouteResponse:
    tasks = [
        Task(
            task_id=task.task_id,
            options=tuple(RoomOption(**option.model_dump()) for option in task.options),
            after=frozenset(task.after),
            result_minutes=task.result_minutes,
        )
        for task in request.tasks
    ]
    corridors = [(c.from_room_id, c.to_room_id, c.minutes) for c in request.corridors]
    try:
        plan = plan_route(tasks, request.start_room_id, corridors, keep_order=request.clinical_priority == "EMERGENCY")
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    planned = [stop.task_id for stop in plan.stops]
    return RouteResponse(
        stops=[
            StopOut(
                sequence_order=position, task_id=stop.task_id, room_id=stop.room_id,
                walk_minutes=round(stop.walk_minutes, 1), arrive_in_minutes=round(stop.arrive_in, 1),
                wait_minutes=round(stop.wait_minutes, 1), start_in_minutes=round(stop.start_in, 1),
                finish_in_minutes=round(stop.finish_in, 1),
            )
            for position, stop in enumerate(plan.stops, start=1)
        ],
        blocked_task_ids=list(plan.blocked),
        total_minutes=round(plan.total_minutes, 1),
        walk_minutes=round(plan.walk_minutes, 1),
        minutes_saved=round(plan.minutes_saved, 1),
        reordered=planned != [task.task_id for task in tasks if task.task_id in set(planned)],
    )
