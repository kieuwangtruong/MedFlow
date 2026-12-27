"""Calibrated P50/P80/P90 wait prediction from one queue snapshot. No state is kept here."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import numpy as np

from .queue_features import FEATURES, MIN_SLOT_MINUTES, QueueSnapshot, scale_minutes, snapshot_rows

QUANTILES = (0.5, 0.8, 0.9)
# Used only when the trained artifact cannot be loaded: plain queueing formula.
FORMULA_SPREAD = {0.5: 1.0, 0.8: 1.5, 0.9: 2.0}
MAX_OVERTAKE_LOAD = 0.6
MAX_PEOPLE_AHEAD = 200
logger = logging.getLogger(__name__)


class WaitModel:
    def __init__(self, artifact_dir: Path | str | None = None) -> None:
        self.models: dict[float, object] = {}
        self.calibration: dict[float, float] = {q: 1.0 for q in QUANTILES}
        self.version = "formula"
        if artifact_dir is not None:
            self._load(Path(artifact_dir))

    @property
    def trained(self) -> bool:
        return bool(self.models)

    def _load(self, folder: Path) -> None:
        try:
            metadata = json.loads((folder / "wait_model.json").read_text(encoding="utf-8"))
            if tuple(metadata["features"]) != FEATURES:
                raise ValueError("artifact was trained with different features")
            models = joblib.load(folder / "wait_quantiles.joblib")
            self.models = {q: models[str(q)] for q in QUANTILES}
            self.calibration = {q: float(metadata["calibration"][str(q)]) for q in QUANTILES}
            self.version = metadata["model_version"]
        except Exception as error:  # the service must answer even without the artifact
            self.models = {}
            logger.warning("wait model not loaded, using the queueing formula: %s", error)

    def predict(self, snapshot: QueueSnapshot, overtaking_per_hour: float = 0.0) -> dict[str, float]:
        """`overtaking_per_hour`: arrivals that will be served before this patient."""
        ahead = min(max(int(snapshot.people_ahead), 0), MAX_PEOPLE_AHEAD)
        snapshot = QueueSnapshot(**{**snapshot.__dict__, "people_ahead": ahead})
        result = self._learned(snapshot) if self.trained else self._formula(snapshot)
        # While one waits, higher tiers keep arriving and each takes one slot: W = W0 / (1 - rate * slot).
        load = min(max(overtaking_per_hour, 0.0) * max(snapshot.slot_minutes, MIN_SLOT_MINUTES) / 60.0, MAX_OVERTAKE_LOAD)
        return {name: round(value / (1.0 - load), 1) for name, value in result.items()}

    def _learned(self, snapshot: QueueSnapshot) -> dict[str, float]:
        rows = snapshot_rows(snapshot)
        scale = scale_minutes(rows[:, 0], snapshot.slot_minutes)
        result, floor = {}, 0.0
        for q in QUANTILES:
            minutes = np.maximum(self.models[q].predict(rows), 0.0) * scale * self.calibration[q]
            # Nobody is promised a shorter wait than the person in front of them,
            # and P80 is never below P50.
            floor = max(floor, float(minutes.max()))
            result[f"p{int(q * 100)}"] = floor
        return result

    def _formula(self, snapshot: QueueSnapshot) -> dict[str, float]:
        busy = 1 if snapshot.in_service >= max(snapshot.servers, 1) else 0
        minutes = (snapshot.people_ahead + 0.5 * busy) * max(snapshot.slot_minutes, MIN_SLOT_MINUTES)
        return {f"p{int(q * 100)}": minutes * FORMULA_SPREAD[q] for q in QUANTILES}
