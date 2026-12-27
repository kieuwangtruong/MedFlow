"""Rebuild the queue each patient met, using only facts known at that moment."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from data_hub.download import folder_for
from wait_time_module.app.ml.queue_features import STALE_MINUTES

REF = "weirdolucifer/medical-facility-operational-data"
FACILITIES = ("F1", "F2", "F3", "F4")
WALK_IN = "F4"
USED = ["x_ArrivalDTTM", "x_ScheduledDTTM", "x_BeginDTTM", "InProgressSize", "NumScannersUsedToday"]
SLOT_HISTORY = 200


def load_raw(cache: Path) -> dict[str, pd.DataFrame]:
    """The workbook takes minutes to parse, so the needed columns are cached as CSV."""
    cache.mkdir(parents=True, exist_ok=True)
    frames = {}
    for name in FACILITIES:
        path = cache / f"wait_{name}.csv.gz"
        if not path.exists():
            frame = pd.read_excel(folder_for(REF) / "WaitData.Published.xlsx", sheet_name=name, usecols=USED, engine="calamine")
            frame.to_csv(path, index=False)
        frames[name] = pd.read_csv(path, parse_dates=USED[:3])
    return frames


def _minutes(series: pd.Series) -> np.ndarray:
    return (series - pd.Timestamp("2000-01-01")).dt.total_seconds().to_numpy() / 60.0


def _count(sorted_times: np.ndarray, start: np.ndarray, end: np.ndarray) -> np.ndarray:
    """Events in [start, end)."""
    return np.searchsorted(sorted_times, end, "left") - np.searchsorted(sorted_times, start, "left")


def build(frame: pd.DataFrame, walk_in: bool) -> pd.DataFrame:
    """One row per patient. `wait` is minutes from being ready to being called.

    A booked patient who shows up early is not waiting for the room yet, so booked
    facilities count from max(arrival, appointment), exactly like MedFlow's
    operational wait. Walk-in patients count from arrival.
    """
    arrival, scheduled, begin = (_minutes(frame[c]) for c in USED[:3])
    ready = arrival if walk_in else np.maximum(arrival, scheduled)
    order = np.argsort(ready, kind="stable")
    ready, begin = ready[order], begin[order]
    waited = np.maximum(begin - ready, 0.0)

    ready_sorted, begin_sorted = np.sort(ready), np.sort(begin)
    # Called before the appointment: never part of the line of people who are ready.
    joined = begin > ready
    line_in, line_out = np.sort(ready[joined]), np.sort(begin[joined])
    ahead = np.searchsorted(line_in, ready, "left") - np.searchsorted(line_out, ready, "right")

    # Minutes between two starts while somebody was waiting: the room's real pace.
    gaps = np.diff(begin_sorted)
    waiting_then = (np.searchsorted(line_in, begin_sorted[:-1], "right") - np.searchsorted(line_out, begin_sorted[:-1], "right")) > 0
    busy = waiting_then & (gaps < 240)
    pace = pd.Series(np.where(busy, gaps, np.nan)).rolling(SLOT_HISTORY, min_periods=30).mean().ffill().to_numpy()
    last = np.searchsorted(begin_sorted, ready, "left") - 1  # latest start before this patient
    slot = np.where(last >= 1, pace[np.clip(last - 1, 0, None)], np.nan)

    waits_by_start = waited[np.argsort(begin, kind="stable")]
    mean4 = pd.Series(waits_by_start).rolling(4, min_periods=1).mean().to_numpy()
    since = np.where(last >= 0, ready - begin_sorted[np.clip(last, 0, None)], np.nan)
    same_day = since < STALE_MINUTES  # nothing is learnt from yesterday's last patient
    return pd.DataFrame({
        "ready": ready,
        "wait": waited,
        "people_ahead": ahead,
        "in_service": frame["InProgressSize"].to_numpy()[order],
        "servers": frame["NumScannersUsedToday"].to_numpy()[order],
        "slot_minutes": slot,
        "starts_30": _count(begin_sorted, ready - 30, ready),
        "starts_60": _count(begin_sorted, ready - 60, ready),
        "arrivals_30": _count(ready_sorted, ready - 30, ready),
        "arrivals_60": _count(ready_sorted, ready - 60, ready),
        "since_last_start": np.where(same_day, since, np.nan),
        "recent_wait": np.where(same_day, mean4[np.clip(last, 0, None)], np.nan),
        "last_wait": np.where(same_day, waits_by_start[np.clip(last, 0, None)], np.nan),
        "hour": (ready / 60.0) % 24,
    }).dropna(subset=["slot_minutes"]).reset_index(drop=True)
