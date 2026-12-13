"""M08 (Evidence-based Skill Gap) and M10 (What-if Simulator)."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Iterable, Sequence

import pandas as pd

from .data_loader import canonicalize_user_skills

DISCLAIMER = (
    "Chỉ số coverage đo mức độ bao phủ các kỹ năng được đề cập trong mẫu JD đủ điều kiện, "
    "không phải năng lực được kiểm chứng và không phải xác suất trúng tuyển."
)


def compute_coverage(
    user_skills: Iterable[str],
    jd_skill_sets: Sequence[frozenset[str] | set[str]],
) -> float:
    """Compute C(S, J+) = mean(|S & R_j| / |R_j|) over non-empty JDs R_j."""
    user_set = set(user_skills)
    non_empty = [r_j for r_j in jd_skill_sets if r_j]
    if not non_empty or not user_set:
        return 0.0
    total = sum(len(user_set & r_j) / len(r_j) for r_j in non_empty)
    return total / len(non_empty)


def resolve_role_name(
    role_query: str,
    df: pd.DataFrame,
    taxonomy: dict[str, Any] | None = None,
) -> str | None:
    """Resolve either a role_id (e.g. 'backend') or role_name ('Backend') to primary_role."""
    q = (role_query or "").strip()
    if not q or q.casefold() == "unknown":
        return None
    if taxonomy:
        by_id = taxonomy.get("roles_by_id", {})
        if q in by_id:
            return by_id[q]["role_name"]
        q_cf = q.casefold()
        for rid, entry in by_id.items():
            if rid.casefold() == q_cf or entry["role_name"].casefold() == q_cf:
                return entry["role_name"]
    existing = [str(r) for r in df["primary_role"].dropna().unique() if str(r) != "unknown"]
    for r in existing:
        if r == q or r.casefold() == q.casefold():
            return r
    return None


def filter_cohort(
    df: pd.DataFrame,
    target_role: str,
    *,
    taxonomy: dict[str, Any] | None = None,
    target_seniority: str | None = None,
    location: str | None = None,
) -> tuple[str | None, pd.DataFrame, pd.DataFrame]:
    """Filter JD cohort by role and optional seniority/location (never auto-defaulting)."""
    resolved = resolve_role_name(target_role, df, taxonomy=taxonomy)
    if resolved is None:
        empty = df.iloc[0:0].copy()
        return None, empty, empty

    cohort = df[df["primary_role"] == resolved].copy()
    if target_seniority is not None and str(target_seniority).strip():
        sen_key = str(target_seniority).strip().casefold()
        cohort = cohort[cohort["seniority_norm"].astype(str).str.casefold() == sen_key]
    if location is not None and str(location).strip():
        loc_key = str(location).strip().casefold()
        cohort = cohort[
            cohort["location_list"].apply(lambda xs: any(str(x).casefold() == loc_key for x in xs))
        ]

    pos_df = cohort[cohort["extracted_skill_count"] > 0].copy()
    return resolved, cohort.reset_index(drop=True), pos_df.reset_index(drop=True)


def analyze_skill_gap(
    raw_user_skills: list[str],
    df: pd.DataFrame,
    target_role: str,
    alias_lookup: dict[str, str],
    *,
    taxonomy: dict[str, Any] | None = None,
    skill_meta: dict[str, dict[str, str]] | None = None,
    learning_costs: dict[str, dict[str, Any]] | None = None,
    target_seniority: str | None = None,
    location: str | None = None,
    min_jds: int = 30,
    allow_exploratory: bool = False,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """M08: Compute coverage, matched skills, missing skills, and JD evidence for a target role."""
    user_skills, unrecognized = canonicalize_user_skills(raw_user_skills, alias_lookup)
    user_set = set(user_skills)

    resolved_role, cohort_df, pos_df = filter_cohort(
        df,
        target_role,
        taxonomy=taxonomy,
        target_seniority=target_seniority,
        location=location,
    )

    n_total = len(cohort_df)
    n_eligible = len(pos_df)
    n_missing_extract = n_total - n_eligible

    warnings: list[str] = []
    if not user_set:
        warnings.append("user_skills_not_declared: Người dùng chưa khai báo kỹ năng hợp lệ; coverage bằng 0.")
    if unrecognized:
        warnings.append(f"unrecognized_skills: {unrecognized}")
    if n_missing_extract > 0:
        warnings.append(
            f"unextracted_jds: {n_missing_extract}/{n_total} JD trong nhóm không trích xuất được kỹ năng và bị loại khỏi mẫu số J+."
        )
    warnings.append(
        "requirement_type_note: Tất cả kỹ năng hiện ở mức 'mentioned' (chưa tách required/preferred ở extractor hiện tại)."
    )

    provenance = {
        "corpus_version": (meta or {}).get("corpus_version", "unknown"),
        "dictionary_version": (meta or {}).get("dictionary_version", "unknown"),
        "taxonomy_version": (meta or {}).get("taxonomy_version", "unknown"),
        "skill_source_mode": (meta or {}).get("skill_source_mode", "dictionary"),
    }
    cohort_info = {
        "requested_role": target_role,
        "resolved_role": resolved_role,
        "target_seniority": target_seniority,
        "location": location,
        "count_total": n_total,
        "count_eligible": n_eligible,
        "count_without_skills": n_missing_extract,
        "min_jds_threshold": min_jds,
    }

    if resolved_role is None:
        warnings.append(f"unknown_role: Không tìm thấy nghề '{target_role}' trong dữ liệu/taxonomy.")
        return {
            "status": "insufficient_data",
            "is_exploratory": False,
            **provenance,
            "cohort": cohort_info,
            "user_skills_canonical": user_skills,
            "user_skills_unrecognized": unrecognized,
            "coverage": None,
            "matched_skills": [],
            "user_skills_not_in_role": user_skills,
            "missing_skills": [],
            "evidence_jd_ids": [],
            "warnings": warnings,
            "disclaimer": DISCLAIMER,
        }

    is_sufficient = n_eligible >= min_jds
    if not is_sufficient and (not allow_exploratory or n_eligible == 0):
        warnings.append(
            f"insufficient_data: Nhóm '{resolved_role}' chỉ có {n_eligible} JD có kỹ năng (< ngưỡng {min_jds}); không tính điểm gợi ý."
        )
        return {
            "status": "insufficient_data",
            "is_exploratory": False,
            **provenance,
            "cohort": cohort_info,
            "user_skills_canonical": user_skills,
            "user_skills_unrecognized": unrecognized,
            "coverage": None,
            "matched_skills": [],
            "user_skills_not_in_role": user_skills,
            "missing_skills": [],
            "evidence_jd_ids": [],
            "warnings": warnings,
            "disclaimer": DISCLAIMER,
        }

    if not is_sufficient:
        warnings.append(
            f"exploratory_small_sample: Nhóm '{resolved_role}' chỉ có {n_eligible} JD có kỹ năng (< ngưỡng {min_jds}); chỉ mang tính tham khảo."
        )

    jd_sets = pos_df["skill_set"].tolist()
    jd_ids = pos_df["jd_id"].tolist()
    coverage = compute_coverage(user_set, jd_sets)

    skill_jd_counts: Counter[str] = Counter()
    skill_gain_sum: defaultdict[str, float] = defaultdict(float)
    skill_evidence: defaultdict[str, list[str]] = defaultdict(list)

    for jid, r_j in zip(jd_ids, jd_sets):
        inv_len = 1.0 / len(r_j)
        for s in r_j:
            skill_jd_counts[s] += 1
            skill_gain_sum[s] += inv_len
            if len(skill_evidence[s]) < 5:
                skill_evidence[s].append(jid)

    smeta = skill_meta or {}
    costs = learning_costs or {}

    matched_skills: list[dict[str, Any]] = []
    missing_skills: list[dict[str, Any]] = []

    for skill, cnt in skill_jd_counts.most_common():
        entry_meta = smeta.get(skill, {})
        demand_pct = round(cnt / n_eligible * 100.0, 2)
        if skill in user_set:
            matched_skills.append({
                "skill": skill,
                "skill_id": entry_meta.get("skill_id", ""),
                "category": entry_meta.get("category", "unknown"),
                "jd_count": cnt,
                "demand_pct": demand_pct,
                "requirement_type": "mentioned",
                "evidence_jd_ids": skill_evidence[skill],
            })
        else:
            cost_info = costs.get(skill)
            missing_skills.append({
                "skill": skill,
                "skill_id": entry_meta.get("skill_id", ""),
                "category": entry_meta.get("category", "unknown"),
                "jd_count": cnt,
                "demand_pct": demand_pct,
                "single_skill_coverage_gain": round(skill_gain_sum[skill] / n_eligible, 6),
                "estimated_hours": cost_info["hours"] if cost_info else None,
                "cost_status": "estimated" if cost_info else "unknown_cost",
                "requirement_type": "mentioned",
                "evidence_jd_ids": skill_evidence[skill],
            })

    missing_skills.sort(
        key=lambda x: (-x["single_skill_coverage_gain"], -x["jd_count"], x["skill"])
    )
    matched_names = {m["skill"] for m in matched_skills}
    user_not_in_role = [s for s in user_skills if s not in matched_names]

    return {
        "status": "ok" if is_sufficient else "exploratory",
        "is_exploratory": not is_sufficient,
        **provenance,
        "cohort": cohort_info,
        "user_skills_canonical": user_skills,
        "user_skills_unrecognized": unrecognized,
        "coverage": round(coverage, 6),
        "matched_skills": matched_skills,
        "user_skills_not_in_role": user_not_in_role,
        "missing_skills": missing_skills,
        "evidence_jd_ids": jd_ids[:5],
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }


def simulate_what_if(
    raw_user_skills: list[str],
    add_skills: list[str],
    df: pd.DataFrame,
    target_role: str,
    alias_lookup: dict[str, str],
    *,
    remove_skills: list[str] | None = None,
    taxonomy: dict[str, Any] | None = None,
    target_seniority: str | None = None,
    location: str | None = None,
    min_jds: int = 30,
    allow_exploratory: bool = False,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """M10: Simulate projected coverage delta when adding or removing skills."""
    base_skills, unrec_base = canonicalize_user_skills(raw_user_skills, alias_lookup)
    add_canon, unrec_add = canonicalize_user_skills(add_skills, alias_lookup)
    rem_canon, unrec_rem = canonicalize_user_skills(remove_skills or [], alias_lookup)

    base_set = set(base_skills)
    add_set = set(add_canon)
    rem_set = set(rem_canon)

    already_known = [s for s in add_canon if s in base_set]
    newly_added = [s for s in add_canon if s not in base_set]
    actually_removed = [s for s in rem_canon if s in base_set]

    simulated_set = (base_set | add_set) - rem_set

    resolved_role, cohort_df, pos_df = filter_cohort(
        df,
        target_role,
        taxonomy=taxonomy,
        target_seniority=target_seniority,
        location=location,
    )
    n_total = len(cohort_df)
    n_eligible = len(pos_df)

    warnings: list[str] = []
    if unrec_base:
        warnings.append(f"unrecognized_base_skills: {unrec_base}")
    if unrec_add:
        warnings.append(f"unrecognized_add_skills: {unrec_add}")
    if unrec_rem:
        warnings.append(f"unrecognized_remove_skills: {unrec_rem}")
    if already_known:
        warnings.append(
            f"already_known_skills: {already_known} đã có trong hồ sơ nên không tạo thêm coverage."
        )

    is_sufficient = resolved_role is not None and n_eligible >= min_jds
    if not is_sufficient and (resolved_role is None or not allow_exploratory or n_eligible == 0):
        warnings.append("insufficient_data: Không đủ JD để mô phỏng What-if.")
        return {
            "status": "insufficient_data",
            "corpus_version": (meta or {}).get("corpus_version", "unknown"),
            "cohort": {
                "requested_role": target_role,
                "resolved_role": resolved_role,
                "target_seniority": target_seniority,
                "location": location,
                "count_total": n_total,
                "count_eligible": n_eligible,
            },
            "coverage_before": None,
            "coverage_after": None,
            "marginal_gain": None,
            "newly_added_skills": newly_added,
            "already_known_skills": already_known,
            "removed_skills": actually_removed,
            "evidence_jd_ids": [],
            "warnings": warnings,
            "disclaimer": DISCLAIMER,
        }

    jd_sets = pos_df["skill_set"].tolist()
    jd_ids = pos_df["jd_id"].tolist()
    cov_before = compute_coverage(base_set, jd_sets)
    cov_after = compute_coverage(simulated_set, jd_sets)
    marginal_gain = cov_after - cov_before

    # If exact same effective set, enforce exact 0.0 to avoid floating point noise (TC07)
    if simulated_set == base_set:
        marginal_gain = 0.0
        cov_after = cov_before

    newly_added_set = set(newly_added)
    impacted_jds = [
        jid for jid, r_j in zip(jd_ids, jd_sets) if newly_added_set & r_j
    ]

    return {
        "status": "ok" if is_sufficient else "exploratory",
        "corpus_version": (meta or {}).get("corpus_version", "unknown"),
        "cohort": {
            "requested_role": target_role,
            "resolved_role": resolved_role,
            "target_seniority": target_seniority,
            "location": location,
            "count_total": n_total,
            "count_eligible": n_eligible,
        },
        "base_skills": base_skills,
        "simulated_skills": sorted(simulated_set),
        "newly_added_skills": newly_added,
        "already_known_skills": already_known,
        "removed_skills": actually_removed,
        "coverage_before": round(cov_before, 6),
        "coverage_after": round(cov_after, 6),
        "marginal_gain": round(marginal_gain, 6),
        "delta_pct_points": round(marginal_gain * 100.0, 2),
        "impacted_jd_count": len(impacted_jds),
        "evidence_jd_ids": impacted_jds[:5],
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }
