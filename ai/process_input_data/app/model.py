"""The intake encoder: one ONNX file, its tokenizer and the thresholds chosen when it was trained."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Reading:
    departments: dict[str, float]
    danger: dict[str, float]
    urgent: float

    @property
    def danger_probability(self) -> float:
        return 1.0 - self.danger.get("NONE", 1.0)

    @property
    def danger_code(self) -> str:
        return max((code for code in self.danger if code != "NONE"), key=self.danger.__getitem__)


def _softmax(logits: np.ndarray, temperature: float) -> np.ndarray:
    scaled = logits / temperature
    scaled -= scaled.max(axis=-1, keepdims=True)
    exp = np.exp(scaled)
    return exp / exp.sum(axis=-1, keepdims=True)


class IntakeModel:
    def __init__(self) -> None:
        self.metadata: dict[str, Any] | None = None
        self._session = None
        self._tokenizer = None

    def load(self, folder: Path) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        metadata_file = folder / "metadata.json"
        if not metadata_file.exists():
            raise FileNotFoundError(f"Không tìm thấy mô hình đọc triệu chứng tại {folder}")
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        tokenizer.no_padding()
        tokenizer.enable_truncation(int(metadata["max_tokens"]))
        options = ort.SessionOptions()
        # The free server has a fraction of one core: more threads only add switching.
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(folder / metadata["file"]), options, providers=["CPUExecutionProvider"])
        self._tokenizer = tokenizer
        self.metadata = metadata

    def is_ready(self) -> bool:
        return self._session is not None

    def read(self, texts: list[str]) -> list[Reading]:
        if self._session is None or self.metadata is None:
            raise RuntimeError("Mô hình đọc triệu chứng chưa được nạp")
        encoded = self._tokenizer.encode_batch(texts)
        width = max(len(item.ids) for item in encoded)
        pad = int(self.metadata["pad_id"])
        ids = np.full((len(encoded), width), pad, dtype=np.int64)
        mask = np.zeros((len(encoded), width), dtype=np.int64)
        for row, item in enumerate(encoded):
            ids[row, : len(item.ids)] = item.ids
            mask[row, : len(item.ids)] = 1
        department, danger, urgent = self._session.run(None, {"input_ids": ids, "attention_mask": mask})
        temperature = self.metadata["temperature"]
        departments = _softmax(department, temperature["department"])
        dangers = _softmax(danger, temperature["danger"])
        urgents = 1.0 / (1.0 + np.exp(-urgent / temperature["urgent"]))
        names, flags = self.metadata["departments"], self.metadata["red_flags"]
        return [
            Reading(
                departments=dict(zip(names, map(float, departments[row]))),
                danger=dict(zip(flags, map(float, dangers[row]))),
                urgent=float(urgents[row]),
            )
            for row in range(len(texts))
        ]


model_container = IntakeModel()
