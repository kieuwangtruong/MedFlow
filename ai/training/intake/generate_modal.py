"""Turn the seeds into Vietnamese patient sentences with Gemma 4 12B on Modal T4.

    modal run -m training.intake.generate_modal --limit 64     # pilot
    modal run -m training.intake.generate_modal                # everything, resumes where it stopped

Gemma was picked after comparing four open models on the same seeds: Qwen3.5-4B turned
"no breathing difficulty" into "khó thở", which would poison the labels.
Output is constrained by the prompt, not by a JSON grammar: grammar sampling runs on the
CPU and left the GPU idle.
"""
from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import modal

SERVER = "ghcr.io/ggml-org/llama.cpp:server-cuda-b13409"
REPO, FILE = "google/gemma-4-12B-it-qat-q4_0-gguf", "gemma-4-12b-it-qat-q4_0.gguf"
SLOTS, CONTEXT = 24, 768
PROCESSED = Path(__file__).resolve().parents[2] / "data_hub" / "processed"

image = (
    modal.Image.from_registry(SERVER, add_python="3.12").entrypoint([])
    .uv_pip_install("huggingface_hub==1.0.1", "requests==2.32.5")
)
weights = modal.Volume.from_name("clinic-intake-llm", create_if_missing=True)
app = modal.App("clinic-intake-datagen", image=image)

SYSTEM = """Bạn viết lại dữ kiện thành lời người bệnh Việt Nam tự gõ vào máy đăng ký khám.
Quy tắc:
- Chỉ dùng dữ kiện được cho. Không thêm triệu chứng, không bớt dấu hiệu quan trọng, giữ đúng chỗ phủ định ("không sốt" vẫn là không sốt), bên trái/phải, thời gian, mức độ.
- Nói như người dân bình thường, không dùng thuật ngữ y khoa, không nêu tên bệnh nếu dữ kiện không nêu.
- Dữ kiện tiếng Anh phải chuyển hẳn sang tiếng Việt.
Trả về đúng 3 dòng, mỗi dòng một bản khác nhau về từ ngữ, không 
