"""Person 4 Task 1 — Multi-role Fit: coverage across the four occupational groups.

Aggregates per-role profiles (built by Person 2, `build_role_profiles`) up to the
four role *families* defined in the open taxonomy. Weighting is proportional to each
role's within-family |J+| so roles with few samples do not skew the group profile.
Every family/role output carries its sample basis (|J|, |J+|, data status) and warns
when data is insufficient — coverage is only reported over JDs that extracted skills.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

import pandas as pd

from ..mining.loader import canonicalize_user_skills


def fit_families(
    df: pd.DataFrame,
    profiles: dict[str, dict[str, Any]],
    taxonomy: dict[str, Any],
    *,
    min_jds: int = 30,
) -> dict[str, Any]:
    """Compute multi-role coverage for the four taxonomy families."""
    known = df[df["primary_role"] != "unknown"]
    family_by_role = {
        r["role_name"]: r["role_family"]
        for r in taxonomy.get("roles_by_name", {}).values()
    }

    # Pre-join each role to its family on the observed data (fills any mismatch).
    families: dict[str, set[str]] = {}
    for rname, group in known.groupby("primary_role"):
        fam = family_by_role.get(rname, group["role_family"].iloc[0] if len(group) else "unknown")
        families.setdefault(fam, set()).add(rname)

    family_rows = []
    for family in sorted(families):
        fam_roles = families[family]
        fam_df = known[known["primary_role"].isin(fam_roles)]
        n_total = len(fam_df)
        pos = fam_df[fam_df["extracted_skill_count"] > 0]
        n_pos = len(pos)
        sufficient = n_pos >= min_jds

        # Pooled demand across family JDs (denominator = |J+| of the family).
        counts: Counter[str] = Counter()
        for skills in pos["skill_list"]:
            counts.update(set(skills))
        demand = {s: round(c / n_pos, 4) for s, c in counts.most_common()} if n_pos else {}

        family_rows.append({
            "family": family,
            "n_total": n_total,
            "n_with_skills": n_pos,
            "missing_skill_jds": n_total - n_pos,
            "missing_skill_pct": round((n_total - n_pos) / max(n_total, 1) * 100.0, 2),
            "data_status": "sufficient" if sufficient else "insufficient_data",
            "roles": sorted(fam_roles),
            "top_skills": [{"skill": s, "jd_count": counts[s], "coverage": demand[s]} for s in list(demand)[:8]],
            "skill_demand": demand,
        })
    if not family_rows:
        return {"status": "insufficient_data", "families": [], "warnings": ["no_data: Không có JD nào để tính family fit."]}

    family_df = pd.DataFrame(family_rows).sort_values("n_with_skills", ascending=False).reset_index(drop=True)
    sufficient_families = set(family_df.loc[family_df["data_status"] == "sufficient", "family"])
    return {
        "status": "ok" if sufficient_families else "insufficient_data",
        "min_jds": min_jds,
        "families": family_rows,
        "sufficient_families": sorted(sufficient_families),
        "insufficient_families": sorted(family_df.loc[family_df["data_status"] == "insufficient_data", "family"].tolist()),
    }


def _family_jd_sets(df: pd.DataFrame, taxonomy: dict[str, Any]) -> dict[str, list[set[str]]]:
    """Return per-family lists of extracted skill sets (only JDs with >=1 skill)."""
    known = df[df["primary_role"] != "unknown"]
    family_by_role = {
        r["role_name"]: r["role_family"]
        for r in taxonomy.get("roles_by_name", {}).values()
    }
    out: dict[str, list[set[str]]] = {}
    for rname, group in known.groupby("primary_role"):
        fam = family_by_role.get(rname, group["role_family"].iloc[0] if len(group) else "unknown")
        out.setdefault(fam, []).extend(
            [set(xs) for xs in group[group["extracted_skill_count"] > 0]["skill_list"]]
        )
    return out


def _average_jd_coverage(user_set: set[str], jd_skill_sets: list[set[str]]) -> float:
    """A shared, auditable coverage baseline: C(S, J+) = mean over JDs of |S & R_j| / |R_j|."""
    if not user_set or not jd_skill_sets:
        return 0.0
    total = 0.0
    for r_j in jd_skill_sets:
        if r_j:
            total += len(user_set & r_j) / len(r_j)
    return total / len(jd_skill_sets)


def fit_user_families(
    raw_user_skills: list[str],
    df: pd.DataFrame,
    profiles: dict[str, dict[str, Any]],
    alias_lookup: dict[str, str],
    taxonomy: dict[str, Any],
    *,
    min_jds: int = 30,
) -> dict[str, Any]:
    """Rank the four families for a user skill set, with sample basis and warnings."""
    user_skills, unrecognized = canonicalize_user_skills(raw_user_skills, alias_lookup)
    user_set = set(user_skills)
    warnings: list[str] = []
    if not user_set:
        warnings.append("user_skills_not_declared: Người dùng chưa khai báo kỹ năng hợp lệ; coverage mặc định bằng 0.")
    if unrecognized:
        warnings.append(f"unrecognized_skills: {unrecognized}")

    family_sets = _family_jd_sets(df, taxonomy)
    results = []
    for family, jd_sets in sorted(family_sets.items()):
        n_pos = len(jd_sets)
        sufficient = n_pos >= min_jds
        base = _average_jd_coverage(user_set, jd_sets)
        demand = _family_skill_demand(df, family, taxonomy)
        matched = [s for s in demand if s in user_set][:8]
        missing = [s for s in demand if s not in user_set][:8]
        results.append({
            "family": family,
            "n_total": int(_family_n_total(df, family, taxonomy)),
            "n_with_skills": n_pos,
            "data_status": "sufficient" if sufficient else "insufficient_data",
            "coverage": round(base, 4),
            "matched_skills": matched,
            "missing_top_skills": missing,
        })

    results.sort(key=lambda x: (-x["coverage"], -x["n_with_skills"], x["family"]))
    return {
        "status": "ok" if any(r["data_status"] == "sufficient" for r in results) else "insufficient_data",
        "user_skills_canonical": user_skills,
        "user_skills_unrecognized": unrecognized,
        "families": results,
        "warnings": warnings,
        "disclaimer": "Coverage là độ bao phủ của các kỹ năng tự khai báo lên yêu cầu trong mẫu JD, không phải xác suất trúng tuyển hoặc năng lực đã kiểm chứng.",
    }


def _family_role_names(taxonomy: dict[str, Any], family: str) -> set[str]:
    """Role names belonging to a family in the open taxonomy."""
    return {rp["role_name"] for rp in taxonomy.get("roles_by_name", {}).values() if rp["role_family"] == family}


def _family_n_total(df: pd.DataFrame, family: str, taxonomy: dict[str, Any]) -> int:
    known = df[df["primary_role"] != "unknown"]
    return int(len(known[known["primary_role"].isin(_family_role_names(taxonomy, family))]))


def _family_skill_demand(df: pd.DataFrame, family: str, taxonomy: dict[str, Any]) -> list[str]:
    known = df[df["primary_role"] != "unknown"]
    fam_roles = _family_role_names(taxonomy, family)
    pos = known[known["primary_role"].isin(fam_roles)]
    pos = pos[pos["extracted_skill_count"] > 0]
    if pos.empty:
        return []
    counts: Counter[str] = Counter()
    for skills in pos["skill_list"]:
        counts.update(set(skills))
    return [s for s, _ in counts.most_common()]
