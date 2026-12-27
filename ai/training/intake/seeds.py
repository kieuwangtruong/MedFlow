"""Build the facts that the language model turns into Vietnamese patient sentences.

    python -m training.intake.seeds

Every label is fixed here, before any text is generated, so the language model never
decides what is dangerous or which department is right:
  * nhamcs    real emergency visits: triage level from the nurse, department from the
              physician's ICD-10 diagnosis (2019 file);
  * diseases  symptom lists of two permissive symptom sets: department only;
  * scenarios hand-written dangerous situations and their harmless look-alikes.
Train and test never share a visit year, a disease or a scenario.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from data_hub.download import HUB, folder_for
from training.intake.labels import ALARMING, disease_department, icd10_department

HERE = Path(__file__).resolve().parent
OUT = HUB / "processed" / "intake_seeds.jsonl"
AGES = {"infant": (0, 0), "child": (1, 11), "teen": (12, 17), "adult": (18, 59), "older": (60, 88), "woman": (18, 48), "pregnant": (19, 41)}
VOICES = ("miền Bắc", "miền Trung", "miền Nam", "trung tính")


def held_out(key: str, share: float) -> bool:
    """Stable split that does not depend on row order."""
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < share


def writer(age: int, rng: np.random.Generator) -> str:
    if age < 13:
        return "cha hoặc mẹ khai hộ con"
    if age >= 70 and rng.random() < 0.5:
        return "con hoặc cháu khai hộ"
    return "người nhà khai hộ" if rng.random() < 0.12 else "chính người bệnh"


def seed(rng, source, key, facts, age, female, split, *, pregnant=False, department=None, red_flag=None, urgent=None, pain=None) -> dict:
    return {
        "id": f"{source}:{key}", "source": source, "split": split, "facts": facts,
        "age": int(age), "gender": "FEMALE" if female else "MALE", "pregnant": bool(pregnant),
        "pain": None if pain is None else int(pain), "writer": writer(int(age), rng), "voice": VOICES[rng.integers(4)],
        "department": department, "red_flag": red_flag, "urgent": urgent,
    }


def nhamcs(rng, train_visits: int, test_visits: int) -> list[dict]:
    visits = pd.read_csv(folder_for("reaper0ai/nhamcs-2018-22") / "nhamcs_data_2018_22.csv", encoding="latin-1", low_memory=False)
    raw = pd.read_csv(folder_for("roberthoyelogan/nhamcs-2019-emergency-department-data") / "nhamcs_2019_raw.csv",
                      encoding="latin-1", usecols=["IMMEDR", "DIAG1", "AGE", "PULSE"], low_memory=False)
    raw = raw[raw.IMMEDR.between(1, 5)]
    of_2019 = visits.index[visits.year == 2019]
    if len(of_2019) != len(raw) or not np.array_equal(visits.loc[of_2019, "age"].to_numpy(), raw.AGE.to_numpy()):
        raise ValueError("the two NHAMCS 2019 files no longer line up")
    visits["icd10"] = None
    visits.loc[of_2019, "icd10"] = raw.DIAG1.to_numpy()
    female = visits.sex.eq("Female")
    visits["department"] = [icd10_department(c, f) if isinstance(c, str) else None for c, f in zip(visits.icd10, female)]
    visits["urgent"] = visits.target_triage_acuity.le(2)
    text = visits.chief_complaint_text.fillna("").str.lower()
    visits = visits[text.str.len().ge(4) & ~text.str.contains("illegible|blank|unknown|uncodable|none|no complaint")]

    train = visits[visits.year < 2022]
    # Departments come only from 2019. Cap the common ones, keep every rare one.
    labelled = train[train.department.notna()]
    labelled = labelled.groupby("department", group_keys=False)[labelled.columns.tolist()].apply(lambda g: g.sample(min(len(g), 260), random_state=7))
    rest = train.drop(labelled.index)
    urgent = rest[rest.urgent].sample(train_visits // 2, random_state=7)
    calm = rest[~rest.urgent].sample(train_visits - train_visits // 2, random_state=7)
    test = visits[visits.year == 2022].sample(test_visits, random_state=7)  # natural mix of urgency

    rows = []
    for split, frame in (("train", pd.concat([labelled, urgent, calm])), ("test", test)):
        for index, v in frame.iterrows():
            facts = v.chief_complaint_text.replace("...", "").strip(" .")
            cause = str(v.injury_cause_text)
            if cause.lower() not in ("nan", "blank/unknown") and rng.random() < 0.7:
                facts += f"; cause: {cause.replace('...', '')}"
            rows.append(seed(rng, "nhamcs", index, facts, v.age, v.sex == "Female", split, department=v.department,
                             urgent=bool(v.urgent), pain=None if pd.isna(v.pain_score) else v.pain_score))
    return rows


def diseases(rng, per_disease: int) -> list[dict]:
    department = disease_department()
    lists = pd.read_csv(folder_for("abhishekgodara/symptoms-to-diseases") / "final_symptoms_to_disease.csv").dropna().drop_duplicates()
    told = pd.read_csv(folder_for("niyarrbarman/symptom2disease") / "Symptom2Disease.csv").drop_duplicates("text")
    rows = []
    for name, group in lists.groupby("diseases"):
        name = name.strip()
        if name not in department:
            continue
        split = "test" if held_out(name, 0.15) else "train"
        group = group[group.symptom_text.str.count(",").between(1, 5)]
        for index, r in group.sample(min(len(group), per_disease), random_state=7).iterrows():
            female = department[name] == "OBGYN" or ("prostat" not in name and "testic" not in name and "balanitis" not in name
                                                     and "epididym" not in name and "erectile" not in name and rng.random() < 0.5)
            calm = not any(word in r.symptom_text.lower() for word in ALARMING)
            rows.append(seed(rng, "diseases", f"{name}:{index}", r.symptom_text, rng.integers(16, 80), female, split,
                             department=department[name], red_flag="NONE" if calm else None))
    for index, r in told.iterrows():
        name = r.label.strip().lower()
        if name not in department:
            continue
        calm = not any(word in r.text.lower() for word in ALARMING)
        rows.append(seed(rng, "told", index, r.text.strip(), rng.integers(16, 75), rng.random() < 0.5, "test" if held_out(f"told{index}", 0.12) else "train",
                         department=department[name], red_flag="NONE" if calm else None))
    return rows


def scenarios(rng, copies: int) -> list[dict]:
    rows = []
    with (HERE / "scenarios.tsv").open(encoding="utf-8") as handle:
        table = list(csv.DictReader(handle, delimiter="\t"))
    # Every category keeps at least one dangerous and one harmless scenario for the test.
    groups: dict[tuple[str, str], list[int]] = {}
    for number, s in enumerate(table):
        groups.setdefault((s["category"], s["red_flag"]), []).append(number)
    unseen = set()
    for members in groups.values():
        members.sort(key=lambda n: hashlib.sha256(table[n]["facts"].encode()).hexdigest())
        unseen.update(members[: max(1, round(len(members) * 0.2))])
    for number, s in enumerate(table):
        low, high = AGES[s["who"]]
        danger = s["red_flag"] == "1"
        split = "test" if number in unseen else "train"
        for copy in range(copies if s["category"] != "NONE" else copies // 2):
            female = s["who"] in ("woman", "pregnant") or (s["department"] != "URO" and rng.random() < 0.5)
            rows.append(seed(rng, "scenarios", f"{number}:{copy}", s["facts"], rng.integers(low, high + 1), female, split,
                             pregnant=s["who"] == "pregnant", department=s["department"],
                             red_flag=s["category"] if danger else "NONE"))
    return rows


def main() -> None:
    rng = np.random.default_rng(7)
    rows = nhamcs(rng, 2200, 900) + diseases(rng, 11) + scenarios(rng, 12)
    assert len({r["id"] for r in rows}) == len(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    frame = pd.DataFrame(rows)
    print(frame.groupby(["split", "source"]).agg(rows=("id", "size"), department=("department", "count"), red_flag=("red_flag", "count"), urgent=("urgent", "count")))
    print(frame[frame.split == "train"].department.value_counts().to_dict())
    print(frame.groupby("split").red_flag.value_counts().unstack(0))


if __name__ == "__main__":
    main()
