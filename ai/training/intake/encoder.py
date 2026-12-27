"""Encoder with three heads: department, danger, urgency. Runs on the GPU worker only."""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from torch import nn
from transformers import AutoConfig, AutoModel

from training.intake.labels import DEPARTMENTS, RED_FLAGS

FLAGS = tuple(RED_FLAGS)  # NONE first
MAX_TOKENS = 128
IGNORE = -100


@dataclass(frozen=True)
class Candidate:
    """`layers`: keep only the first n, which is how a base model is made small enough for the free server."""

    name: str
    repo: str
    revision: str
    licence: str
    layers: int | None = None
    learning_rate: float = 4e-5
    epochs: int = 4
    batch: int = 64


class IntakeNet(nn.Module):
    def __init__(self, candidate: Candidate) -> None:
        super().__init__()
        config = AutoConfig.from_pretrained(candidate.repo, revision=candidate.revision)
        self.encoder = AutoModel.from_pretrained(candidate.repo, revision=candidate.revision, config=config, dtype=torch.float32)
        if hasattr(self.encoder, "pooler"):
            self.encoder.pooler = None
        if candidate.layers:
            stack = self.encoder.encoder.layer if hasattr(self.encoder, "encoder") else self.encoder.layers
            del stack[candidate.layers:]
            config.num_hidden_layers = candidate.layers
        width = config.hidden_size
        self.dropout = nn.Dropout(0.1)
        self.department = nn.Linear(width, len(DEPARTMENTS))
        self.danger = nn.Linear(width, len(FLAGS))
        self.urgent = nn.Linear(width, 1)

    def forward(self, input_ids, attention_mask):
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
        pooled = self.dropout((hidden * mask).sum(1) / mask.sum(1).clamp(min=1.0))
        return self.department(pooled), self.danger(pooled), self.urgent(pooled).squeeze(-1)


def encode(tokenizer, texts: list[str]) -> list[list[int]]:
    tokenizer.no_padding()
    tokenizer.enable_truncation(MAX_TOKENS)
    return [item.ids for item in tokenizer.encode_batch(texts)]


def batches(ids: list[list[int]], size: int, pad: int, rng: np.random.Generator | None):
    """Similar lengths together; shuffled when training."""
    order = np.argsort([len(i) + (rng.uniform(0, 6) if rng is not None else 0) for i in ids])
    groups = [order[start:start + size] for start in range(0, len(order), size)]
    if rng is not None:
        rng.shuffle(groups)
    for group in groups:
        width = max(len(ids[i]) for i in group)
        tokens = np.full((len(group), width), pad, dtype=np.int64)
        mask = np.zeros((len(group), width), dtype=np.int64)
        for row, i in enumerate(group):
            tokens[row, : len(ids[i])] = ids[i]
            mask[row, : len(ids[i])] = 1
        yield group, torch.from_numpy(tokens), torch.from_numpy(mask)


def targets(rows: list[dict]) -> dict[str, np.ndarray]:
    return {
        "department": np.array([DEPARTMENTS.index(r["department"]) if r["department"] else IGNORE for r in rows]),
        "danger": np.array([FLAGS.index(r["red_flag"]) if r["red_flag"] else IGNORE for r in rows]),
        "urgent": np.array([IGNORE if r["urgent"] is None else int(r["urgent"]) for r in rows]),
    }


def fit(candidate: Candidate, tokenizer, pad: int, rows: list[dict], seed: int = 17) -> IntakeNet:
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    net = IntakeNet(candidate).cuda()
    ids, wanted = encode(tokenizer, [r["text"] for r in rows]), targets(rows)
    heads = [p for name, p in net.named_parameters() if not name.startswith("encoder.")]
    body = [p for name, p in net.named_parameters() if name.startswith("encoder.")]
    optimiser = torch.optim.AdamW([{"params": body, "lr": candidate.learning_rate}, {"params": heads, "lr": 1e-3}], weight_decay=0.01)
    steps = candidate.epochs * math.ceil(len(rows) / candidate.batch)
    warm = max(1, steps // 10)
    schedule = torch.optim.lr_scheduler.LambdaLR(optimiser, lambda s: s / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, steps - warm))))
    scaler = torch.amp.GradScaler("cuda")
    department_loss = nn.CrossEntropyLoss(ignore_index=IGNORE, label_smoothing=0.05)
    danger_loss = nn.CrossEntropyLoss(ignore_index=IGNORE)
    for _ in range(candidate.epochs):
        net.train()
        for group, tokens, mask in batches(ids, candidate.batch, pad, rng):
            with torch.autocast("cuda", dtype=torch.float16):
                department, danger, urgent = net(tokens.cuda(non_blocking=True), mask.cuda(non_blocking=True))
            loss = department.sum() * 0.0
            known = {name: torch.from_numpy(values[group]).cuda() for name, values in wanted.items()}
            if (known["department"] != IGNORE).any():
                loss = loss + department_loss(department.float(), known["department"])
            if (known["danger"] != IGNORE).any():
                loss = loss + danger_loss(danger.float(), known["danger"])
            graded = known["urgent"] != IGNORE
            if graded.any():
                loss = loss + 0.7 * nn.functional.binary_cross_entropy_with_logits(urgent.float()[graded], known["urgent"][graded].float())
            optimiser.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(optimiser)
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            scaler.step(optimiser)
            scaler.update()
            schedule.step()
    return net.eval()


@torch.no_grad()
def predict(net: IntakeNet, tokenizer, pad: int, texts: list[str]) -> dict[str, np.ndarray]:
    ids = encode(tokenizer, texts)
    out = {"department": np.zeros((len(ids), len(DEPARTMENTS)), np.float32), "danger": np.zeros((len(ids), len(FLAGS)), np.float32), "urgent": np.zeros(len(ids), np.float32)}
    for group, tokens, mask in batches(ids, 256, pad, None):
        with torch.autocast("cuda", dtype=torch.float16):
            answers = net(tokens.cuda(), mask.cuda())
        for name, answer in zip(out, answers):
            out[name][group] = answer.float().cpu().numpy()
    return out


def folds_of(rows: list[dict], count: int) -> np.ndarray:
    """Whole scenarios and diseases per fold, every danger category in every fold."""
    place: dict[str, int] = {}
    seen: dict[tuple, int] = {}
    for row in sorted(rows, key=lambda r: r["group"]):
        if row["group"] not in place:
            kind = (row["source"], row["red_flag"], row["department"])
            place[row["group"]] = seen.get(kind, 0) % count
            seen[kind] = seen.get(kind, 0) + 1
    return np.array([place[r["group"]] for r in rows])


def cross_validate(candidate: Candidate, tokenizer, pad: int, rows: list[dict], count: int = 4) -> dict[str, np.ndarray]:
    """Every training sentence is scored by a model that never saw its story."""
    fold = folds_of(rows, count)
    result = None
    for number in range(count):
        started = time.time()
        inside = [r for r, f in zip(rows, fold) if f != number]
        outside = np.flatnonzero(fold == number)
        net = fit(candidate, tokenizer, pad, inside)
        answer = predict(net, tokenizer, pad, [rows[i]["text"] for i in outside])
        result = result or {name: np.zeros((len(rows), *values.shape[1:]), np.float32) for name, values in answer.items()}
        for name, values in answer.items():
            result[name][outside] = values
        print(f"{candidate.name}: fold {number + 1}/{count} in {time.time() - started:.0f}s", flush=True)
        del net
        torch.cuda.empty_cache()
    return result


# --- vocabulary -------------------------------------------------------------------------------

def load_tokenizer(candidate: Candidate):
    """Fast tokenizer and its padding id. PhoBERT-style files are converted: the service has no slow tokenizer."""
    from huggingface_hub import hf_hub_download, list_repo_files
 
