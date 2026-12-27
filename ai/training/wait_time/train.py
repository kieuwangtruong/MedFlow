"""Train and honestly evaluate the wait model.

    python -m training.wait_time.train            # evaluate and write the artifact
    python -m training.wait_time.train --no-save  # evaluate only

Two questions are answered before anything is saved:
  * future:   trained on the first 80 % of days, tested on the last 20 %;
  * new site: trained on three facilities, tested on the fourth.
"""
from __future__ import annotations

import argparse
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor

from data_hub.download import HUB
from training.wait_time.snapshots import FACILITIES, REF, WALK_IN, build, load_raw
from wait_time_module.app.ml.queue_features import FEATURES, feature_columns, scale_minutes
from wait_time_module.app.ml.wait_model import QUANTILES

ARTIFACTS = Path(__file__).resolve().parents[2] / "wait_time_module" / "artifacts"
CALIBRATION_SHARE = 0.15
LEGACY_CONSTANT = 12.0  # what the service answered before: its model file never existed


def matrix(frame: pd.DataFrame) -> np.ndarray:
    return feature_columns(
        frame.people_ahead, frame.in_service, frame.servers, frame.slot_minutes, frame.starts_30, frame.starts_60,
        frame.arrivals_30, frame.arrivals_60, frame.since_last_start, frame.recent_wait, frame.last_wait, frame.hour,
    )


def scale(frame: pd.DataFrame) -> np.ndarray:
    return scale_minutes(frame.people_ahead, frame.slot_minutes)


def split_by_time(frames: list[pd.DataFrame], share: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The last `share` of every facility's days. Never a random split: neighbours leak."""
    early, late = [], []
    for frame in frames:
        cut = np.quantile(frame.ready, 1 - share)
        cut = np.floor(cut / 1440) * 1440  # whole days only
        early.append(frame[frame.ready < cut])
        late.append(frame[frame.ready >= cut])
    return pd.concat(early, ignore_index=True), pd.concat(late, ignore_index=True)


def fit(frames: list[pd.DataFrame]) -> tuple[dict[float, HistGradientBoostingRegressor], dict[float, float]]:
    train, calibration = split_by_time(frames, CALIBRATION_SHARE)
    models, factors = {}, {}
    for q in QUANTILES:
        model = HistGradientBoostingRegressor(
            loss="quantile", quantile=q, learning_rate=0.06, max_iter=400, max_leaf_nodes=31,
            min_samples_leaf=200, l2_regularization=1.0, early_stopping=True, validation_fraction=0.1,
            n_iter_no_change=25, random_state=17,
        )
        # Pinball loss is homogeneous: weighting by the queue position optimises error in service slots.
        model.fit(matrix(train), train.wait / scale(train), sample_weight=train.people_ahead + 1)
        predicted = np.maximum(model.predict(matrix(calibration)), 1e-6) * scale(calibration)
        models[q] = model
        # Split-conformal factor: the multiplier that gives the promised coverage on unseen days.
        factors[q] = 1.0 if q == 0.5 else float(np.quantile(calibration.wait / predicted, q))
    return models, factors


def predict(models, factors, frame: pd.DataFrame) -> dict[float, np.ndarray]:
    rows, size, result, floor = matrix(frame), scale(frame), {}, np.zeros(len(frame))
    for q in QUANTILES:
        floor = np.maximum(floor, np.maximum(models[q].predict(rows), 0.0) * size * factors[q])
        result[q] = floor
    return result


def pinball(actual, predicted, q: float) -> float:
    error = np.asarray(actual) - np.asarray(predicted)
    return float(np.mean(np.maximum(q * error, (q - 1) * error)))


def score(test: pd.DataFrame, predicted: dict[float, np.ndarray], train: pd.DataFrame) -> dict:
    wait = test.wait.to_numpy()
    formula = (test.people_ahead * test.slot_minutes).to_numpy()
    recent = test.recent_wait.fillna(train.wait.median()).to_numpy()
    long = wait >= np.quantile(wait, 0.8)
    within = lambda p: float(np.mean(np.abs(wait - p) <= 10))  # noqa: E731
    return {
        "rows": int(len(test)),
        "mae_minutes": {
            "model_p50": round(float(np.mean(np.abs(wait - predicted[0.5]))), 2),
            "formula_people_x_slot": round(float(np.mean(np.abs(wait - formula))), 2),
            "average_of_last_4_patients": round(float(np.mean(np.abs(wait - recent))), 2),
            "legacy_constant_12": round(float(np.mean(np.abs(wait - LEGACY_CONSTANT))), 2),
        },
        "within_10_minutes": {"model_p50": round(within(predicted[0.5]), 3), "formula_people_x_slot": round(within(formula), 3)},
        "mae_on_longest_fifth": {
 
