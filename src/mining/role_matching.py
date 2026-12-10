"""M07: Role Requirement Profiles & Explore-Mode Role Matching."""
from __future__ import annotations

import math
from collections import Counter
from typing import Any

import pandas as pd

from .loader import canonicalize_user_skills


def build_role_profiles(
    df: pd.DataFrame,
    taxonomy: dict[str, Any],
    *,
    min_jds: int = 30,
) -> dict[str, dict[str, Any]]:
    """Build skill demand & role-specificity (TF-IDF) profiles for open-taxonomy roles."""
    known = df[df["primary_role"] != "unknown"]
    role_groups = {str(r): g for r, g in known.groupby("primary_role", sort=True)}

    # Document frequency across roles (how many roles mention each skill) for role-level IDF
    role_df_counts: Counter[str] = Counter()
    role_skill_counts: dict[str, Counter[str]] = {}
    role_pos_counts: dict[str, int] = {}

    for rname, group in role_groups.items():
        pos = group[group["extracted_skill_count"] > 0]
        role_pos_counts[rname] = len(pos)
        c: Counter[str] = Counter()
        for skills in pos["skill_list"]:
            c.update(set(skills))
        role_skill_counts[rname] = c
        for s in c:
            role_df_counts[s] += 1

    n_roles_active = max(1, sum(1 for v in role_pos_counts.values() if v > 0))
    idf = {
        s: math.log((1.0 + n_roles_active) / (1.0 + df_r)) + 1.0
        for s, df_r in role_df_counts.items()
    }

    profiles: dict[str, dict[str, Any]] = {}
    catalog_roles = taxonomy.get("roles_by_name", {})
    all_role_names = sorted(set(catalog_roles) | set(role_groups))

    for rname in all_role_names:
        group = role_groups.get(rname)
        meta = catalog_roles.get(rname, {})
        n_total = len(group) if group is not None else 0
        n_pos = role_pos_counts.get(rname, 0)
        sufficient = n_pos >= min_jds
        c = role_skill_counts.get(rname, Counter())

        demand = {s: round(cnt / n_pos, 4) for s, cnt in c.most_common()} if n_pos > 0 else {}
        tfidf = {s: round((cnt / n_pos) * idf.get(s, 1.0), 4) for s, cnt in c.most_common()} if n_pos > 0 else {}

        profiles[rname] = {
            "role_id": meta.get("role_id", rname.lower().replace(" ", "_")),
            "role_name": rname,
            "role_family": meta.get("role_family", group["role_family"].iloc[0] if group is not None and len(group) else "unknown"),
            "n_total": n_total,
            "n_with_skills": n_pos,
            "data_status": "sufficient" if sufficient else "insufficient_data",
            "top_skills": [{"skill": s, "jd_count": c[s], "coverage": demand[s], "tfidf": tfidf[s]} for s in list(demand)[:15]],
            "skill_demand": demand,
            "skill_tfidf": tfidf,
            "sample_jd_ids": group[group["extracted_skill_count"] > 0]["jd_id"].head(5).tolist() if n_pos > 0 else [],
        }
    return profiles


def _average_jd_coverage(user_set: set[str], jd_skill_sets: list[set[str]]) -> float:
    """Baseline C(S, J+) = mean(|S & R_j| / |R_j|) over non-empty JDs."""
    if not user_set or not jd_skill_sets:
        return 0.0
    total = 0.0
    for r_j in jd_skill_sets:
        if r_j:
            total += len(user_set & r_j) / len(r_j)
    return total / len(jd_skill_sets)


def _weighted_structural_score(
    user_set: set[str],
    jd_skill_sets: list[set[str]],
    profile: dict[str, Any],
) -> float:
    """Weighted JD coverage + TF-IDF role profile cosine similarity."""
    if not user_set or not jd_skill_sets:
        return 0.0
    weights = profile.get("skill_tfidf") or {}
    if not weights:
        return _average_jd_coverage(user_set, jd_skill_sets)

    # 1. Weighted JD coverage
    w_cov_sum = 0.0
    for r_j in jd_skill_sets:
        denom = sum(weights.get(s, 1.0) for s in r_j)
        if denom > 0:
            num = sum(weights.get(s, 1.0) for s in (user_set & r_j))
            w_cov_sum += num / denom
    w_cov = w_cov_sum / len(jd_skill_sets)

    # 2. Cosine similarity between user skills (weighted by role TF-IDF) and role profile TF-IDF
    dot = sum(weights.get(s, 0.0) ** 2 for s in user_set if s in weights)
    norm_u = math.sqrt(sum(weights.get(s, 0.5) ** 2 for s in user_set))
    norm_p = math.sqrt(sum(v ** 2 for v in weights.values()))
    cosine = (dot / (norm_u * norm_p)) if (norm_u > 0 and norm_p > 0) else 0.0

    return 0.6 * w_cov + 0.4 * cosine


def match_roles_explore(
    raw_user_skills: list[str],
    df: pd.DataFrame,
    profiles: dict[str, dict[str, Any]],
    alias_lookup: dict[str, str],
    *,
    target_seniority: str | None = None,
    location: str | None = None,
    interests: list[str] | None = None,
    min_jds: int = 30,
    top_k: int = 5,
    method: str = "weighted_structural",
    close_threshold: float = 0.03,
) -> dict[str, Any]:
    """Explore mode: rank sufficient roles for user skills with evidence & warnings."""
    if method not in {"baseline_overlap", "weighted_structural"}:
        raise ValueError(f"Unknown matching method: {method}")

    user_skills, unrecognized = canonicalize_user_skills(raw_user_skills, alias_lookup)
    user_set = set(user_skills)
    warnings: list[str] = []
    if not user_set:
        warnings.append("user_skills_not_declared: Người dùng chưa khai báo kỹ năng hợp lệ; coverage mặc định bằng 0.")
    if unrecognized:
        warnings.append(f"unrecognized_skills: {unrecognized}")

    # Filter cohort ONLY if user explicitly requested seniority/location (TC12: never default)
    cohort = df[df["primary_role"] != "unknown"].copy()
    if target_seniority:
        cohort = cohort[cohort["seniority_norm"] == target_seniority.casefold()]
    if location:
        loc_key = location.casefold()
        cohort = cohort[cohort["location_list"].apply(lambda xs: loc_key in [x.casefold() for x in xs])]

    interest_tokens = {i.strip().casefold() for i in (interests or []) if i and i.strip()}

    candidates = []
    insufficient_roles = []

    for rname, prof in sorted(profiles.items()):
        sub = cohort[cohort["primary_role"] == rname]
        pos = sub[sub["extracted_skill_count"] > 0]
        n_total = len(sub)
        n_pos = len(pos)
        if n_pos < min_jds:
            insufficient_roles.append({
                "role_id": prof["role_id"],
                "role_name": rname,
                "n_total": n_total,
                "n_with_skills": n_pos,
                "status": "insufficient_data",
            })
            continue

        jd_sets = [set(xs) for xs in pos["skill_list"]]
        base_cov = _average_jd_coverage(user_set, jd_sets)
        struct_score = _weighted_structural_score(user_set, jd_sets, prof)
        score = base_cov if method == "baseline_overlap" else struct_score

        interest_match = bool(
            interest_tokens
            and (rname.casefold() in interest_tokens or prof["role_family"].casefold() in interest_tokens)
        )

        # Evidence: top matched and missing skills in this role
        demand = prof["skill_demand"]
        matched = [s for s in demand if s in user_set][:8]
        missing = [s for s in demand if s not in user_set][:8]

        candidates.append({
            "role_id": prof["role_id"],
            "role_name": rname,
            "role_family": prof["role_family"],
            "n_total": n_total,
            "n_with_skills": n_pos,
            "score": round(score, 4),
            "baseline_coverage": round(base_cov, 4),
            "weighted_structural_score": round(struct_score, 4),
            "interest_match": interest_match,
            "matched_skills": matched,
            "missing_top_skills": missing,
            "evidence_jd_ids": pos["jd_id"].head(5).tolist(),
        })

    candidates.sort(key=lambda x: (-x["score"], -x["interest_match"], -x["n_with_skills"], x["role_name"]))
    top_candidates = candidates[:top_k]

    if len(top_candidates) >= 2:
        diff = top_candidates[0]["score"] - top_candidates[1]["score"]
        if diff < close_threshold:
            warnings.append(
                f"close_scores: Điểm giữa '{top_candidates[0]['role_name']}' ({top_candidates[0]['score']}) và "
                f"'{top_candidates[1]['role_name']}' ({top_candidates[1]['score']}) chênh lệch nhỏ (< {close_threshold}); "
                "không nên kết luận nghề đứng đầu chắc chắn phù hợp hơn."
            )

    if not top_candidates:
        warnings.append("insufficient_data: Không có nhóm nghề nào đủ dữ liệu trong bộ lọc hiện tại.")

    return {
        "status": "ok" if top_candidates else "insufficient_data",
        "method": method,
        "filters": {"target_seniority": target_seniority, "location": location, "interests": interests or []},
        "user_skills_canonical": user_skills,
        "user_skills_unrecognized": unrecognized,
        "role_candidates": top_candidates,
        "insufficient_roles": insufficient_roles,
        "warnings": warnings,
        "disclaimer": "Điểm so khớp phản ánh mức độ bao phủ kỹ năng được đề cập trong mẫu JD, không phải xác suất trúng tuyển.",
    }
