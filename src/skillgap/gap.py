"""Person 4 Task 2 — Evidence-based Skill Gap Analysis (M08).

Given a user's self-declared skill set and a target role (or a whole family), split
demanded skills into `matched` / `missing` (uncovered) / `not_observed`, report the
coverage basis |J| / |J+| and the JD evidence behind each gap. Coverage is defined as
in loader/role_matching only over JDs that extracted >=1 skill (|J+|); user skills that
a role never demands are reported separately, never silently treated as irrelevant.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

import pandas as pd

from ..mining.loader import canonicalize_user_skills


def _role_demand_from_profiles(profiles: dict[str, dict[str, Any]], role: str) -> dict[str, float]:
    prof = profiles.get(role)
    if prof is None:
        return {}
    return dict(prof.get("skill_demand", {}) or {})


def _aggregate_family_demand(
    profiles: dict[str, dict[str, Any]],
    taxonomy: dict[str, Any],
    family: str,
) -> dict[str, float]:
    """Weighted per-role demand summed across a family, normalized by family |J+|."""
    fam_roles = {
        rp["role_name"] for rp in taxonomy.get("roles_by_name", {}).values() if rp["role_family"] == family
    }
    counts: Counter[str] = Counter()
    total_pos = 0
    for rname in fam_roles:
        prof = profiles.get(rname)
        if not prof:
            continue
        n_pos = prof.get("n_with_skills", 0)
        if n_pos <= 0:
            continue
        total_pos += n_pos
        demand = prof.get("skill_demand") or {}
        for skill, cov in demand.items():
            counts[skill] += int(round(cov * n_pos))
    if total_pos <= 0:
        return {}
    return {s: round(c / total_pos, 4) for s, c in counts.most_common()}


def select_cohort(
    df: pd.DataFrame,
    target_label: str,
    taxonomy: dict[str, Any],
    *,
    target_kind: str = "role",
) -> pd.DataFrame:
    """Return the skill-positive JD cohort (J+) and the family members for a role/family.

    Used by both the gap analysis and the what-if simulator so coverage is computed on
    exactly the same JDs. `primary_role == unknown` never joins.
    """
    if target_kind == "family":
        members = _family_role_names(taxonomy, target_label)
        cohort = df[(df["primary_role"].isin(members)) & (df["primary_role"] != "unknown")]
    else:
        members = {target_label}
        cohort = df[df["primary_role"] == target_label]
    return cohort[cohort["extracted_skill_count"] > 0]


def compute_skill_gap(
    raw_user_skills: list[str],
    target_label: str,
    df: pd.DataFrame,
    profiles: dict[str, dict[str, Any]],
    alias_lookup: dict[str, str],
    taxonomy: dict[str, Any],
    *,
    target_kind: str = "role",  # "role" or "family"
    min_jds: int = 30,
    max_gap_skills: int | None = 20,
    max_evidence: int = 3,
) -> dict[str, Any]:
    """Identify uncovered skills for a target role/family with demand, evidence and basis."""
    user_skills, unrecognized = canonicalize_user_skills(raw_user_skills, alias_lookup)
    user_set = set(user_skills)
    warnings: list[str] = []
    if not user_set:
        warnings.append("user_skills_not_declared: Người dùng chưa khai báo kỹ năng hợp lệ; không thể đánh giá gap.")

    if target_kind == "family":
        demand = _aggregate_family_demand(profiles, taxonomy, target_label)
        members = sorted(_family_role_names(taxonomy, target_label))
    else:
        demand = _role_demand_from_profiles(profiles, target_label)
        members = [target_label]
    cohort = select_cohort(df, target_label, taxonomy, target_kind=target_kind)
    n_total = len(df[df["primary_role"].isin(members)]) if members else 0
    n_pos = len(cohort)
    sufficient = n_pos >= min_jds

    coverage = _average_jd_coverage(user_set, [set(xs) for xs in cohort["skill_list"]])

    # Split demanded skills.
    matched = []       # in demand and user
    missing = []       # in demand, not in user  (the gaps, sorted by demand)
    jd_counts: Counter[str] = Counter()
    for xs in cohort["skill_list"]:
        jd_counts.update(set(xs))
    for skill, cov in sorted(demand.items(), key=lambda kv: kv[1], reverse=True):
        # jd_count = JDs in the cohort |J+| that mention the skill (not the evidence sample size)
        item = {"skill": skill, "demand": cov, "jd_count": int(jd_counts.get(skill, 0))}
        if skill in user_set:
            matched.append(item)
        else:
            item["evidence_jd_ids"] = _evidence_jd_ids(cohort, skill, max_evidence)
            missing.append(item)

    # Declared-but-unobserved.
    not_observed = sorted(user_set - set(demand))

    sample_evidence: list[dict[str, Any]] = []
    for diff, skills in (("missing", missing), ("matched", matched)):
        for it in skills[:5]:
            sample_evidence.append({
                "target": target_label,
                "kind": diff,
                "skill": it["skill"],
                "demand": it["demand"],
                "evidence_jd_ids": it.get("evidence_jd_ids", []) or _evidence_jd_ids(cohort, it["skill"], max_evidence),
            })

    if missing and not user_set and sufficient:
        warnings.append("missing_skills_likely_unmeasured: Người dùng không khai báo kỹ năng; các missing skill dưới đây không nên hiểu là 'thiếu năng lực thực'.")

    return {
        "target": target_label,
        "target_kind": target_kind,
        "members": members if target_kind == "family" else None,
        "data_status": "sufficient" if sufficient else "insufficient_data",
        "basis": {
            "n_total": n_total,
            "n_with_skills": n_pos,
            "missing_skill_jds": n_total - n_pos,
            "missing_skill_pct": round((n_total - n_pos) / max(n_total, 1) * 100.0, 2),
        },
        "user_skills": user_skills,
        "user_skills_unrecognized": unrecognized,
        "coverage": round(coverage, 4),
        "n_matched": len(matched),
        "n_missing": len(missing),
        "matched_skills": matched,
        "missing_skills": missing[:max_gap_skills] if max_gap_skills else missing,
        "not_observed_in_role": not_observed[:20],
        "sample_evidence": sample_evidence,
        "warnings": warnings,
        "disclaimer": "matched/missing phản ánh kỹ năng được đề cập trong mẫu JD (|J+|), không phải năng lực đã kiểm chứng hay xác suất trúng tuyển.",
    }


def _family_role_names(taxonomy: dict[str, Any], family: str) -> set[str]:
    return {rp["role_name"] for rp in taxonomy.get("roles_by_name", {}).values() if rp["role_family"] == family}


def _average_jd_coverage(user_set: set[str], jd_skill_sets: list[set[str]]) -> float:
    if not user_set or not jd_skill_sets:
        return 0.0
    total = 0.0
    for r_j in jd_skill_sets:
        if r_j:
            total += len(user_set & r_j) / len(r_j)
    return total / len(jd_skill_sets)


def _evidence_jd_ids(cohort: pd.DataFrame, skill: str, max_evidence: int) -> list[str]:
    """Sample JD IDs whose extracted skills contain `skill` (up to max_evidence)."""
    matches = cohort[cohort["skill_list"].apply(lambda xs: skill in xs)]
    return matches["jd_id"].head(max_evidence).tolist()
