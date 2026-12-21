"""Budget-aware Skill Prioritization (M09 · H3).

Chooses a *set* of skills to learn under an hour budget B so that the coverage
C(S, J+) of the target cohort rises the most:

    max_{A' ⊆ A}  C(S ∪ A', J+) − C(S, J+)   s.t.  Σ_{s ∈ A'} c(s) ≤ B

With the MVP coverage C(S, J+) = mean_j |S ∩ R_j| / |R_j| the objective is *additive*
over skills: adding s ∉ S raises coverage by exactly

    g(s) = (1 / |J+|) · Σ_{j : s ∈ R_j} 1 / |R_j|

independent of the other skills chosen. The problem is therefore a 0/1 knapsack, so
the exact optimum is computable by dynamic programming over integer hours — no
heuristics needed for the benchmark. Three methods are compared at the same budget:

* ``frequency``  — baseline: walk skills by demand (share of JDs mentioning it), take
  each one that still fits;
* ``greedy``     — gain / cost ratio, take each one that still fits;
* ``exact``      — 0/1 knapsack DP (optimal for the additive objective).

Guarantees (spec M09 / TC08 / TC09 / TC10):

* no plan ever exceeds the budget; budget = 0 → empty plan, cost 0;
* a skill without a cost estimate is ``unknown_cost``: it is excluded and listed,
  never treated as 0 hours; with no budget the module runs ``coverage_only``;
* no prerequisite data is verified, so no learning order is produced (the plan is
  a set, and the response says so).

Every recommendation is validated on JDs *not* used to pick it: the cohort is split
by ``duplicate_cluster_id`` (so copies of one JD never straddle the split), skills are
chosen on the train part and the coverage gain is measured on the held-out part.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from ..mining.loader import ROOT, canonicalize_user_skills
from .gap import select_cohort

DEFAULT_COSTS = ROOT / "configs/skills/learning_hours.v2.json"          # median course durations
TEAM_COSTS_V1 = ROOT / "configs/skills/learning_cost_assumptions.v1.json"  # former team estimate, kept for comparison
METHODS = ("frequency", "greedy", "exact")
MAX_BUDGET_HOURS = 2000
_SCALE = 10**9  # integer gains for deterministic DP tie-breaking


# --------------------------------------------------------------------------- #
# Inputs: cost assumptions and per-skill gains
# --------------------------------------------------------------------------- #
def load_cost_assumptions(path: Path = DEFAULT_COSTS) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {
        "version": data.get("cost_version", "unknown"),
        "status": data.get("status", "assumption_unverified"),
        "by_category": {k: int(v) for k, v in (data.get("by_category") or {}).items()},
        "by_skill": {k: int(v) for k, v in (data.get("by_skill") or {}).items()},
        "origin": "course" if data.get("source") else "assumption",
        "skill_source": data.get("skill_source") or {},
    }


def _n_courses(skill: str, sources: dict[str, str], assumptions: dict[str, Any]) -> int | None:
    """How many courses the hours of this skill rest on (None: category median or user value)."""
    if sources.get(skill) != "course:skill":
        return None
    return (assumptions.get("skill_source") or {}).get(skill, {}).get("n_courses")


def resolve_costs(
    skills: list[str],
    skill_meta: dict[str, dict[str, Any]],
    assumptions: dict[str, Any],
    overrides: dict[str, int] | None = None,
) -> tuple[dict[str, int], dict[str, str], list[str]]:
    """Hours per skill + where each number came from; unknown costs are returned apart."""
    overrides = overrides or {}
    costs: dict[str, int] = {}
    sources: dict[str, str] = {}
    unknown: list[str] = []
    origin = assumptions.get("origin", "assumption")
    for s in skills:
        if s in overrides:
            costs[s], sources[s] = int(overrides[s]), "user"
        elif s in assumptions["by_skill"]:
            costs[s], sources[s] = assumptions["by_skill"][s], f"{origin}:skill"
        else:
            cat = (skill_meta.get(s) or {}).get("category")
            if cat in assumptions["by_category"]:
                costs[s], sources[s] = assumptions["by_category"][cat], f"{origin}:category:{cat}"
            else:
                unknown.append(s)
    # a non-positive cost would let the optimizer take the skill "for free"
    for s in [s for s, c in costs.items() if c <= 0]:
        costs.pop(s)
        sources.pop(s)
        unknown.append(s)
    return costs, sources, sorted(unknown)


def skill_gains(user_set: set[str], jd_sets: list[set[str]]) -> dict[str, float]:
    """Exact marginal coverage gain g(s) for every skill s ∉ S demanded in the cohort."""
    n = len(jd_sets)
    if n == 0:
        return {}
    acc: Counter[str] = Counter()
    for r in jd_sets:
        if not r:
            continue
        w = 1.0 / len(r)
        for s in r:
            if s not in user_set:
                acc[s] += w
    return {s: v / n for s, v in acc.items()}


def skill_demand(jd_sets: list[set[str]]) -> dict[str, float]:
    n = len(jd_sets)
    cnt: Counter[str] = Counter()
    for r in jd_sets:
        cnt.update(r)
    return {s: c / n for s, c in cnt.items()} if n else {}


def coverage(user_set: set[str], jd_sets: list[set[str]]) -> float:
    if not user_set or not jd_sets:
        return 0.0
    return sum(len(user_set & r) / len(r) for r in jd_sets if r) / len(jd_sets)


# --------------------------------------------------------------------------- #
# Selection methods (all deterministic, all budget-feasible)
# --------------------------------------------------------------------------- #
def _fill_in_order(order: list[str], costs: dict[str, int], budget: int) -> list[str]:
    chosen, spent = [], 0
    for s in order:
        if spent + costs[s] <= budget:
            chosen.append(s)
            spent += costs[s]
    return chosen


def select_frequency(cands: list[str], demand: dict[str, float], costs: dict[str, int], budget: int) -> list[str]:
    order = sorted(cands, key=lambda s: (-demand.get(s, 0.0), costs[s], s))
    return _fill_in_order(order, costs, budget)


def select_greedy(cands: list[str], gains: dict[str, float], costs: dict[str, int], budget: int) -> list[str]:
    order = sorted(cands, key=lambda s: (-gains.get(s, 0.0) / costs[s], costs[s], s))
    return _fill_in_order(order, costs, budget)


def select_exact(cands: list[str], gains: dict[str, float], costs: dict[str, int], budget: int) -> list[str]:
    """0/1 knapsack DP over integer hours. Ties prefer the cheaper plan."""
    items = sorted(s for s in cands if costs[s] <= budget and gains.get(s, 0.0) > 0)
    if budget <= 0 or not items:
        return []
    vals = [round(gains[s] * _SCALE) for s in items]
    best = [0] * (budget + 1)
    take = [[False] * (budget + 1) for _ in items]
    for i, s in enumerate(items):
        c, v = costs[s], vals[i]
        for b in range(budget, c - 1, -1):
            if best[b - c] + v > best[b]:
                best[b] = best[b - c] + v
                take[i][b] = True
    # smallest budget reaching the optimum value -> cheapest optimal plan
    top = max(best)
    b = next(x for x in range(budget + 1) if best[x] == top)
    chosen = []
    for i in range(len(items) - 1, -1, -1):
        if take[i][b]:
            chosen.append(items[i])
            b -= costs[items[i]]
    return sorted(chosen)


def run_method(method: str, cands, gains, demand, costs, budget) -> list[str]:
    if method == "frequency":
        return select_frequency(cands, demand, costs, budget)
    if method == "greedy":
        return select_greedy(cands, gains, costs, budget)
    if method == "exact":
        return select_exact(cands, gains, costs, budget)
    raise ValueError(f"unknown method: {method}")


# --------------------------------------------------------------------------- #
# Held-out split (by duplicate cluster, seeded, stable across runs)
# --------------------------------------------------------------------------- #
def split_cohort(cohort: pd.DataFrame, *, test_frac: float = 0.3, seed: int = 13) -> tuple[pd.DataFrame, pd.DataFrame]:
    key_col = "duplicate_cluster_id" if "duplicate_cluster_id" in cohort.columns else "jd_id"
    keys = cohort[key_col].fillna(cohort["jd_id"]).astype(str)

    def bucket(k: str) -> float:
        h = hashlib.sha256(f"{seed}:{k}".encode()).hexdigest()
        return int(h[:8], 16) / 0xFFFFFFFF

    is_test = keys.map(bucket) < test_frac
    return cohort[~is_test], cohort[is_test]


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def plan_learning(
    raw_user_skills: list[str],
    target_label: str,
    df: pd.DataFrame,
    alias_lookup: dict[str, str],
    taxonomy: dict[str, Any],
    skill_meta: dict[str, dict[str, Any]],
    *,
    budget_hours: int | None,
    target_kind: str = "role",
    cost_overrides: dict[str, int] | None = None,
    assumptions: dict[str, Any] | None = None,
    min_jds: int = 30,
    test_frac: float = 0.3,
    seed: int = 13,
    max_alternatives: int = 15,
) -> dict[str, Any]:
    """Recommend a skill set within ``budget_hours`` and validate it on held-out JDs."""
    assumptions = assumptions or load_cost_assumptions()
    user_skills, unrecognized = canonicalize_user_skills(raw_user_skills, alias_lookup)
    user_set = set(user_skills)
    overrides_canon: dict[str, int] = {}
    for raw, hours in (cost_overrides or {}).items():
        canon, _ = canonicalize_user_skills([raw], alias_lookup)
        if canon:
            overrides_canon[canon[0]] = int(hours)

    cohort = select_cohort(df, target_label, taxonomy, target_kind=target_kind)
    jd_sets = [set(xs) for xs in cohort["skill_list"]]
    n_pos = len(jd_sets)
    sufficient = n_pos >= min_jds

    warnings: list[str] = []
    if unrecognized:
        warnings.append(f"unrecognized_skills: {unrecognized}")
    if not user_set:
        warnings.append("user_skills_not_declared: chưa khai báo kỹ năng; kế hoạch tính từ coverage 0.")
    warnings.append("no_verified_prerequisites: chưa có quan hệ tiên quyết được kiểm chứng nên kết quả là một TẬP kỹ năng, không phải thứ tự học.")
    if assumptions.get("status") != "verified":
        warnings.append(f"cost_is_estimate: số giờ lấy từ {assumptions.get('version')} ({assumptions.get('status')}); có thể ghi đè từng kỹ năng.")

    base = {
        "target": target_label,
        "target_kind": target_kind,
        "data_status": "sufficient" if sufficient else "insufficient_data",
        "basis": {"n_with_skills": n_pos},
        "user_skills": user_skills,
        "user_skills_unrecognized": unrecognized,
        "budget_hours": budget_hours,
        "cost_version": assumptions.get("version"),
        "method_version": "m09.v1",
        "disclaimer": "Mức tăng là coverage theo chỉ số đã định nghĩa trên mẫu JD, không phải năng lực đã kiểm chứng hay xác suất trúng tuyển. Số giờ là thời lượng khóa học điển hình, không phải thời gian để thành thạo.",
    }
    if not sufficient:
        warnings.append(f"insufficient_data: cohort chỉ có {n_pos} JD có kỹ năng (< {min_jds}); không đưa ra kế hoạch.")
        return {**base, "status": "insufficient_data", "mode": None, "plan": None,
                "methods": {}, "candidates": [], "unknown_cost_skills": [], "warnings": warnings}

    gains = skill_gains(user_set, jd_sets)
    demand = skill_demand(jd_sets)
    candidates = sorted(gains)
    costs, cost_src, unknown_cost = resolve_costs(candidates, skill_meta, assumptions, overrides_canon)
    if unknown_cost:
        warnings.append(f"unknown_cost: {len(unknown_cost)} kỹ năng chưa có ước lượng giờ nên không đưa vào tối ưu (không coi là 0 giờ).")
    priced = [s for s in candidates if s in costs]
    cov_before = coverage(user_set, jd_sets)

    cand_rows = sorted(
        ({"skill": s, "gain": round(gains[s], 4), "demand": round(demand.get(s, 0.0), 4),
          "hours": costs.get(s), "cost_source": cost_src.get(s, "unknown"), "n_courses": _n_courses(s, cost_src, assumptions),
          "gain_per_10h": round(gains[s] / costs[s] * 10, 4) if s in costs else None}
         for s in candidates),
        key=lambda r: -r["gain"],
    )[:max_alternatives]

    # coverage_only: no budget given -> rank by gain, no set selection
    if budget_hours is None:
        return {**base, "status": "ok", "mode": "coverage_only", "plan": None, "methods": {},
                "coverage_before": round(cov_before, 4), "candidates": cand_rows,
                "unknown_cost_skills": unknown_cost, "warnings": warnings}

    budget = int(budget_hours)

    # Recommendation: exact optimum on the whole cohort.
    chosen = run_method("exact", priced, gains, demand, costs, budget)
    cov_after = coverage(user_set | set(chosen), jd_sets)
    plan = {
        "method": "exact",
        "skills": [{"skill": s, "hours": costs[s], "gain": round(gains[s], 4),
                    "cost_source": cost_src[s], "n_courses": _n_courses(s, cost_src, assumptions),
                    "evidence_jd_ids": _evidence(cohort, s)} for s in
                   sorted(chosen, key=lambda s: -gains[s])],
        "total_hours": sum(costs[s] for s in chosen),
        "coverage_before": round(cov_before, 4),
        "coverage_after": round(cov_after, 4),
        "gain": round(cov_after - cov_before, 4),
    }

    # Validation: choose on train JDs, measure on held-out JDs, for every method.
    train, test = split_cohort(cohort, test_frac=test_frac, seed=seed)
    tr_sets = [set(xs) for xs in train["skill_list"]]
    te_sets = [set(xs) for xs in test["skill_list"]]
    tr_gains, tr_demand = skill_gains(user_set, tr_sets), skill_demand(tr_sets)
    tr_cands = [s for s in priced if s in tr_gains]
    te_before = coverage(user_set, te_sets)
    methods: dict[str, Any] = {}
    for m in METHODS:
        picked = run_method(m, tr_cands, tr_gains, tr_demand, costs, budget)
        hours = sum(costs[s] for s in picked)
        methods[m] = {
            "skills": picked,
            "total_hours": hours,
            "within_budget": hours <= budget,
            "train_gain": round(coverage(user_set | set(picked), tr_sets) - coverage(user_set, tr_sets), 4),
            "heldout_gain": round(coverage(user_set | set(picked), te_sets) - te_before, 4),
        }

    return {
        **base,
        "status": "ok",
        "mode": "budget",
        "plan": plan,
        "validation": {"split_by": "duplicate_cluster_id", "seed": seed, "test_frac": test_frac,
                       "n_train": len(tr_sets), "n_heldout": len(te_sets)},
        "methods": methods,
        "candidates": cand_rows,
        "unknown_cost_skills": unknown_cost,
        "warnings": warnings,
    }


def _evidence(cohort: pd.DataFrame, skill: str, k: int = 3) -> list[str]:
    hit = cohort[cohort["skill_list"].apply(lambda xs: skill in xs)]
    return hit["jd_id"].head(k).tolist()
