"""H3 Experiment: Budget-aware Skill Optimization vs Frequency Baseline on held-out JDs."""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import wilcoxon

from .data_loader import split_train_test_by_cluster
from .gap import compute_coverage, filter_cohort
from .optimizer import optimize_learning_plan


def _bootstrap_ci(values: list[float], n_boot: int = 500, seed: int = 4930) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    rng = np.random.default_rng(seed)
    arr = np.array(values, dtype=float)
    means = [float(np.mean(rng.choice(arr, size=len(arr), replace=True))) for _ in range(n_boot)]
    return round(float(np.percentile(means, 2.5)), 6), round(float(np.percentile(means, 97.5)), 6)


def generate_benchmark_profiles(
    train_df: pd.DataFrame,
    *,
    min_train_jds: int = 30,
    min_test_jds: int = 20,
    test_df: pd.DataFrame | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministically construct diverse starter student profiles per eligible role from train JDs."""
    profiles: list[dict[str, Any]] = []
    role_audit: list[dict[str, Any]] = []

    known_roles = sorted(r for r in train_df["primary_role"].dropna().unique() if r != "unknown")
    for role in known_roles:
        tr_pos = train_df[(train_df["primary_role"] == role) & (train_df["extracted_skill_count"] > 0)]
        te_pos = (
            test_df[(test_df["primary_role"] == role) & (test_df["extracted_skill_count"] > 0)]
            if test_df is not None
            else tr_pos
        )
        n_tr = len(tr_pos)
        n_te = len(te_pos)
        eligible = n_tr >= min_train_jds and n_te >= min_test_jds
        role_audit.append({
            "role": role,
            "train_jds_with_skills": n_tr,
            "test_jds_with_skills": n_te,
            "status": "eligible" if eligible else "excluded_insufficient_split_sample",
        })
        if not eligible:
            continue

        cnt: Counter[str] = Counter()
        for sks in tr_pos["skill_list"]:
            cnt.update(set(sks))
        top = [s for s, _ in cnt.most_common(12)]

        # 5 deterministic student starter archetypes per role (using train frequencies only)
        archetypes = [
            ("empty_starter", []),
            ("core_1", top[:1]),
            ("core_2", top[:2]),
            ("alt_pair_a", [top[i] for i in (1, 3) if i < len(top)]),
            ("alt_pair_b", [top[i] for i in (2, 4, 5) if i < len(top)]),
        ]
        for arch_name, skills in archetypes:
            profiles.append({
                "profile_id": f"{role}::{arch_name}",
                "target_role": role,
                "archetype": arch_name,
                "skills": skills,
            })
    return profiles, role_audit


def _evaluate_suite(
    profiles: list[dict[str, Any]],
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    alias_lookup: dict[str, str],
    learning_costs: dict[str, dict[str, Any]],
    *,
    budgets: tuple[float, ...] = (12.0, 24.0, 40.0),
    min_train_jds: int = 30,
    taxonomy: dict[str, Any] | None = None,
    skill_meta: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Run all 3 M09 strategies on train_df and measure true coverage gain on held-out test_df."""
    rows: list[dict[str, Any]] = []
    # Cache test JD skill sets per role
    test_sets_by_role: dict[str, list[frozenset[str]]] = {}
    for prof in profiles:
        role = prof["target_role"]
        if role not in test_sets_by_role:
            _, _, te_pos = filter_cohort(test_df, role, taxonomy=taxonomy)
            test_sets_by_role[role] = te_pos["skill_set"].tolist()

    for prof in profiles:
        role = prof["target_role"]
        te_sets = test_sets_by_role[role]
        if not te_sets:
            continue
        base_skills = prof["skills"]
        cov_test_before = compute_coverage(base_skills, te_sets)

        for budget in budgets:
            plan = optimize_learning_plan(
                base_skills,
                train_df,
                role,
                alias_lookup,
                learning_costs=learning_costs,
                budget_hours=budget,
                taxonomy=taxonomy,
                skill_meta=skill_meta,
                min_jds=min_train_jds,
            )
            if plan["status"] != "ok" or plan["mode"] != "budget":
                continue

            rec_base = set(plan["cohort"]["count_eligible"] and base_skills or [])
            base_set = set(base_skills)
            methods = plan["methods"]
            entry: dict[str, Any] = {
                "profile_id": prof["profile_id"],
                "target_role": role,
                "archetype": prof["archetype"],
                "budget_hours": budget,
                "n_train_jds": plan["cohort"]["count_eligible"],
                "n_test_jds": len(te_sets),
                "test_coverage_before": round(cov_test_before, 6),
            }
            for mname in ("frequency_baseline", "greedy_gain_per_cost", "exact_knapsack"):
                mres = methods[mname]
                chosen = mres["selected_skills"]
                cov_test_after = compute_coverage(base_set | set(chosen), te_sets)
                test_gain = cov_test_after - cov_test_before
                entry[f"{mname}_skills"] = "; ".join(chosen)
                entry[f"{mname}_hours"] = mres["total_hours"]
                entry[f"{mname}_train_gain"] = mres["coverage_gain"]
                entry[f"{mname}_test_gain"] = round(test_gain, 6)
                entry[f"{mname}_violations"] = len(mres["constraint_violations"])
            entry["greedy_minus_freq_test"] = round(
                entry["greedy_gain_per_cost_test_gain"] - entry["frequency_baseline_test_gain"], 6
            )
            entry["exact_minus_freq_test"] = round(
                entry["exact_knapsack_test_gain"] - entry["frequency_baseline_test_gain"], 6
            )
            entry["exact_minus_greedy_test"] = round(
                entry["exact_knapsack_test_gain"] - entry["greedy_gain_per_cost_test_gain"], 6
            )
            rows.append(entry)
    return rows


def _summarize_comparisons(rows: list[dict[str, Any]], *, seed: int = 4930) -> dict[str, Any]:
    if not rows:
        return {"n_trials": 0, "supported": None}

    df = pd.DataFrame(rows)

    def _pair_stats(col_a: str, col_b: str) -> dict[str, Any]:
        diffs = (df[col_a] - df[col_b]).tolist()
        wins = sum(1 for d in diffs if d > 1e-9)
        ties = sum(1 for d in diffs if abs(d) <= 1e-9)
        losses = sum(1 for d in diffs if d < -1e-9)
        ci_low, ci_high = _bootstrap_ci(diffs, seed=seed)
        non_zero = [d for d in diffs if abs(d) > 1e-9]
        if len(non_zero) >= 5:
            _, p_val = wilcoxon(non_zero, alternative="two-sided")
            p_val = float(p_val)
        else:
            p_val = None
        return {
            "mean_diff": round(float(np.mean(diffs)), 6),
            "ci_95": [ci_low, ci_high],
            "wilcoxon_p_value": round(p_val, 8) if p_val is not None and not math.isnan(p_val) else None,
            "wins": wins,
            "ties": ties,
            "losses": losses,
        }

    by_budget = []
    for b, g in df.groupby("budget_hours", sort=True):
        by_budget.append({
            "budget_hours": float(b),
            "n_trials": len(g),
            "frequency_mean_test_gain": round(float(g["frequency_baseline_test_gain"].mean()), 6),
            "greedy_mean_test_gain": round(float(g["greedy_gain_per_cost_test_gain"].mean()), 6),
            "exact_mean_test_gain": round(float(g["exact_knapsack_test_gain"].mean()), 6),
            "greedy_vs_freq_diff": round(float(g["greedy_minus_freq_test"].mean()), 6),
            "exact_vs_freq_diff": round(float(g["exact_minus_freq_test"].mean()), 6),
        })

    by_role = []
    for role, g in df.groupby("target_role", sort=True):
        by_role.append({
            "target_role": role,
            "n_trials": len(g),
            "frequency_mean_test_gain": round(float(g["frequency_baseline_test_gain"].mean()), 6),
            "greedy_mean_test_gain": round(float(g["greedy_gain_per_cost_test_gain"].mean()), 6),
            "exact_mean_test_gain": round(float(g["exact_knapsack_test_gain"].mean()), 6),
        })

    greedy_vs_freq = _pair_stats("greedy_gain_per_cost_test_gain", "frequency_baseline_test_gain")
    exact_vs_freq = _pair_stats("exact_knapsack_test_gain", "frequency_baseline_test_gain")
    exact_vs_greedy = _pair_stats("exact_knapsack_test_gain", "greedy_gain_per_cost_test_gain")

    total_violations = int(
        df["frequency_baseline_violations"].sum()
        + df["greedy_gain_per_cost_violations"].sum()
        + df["exact_knapsack_violations"].sum()
    )

    p_g = greedy_vs_freq["wilcoxon_p_value"]
    p_e = exact_vs_freq["wilcoxon_p_value"]
    greedy_sig = bool(
        greedy_vs_freq["mean_diff"] > 0
        and greedy_vs_freq["ci_95"][0] > 0
        and (p_g is None or p_g < 0.05)
        and total_violations == 0
    )
    exact_sig = bool(
        exact_vs_freq["mean_diff"] > 0
        and exact_vs_freq["ci_95"][0] > 0
        and (p_e is None or p_e < 0.05)
        and total_violations == 0
    )

    return {
        "n_trials": len(df),
        "total_constraint_violations": total_violations,
        "overall_mean_test_gain": {
            "frequency_baseline": round(float(df["frequency_baseline_test_gain"].mean()), 6),
            "greedy_gain_per_cost": round(float(df["greedy_gain_per_cost_test_gain"].mean()), 6),
            "exact_knapsack": round(float(df["exact_knapsack_test_gain"].mean()), 6),
        },
        "greedy_vs_frequency": greedy_vs_freq,
        "exact_vs_frequency": exact_vs_freq,
        "exact_vs_greedy": exact_vs_greedy,
        "by_budget": by_budget,
        "by_role": by_role,
        "greedy_supported": greedy_sig,
        "exact_supported": exact_sig,
        "supported": exact_sig,
    }


def run_h3_experiment(
    df: pd.DataFrame,
    alias_lookup: dict[str, str],
    learning_costs: dict[str, dict[str, Any]],
    *,
    taxonomy: dict[str, Any] | None = None,
    skill_meta: dict[str, dict[str, str]] | None = None,
    budgets: tuple[float, ...] = (12.0, 24.0, 40.0),
    test_ratio: float = 0.2,
    min_train_jds: int = 30,
    min_test_jds: int = 20,
    seed: int = 4930,
) -> dict[str, Any]:
    """Run full leak-free H3 evaluation plus technical-only and cost-perturbation ablations."""
    train_df, test_df = split_train_test_by_cluster(df, test_ratio=test_ratio, seed=seed)
    train_clusters = set(train_df["duplicate_cluster_id"])
    test_clusters = set(test_df["duplicate_cluster_id"])
    cluster_overlap = len(train_clusters & test_clusters)

    profiles, role_audit = generate_benchmark_profiles(
        train_df,
        test_df=test_df,
        min_train_jds=min_train_jds,
        min_test_jds=min_test_jds,
    )

    main_rows = _evaluate_suite(
        profiles,
        train_df,
        test_df,
        alias_lookup,
        learning_costs,
        budgets=budgets,
        min_train_jds=min_train_jds,
        taxonomy=taxonomy,
        skill_meta=skill_meta,
    )
    main_summary = _summarize_comparisons(main_rows, seed=seed)

    # Ablation 1: Technical skills only (excluding Agile/Scrum/Kanban/Jira/Confluence)
    non_tech = {"Agile", "Scrum", "Kanban", "Jira", "Confluence"}
    tech_costs = {k: v for k, v in learning_costs.items() if k not in non_tech}
    tech_rows = _evaluate_suite(
        profiles,
        train_df,
        test_df,
        alias_lookup,
        tech_costs,
        budgets=budgets,
        min_train_jds=min_train_jds,
        taxonomy=taxonomy,
        skill_meta=skill_meta,
    )
    tech_summary = _summarize_comparisons(tech_rows, seed=seed)

    # Ablation 2: Cost sensitivity (+-25% deterministic perturbation)
    rng = np.random.default_rng(seed + 7)
    perturbed_costs = {
        k: {**v, "hours": round(max(1.0, float(v["hours"]) * float(rng.uniform(0.75, 1.25))), 1)}
        for k, v in learning_costs.items()
    }
    sens_rows = _evaluate_suite(
        profiles,
        train_df,
        test_df,
        alias_lookup,
        perturbed_costs,
        budgets=budgets,
        min_train_jds=min_train_jds,
        taxonomy=taxonomy,
        skill_meta=skill_meta,
    )
    sens_summary = _summarize_comparisons(sens_rows, seed=seed)

    return {
        "hypothesis": "H3",
        "question": "Lựa chọn kỹ năng theo gain/cost và tối ưu knapsack có tăng held-out coverage cao hơn baseline tần suất trong cùng ngân sách giờ không?",
        "split_info": {
            "seed": seed,
            "test_ratio": test_ratio,
            "train_jds": len(train_df),
            "test_jds": len(test_df),
            "cluster_overlap_leakage": cluster_overlap,
        },
        "role_audit": role_audit,
        "n_profiles": len(profiles),
        "budgets": list(budgets),
        "main_results": main_summary,
        "ablations": {
            "technical_skills_only": tech_summary,
            "cost_perturbation_25pct": sens_summary,
        },
        "trials_df": pd.DataFrame(main_rows),
    }


def plot_h3_results(h3_res: dict[str, Any], out_dir: Path) -> list[Path]:
    """Generate comparison figures for H3 by budget and by role."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    by_budget = h3_res.get("main_results", {}).get("by_budget", [])
    if by_budget:
        budgets = [f"{int(r['budget_hours'])}h" for r in by_budget]
        f_vals = [r["frequency_mean_test_gain"] * 100.0 for r in by_budget]
        g_vals = [r["greedy_mean_test_gain"] * 100.0 for r in by_budget]
        e_vals = [r["exact_mean_test_gain"] * 100.0 for r in by_budget]

        x = np.arange(len(budgets))
        w = 0.26
        fig, ax = plt.subplots(figsize=(8.8, 4.6))
        b1 = ax.bar(x - w, f_vals, w, label="Baseline (Frequency)", color="#94a3b8")
        b2 = ax.bar(x, g_vals, w, label="Greedy (Gain / Hour)", color="#159f80")
        b3 = ax.bar(x + w, e_vals, w, label="Exact Knapsack", color="#2563eb")
        ax.bar_label(b1, fmt="%.2f%%", padding=3, fontsize=8)
        ax.bar_label(b2, fmt="%.2f%%", padding=3, fontsize=8)
        ax.bar_label(b3, fmt="%.2f%%", padding=3, fontsize=8)
        ax.set_xticks(x, budgets)
        ax.set_ylabel("Mức tăng Coverage trên Held-out Test (điểm %)")
        ax.set_title("H3: So sánh mức tăng Coverage trên tập Test theo ngân sách giờ học")
        ax.legend(loc="upper left")
        fig.tight_layout()
        p1 = out_dir / "h3_coverage_gain_by_budget.png"
        fig.savefig(p1, dpi=160, bbox_inches="tight")
        plt.close(fig)
        saved.append(p1)

    by_role = h3_res.get("main_results", {}).get("by_role", [])
    if by_role:
        roles = [r["target_role"] for r in by_role]
        f_vals = [r["frequency_mean_test_gain"] * 100.0 for r in by_role]
        g_vals = [r["greedy_mean_test_gain"] * 100.0 for r in by_role]
        e_vals = [r["exact_mean_test_gain"] * 100.0 for r in by_role]

        y = np.arange(len(roles))
        h = 0.26
        fig, ax = plt.subplots(figsize=(9.5, max(4.5, len(roles) * 0.65)))
        ax.barh(y - h, f_vals, h, label="Baseline (Frequency)", color="#94a3b8")
        ax.barh(y, g_vals, h, label="Greedy (Gain / Hour)", color="#159f80")
        ax.barh(y + h, e_vals, h, label="Exact Knapsack", color="#2563eb")
        ax.set_yticks(y, roles)
        ax.invert_yaxis()
        max_val = max(f_vals + g_vals + e_vals, default=10.0)
        ax.set_xlim(0, max_val * 1.12)
        ax.grid(axis="x", linestyle="--", alpha=0.3)
        ax.set_axisbelow(True)
        ax.set_xlabel("Mức tăng Coverage trung bình trên Held-out Test (điểm %)")
        ax.set_title("H3: Hiệu quả tối ưu theo từng nhóm nghề (trung bình các ngân sách)", pad=28)
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=3, frameon=True)
        fig.tight_layout()
        p2 = out_dir / "h3_coverage_gain_by_role.png"
        fig.savefig(p2, dpi=160, bbox_inches="tight")
        plt.close(fig)
        saved.append(p2)

    return saved
