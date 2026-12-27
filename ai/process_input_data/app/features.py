"""The exact text the intake model reads. Training and serving both use this file."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

ONSET_TEXT = {
    "today": "mới bị hôm nay",
    "1-3-days": "bị 1-3 ngày nay",
    "week": "bị khoảng một tuần nay",
    "longer": "bị đã lâu",
}
SPACES = re.compile(r"\s+")


def clean(text: str) -> str:
    """Punctuation stays: "không sốt, khó thở" and "không sốt khó thở" mean different things."""
    return SPACES.sub(" ", unicodedata.normalize("NFC", text).lower()).strip()


def compose(
    text: str,
    age: int | None = None,
    gender: str = "UNKNOWN",
    pregnancy: str = "NA",
    symptoms: Sequence[str] = (),
    onset: str = "",
    pain: int | None = None,
) -> str:
    """One line: who | what they wrote | what they ticked. Unknown facts are left out, never guessed."""
    who = [{"FEMALE": "nữ", "MALE": "nam"}.get(gender, "")]
    who.append("" if age is None else f"{age} tuổi")
    who.append("đang mang thai" if pregnancy == "YES" else "")
    parts = [
        " ".join(word for word in who if word),
        clean(text),
        "kèm " + clean(", ".join(symptoms)) if symptoms else "",
        ONSET_TEXT.get(onset, ""),
        "" if not pain else f"đau {pain}/10",
    ]
    return " | ".join(part for part in parts if part)
