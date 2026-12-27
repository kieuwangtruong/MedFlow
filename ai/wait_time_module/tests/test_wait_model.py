from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import app
from wait_time_module.app.ml.queue_features import QueueSnapshot
from wait_time_module.app.ml.wait_model import WaitModel

ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"


def busy_room(people_ahead: int, **changes) -> QueueSnapshot:
    values = {
        "people_ahead": people_ahead, "in_service": 1, "servers": 1, "slot_minutes": 10.0, "starts_last_30m": 3, "starts_last_60m": 6,
        "arrivals_last_30m": 3, "arrivals_last_60m": 7, "minutes_since_last_start": 4.0, "recent_waits": (25.0, 22.0, 30.0, 18.0), "hour": 9.5,
    }
    return QueueSnapshot(**{**values, **changes})


@pytest.fixture(scope="module")
def model() -> WaitModel:
    model = WaitModel(ARTIFACTS)
    assert model.trained, "the trained artifact must ship with the service"
    return model


def test_quantiles_are_ordered_and_nobody_overtakes_by_waiting_behind(model: WaitModel) -> None:
    previous = {"p50": 0.0, "p80": 0.0, "p90": 0.0}
    for ahead in range(0, 40):
        wait = model.predict(busy_room(ahead))
        assert 0 <= wait["p50"] <= wait["p80"] <= wait["p90"]
        assert all(wait[q] >= previous[q] for q in wait)
        previous = wait


def test_queue_longer_than_any_training_example_keeps_growing(model: WaitModel) -> None:
    """Trees alone would flatten out at the longest queue they have seen (22 people)."""
    thirty, sixty = model.predict(busy_room(30))["p50"], model.predict(busy_room(60))["p50"]
    assert sixty > 1.6 * thirty
    assert 0.4 * 600 < sixty < 1.6 * 600  # 60 people at 10 minutes each


def test_slower_room_means_longer_wait(model: WaitModel) -> None:
    slow = busy_room(5, slot_minutes=20.0, starts_last_30m=1, starts_last_60m=3, minutes_since_last_start=8.0, recent_waits=(50.0, 44.0, 60.0, 36.0))
    assert model.predict(slow)["p50"] > model.predict(busy_room(5))["p50"]


def test_urgent_arrivals_push_a_normal_patient_back(model: WaitModel) -> None:
    calm, pushed = model.predict(busy_room(5)), model.predict(busy_room(5), overtaking_per_hour=2)
    assert pushed["p50"] == pytest.approx(calm["p50"] / (1 - 2 * 10 / 60), rel=0.02)


def test_answers_without_the_artifact(tmp_path: Path) -> None:
    model = WaitModel(tmp_path)
    assert not model.trained and model.version == "formula"
    assert model.predict(busy_room(4)) == {"p50": 45.0, "p80": 67.5, "p90": 90.0}


def test_endpoint_returns_one_estimate_per_snapshot() -> None:
    body = {"snapshots": [
        {"snapshot_id": "now", "people_ahead": 3, "in_service": 1, "slot_minutes": 10, "hour": 9},
        {"snapshot_id": "empty", "people_ahead": 0, "slot_minutes": 10, "hour": 9, "minutes_since_last_start": 900},
    ]}
    with TestClient(app) as client:
        response = client.post("/api/v1/wait-time/predict", json=body)
        invalid = client.post("/api/v1/wait-time/predict", json={"snapshots": [{"snapshot_id": "x", "people_ahead": -1, "slot_minutes": 10, "hour": 9}]})
    assert response.status_code == 200 and response.json()["trained"] is True
    now, empty = 
