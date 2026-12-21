"""Data loading, dictionary skill extraction, user skill canonicalization, and leak-free splits."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.preparation.skill_dictionary import _context_ok, _pattern, load as validate_dictionary

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = ROOT / "datasets/eligible_jds.csv"
DEFAULT_DICTIONARY = ROOT / "configs/skills/skill_dictionary.v1.json"
DEFAULT_TAXONOMY = ROOT / "configs/taxonomy/role_catalog.v1.json"
DEFAULT_COSTS = ROOT / "configs/skills/skill_learning_costs.v1.json"


def load_role_taxonomy(path: Path = DEFAULT_TAXONOMY) -> dict[str, Any]:
    """Load open role taxonomy catalog without hardcoding 4 roles."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    families = {f["id"]: f["name"] for f in data.get("families", [])}
    roles_by_name: dict[str, dict[str, str]] = {}
    roles_by_id: dict[str, dict[str, str]] = {}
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
) -> tuple[
    dict[str, Any],
    list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]],
    dict[str, dict[str, str]],
    dict[str, str],
]:
    """Load approved skills & aliases, reusing preparation's validated rules and patterns."""
    data, _ = validate_dictionary(path)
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
            compiled.append((_pattern(atext), skill, alias))

    for akey in ambiguous_aliases:
        alias_lookup.pop(akey, None)

    return data, compiled, skill_meta, alias_lookup


def extract_skills_from_text(
    text: str,
    compiled: list[tuple[re.Pattern[str], dict[str, Any], dict[str, Any]]],
) -> list[str]:
    """Extract unique canonical skill names using longest-span non-overlapping matching."""
    norm = unicodedata.normalize("NFC", text or "")
    if not norm.strip():
        return []
    matches: list[tuple[int, int, dict[str, Any], dict[str, Any]]] = []
    lowered = norm.casefold()
    for pattern, skill, alias in compiled:
        if alias["text"].casefold() not in lowered:  # cheap skip: most aliases are absent from most JDs
            continue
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


def canonicalize_user_skills(
    raw_skills: list[str],
    alias_lookup: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Map user-provided skill strings to canonical names; preserve unrecognized inputs separately."""
    canonical: list[str] = []
    unrecognized: list[str] = []
    seen: set[str] = set()
    for raw in raw_skills or []:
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


def load_learning_costs(path: Path = DEFAULT_COSTS) -> dict[str, dict[str, Any]]:
    """Load estimated learning hours per skill; missing skills must be treated as unknown_cost."""
    p = Path(path)
    if not p.is_file():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    costs: dict[str, dict[str, Any]] = {}
    for entry in data.get("skills", []):
        cname = entry.get("canonical_name")
        hours = entry.get("hours")
        if cname and hours is not None and float(hours) > 0:
            costs[cname] = {
                "hours": float(hours),
                "assumption_basis": entry.get("assumption_basis", "estimated_intro"),
                "source": data.get("assumption_source", "team_estimate_v1"),
            }
    return costs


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


def _split_semicolon_skills(val: Any) -> list[str]:
    if not isinstance(val, str) or not val.strip():
        return []
    seen: set[str] = set()
    out: list[str] = []
    for part in val.split(";"):
        s = part.strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _compose_jd_text(row: pd.Series) -> str:
    duties = str(row.get("duties") or "") if pd.notna(row.get("duties")) else ""
    reqs = str(row.get("requirements") or "") if pd.notna(row.get("requirements")) else ""
    combined = (duties + "\n" + reqs).strip()
    if combined:
        return combined
    return str(row.get("jd_text") or "") if pd.notna(row.get("jd_text")) else ""


def load_decision_jds(
    csv_path: Path = DEFAULT_DATASET,
    *,
    dictionary_path: Path = DEFAULT_DICTIONARY,
    taxonomy_path: Path = DEFAULT_TAXONOMY,
    extracted_skills_csv: Path | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load eligible JDs with normalized skills, role metadata, and cluster IDs.

    If `extracted_skills_csv` (Person 2's `jd_skills_extracted.csv`) is provided and exists,
    reuse those extracted skills by `jd_id` to guarantee 100% consistency across P2 and P3 while
    retaining `duplicate_cluster_id`, `title`, and `source_url` from `csv_path`.
    """
    df = pd.read_csv(csv_path, encoding="utf-8-sig", dtype={"jd_id": str})
    taxonomy = load_role_taxonomy(taxonomy_path)
    dict_data, compiled, skill_meta, alias_lookup = load_skill_dictionary(dictionary_path)

    df["primary_role"] = df["primary_role"].fillna("unknown").replace("", "unknown").astype(str)
    if "role_family" in df.columns:
        df["role_family"] = df["role_family"].fillna("unknown").replace("", "unknown").astype(str)
    else:
        df["role_family"] = df["primary_role"].map(
            lambda r: taxonomy["roles_by_name"].get(r, {}).get("role_family", "unknown")
        )

    if "seniority_norm" in df.columns:
        df["seniority_norm"] = df["seniority_norm"].fillna("unknown").replace("", "unknown").astype(str)
    else:
        df["seniority_norm"] = "unknown"

    df["location_list"] = (
        df["location_norm"].apply(_parse_json_list) if "location_norm" in df.columns else [[] for _ in range(len(df))]
    )

    if "duplicate_cluster_id" in df.columns:
        df["duplicate_cluster_id"] = df["duplicate_cluster_id"].fillna(df["jd_id"]).astype(str)
    else:
        df["duplicate_cluster_id"] = df["jd_id"].astype(str)

    skill_source_mode = "dictionary"
    if extracted_skills_csv is not None and Path(extracted_skills_csv).is_file():
        p2_df = pd.read_csv(extracted_skills_csv, encoding="utf-8-sig", dtype={"jd_id": str})
        if "jd_id" in p2_df.columns and "skills_extracted" in p2_df.columns:
            p2_map = dict(zip(p2_df["jd_id"], p2_df["skills_extracted"].apply(_split_semicolon_skills)))
            df["skill_list"] = df["jd_id"].map(lambda jid: p2_map.get(jid, []))
            skill_source_mode = f"p2_export:{Path(extracted_skills_csv).name}"
        else:
            df["skill_list"] = df.apply(_compose_jd_text, axis=1).apply(lambda t: extract_skills_from_text(t, compiled))
    else:
        df["skill_list"] = df.apply(_compose_jd_text, axis=1).apply(lambda t: extract_skills_from_text(t, compiled))

    df["skill_set"] = df["skill_list"].apply(frozenset)
    df["extracted_skill_count"] = df["skill_list"].apply(len)

    corpus_version = (
        str(df["release_id"].dropna().iloc[0])
        if "release_id" in df.columns and not df["release_id"].dropna().empty
        else Path(csv_path).stem
    )

    meta = {
        "dataset_path": str(csv_path),
        "corpus_version": corpus_version,
        "dictionary_version": dict_data.get("dictionary_version", "unknown"),
        "taxonomy_version": taxonomy["taxonomy_version"],
        "skill_source_mode": skill_source_mode,
        "total_jds": len(df),
        "jds_with_skills": int((df["extracted_skill_count"] > 0).sum()),
        "taxonomy": taxonomy,
        "skill_meta": skill_meta,
        "alias_lookup": alias_lookup,
    }
    return df.reset_index(drop=True), meta


def split_train_test_by_cluster(
    df: pd.DataFrame,
    *,
    test_ratio: float = 0.2,
    seed: int = 4930,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split JDs into train and held-out test sets grouped by `duplicate_cluster_id`.

    Stratifies clusters by their majority `primary_role` so rare roles remain represented
    while guaranteeing zero `duplicate_cluster_id` leakage between train and test.
    """
    if not 0.0 < test_ratio < 1.0:
        raise ValueError(f"test_ratio must be in (0, 1), got {test_ratio}")
    if df.empty:
        return df.copy(), df.copy()

    cluster_col = "duplicate_cluster_id" if "duplicate_cluster_id" in df.columns else "jd_id"
    clusters = (
        df.groupby(cluster_col, sort=True)["primary_role"]
        .agg(lambda s: s.mode().iloc[0] if not s.mode().empty else "unknown")
        .reset_index()
    )

    rng = np.random.default_rng(seed)
    test_clusters: set[str] = set()
    for _, role_clusters in clusters.groupby("primary_role", sort=True):
        cids = role_clusters[cluster_col].to_numpy(copy=True)
        rng.shuffle(cids)
        n_test = int(round(len(cids) * test_ratio))
        if len(cids) >= 5 and n_test == 0:
            n_test = 1
        test_clusters.update(cids[:n_test].tolist())

    is_test = df[cluster_col].isin(test_clusters)
    train_df = df[~is_test].reset_index(drop=True)
    test_df = df[is_test].reset_index(drop=True)
    return train_df, test_df
