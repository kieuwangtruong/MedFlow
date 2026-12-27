from __future__ import annotations

import itertools
import random

import pytest
from fastapi.testclient import TestClient

from main import app
from service_routing_optimization.optimization import RoomOption, Task, WalkingTimes, plan_route


def room(name: str, wait: float, load: float = 1.0, service: float = 10.0) -> RoomOption:
    return RoomOption(name, wait, wait, load, service)


def test_waiting_time_changes_the_order() -> None:
    """The defect this module was rewritten for: waits used to have no influence at all."""
    corridors = [("reception", "A", 1), ("reception", "B", 1), ("A", "B", 1)]
    draining = Task("a", (room("A", 30, load=0.2),))
    short = Task("b", (room("B", 2),))
    assert [s.task_id for s in plan_route([draining, short], "reception", corridors).stops] == ["b", "a"]
    empty_now = Task("a", (room("A", 0, load=1.4),))
    assert [s.task_id for s in plan_route([short, empty_now], "reception", corridors).stops][0] == "a"


def test_matches_brute_force_on_random_hospitals() -> None:
    rng = random.Random(3)
    for _ in range(150):
        rooms = [f"R{i}" for i in range(5)]
        corridors = [(a, b, rng.uniform(1, 9)) for a, b in itertools.combinations(["reception", *rooms], 2) if rng.random() < 0.8]
        tasks = [Task(r, (RoomOption(r, w := rng.uniform(0, 60), w * rng.uniform(1, 2), rng.uniform(0, 1.6), rng.uniform(3, 20)),)) for r in rooms[:4]]
        walking = WalkingTimes(corridors)

        def finish(order: tuple[Task, ...]) -> float:
            clock, place = 0.0, "reception"
            for task in order:
                clock += walking.between(place, task.options[0].room_id)
                clock += task.options[0].wait_at(clock) + task.options[0].service_minutes
                place = task.options[0].room_id
            return clock

        assert plan_route(tasks, "reception", corridors).total_minutes == pytest.approx(min(map(finish, itertools.permutations(tasks))))


def test_review_waits_for_every_result() -> None:
    blood = Task("blood", (room("LAB", 5, service=5),), result_minutes=40)
    xray = Task("xray", (room("XR", 10),), result_minutes=10)
    review = Task("review", (room("DOC", 0),), after=frozenset({"blood", "xray"}))
    plan = plan_route([review, xray, blood], "DOC", [])
    assert [s.task_id for s in plan.stops] == ["blood", "xray", "review"]
    blood_stop = plan.stops[0]
    assert plan.stops[-1].start_in >= blood_stop.finish_in + 40


def test_closed_room_blocks_only_what_depends_on_it() -> None:
    plan = plan_route([
        Task("xray", ()), Task("ultrasound", (room("US", 5),)), Task("review", (room("DOC", 0),), after=frozenset({"xray"})),
    ], "reception", [])
    assert [s.task_id for s in plan.stops] == ["ultrasound"]
    assert plan.blocked == ("xray", "review")


def test_picks_the_better_of_two_equivalent_rooms() -> None:
    corridors = [("reception", "XR1", 1), ("reception", "XR2", 4)]
    plan = plan_route([Task("xray", (room("XR1", 30), room("XR2", 5)))], "reception", corridors)
    assert plan.stops[0].room_id == "XR2"


def test_emergency_keeps_the_clinicians_order() -> None:
    tasks = [Task("first", (room("A", 60),)), Task("second", (room("B", 0),))]
    assert [s.task_id for s in plan_route(tasks, "reception", [], keep_order=True).stops] == ["first", "second"]


def test_arriving_later_never_means_starting_earlier() -> None:
    option = room("A", 25, load=0.0)
    starts = [t + option.wait_at(t) for t in range(0, 60, 5)]
    assert starts == sorted(starts)


def test_cycles_are_refused() -> None:
    a, b = Task("a", (room("A", 1),), after=frozenset({"b"})), Task("b", (room("B", 1),), after=frozenset({"a"}))
    with pytest.raises(ValueError, match="cycle"):
        plan_route([a, b], "reception", [])


def test_endpoint_round_trip() -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/routing/optimize", json={
            "tasks": [
                {"task_id": "a", "options": [{"room_id": "A", "wait_p50": 30, "wait_p80": 40, "load": 0.2}]},
                {"task_id": "b", "options": [{"room_id": "B", "wait_p50": 2, "wait_p80":
