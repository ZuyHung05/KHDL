"""Load curated eligible JDs and extract normalized skills for mining."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = ROOT / "datasets/eligible_jds.csv"
DEFAULT_DICTIONARY = ROOT / "configs/skills/skill_dictionary.v1.json"

TARGET_ROLES = ("Backend", "Frontend", "QA/Testing", "Data Analyst/BI")
ROLE_DISPLAY = {
    "Backend": "Backend",
    "Frontend": "Frontend",
    "QA/Testing": "QA/Tester",
    "Data Analyst/BI": "Data Analyst",
}
ENTRY_SENIORITIES = {"intern", "fresher", "junior"}


def _context_ok(text: str, start: int, end: int, skill_id: str) -> bool:
    """Apply the same context guardrails as src.preparation.skill_dictionary."""
    window = text[max(0, start - 35):min(len(text), end + 35)].casefold()
    if skill_id == "lang_java":
        return not re.search(r"javascript|typescript|coffee ?script", window)
    if skill_id == "lang_c":
        return bool(re.search(r"\b(programming|language|embedded|c developer|c programmer)\b", window))
    if skill_id == "lang_go":
        return bool(re.search(r"\b(golang|go language|go developer|go engineer)\b", window))
    return True


def load_skill_dictionary(path: Path = DEFAULT_DICTIONARY) -> tuple[dict[str, Any], list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]], dict[str, dict[str, str]]]:
    """Load and pre-compile approved skills and aliases from skill_dictionary.v1.json."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema_version") != "1.0" or not data.get("dictionary_version"):
        raise ValueError(f"Invalid skill dictionary version in {path}")
    compiled: list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]] = []
    skill_meta: dict[str, dict[str, str]] = {}
    for skill in data.get("skills", []):
        if skill.get("review_status") != "approved":
            continue
        cname = skill["canonical_name"]
        skill_meta[cname] = {
            "skill_id": skill["skill_id"],
            "canonical_name": cname,
            "category": skill.get("category", "other"),
        }
        for alias in skill.get("aliases", []):
            if alias.get("review_status") != "approved":
                continue
            pattern = re.compile(r"(?<![\w])" + re.escape(alias["text"]) + r"(?![\w])", re.I)
            compiled.append((pattern, skill, alias))
    return data, compiled, skill_meta


def extract_skills(
    text: str,
    compiled: list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]],
) -> list[str]:
    """Extract unique canonical skill names using longest-span non-overlapping matching."""
    norm = unicodedata.normalize("NFC", text or "")
    if not norm.strip():
        return []
    matches: list[tuple[int, int, dict[str, Any], dict[str, Any]]] = []
    for pattern, skill, alias in compiled:
        for m in pattern.finditer(norm):
            matches.append((m.start(), m.end(), skill, alias))
    matches.sort(key=lambda x: (x[0], -(x[1] - x[0]), x[2]["skill_id"]))
    occupied: list[tuple[int, int]] = []
    found: list[str] = []
    seen: set[str] = set()
    for start, end, skill, alias in matches:
        if any(start < e and end > st for st, e in occupied):
            continue
        if alias.get("match_context") == "context_required" and not _context_ok(norm, start, end, skill["skill_id"]):
            continue
        occupied.append((start, end))
        cname = skill["canonical_name"]
        if cname not in seen:
            seen.add(cname)
            found.append(cname)
    return found


def _parse_json_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x) for x in val if x]
    if not isinstance(val, str) or not val.strip():
        return []
    try:
        parsed = json.loads(val)
        return [str(x) for x in parsed if x] if isinstance(parsed, list) else []
    except ValueError:
        return []


def _split_csv_skills(val: Any) -> list[str]:
    if not isinstance(val, str) or not val.strip():
        return []
    seen: set[str] = set()
    out: list[str] = []
    for part in val.split(";"):
        s = part.strip()
        if s and s.casefold() not in seen:
            seen.add(s.casefold())
            out.append(s)
    return out


def load_jds(
    csv_path: Path = DEFAULT_DATASET,
    *,
    skill_source: str = "dictionary",
    dictionary_path: Path = DEFAULT_DICTIONARY,
    roles: tuple[str, ...] | None = TARGET_ROLES,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load eligible JDs, normalize metadata, and extract skill lists per JD."""
    if skill_source not in {"dictionary", "csv"}:
        raise ValueError(f"Unsupported skill_source: {skill_source!r} (expected 'dictionary' or 'csv')")

    df = pd.read_csv(csv_path, encoding="utf-8-sig", dtype={"jd_id": str})
    total_eligible = len(df)

    dict_data, compiled, skill_meta = load_skill_dictionary(dictionary_path)

    df["primary_role"] = df["primary_role"].fillna("unknown").astype(str)
    df["seniority_norm"] = df["seniority_norm"].fillna("unknown").replace("", "unknown").astype(str)
    df["location_list"] = df["location_norm"].apply(_parse_json_list) if "location_norm" in df.columns else [[] for _ in range(len(df))]
    df["is_entry_level"] = df["seniority_norm"].isin(ENTRY_SENIORITIES)
    df["role_display"] = df["primary_role"].map(lambda r: ROLE_DISPLAY.get(r, r))

    if roles is not None:
        df = df[df["primary_role"].isin(roles)].copy()
    else:
        df = df.copy()

    if skill_source == "dictionary":
        def _row_text(row: pd.Series) -> str:
            duties = str(row.get("duties") or "") if pd.notna(row.get("duties")) else ""
            reqs = str(row.get("requirements") or "") if pd.notna(row.get("requirements")) else ""
            combined = (duties + "\n" + reqs).strip()
            if combined:
                return combined
            return str(row.get("jd_text") or "") if pd.notna(row.get("jd_text")) else ""

        texts = df.apply(_row_text, axis=1)
        df["skill_list"] = texts.apply(lambda t: extract_skills(t, compiled))
    else:
        df["skill_list"] = df["skills"].apply(_split_csv_skills)
        for skills in df["skill_list"]:
            for s in skills:
                if s not in skill_meta:
                    skill_meta[s] = {"skill_id": s.lower().replace(" ", "_"), "canonical_name": s, "category": "unknown"}

    df["extracted_skill_count"] = df["skill_list"].apply(len)

    meta = {
        "dataset_path": str(csv_path),
        "dictionary_path": str(dictionary_path),
        "dictionary_version": dict_data.get("dictionary_version"),
        "skill_source": skill_source,
        "total_eligible_jds": total_eligible,
        "filtered_jds": len(df),
        "roles_filter": list(roles) if roles is not None else None,
        "jds_with_skills": int((df["extracted_skill_count"] > 0).sum()),
        "skill_meta": skill_meta,
    }
    return df.reset_index(drop=True), meta


def export_extracted_skills(df: pd.DataFrame, out_path: Path) -> Path:
    """Export normalized per-JD skills so Person 3 & Person 4 share identical skill lists."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out = pd.DataFrame({
        "jd_id": df["jd_id"],
        "primary_role": df["primary_role"],
        "role_display": df["role_display"],
        "seniority_norm": df["seniority_norm"],
        "is_entry_level": df["is_entry_level"],
        "location_norm": df["location_list"].apply(lambda xs: json.dumps(xs, ensure_ascii=False)),
        "skills_extracted": df["skill_list"].apply(lambda xs: "; ".join(xs)),
        "extracted_skill_count": df["extracted_skill_count"],
    })
    out.to_csv(out_path, index=False, encoding="utf-8-sig")
    return out_path
