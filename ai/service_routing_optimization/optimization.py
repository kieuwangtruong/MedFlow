"""Choose the room order that lets a patient finish earliest.

The previous cost added up today's waiting times of all rooms. That sum is the same
for every order, so waiting never influenced the route. Here time moves forward while
the patient walks, waits and is served: a queue that is draining is worth visiting
later, a queue that is growing is worth visiting first.
"""
from __future__ import annotations

import heapq
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

MAX_TASKS = 8  # exact search; 8 tasks still answer in well under a second
RISK_WEIGHT = 0.5  # plan with P50 plus half of the gap to P80, so risky queues cost more
UNKNOWN_WALK_MINUTES = 5.0  # two rooms without a known corridor between them


@dataclass(frozen=True)
class RoomOption:
    room_id: str
    wait_p50: float
    wait_p80: float
    load: float = 1.0  # work arriving / work the room can do; below 1 the queue drains
    service_minutes: float = 10.0

    def wait_at(self, minutes_from_now: float) -> float:
        """Predicted wait for somebody who reaches the room later than now.

        The slope never goes below -1: arriving later can shorten the wait, but never
        makes the patient start earlier than somebody who arrived before.
        """
        planned = self.wait_p50 + RISK_WEIGHT * max(self.wait_p80 - self.wait_p50, 0.0)
        slope = min(max(self.load - 1.0, -1.0), 0.5)
        return max(planned + slope * minutes_from_now, 0.0)


@dataclass(frozen=True)
class Task:
    task_id: str
    options: tuple[RoomOption, ...]  # rooms able to do it; empty when all are closed
    after: frozenset[str] = frozenset()  # tasks whose result is needed first
    result_minutes: float = 0.0  # time until the result is available


@dataclass(frozen=True)
class Stop:
    task_id: str
    room_id: str
    walk_minutes: float
    arrive_in: float
    wait_minutes: float
    start_in: float
    finish_in: float


@dataclass(frozen=True)
class Plan:
    stops: tuple[Stop, ...] = ()
    blocked: tuple[str, ...] = ()  # cannot be done now: no open room, or waiting for such a task
    total_minutes: float = 0.0
    walk_minutes: float = 0.0
    minutes_saved: float = 0.0  # against doing the tasks in the order they were ordered


@dataclass
class WalkingTimes:
    """Shortest walking time between rooms; each start room is searched once."""

    edges: Iterable[tuple[str, str, float]]
    _graph: dict[str, dict[str, float]] = field(default_factory=dict)
    _known: dict[str, Mapping[str, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for first, second, minutes in self.edges:
            for a, b in ((first, second), (second, first)):
                neighbours = self._graph.setdefault(a, {})
                neighbours[b] = min(minutes, neighbours.get(b, minutes))

    def between(self, start: str, end: str) -> float:
        if start == end:
            return 0.0
        if start not in self._known:
            self._known[start] = self._search(start)
        return self._known[start].get(end, UNKNOWN_WALK_MINUTES)

    def _search(self, start: str) -> dict[str, float]:
        best = {start: 0.0}
        heap = [(0.0, start)]
        while heap:
            distance, room = heapq.heappop(heap)
            if distance > best[room]:
                continue
            for neighbour, minutes in self._graph.get(room, {}).items():
                candidate = distance + minutes
                if candidate < best.get(neighbour, float("inf")):
                    best[neighbour] = candidate
                    heapq.heappush(heap, (candidate, neighbour))
        return best


def _split_blocked(tasks: list[Task]) -> tuple[list[Task], list[str]]:
    """Closed rooms block their own task and whatever needs its result, nothing else."""
    known = {task.task_id for task in tasks}
    blocked = {task.task_id for task in tasks if not task.options}
    changed = True
    while changed:
        changed = False
        for task in tasks:
            if task.task_id not in blocked and task.after & blocked:
                blocked.add(task.task_id)
                changed = True
    ready = [Task(t.task_id, t.options, t.after & known, t.result_minutes) for t in tasks if t.task_id not in blocked]
    return ready, [task.task_id for task in tasks if task.task_id in blocked]


def _visit(task: Task, option: RoomOption, clock: float, place: str, results: Mapping[str, float], walking: WalkingTimes) -> Stop:
    walk = walking.between(place, option.room_id)
    arrive = max(clock + walk, *(results[needed] for needed in task.after)) if task.after else clock + walk
    wait = option.wait_at(arrive)
    return Stop(task.task_id, option.room_id, walk, arrive, wait, arrive + wait, arrive + wait + option.service_minutes)


def _search(tasks: list[Task], start: str, walking: WalkingTimes, fixed_order: bool) -> tuple[Stop, ...]:
    best: tuple[float, float, tuple[Stop, ...]] = (float("inf"), float("inf"), ())

    def extend(stops: tuple[Stop, ...], results: dict[str, float], clock: float, walked: float, place: str) -> None:
        nonlocal best
        if len(stops) == len(tasks):
            best = min(best, (round(clock, 3), walked, stops), key=lambda plan: plan[:2])
            return
        candidates = [t for t in tasks if t.task_id not in results and t.after <= results.keys()]
        for task in candidates[:1] if fixed_order else candidates:
            visits = [_visit(task, option, clock, place, results, walking) for option in task.options]
            for stop in sorted(visits, key=lambda v: (v.finish_in, v.walk_minutes)):
                if (round(stop.finish_in, 3), walked + stop.walk_minutes) >= best[:2]:
                    break  # time only moves forward: nothing below this branch can be better
                extend((*stops, stop), {**results, task.task_id: stop.finish_in + task.result_minutes},
                       stop.finish_in, walked + stop.walk_minutes, stop.room_id)

    extend((), {}, 0.0, 0.0, start)
    return best[2]


def plan_route(tasks: list[Task], start: str, edges: Iterable[tuple[str, str, float]], keep_order: bool = False) -> Plan:
    """`keep_order` is for emergencies: the clinician's order is never rearranged."""
    if len(tasks) > MAX_TASKS:
        raise ValueError(f"at most {MAX_TASKS} tasks can be planned at once")
    ready, blocked = _split_blocked(tasks)
    walking = WalkingTimes(edges)
    as_ordered = _search(ready, start, walking, fixed_order=True)
    if len(as_ordered) != len(ready):
        raise ValueError("task dependencies contain a cycle")
    stops = as_ordered if keep_order else _search(ready, start, walking, fixed_order=False)
    total = stops[-1].finish_in if stops else 0.0
    return Plan(
        stops=stops, blocked=tuple(blocked), total_minutes=total, walk_minutes=sum(s.walk_minutes for s in stops),
        minutes_saved=max((as_ordered[-1].finish_in if as_ordered else 0.0) - total, 0.0),
    )
