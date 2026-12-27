"""Choose the shipped intake model and its thresholds, then measure it once.

    python -m training.intake.evaluate

Choices (model, temperature, thresholds) use only cross-validated predictions on training
sentences. Test splits, the Korean triage visits, the challenge set and ViMedical are scored
afterwards with the int8 file the service will load.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline, make_union

from data_hub.download import folder_for
from process_input_data.app.features import compose
from training.intake.dataset import OUT as DATASET, PROCESSED, folds_of
from training.intake.labels import DEPARTMENTS, RED_FLAGS

AI = Path(__file__).resolve().parents[2]
RUNS = PROCESSED / "runs"
SHIP = AI / "process_input_data" / "models" / "intake"
REPORT = AI / "process_input_data" / "reports" / "intake_evaluation.json"
CHALLENGE = Path(__file__).with_name("challenge_set.tsv")
FLAGS = list(RED_FLAGS)
MAX_MB = 50
DANGER_RECALL, REVIEW_RECALL = 0.95, 0.99


# --- scoring ----------------------------------------------------------------------------------

def softmax(x, t=1.0):
    z = x / t - (x / t).max(-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(-1, keepdims=True)


def sigmoid(x, t=1.0):
    return 1 / (1 + np.exp(-x / t))


def temperature(logits, labels, binary=False):
    """Divide logits so that probabilities mean what they say on unseen sentences."""
    best = (np.inf, 1.0)
    for t in np.arange(0.4, 4.01, 0.05):
        if binary:
            p = np.clip(sigmoid(logits, t), 1e-7, 1 - 1e-7)
            loss = -np.mean(labels * np.log(p) + (1 - labels) * np.log(1 - p))
        else:
            loss = -np.mean(np.log(np.clip(softmax(logits, t)[np.arange(len(labels)), labels], 1e-9, 1)))
        best = min(best, (loss, float(round(t, 2))))
    return best[1]


def labels_of(rows):
    return {
        "department": np.array([DEPARTMENTS.index(r["department"]) if r["department"] else -1 for r in rows]),
        "danger": np.array([FLAGS.index(r["red_flag"]) if r["red_flag"] else -1 for r in rows]),
        "urgent": np.array([-1 if r["urgent"] is None else int(r["urgent"]) for r in rows]),
    }


def probabilities(logits, temps):
    return {
        "department": softmax(logits["department"], temps["department"]),
        "danger": softmax(logits["danger"], temps["danger"]),
        "urgent": sigmoid(logits["urgent"], temps["urgent"]) if logits["urgent"].ndim == 1 else logits["urgent"],
    }


def choose(logits, rows):
    y = labels_of(rows)
    known = {k: v >= 0 for k, v in y.items()}
    temps = {
        "department": temperature(logits["department"][known["department"]], y["department"][known["department"]]),
        "danger": temperature(logits["danger"][known["danger"]], y["danger"][known["danger"]]),
        "urgent": temperature(logits["urgent"][known["urgent"]], y["urgent"][known["urgent"]], binary=True),
    }
    p = probabilities(logits, temps)
    danger = 1 - p["danger"][:, 0]
    positive = known["danger"] & (y["danger"] > 0)

    def at_recall(target):
        scores = np.sort(danger[positive])
        return float(scores[int(np.floor((1 - target) * len(scores)))])

    urgent, graded = p["urgent"][known["urgent"]], y["urgent"][known["urgent"]]
    grid = np.unique(np.round(urgent, 3))
    youden = max(grid, key=lambda t: np.mean(urgent[graded == 1] >= t) - np.mean(urgent[graded == 0] >= t))
    top = p["department"][known["department"]]
    right = top.argmax(1) == y["department"][known["department"]]
    confidence = next((float(t) for t in np.arange(0.25, 0.71, 0.01) if right[top.max(1) >= t].mean() >= 0.8), 0.45)
    thresholds = {"danger": at_recall(DANGER_RECALL), "review": at_recall(REVIEW_RECALL), "urgent": float(youden), "confidence": round(confidence, 2)}
    return temps, {k: round(v, 4) for k, v in thresholds.items()}


def measure(p, rows, thresholds):
    y = labels_of(rows)
    out = {}
    d = y["department"] >= 0
    if d.any():
        order = np.argsort(-p["department"][d], 1)
        out["department_top1"] = round(float(np.mean(order[:, 0] == y["department"][d])), 4)
        out["department_top3"] = round(float(np.mean((order[:, :3] == y["department"][d][:, None]).any(1))), 4)
        out["department_rows"] = int(d.sum())
    k = y["danger"] >= 0
    if k.any():
        danger = 1 - p["danger"][k, 0]
        pos, neg = y["danger"][k] > 0, y["danger"][k] == 0
        flagged = danger >= thresholds["danger"]
        if pos.any():
            out["danger_recall"] = round(float(flagged[pos].mean()), 4)
            out["danger_recall_with_review"] = round(float((danger >= thresholds["review"])[pos].mean()), 4)
            out["danger_kind_right_when_flagged"] = round(float((p["danger"][k][pos & flagged].argmax(1) == y["danger"][k][pos & flagged]).mean()), 4) if (pos & flagged).any() else None
            out["dangerous_rows"] = int(pos.sum())
        if neg.any():
            out["false_alarm"] = round(float(flagged[neg].mean()), 4)
            out["safe_rows"] = int(neg.sum())
        if pos.any() and neg.any():
            out["danger_auroc"] = round(float(roc_auc_score(pos[pos | neg], danger[pos | neg])), 4)
    u = y["urgent"] >= 0
    if u.any() and len(set(y["urgent"][u])) == 2:
        out["urgent_auroc"] = round(float(roc_auc_score(y["urgent"][u], p["urgent"][u])), 4)
        called = p["urgent"][u] >= thresholds["urgent"]
        out["urgent_recall"] = round(float(called[y["urgent"][u] == 1].mean()), 4)
        out["urgent_false_alarm"] = round(float(called[y["urgent"][u] == 0].mean()), 4)
        out["urgent_rows"] = int(u.sum())
    return out


def by_source(p, rows, thresholds):
    result = {}
    for source in sorted({(r["split"], r["source"]) for r in rows}):
        pick = np.array([(r["split"], r["source"]) == source for r in rows])
        result["/".join(source)] = measure({k: v[pick] for k, v in p.items()}, [r for r, s in zip(rows, pick) if s], thresholds)
    return result


# --- baseline ---------------------------------------------------------------------------------

def tfidf():
    return make_pipeline(
        make_union(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2), TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=3, max_features=150_000)),
        LogisticRegression(max_iter=2000, C=4.0),
    )


def baseline(learn, test):
    """TF-IDF + logistic regression on the same sentences, as log-probabilities so the same choices apply."""
    texts = np.array([r["text"] for r in learn])
    folds = np.array(folds_of(learn, 4))
    y = labels_of(learn)
    sizes = {"department": len(DEPARTMENTS), "danger": len(FLAGS), "urgent": 2}
    cv = {k: np.zeros((len(learn), n)) for k, n in sizes.items()}
    tests = {}
    for head, n in sizes.items():
        known = y[head] >= 0
        for fold in [*range(4), None]:
            fit = known & (folds != fold) if fold is not None else known
            model = tfidf().fit(texts[fit], y[head][fit])
            full = np.full((0, n), 0.0)
            target = np.flatnonzero(folds == fold) if fold is not None else None
            source = texts[target] if fold is not None else np.array([r["text"] for r in test])
            prob = np.full((len(source), n), 1e-6)
            prob[:, model.classes_] = model.predict_proba(source)
            del full
            if fold is None:
                tests[head] = np.log(prob)
            else:
                cv[head][target] = np.log(prob)
    fix = lambda d: {**d, "urgent": d["urgent"][:, 1] - d["urgent"][:, 0]}  # noqa: E731
    return fix(cv), fix(tests)


# --- outside sets -----------------------------------------------------------------------------

VIMEDICAL = [  # first match wins; several depart
