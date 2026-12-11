"""Load curated eligible JDs, open role taxonomy, and normalized skill dictionary."""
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
DEFAULT_TAXONOMY = ROOT / "configs/taxonomy/role_catalog.v1.json"

ENTRY_SENIORITIES = {"intern", "fresher", "junior"}


def _context_ok(text: str, start: int, end: int, skill_id: str) -> bool:
    """Apply context guardrails so Java != JavaScript and C/Go are not false-matched."""
    window = text[max(0, start - 35):min(len(text), end + 35)].casefold()
    if skill_id == "lang_java":
        return not re.search(r"javascript|typescript|coffee ?script", window)
    if skill_id == "lang_c":
        return bool(re.search(r"\b(programming|language|embedded|c developer|c programmer)\b", window))
    if skill_id == "lang_go":
        return bool(re.search(r"\b(golang|go language|go developer|go engineer)\b", window))
    return True


def load_role_taxonomy(path: Path = DEFAULT_TAXONOMY) -> dict[str, Any]:
    """Load open role taxonomy catalog."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    families = {f["id"]: f["name"] for f in data.get("families", [])}
    roles_by_name = {}
    roles_by_id = {}
    for r in data.get("roles", []):
        entry = {
            "role_id": r["id"],
            "role_name": r["name"],
            "family_id": r["family_id"],
            "role_family": families.get(r["family_id"], "unknown"),
        }
        roles_by_name[r["name"]] = entry
        roles_by_id[r["id"]] = entry
    return {
        "taxonomy_version": data.get("taxonomy_version", "unknown"),
        "families": families,
        "roles_by_name": roles_by_name,
        "roles_by_id": roles_by_id,
    }


def load_skill_dictionary(
    path: Path = DEFAULT_DICTIONARY,
) -> tuple[dict[str, Any], list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]], dict[str, dict[str, str]], dict[str, str]]:
    """Load and pre-compile approved skills and aliases from skill_dictionary.v1.json."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema_version") != "1.0" or not data.get("dictionary_version"):
        raise ValueError(f"Invalid skill dictionary version in {path}")
    compiled: list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]] = []
    skill_meta: dict[str, dict[str, str]] = {}
    alias_lookup: dict[str, str] = {}
    ambiguous_aliases: set[str] = set()

    for skill in data.get("skills", []):
        if skill.get("review_status") != "approved":
            continue
        cname = skill["canonical_name"]
        skill_meta[cname] = {
            "skill_id": skill["skill_id"],
            "canonical_name": cname,
            "category": skill.get("category", "other"),
        }
        ckey = unicodedata.normalize("NFC", cname).casefold()
        alias_lookup[ckey] = cname
        for alias in skill.get("aliases", []):
            if alias.get("review_status") != "approved":
                continue
            atext = alias["text"]
            akey = unicodedata.normalize("NFC", atext).casefold()
            if alias.get("match_context") != "context_required":
                if akey in alias_lookup and alias_lookup[akey] != cname:
                    ambiguous_aliases.add(akey)
                else:
                    alias_lookup[akey] = cname
            pattern = re.compile(r"(?<![\w])" + re.escape(atext) + r"(?![\w])", re.I)
            compiled.append((pattern, skill, alias))

    for akey in ambiguous_aliases:
        alias_lookup.pop(akey, None)

    return data, compiled, skill_meta, alias_lookup


def canonicalize_user_skills(
    raw_skills: list[str],
    alias_lookup: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Map user-provided skill strings to canonical names; keep unrecognized skills separate."""
    canonical: list[str] = []
    unrecognized: list[str] = []
    seen: set[str] = set()
    for raw in raw_skills:
        cleaned = unicodedata.normalize("NFC", (raw or "").strip())
        if not cleaned:
            continue
        mapped = alias_lookup.get(cleaned.casefold())
        if mapped:
            if mapped not in seen:
                seen.add(mapped)
                canonical.append(mapped)
        else:
            unrecognized.append(cleaned)
    return canonical, unrecognized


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
    taxonomy_path: Path = DEFAULT_TAXONOMY,
    roles: tuple[str, ...] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load eligible JDs across the open taxonomy, preserving unknown fields."""
    if skill_source not in {"dictionary", "csv"}:
        raise ValueError(f"Unsupported skill_source: {skill_source!r} (expected 'dictionary' or 'csv')")

    df = pd.read_csv(csv_path, encoding="utf-8-sig", dtype={"jd_id": str})
    total_eligible = len(df)

    taxonomy = load_role_taxonomy(taxonomy_path)
    dict_data, compiled, skill_meta, alias_lookup = load_skill_dictionary(dictionary_path)

    df["primary_role"] = df["primary_role"].fillna("unknown").replace("", "unknown").astype(str)
    if "role_family" not in df.columns:
        df["role_family"] = df["primary_role"].map(
            lambda r: taxonomy["roles_by_name"].get(r, {}).get("role_family", "unknown")
        )
    else:
        df["role_family"] = df["role_family"].fillna("unknown").replace("", "unknown").astype(str)

    if "seniority_norm" in df.columns:
        df["seniority_norm"] = df["seniority_norm"].fillna("unknown").replace("", "unknown").astype(str)
    else:
        df["seniority_norm"] = "unknown"

    df["location_list"] = (
        df["location_norm"].apply(_parse_json_list) if "location_norm" in df.columns else [[] for _ in range(len(df))]
    )
    df["is_entry_level"] = df["seniority_norm"].isin(ENTRY_SENIORITIES)
    if "member_count" in df.columns:
        df["member_count"] = pd.to_numeric(df["member_count"], errors="coerce").fillna(1).astype(int)
    else:
        df["member_count"] = 1
    df["csv_skill_list"] = df["skills"].apply(_split_csv_skills) if "skills" in df.columns else [[] for _ in range(len(df))]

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
        df["skill_list"] = df["csv_skill_list"]
        for skills in df["skill_list"]:
            for s in skills:
                if s not in skill_meta:
                    skill_meta[s] = {"skill_id": s.lower().replace(" ", "_"), "canonical_name": s, "category": "unknown"}

    df["extracted_skill_count"] = df["skill_list"].apply(len)

    meta = {
        "dataset_path": str(csv_path),
        "dictionary_path": str(dictionary_path),
        "dictionary_version": dict_data.get("dictionary_version"),
        "taxonomy_version": taxonomy["taxonomy_version"],
        "taxonomy": taxonomy,
        "skill_source": skill_source,
        "total_eligible_jds": total_eligible,
        "filtered_jds": len(df),
        "roles_filter": list(roles) if roles is not None else None,
        "jds_with_skills": int((df["extracted_skill_count"] > 0).sum()),
        "skill_meta": skill_meta,
        "alias_lookup": alias_lookup,
    }
    return df.reset_index(drop=True), meta


def export_extracted_skills(df: pd.DataFrame, out_path: Path) -> Path:
    """Export normalized per-JD skills for downstream P3/P4 consistency."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out = pd.DataFrame({
        "jd_id": df["jd_id"],
        "role_family": df["role_family"],
        "primary_role": df["primary_role"],
        "seniority_norm": df["seniority_norm"],
        "is_entry_level": df["is_entry_level"],
        "location_norm": df["location_list"].apply(lambda xs: json.dumps(xs, ensure_ascii=False)),
        "skills_extracted": df["skill_list"].apply(lambda xs: "; ".join(xs)),
        "extracted_skill_count": df["extracted_skill_count"],
    })
    out.to_csv(out_path, index=False, encoding="utf-8-sig")
    return out_path
