"""Seeds + generated sentences -> rows for the encoder.

    python -m training.intake.dataset

Test rows keep the sentences as written. Training rows also get the ways people really
type: no accents, chat abbreviations, typos, missing punctuation, denied danger signs.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

from process_input_data.app.features import compose

PROCESSED = Path(__file__).resolve().parents[2] / "data_hub" / "processed"
SEEDS, GENERATED, OUT = (PROCESSED / name for name in ("intake_seeds.jsonl", "intake_generated.jsonl", "intake_dataset.jsonl"))

VIETNAMESE = re.compile(r"[ăâđêôơưáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]")
FOREIGN = re.compile(r"[^\x00-\x7fÀ-ỹăĂâÂđĐêÊôÔơƠưƯ‘’“”–—…°\s]")
ENGLISH = re.compile(r"\b(the|and|with|of|pain|patient|bleeding|unspecified|disease|disorder|swelling|symptom|left|right|from|has|since|chest|fever)\b", re.I)
LABEL = re.compile(r"^\s*(?:[-*•]\s*|\d+[.):]\s*|dòng\s*\d+\s*[:.]\s*|bản\s*\d+\s*[:.]\s*)", re.I)
META = re.compile(r"dưới đây|phiên bản|người bệnh:|dữ kiện|miền (bắc|trung|nam)\b|giọng ", re.I)

CHAT = {
    "không": ("ko", "k", "hok", "khong"), "được": ("dc", "đc"), "rồi": ("r", "rùi"), "quá": ("wá", "qá"), "gì": ("j",), "với": ("vs",),
    "người": ("ng",), "bác sĩ": ("bs",), "mình": ("mk",), "cũng": ("cug",), "vậy": ("v",), "nhiều": ("nhìu",), "giờ": ("h",), "ngày": ("ngày", "ngay"),
    "em": ("e",), "anh": ("a",), "biết": ("bít",), "bị": ("bị", "bi"), "đau": ("đau", "dau"),
}
DENIED_DANGER = (
    "không khó thở", "không đau ngực", "không co giật", "không ngất", "không chảy máu", "không yếu tay chân", "không nói khó", "không nôn ra máu",
    "không khó thở hay đau ngực", "không sốt, không co giật", "chưa ngất lần nào", "không bị méo miệng hay yếu tay",
)
DENIED_HARMLESS = ("không sốt", "không ho", "không sổ mũi", "không dị ứng thuốc gì", "không tiêu chảy", "không nổi mẩn", "chưa uống thuốc gì")
CHIPS = {"Sốt": ("sốt",), "Ho": ("ho ", "ho,", "ho."), "Đau đầu": ("đau đầu", "nhức đầu"), "Buồn nôn": ("buồn nôn", "muốn nôn", "muốn ói"),
         "Chóng mặt": ("chóng mặt", "choáng"), "Đau bụng": ("đau bụng", "bụng đau"), "Mệt mỏi": ("mệt",)}
TIME = re.compile(r"\d|hôm|ngày|tuần|tháng|năm|sáng|trưa|chiều|tối|đêm|lâu|mới|vừa|nãy")


def sentences(text: str) -> list[str]:
    """Usable lines of one answer; the model occasionally adds a title or leaves English in."""
    kept = []
    for line in text.splitlines():
        line = LABEL.sub("", line).strip().strip('"“”').strip()
        if not 3 <= len(line) <= 420 or META.search(line) or FOREIGN.search(line) or ENGLISH.search(line):
            continue
        if len(line) > 12 and not VIETNAMESE.search(line.lower()):
            continue
        if line.lower() not in (k.lower() for k in kept):
            kept.append(line)
    return kept[:4]


def without_accents(text: str) -> str:
    bare = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return bare.replace("đ", "d").replace("Đ", "D")


def chat_style(text: str, rng: random.Random) -> str:
    for word, forms in CHAT.items():
        if rng.random() < 0.6:
            text = re.sub(rf"(?<!\w){word}(?!\w)", lambda _: rng.choice(forms), text, flags=re.I)
    return text


def typo(text: str, rng: random.Random) -> str:
    letters = list(text)
    for _ in range(rng.randint(1, 2)):
        at = rng.randrange(1, max(len(letters) - 1, 2))
        if at + 1 >= len(letters) or not (letters[at].isalpha() and letters[at + 1].isalpha()):
            continue
        if rng.random() < 0.5:
            letters[at], letters[at + 1] = letters[at + 1], letters[at]
        else:
            del letters[at]
    return "".join(letters)


def as_typed(text: str, red_flag: str | None, rng: random.Random) -> str:
    """Never touches the words that carry the label; a danger sign is only denied where there is none."""
    if red_flag == "NONE" and rng.random() < 0.22:
        text = f"{text.rstrip(' .')}, {rng.choice(DENIED_DANGER)}"
    elif rng.random() < 0.12:
        denied = rng.choice(DENIED_HARMLESS)
        if denied.split(" ", 1)[1].split()[0] not in text.lower():
            text = f"{text.rstrip(' .')}, {denied}" if rng.random() < 0.6 else f"{denied}, {text}"
    if rng.random() < 0.18:
        text = chat_style(text, rng)
    if rng.random() < 0.12 and len(text) > 8:
        text = typo(text, rng)
    if rng.random() < 0.25:
        text = re.sub(r"[.,!?;]", "", text)
    if rng.random() < 0.25:
        text = without_accents(text)
    return text


def model_input(seed: dict, text: str, rng: random.Random | None) -> str:
    """`rng` None: the form as filled in at the desk. Otherwise fields go missing as they do in practice."""
    known = lambda share: rng is None or rng.random() < share  # noqa: E731
    symptoms, onset = [], ""
    if rng is not None:
        symptoms = [chip for chip, words in CHIPS.items() if any(w in text.lower() for w in words) and "không" not in text.lower() and rng.random() < 0.35]
        if not TIME.search(text.lower()) and rng.random() < 0.4:
            onset = rng.choice(("today", "1-3-days", "week", "longer"))
    return compose(
        text,
        age=seed["age"] if known(0.85) else None,
        gender=seed["gender"] if known(0.85) else "UNKNOWN",
        pregnancy="YES" if seed["pregnant"] else "NA",
        symptoms=symptoms,
        onset=onset,
        pain=seed["pain"] if seed["pain"] and known(0.5) else None,
    )


def group_of(seed: dict) -> str:
    """Rows that tell the same story stay on the same side of every split."""
    key = seed["id"].split(":")
    return ":".join(key[:2]) if seed["source"] in ("scenarios", "diseases") else seed["id"]


def build() -> list[dict]:
    seeds = {s["id"]: s for s in map(json.loads, SEEDS.read_text(encoding="utf-8").splitlines())}
    rows, seen = [], set()
    for line in GENERATED.read_text(encoding="utf-8").splitlines():
        answer = json.loads(line)
        seed = seeds[answer["id"]]
        train = seed["split"] == "train"
        for number, sentence in enumerate(sentences(answer["text"])):
            rng = random.Random(hashlib.sha256(f"{seed['id']}#{number}".encode()).digest())
            text = as_typed(sentence, seed["red_flag"], rng) if train else sentence
            key = (seed["split"], text.lower(), seed["age"], seed["gender"])
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "id": f"{seed['id']}#{number}", "group": group_of(seed), "source": seed["source"], "sp
