"""M09: Budget-aware Skill Prioritization / Optimization with strict constraint verification."""
from __future__ import annotations

from typing import Any

import pandas as pd

from .gap import DISCLAIMER, analyze_skill_gap, compute_coverage, filter_cohort


def validate_prerequisites(
    prerequisites: dict[str, list[str]] | None,
) -> tuple[bool, list[str]]:
    """Detect cycles in verified prerequisite DAG (TC10). Returns (is_valid, cycle_nodes)."""
    if not prerequisites:
        return True, []

    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited
    parent_stack: list[str] = []

    def _dfs(node: str) -> list[str] | None:
        state[node] = 1
        parent_stack.append(node)
        for dep in prerequisites.get(node, []):
            dep_state = state.get(dep, 0)
            if dep_state == 1:
                idx = parent_stack.index(dep)
                return parent_stack[idx:] + [dep]
            if dep_state == 0:
                cyc = _dfs(dep)
                if cyc:
                    return cyc
        parent_stack.pop()
        state[node] = 2
        return None

    all_nodes = sorted(set(prerequisites) | {d for deps in prerequisites.values() for d in deps})
    for n in all_nodes:
        if state.get(n, 0) == 0:
            cyc = _dfs(n)
            if cyc:
                return False, cyc
    return True, []


def _prereqs_met(
    skill: str,
    known_or_chosen: set[str],
    prerequisites: dict[str, list[str]],
) -> bool:
    return all(dep in known_or_chosen for dep in prerequisites.get(skill, []))


def _check_violations(
    chosen_order: list[str],
    initial_skills: set[str],
    costs_by_skill: dict[str, float],
    budget_hours: float,
    prerequisites: dict[str, list[str]],
) -> list[str]:
    violations: list[str] = []
    total_cost = sum(costs_by_skill[s] for s in chosen_order)
    if total_cost > budget_hours + 1e-9:
        violations.append(f"budget_exceeded: {total_cost:.2f} > {budget_hours:.2f}")
    seen = set(initial_skills)
    for s in chosen_order:
        for dep in prerequisites.get(s, []):
            if dep not in seen:
                violations.append(f"prerequisite_unmet: {s} requires {dep}")
        seen.add(s)
    return violations


def _solve_frequency_baseline(
    candidates: list[dict[str, Any]],
    initial_skills: set[str],
    jd_sets: list[frozenset[str]],
    cov_before: float,
    budget_hours: float,
    prerequisites: dict[str, list[str]],
) -> dict[str, Any]:
    """Baseline: pick missing skills sorted by JD frequency descending within budget."""
    ordered = sorted(
        candidates,
        key=lambda x: (-x["jd_count"], -x["single_skill_coverage_gain"], x["skill"]),
    )
    remaining_pool = list(ordered)
    chosen: list[dict[str, Any]] = []
    chosen_names: list[str] = []
    known = set(initial_skills)
    rem_budget = float(budget_hours)

    while remaining_pool:
        picked_idx = None
        for idx, item in enumerate(remaining_pool):
            cost = float(item["estimated_hours"])
            if cost <= rem_budget + 1e-9 and _prereqs_met(item["skill"], known, prerequisites):
                picked_idx = idx
                break
        if picked_idx is None:
            break
        item = remaining_pool.pop(picked_idx)
        chosen.append(item)
        chosen_names.append(item["skill"])
        known.add(item["skill"])
        rem_budget -= float(item["estimated_hours"])

    cov_after = compute_coverage(known, jd_sets)
    costs_map = {c["skill"]: float(c["estimated_hours"]) for c in candidates}
    total_hours = sum(float(c["estimated_hours"]) for c in chosen)
    return {
        "method": "frequency_baseline",
        "selected_skills": chosen_names,
        "selected_details": chosen,
        "total_hours": round(total_hours, 2),
        "remaining_hours": round(max(0.0, budget_hours - total_hours), 2),
        "coverage_before": round(cov_before, 6),
        "coverage_after": round(cov_after, 6),
        "coverage_gain": round(cov_after - cov_before, 6),
        "constraint_violations": _check_violations(
            chosen_names, initial_skills, costs_map, budget_hours, prerequisites
        ),
    }


def _solve_greedy_gain_per_cost(
    candidates: list[dict[str, Any]],
    initial_skills: set[str],
    jd_sets: list[frozenset[str]],
    cov_before: float,
    budget_hours: float,
    prerequisites: dict[str, list[str]],
) -> dict[str, Any]:
    """Greedy: iteratively pick feasible skill maximizing marginal_gain / cost."""
    remaining_pool = list(candidates)
    chosen: list[dict[str, Any]] = []
    chosen_names: list[str] = []
    known = set(initial_skills)
    current_cov = cov_before
    rem_budget = float(budget_hours)

    while remaining_pool:
        best_idx = None
        best_ratio = -1.0
        best_gain = -1.0
        best_cov = current_cov

        for idx, item in enumerate(remaining_pool):
            cost = float(item["estimated_hours"])
            if cost > rem_budget + 1e-9:
                continue
            if not _prereqs_met(item["skill"], known, prerequisites):
                continue
            new_cov = compute_coverage(known | {item["skill"]}, jd_sets)
            gain = new_cov - current_cov
            ratio = gain / cost if cost > 0 else 0.0
            if (ratio > best_ratio + 1e-12) or (
                abs(ratio - best_ratio) <= 1e-12 and gain > best_gain + 1e-12
            ):
                best_idx = idx
                best_ratio = ratio
                best_gain = gain
                best_cov = new_cov

        if best_idx is None or best_gain <= 0.0:
            break
        item = remaining_pool.pop(best_idx)
        chosen.append(item)
        chosen_names.append(item["skill"])
        known.add(item["skill"])
        current_cov = best_cov
        rem_budget -= float(item["estimated_hours"])

    cov_after = compute_coverage(known, jd_sets)
    costs_map = {c["skill"]: float(c["estimated_hours"]) for c in candidates}
    total_hours = sum(float(c["estimated_hours"]) for c in chosen)
    return {
        "method": "greedy_gain_per_cost",
        "selected_skills": chosen_names,
        "selected_details": chosen,
        "total_hours": round(total_hours, 2),
        "remaining_hours": round(max(0.0, budget_hours - total_hours), 2),
        "coverage_before": round(cov_before, 6),
        "coverage_after": round(cov_after, 6),
        "coverage_gain": round(cov_after - cov_before, 6),
        "constraint_violations": _check_violations(
            chosen_names, initial_skills, costs_map, budget_hours, prerequisites
        ),
    }


def _solve_exact_knapsack(
    candidates: list[dict[str, Any]],
    initial_skills: set[str],
    jd_sets: list[frozenset[str]],
    cov_before: float,
    budget_hours: float,
    prerequisites: dict[str, list[str]],
    *,
    max_candidates: int = 18,
) -> dict[str, Any]:
    """Exact 0/1 subset optimization on top candidate pool for benchmarking Greedy."""
    if not candidates or budget_hours <= 0:
        return {
            "method": "exact_knapsack",
            "selected_skills": [],
            "selected_details": [],
            "total_hours": 0.0,
            "remaining_hours": round(max(0.0, float(budget_hours)), 2),
            "coverage_before": round(cov_before, 6),
            "coverage_after": round(cov_before, 6),
            "coverage_gain": 0.0,
            "constraint_violations": [],
            "exact_pool_size": 0,
        }

    # Build bounded pool of top candidates by gain/cost and raw gain, pulling in any prerequisites.
    by_name = {c["skill"]: c for c in candidates}
    ranked = sorted(
        candidates,
        key=lambda x: (
            -(x["single_skill_coverage_gain"] / float(x["estimated_hours"])),
            -x["single_skill_coverage_gain"],
            x["skill"],
        ),
    )
    pool_names: list[str] = []
    seen_pool: set[str] = set()

    def _add_with_prereqs(sname: str) -> None:
        if sname in seen_pool or sname not in by_name:
            return
        for dep in prerequisites.get(sname, []):
            if dep not in initial_skills:
                _add_with_prereqs(dep)
        if sname not in seen_pool and len(pool_names) < max_candidates:
            seen_pool.add(sname)
            pool_names.append(sname)

    for item in ranked:
        if len(pool_names) >= max_candidates:
            break
        _add_with_prereqs(item["skill"])

    pool = [by_name[n] for n in pool_names]
    has_prereqs = any(
        dep not in initial_skills
        for item in pool
        for dep in prerequisites.get(item["skill"], [])
    )

    # Fast scaled 0/1 Knapsack DP when there are no unmet prerequisites and budget table is small
    scale = 10
    cap_units = int(round(budget_hours * scale))
    if not has_prereqs and cap_units <= 5000:
        weights = [max(1, int(round(float(it["estimated_hours"]) * scale))) for it in pool]
        values = [float(it["single_skill_coverage_gain"]) for it in pool]
        n = len(pool)
        dp = [0.0] * (cap_units + 1)
        keep = [[False] * (cap_units + 1) for _ in range(n)]
        for i in range(n):
            w, v = weights[i], values[i]
            for cap in range(cap_units, w - 1, -1):
                if dp[cap - w] + v > dp[cap] + 1e-12:
                    dp[cap] = dp[cap - w] + v
                    keep[i][cap] = True

        chosen_indices: list[int] = []
        c = cap_units
        for i in range(n - 1, -1, -1):
            if keep[i][c]:
                chosen_indices.append(i)
                c -= weights[i]
        chosen_indices.reverse()
        chosen = [pool[i] for i in chosen_indices]
    else:
        # Exact branch-and-bound on small pool supporting arbitrary float costs & prerequisites
        pool_sorted = sorted(
            pool,
            key=lambda x: -(x["single_skill_coverage_gain"] / float(x["estimated_hours"])),
        )
        n = len(pool_sorted)
        gains = [float(it["single_skill_coverage_gain"]) for it in pool_sorted]
        costs = [float(it["estimated_hours"]) for it in pool_sorted]
        best_val = 0.0
        best_subset: list[int] = []

        def _upper_bound(idx: int, rem_cap: float, cur_val: float) -> float:
            ub = cur_val
            cap = rem_cap
            for j in range(idx, n):
                if costs[j] <= cap:
                    cap -= costs[j]
                    ub += gains[j]
                else:
                    ub += gains[j] * (cap / costs[j])
                    break
            return ub

        def _bnb(idx: int, rem_cap: float, cur_val: float, chosen_idx: list[int], chosen_set: set[str]) -> None:
            nonlocal best_val, best_subset
            if cur_val > best_val + 1e-12:
                # Verify prerequisite feasibility of subset via topological check
                if all(
                    all(dep in (initial_skills | chosen_set) for dep in prerequisites.get(pool_sorted[i]["skill"], []))
                    for i in chosen_idx
                ):
                    best_val = cur_val
                    best_subset = list(chosen_idx)
            if idx >= n:
                return
            if _upper_bound(idx, rem_cap, cur_val) <= best_val + 1e-12:
                return
            if costs[idx] <= rem_cap + 1e-9:
                chosen_idx.append(idx)
                chosen_set.add(pool_sorted[idx]["skill"])
                _bnb(idx + 1, rem_cap - costs[idx], cur_val + gains[idx], chosen_idx, chosen_set)
                chosen_set.remove(pool_sorted[idx]["skill"])
                chosen_idx.pop()
            _bnb(idx + 1, rem_cap, cur_val, chosen_idx, chosen_set)

        _bnb(0, float(budget_hours), 0.0, [], set())
        chosen_raw = [pool_sorted[i] for i in best_subset]
        # Topologically order chosen items so prerequisites come first
        chosen = []
        placed = set(initial_skills)
        rem = list(chosen_raw)
        while rem:
            progressed = False
            for idx, it in enumerate(rem):
                if _prereqs_met(it["skill"], placed, prerequisites):
                    chosen.append(it)
                    placed.add(it["skill"])
                    rem.pop(idx)
                    progressed = True
                    break
            if not progressed:
                break

    chosen_names = [c["skill"] for c in chosen]
    known_after = set(initial_skills) | set(chosen_names)
    cov_after = compute_coverage(known_after, jd_sets)
    costs_map = {c["skill"]: float(c["estimated_hours"]) for c in candidates}
    total_hours = sum(float(c["estimated_hours"]) for c in chosen)
    return {
        "method": "exact_knapsack",
        "selected_skills": chosen_names,
        "selected_details": chosen,
        "total_hours": round(total_hours, 2),
        "remaining_hours": round(max(0.0, budget_hours - total_hours), 2),
        "coverage_before": round(cov_before, 6),
        "coverage_after": round(cov_after, 6),
        "coverage_gain": round(cov_after - cov_before, 6),
        "constraint_violations": _check_violations(
            chosen_names, initial_skills, costs_map, budget_hours, prerequisites
        ),
        "exact_pool_size": len(pool),
    }


def optimize_learning_plan(
    raw_user_skills: list[str],
    df: pd.DataFrame,
    target_role: str,
    alias_lookup: dict[str, str],
    *,
    learning_costs: dict[str, dict[str, Any]] | None = None,
    budget_hours: float | None = 24.0,
    prerequisites: dict[str, list[str]] | None = None,
    taxonomy: dict[str, Any] | None = None,
    skill_meta: dict[str, dict[str, str]] | None = None,
    target_seniority: str | None = None,
    location: str | None = None,
    min_jds: int = 30,
    allow_exploratory: bool = False,
    mode: str = "budget",
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """M09: Recommend an optimal skill subset under time budget and verified prerequisites."""
    prereqs = prerequisites or {}
    valid_dag, cycle_nodes = validate_prerequisites(prereqs)
    if not valid_dag:
        return {
            "status": "prerequisite_error",
            "error": "prerequisite_cycle_detected",
            "cycle_nodes": cycle_nodes,
            "recommended_skill_set": [],
            "total_hours": 0.0,
            "warnings": [f"Phát hiện chu trình tiên quyết không hợp lệ: {' -> '.join(cycle_nodes)}"],
            "disclaimer": DISCLAIMER,
        }

    gap_res = analyze_skill_gap(
        raw_user_skills,
        df,
        target_role,
        alias_lookup,
        taxonomy=taxonomy,
        skill_meta=skill_meta,
        learning_costs=learning_costs,
        target_seniority=target_seniority,
        location=location,
        min_jds=min_jds,
        allow_exploratory=allow_exploratory,
        meta=meta,
    )

    if gap_res["status"] == "insufficient_data":
        return {
            "status": "insufficient_data",
            "mode": mode,
            "corpus_version": gap_res["corpus_version"],
            "cohort": gap_res["cohort"],
            "budget_hours": budget_hours,
            "recommended_skill_set": [],
            "total_hours": 0.0,
            "coverage_before": None,
            "coverage_after_estimated": None,
            "expected_coverage_gain": None,
            "methods": {},
            "excluded_unknown_cost_skills": [],
            "evidence_jd_ids": [],
            "warnings": gap_res["warnings"],
            "disclaimer": DISCLAIMER,
        }

    warnings = list(gap_res["warnings"])
    cov_before = float(gap_res["coverage"])
    user_set = set(gap_res["user_skills_canonical"])
    missing = gap_res["missing_skills"]

    # TC08: Budget <= 0 -> empty recommendation, cost 0, gain 0
    if budget_hours is not None and float(budget_hours) <= 0.0:
        warnings.append("zero_budget: Ngân sách giờ học <= 0, không đề xuất kỹ năng mới.")
        return {
            "status": gap_res["status"],
            "mode": "budget",
            "corpus_version": gap_res["corpus_version"],
            "cohort": gap_res["cohort"],
            "budget_hours": float(budget_hours),
            "recommended_skill_set": [],
            "recommended_details": [],
            "total_hours": 0.0,
            "coverage_before": cov_before,
            "coverage_after_estimated": cov_before,
            "expected_coverage_gain": 0.0,
            "methods": {},
            "excluded_unknown_cost_skills": [],
            "excluded_over_budget_skills": [],
            "evidence_jd_ids": gap_res["evidence_jd_ids"],
            "warnings": warnings,
            "disclaimer": DISCLAIMER,
        }

    known_cost_skills = [m for m in missing if m["estimated_hours"] is not None and float(m["estimated_hours"]) > 0]
    unknown_cost_skills = [m["skill"] for m in missing if m["estimated_hours"] is None]

    # Fallback to coverage_only mode if budget omitted, mode='coverage_only', or no costs known
    if mode == "coverage_only" or budget_hours is None or not known_cost_skills:
        if budget_hours is not None and not known_cost_skills:
            warnings.append(
                "fallback_coverage_only: Không có kỹ năng thiếu nào có ước lượng giờ học; chuyển sang xếp hạng theo coverage."
            )
        top_cov = sorted(missing, key=lambda x: (-x["single_skill_coverage_gain"], -x["jd_count"], x["skill"]))[:5]
        return {
            "status": gap_res["status"],
            "mode": "coverage_only",
            "corpus_version": gap_res["corpus_version"],
            "cohort": gap_res["cohort"],
            "budget_hours": budget_hours,
            "recommended_skill_set": [m["skill"] for m in top_cov],
            "recommended_details": top_cov,
            "total_hours": None,
            "coverage_before": cov_before,
            "coverage_after_estimated": None,
            "expected_coverage_gain": None,
            "methods": {},
            "excluded_unknown_cost_skills": unknown_cost_skills,
            "excluded_over_budget_skills": [],
            "evidence_jd_ids": gap_res["evidence_jd_ids"],
            "warnings": warnings,
            "disclaimer": DISCLAIMER,
        }

    budget = float(budget_hours)
    eligible_candidates = [m for m in known_cost_skills if float(m["estimated_hours"]) <= budget + 1e-9]
    over_budget_skills = [
        {"skill": m["skill"], "estimated_hours": m["estimated_hours"]}
        for m in known_cost_skills
        if float(m["estimated_hours"]) > budget + 1e-9
    ]

    if unknown_cost_skills:
        warnings.append(
            f"unknown_cost_excluded: {len(unknown_cost_skills)} kỹ năng chưa có ước lượng giờ học bị loại khỏi tối ưu ngân sách (không giả định = 0 giờ)."
        )

    _, _, pos_df = filter_cohort(
        df,
        target_role,
        taxonomy=taxonomy,
        target_seniority=target_seniority,
        location=location,
    )
    jd_sets = pos_df["skill_set"].tolist()

    res_freq = _solve_frequency_baseline(eligible_candidates, user_set, jd_sets, cov_before, budget, prereqs)
    res_greedy = _solve_greedy_gain_per_cost(eligible_candidates, user_set, jd_sets, cov_before, budget, prereqs)
    res_exact = _solve_exact_knapsack(eligible_candidates, user_set, jd_sets, cov_before, budget, prereqs)

    # Primary recommendation uses Exact if it strictly beats Greedy, else Greedy (deterministic)
    primary = res_exact if res_exact["coverage_gain"] > res_greedy["coverage_gain"] + 1e-9 else res_greedy
    evidence_ids: list[str] = []
    seen_evi: set[str] = set()
    for d in primary["selected_details"]:
        for jid in d.get("evidence_jd_ids", []):
            if jid not in seen_evi:
                seen_evi.add(jid)
                evidence_ids.append(jid)
                if len(evidence_ids) >= 8:
                    break
        if len(evidence_ids) >= 8:
            break

    return {
        "status": gap_res["status"],
        "mode": "budget",
        "corpus_version": gap_res["corpus_version"],
        "cohort": gap_res["cohort"],
        "budget_hours": budget,
        "selected_method": primary["method"],
        "recommended_skill_set": primary["selected_skills"],
        "recommended_details": primary["selected_details"],
        "total_hours": primary["total_hours"],
        "remaining_hours": primary["remaining_hours"],
        "coverage_before": cov_before,
        "coverage_after_estimated": primary["coverage_after"],
        "expected_coverage_gain": primary["coverage_gain"],
        "methods": {
            "frequency_baseline": res_freq,
            "greedy_gain_per_cost": res_greedy,
            "exact_knapsack": res_exact,
        },
        "excluded_unknown_cost_skills": unknown_cost_skills,
        "excluded_over_budget_skills": over_budget_skills,
        "evidence_jd_ids": evidence_ids or gap_res["evidence_jd_ids"],
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }
