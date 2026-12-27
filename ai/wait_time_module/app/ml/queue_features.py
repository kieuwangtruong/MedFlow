"""Queue snapshot -> model features. Training and serving both use this file.

The model never predicts minutes directly. It predicts how many "service slots" a
patient waits per person in front of them, and the queueing law turns that into
minutes. A room that is twice as slow, or a queue longer than anything seen in
training, is therefore handled by the formula and not by extrapolating trees.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FEATURES = (
    "people_ahead",
    "in_service_per_server",
    "servers",
    "load_30m",
    "load_60m",
    "demand_30m",
    "demand_60m",
    "idle_slots",
    "recent_wait_slots",
    "last_wait_slots",
    "hour",
)
MIN_SLOT_MINUTES = 0.5
STALE_MINUTES = 240  # after such a gap the last patients belong to another shift


@dataclass(frozen=True)
class QueueSnapshot:
    """What is known about one room at the moment a patient joins it."""

    people_ahead: int
    in_service: int
    servers: int
    slot_minutes: float  # average minutes between two starts while people are waiting
    starts_last_30m: int
    starts_last_60m: int
    arrivals_last_30m: int
    arrivals_last_60m: int
    minutes_since_last_start: float | None
    recent_waits: tuple[float, ...]  # latest patients who were called, newest first
    hour: float


def scale_minutes(people_ahead, slot_minutes):
    return (np.asarray(people_ahead, dtype=float) + 1.0) * np.maximum(slot_minutes, MIN_SLOT_MINUTES)


def feature_columns(
    people_ahead, in_service, servers, slot_minutes, starts_30, starts_60,
    arrivals_30, arrivals_60, since_last_start, recent_wait, last_wait, hour,
) -> np.ndarray:
    """Vectorised so that training on 130k rows and serving one row share the arithmetic."""
    slot = np.maximum(np.asarray(slot_minutes, dtype=float), MIN_SLOT_MINUTES)
    servers = np.maximum(np.asarray(servers, dtype=float), 1.0)
    return np.column_stack([
        np.asarray(people_ahead, dtype=float),
        np.asarray(in_service, dtype=float) / servers,
        servers,
        np.asarray(starts_30, dtype=float) * slot / 30.0,
        np.asarray(starts_60, dtype=float) * slot / 60.0,
        np.asarray(arrivals_30, dtype=float) * slot / 30.0,
        np.asarray(arrivals_60, dtype=float) * slot / 60.0,
        np.minimum(np.asarray(since_last_start, dtype=float) / slot, 20.0),
        np.asarray(recent_wait, dtype=float) / slot,
        np.asarray(last_wait, dtype=float) / slot,
        np.asarray(hour, dtype=float),
    ])


def snapshot_rows(snapshot: QueueSnapshot) -> np.ndarray:
    """One row per queue position 0..people_ahead, so the caller can enforce monotonicity."""
    positions = np.arange(snapshot.people_ahead + 1)
    n = len(positions)
    since = snapshot.minutes_since_last_start
    if since is not None and since >= STALE_MINUTES:
        since = None
    waits = snapshot.recent_waits[:4] if since is not None else ()
    missing = float("nan")

    def column(value):
        return np.full(n, missing if value is None else value, dtype=float)

    return feature_columns(
        positions, column(snapshot.in_service), column(snapshot.servers), column(snapshot.slot_minutes),
        column(snapshot.starts_last_30m), column(snapshot.starts_last_60m),
        column(snapshot.arrivals_last_30m), column(snapshot.arrivals_last_60m),
        column(since),
        column(sum(waits) / len(waits) if waits else None), column(waits[0] if waits else None),
        column(snapshot.hour),
    )
