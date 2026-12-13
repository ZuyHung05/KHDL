"""Person 4 Task 3 — What-if Simulation & Explainability (M10).

Computes coverage before/after adding skills to a user's set for a target role/family,
reporting the marginal gain per added skill and the change in coverage on the same JDs
(cohort J+ fixed). The simulator is deliberately deterministic and side-effect free:

  * adding an already-declared skill yields gain == 0 (TC07, no fake growth);
  * adding a skill the cohort never demands yields gain == 0 (no invented coverage);
  * adding an empty set is a no-op; gain is never negative (coverage is a set-union).
"""
from __future__ import annotations

from typing import Any

from ..mining.loader import canonicalize_user_skills
from .gap import select_cohort


def _average_jd_coverage(user_set: set[str], jd_skill_sets: list[set[str]]) -> float:
    if not user_set or not jd_skill_sets:
        return 0.0
    total = 0.0
    for r_j in jd_skill_sets:
        if r_j:
            total += len(user_set & r_j) / len(r_j)
    return total / len(jd_skill_sets)


def simulate_whatif(
    raw_user_skills: list[str],
    skills_to_add: list[str],
    target_label: str,
    df,
    alias_lookup: dict[str, str],
    taxonomy: dict[str, Any],
    *,
    target_kind: str = "role",
    min_jds: int = 30,
) -> dict[str, Any]:
    """Coverage before/after adding `skills_to_add` to the user set for a target."""
    user_skills, unrecognized_user = canonicalize_user_skills(raw_user_skills, alias_lookup)
    to_add, unrecognized_add = canonicalize_user_skills(skills_to_add, alias_lookup)
    all_unrecognized = list(dict.fromkeys(unrecognized_user + unrecognized_add))

    user_set = set(user_skills)
    add_set = set(to_add)
    cohort = select_cohort(df, target_label, taxonomy, target_kind=target_kind)
    jd_sets = [set(xs) for xs in cohort["skill_list"]]
    n_total = _n_total(df, target_label, taxonomy, target_kind)
    n_pos = len(jd_sets)
    sufficient = n_pos >= min_jds

    warnings: list[str] = []
    if not user_set:
        warnings.append("user_skills_not_declared: Người dùng chưa khai báo kỹ năng; coverage trước gần bằng 0 và mọi gain mô phỏng chỉ là mức tăng theo chỉ số, không phải năng lực thật.")
    if unrecognized_add:
        warnings.append(f"unrecognized_skills_to_add: {unrecognized_add} (bị bỏ qua, không nằm trong từ điển).")

    before = _average_jd_coverage(user_set, jd_sets)
    new_set = user_set | add_set
    after = _average_jd_coverage(new_set, jd_sets)

    demand_set = _demand_set(df, target_label, taxonomy, target_kind)
    already_declared = sorted(s for s in to_add if s in user_set)
    not_demanded = sorted(s for s in to_add if s not in demand_set)
    actually_gained = sorted(add_set - user_set)

    per_skill = []
    for s in sorted(add_set):
        if s in user_set:
            gain = 0.0  # TC07
            reason = "already_declared: kỹ năng đã nằm trong bộ hiện tại; coverage không đổi."
        else:
            single = user_set | {s}
            cov_single = _average_jd_coverage(single, jd_sets)
            gain = cov_single - before
            reason = "demanded_by_cohort" if s in demand_set else "not_demanded_by_cohort"
        per_skill.append({
            "skill": s,
            "gain": round(max(gain, 0.0), 4),
            "reason": reason,
        })

    total_gain = after - before

    result = {
        "target": target_label,
        "target_kind": target_kind,
        "data_status": "sufficient" if sufficient else "insufficient_data",
        "basis": {
            "n_total": n_total,
            "n_with_skills": n_pos,
            "missing_skill_jds": n_total - n_pos,
            "missing_skill_pct": round((n_total - n_pos) / max(n_total, 1) * 100.0, 2),
        },
        "skills_declared": user_skills,
        "skills_to_add": to_add,
        "skills_to_add_unrecognized": unrecognized_add,
        "coverage_before": round(before, 4),
        "coverage_after": round(after, 4),
        "marginal_gain": round(max(total_gain, 0.0), 4),
        "already_declared": already_declared,
        "not_demanded_by_cohort": not_demanded,
        "per_skill": per_skill,
        "changed_decisions": {
            "score_direction": "improves" if total_gain > 1e-9 else "unchanged",
            "detail": "What-if chỉ thay đổi coverage trong cùng cohort; thứ hạng gia đình/role có thể thay đổi nhưng chưa được mô hình hoá ở mô-đun này.",
        },
        "warnings": list(dict.fromkeys(warnings)),
        "disclaimer": "coverage_before/after là độ bao phủ các kỹ năng tự khai báo lên yêu cầu trong mẫu JD (|J+|), không phải năng lực đã kiểm chứng và không phải xác suất trúng tuyển; gain chỉ có hiệu lực trong top_k cũng như hạng mục coverage đã định nghĩa.",
    }
    return result


def _n_total(df, target_label: str, taxonomy: dict[str, Any], target_kind: str) -> int:
    if target_kind == "family":
        members = _family_role_names(taxonomy, target_label)
        return int(len(df[(df["primary_role"].isin(members)) & (df["primary_role"] != "unknown")]))
    return int((df["primary_role"] == target_label).sum())


def _demand_set(df, target_label: str, taxonomy: dict[str, Any], target_kind: str) -> set[str]:
    cohort = select_cohort(df, target_label, taxonomy, target_kind=target_kind)
    s: set[str] = set()
    for xs in cohort["skill_list"]:
        s.update(set(xs))
    return s


def _family_role_names(taxonomy: dict[str, Any], family: str) -> set[str]:
    return {rp["role_name"] for rp in taxonomy.get("roles_by_name", {}).values() if rp["role_family"] == family}
