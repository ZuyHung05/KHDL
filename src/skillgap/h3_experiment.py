"""H3 experiment — does budget-aware selection beat frequency top-k at the same hours?

H3 (spec §6): choosing skills by gain/cost (greedy) or by the exact knapsack optimum
yields a larger *held-out* coverage gain than picking the most frequent skills, under
the same hour budget.

Design (fixed before looking at results):

* cohorts: every role whose skill-positive cohort |J+| ≥ ``min_jds``;
* split: per role, JDs are split train/held-out by ``duplicate_cluster_id`` (seeded),
  so copies of one posting never straddle the split;
* profiles: synthetic users drawn from *train* JDs only — a random 2–4 skill subset of
  one JD's skills (a candidate who already meets part of a real posting); the held-out
  JDs are never seen when picking skills;
* budgets: 8 / 16 / 24 / 40 / 80 hours; costs from ``learning_hours.v2`` (course durations);
* methods: ``frequency`` (baseline), ``gain_only`` (ablation: ignores cost when
  ordering), ``greedy`` (gain/cost), ``exact`` (0/1 knapsack DP);
* metric: held-out coverage gain; paired difference vs. ``frequency`` with a
  bootstrap 95% CI over profiles; win / tie / loss counts; budget violations;
* sensitivity: the same run with every skill costing 20 h (uniform-cost ablation),
  which shows how much of the advantage comes from the cost information.

H3 is called *supported* at a budget when the CI lower bound of (exact − frequency)
is > 0. The hours are typical course durations, so the conclusion is about the algorithm
under that table, not about the time a person needs to master a skill.

    python -m src.skillgap.h3_experiment            # writes reports/evaluation/
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, DEFAULT_TAXONOMY, ROOT
from .context import SkillGapContext, load_context
from .gap import select_cohort
from .optimizer import (
    DEFAULT_COSTS,
    _fill_in_order,
    coverage,
    load_cost_assumptions,
    resolve_costs,
    run_method,
    skill_demand,
    skill_gains,
    split_cohort,
)

BUDGETS = (8, 16, 24, 40, 80)
METHODS = ("frequency", "gain_only", "greedy", "exact")
COLORS = {"frequency": "#257de0", "gain_only": "#f47230", "greedy": "#00b894", "exact": "#f2a600"}
LABELS = {"frequency": "Frequency top-k (baseline)", "gain_only": "Gain only (ablation)",
          "greedy": "Greedy gain/cost", "exact": "Exact knapsack"}


def _select(method: str, cands, gains, demand, costs, budget) -> list[str]:
    if method == "gain_only":
        order = sorted(cands, key=lambda s: (-gains.get(s, 0.0), s))
        return _fill_in_order(order, costs, budget)
    return run_method(method, cands, gains, demand, costs, budget)


def _bootstrap_mean_ci(values: np.ndarray, n_boot: int, rng: np.random.Generator) -> tuple[float, float]:
    if len(values) == 0:
        return 0.0, 0.0
    idx = rng.integers(0, len(values), size=(n_boot, len(values)))
    means = values[idx].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(lo), float(hi)


def run_experiment(
    ctx: SkillGapContext,
    *,
    assumptions: dict[str, Any],
    budgets: tuple[int, ...] = BUDGETS,
    profiles_per_role: int = 30,
    test_frac: float = 0.3,
    seed: int = 4930,
    n_boot: int = 2000,
    uniform_cost: int | None = None,
) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    roles = sorted(r for r, p in ctx.profiles.items() if p.get("data_status") == "sufficient")
    records: list[dict[str, Any]] = []
    role_basis: dict[str, Any] = {}

    for role in roles:
        cohort = select_cohort(ctx.df, role, ctx.taxonomy, target_kind="role")
        if len(cohort) < ctx.min_jds:
            continue
        train, test = split_cohort(cohort, test_frac=test_frac, seed=seed)
        tr_sets = [set(xs) for xs in train["skill_list"]]
        te_sets = [set(xs) for xs in test["skill_list"]]
        if len(te_sets) < 10:
            continue
        role_basis[role] = {"n_with_skills": len(cohort), "n_train": len(tr_sets), "n_heldout": len(te_sets)}
        donors = [s for s in tr_sets if len(s) >= 4]
        if not donors:
            continue
        tr_demand = skill_demand(tr_sets)
        all_skills = sorted(set().union(*tr_sets))
        if uniform_cost is not None:
            costs = {s: uniform_cost for s in all_skills}
        else:
            costs, _, _ = resolve_costs(all_skills, ctx.meta["skill_meta"], assumptions)

        for p in range(profiles_per_role):
            donor = sorted(donors[int(rng.integers(len(donors)))])
            k = int(rng.integers(2, min(4, len(donor) - 2) + 1))
            user = set(rng.choice(donor, size=k, replace=False).tolist())
            gains = skill_gains(user, tr_sets)
            cands = [s for s in gains if s in costs]
            te_before = coverage(user, te_sets)
            for b in budgets:
                for m in METHODS:
                    picked = _select(m, cands, gains, tr_demand, costs, b)
                    hours = sum(costs[s] for s in picked)
                    records.append({
                        "role": role, "profile": p, "budget": b, "method": m,
                        "n_skills": len(picked), "hours": hours, "violation": hours > b,
                        "heldout_gain": coverage(user | set(picked), te_sets) - te_before,
                    })

    # ---- aggregate ----
    by_budget: list[dict[str, Any]] = []
    for b in budgets:
        row: dict[str, Any] = {"budget": b, "methods": {}, "vs_frequency": {}}
        base = np.array([r["heldout_gain"] for r in records if r["budget"] == b and r["method"] == "frequency"])
        for m in METHODS:
            vals = np.array([r["heldout_gain"] for r in records if r["budget"] == b and r["method"] == m])
            lo, hi = _bootstrap_mean_ci(vals, n_boot, rng)
            row["methods"][m] = {
                "mean_heldout_gain": round(float(vals.mean()) if len(vals) else 0.0, 5),
                "ci95": [round(lo, 5), round(hi, 5)],
                "mean_skills": round(float(np.mean([r["n_skills"] for r in records if r["budget"] == b and r["method"] == m] or [0])), 2),
                "violations": int(sum(r["violation"] for r in records if r["budget"] == b and r["method"] == m)),
            }
            if m != "frequency" and len(vals):
                diff = vals - base
                dlo, dhi = _bootstrap_mean_ci(diff, n_boot, rng)
                row["vs_frequency"][m] = {
                    "mean_diff": round(float(diff.mean()), 5),
                    "ci95": [round(dlo, 5), round(dhi, 5)],
                    "win": int((diff > 1e-12).sum()), "tie": int((np.abs(diff) <= 1e-12).sum()),
                    "loss": int((diff < -1e-12).sum()),
                }
        ex = row["vs_frequency"].get("exact")
        row["h3_verdict"] = (
            "supported" if ex and ex["ci95"][0] > 0
            else "not_supported" if ex and ex["ci95"][1] < 0
            else "inconclusive"
        )
        by_budget.append(row)

    return {
        "n_roles": len(role_basis),
        "n_profiles": len({(r["role"], r["profile"]) for r in records}),
        "n_records": len(records),
        "total_violations": int(sum(r["violation"] for r in records)),
        "roles": role_basis,
        "by_budget": by_budget,
        "_records": records,
    }


def _per_role(records: list[dict[str, Any]], budget: int) -> list[dict[str, Any]]:
    out = []
    for role in sorted({r["role"] for r in records}):
        sub = [r for r in records if r["role"] == role and r["budget"] == budget]
        mean = {m: float(np.mean([r["heldout_gain"] for r in sub if r["method"] == m])) for m in METHODS}
        out.append({"role": role, **{m: round(v, 5) for m, v in mean.items()},
                    "exact_minus_frequency": round(mean["exact"] - mean["frequency"], 5)})
    return sorted(out, key=lambda x: -x["exact_minus_frequency"])


def _chart(result: dict[str, Any], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    budgets = [r["budget"] for r in result["by_budget"]]
    fig, ax = plt.subplots(figsize=(8.4, 4.8), dpi=150)
    for m in METHODS:
        means = [r["methods"][m]["mean_heldout_gain"] * 100 for r in result["by_budget"]]
        lo = [r["methods"][m]["ci95"][0] * 100 for r in result["by_budget"]]
        hi = [r["methods"][m]["ci95"][1] * 100 for r in result["by_budget"]]
        ax.fill_between(budgets, lo, hi, color=COLORS[m], alpha=0.12, linewidth=0)
        ax.plot(budgets, means, color=COLORS[m], linewidth=2, marker="o", markersize=5, label=LABELS[m])
    ax.set_xlabel("Ngân sách học (giờ)")
    ax.set_ylabel("Coverage tăng trên JD held-out (điểm %)")
    ax.set_xticks(budgets)
    ax.grid(axis="y", color="#e7e7e7", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#c2c2c2")
    ax.tick_params(colors="#666666")
    n = result["n_profiles"]
    ax.set_title(f"H3 · Mức tăng coverage held-out theo ngân sách ({result['n_roles']} role, {n} hồ sơ mô phỏng, CI 95%)",
                 fontsize=10.5, loc="left", color="#191919")
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    fig.text(0.01, 0.01, "Giờ học: trung vị thời lượng khóa học (learning_hours.v2); coverage ≠ năng lực/xác suất trúng tuyển.",
             fontsize=7.5, color="#666666")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def _markdown(result: dict[str, Any], uniform: dict[str, Any], per_role: list[dict[str, Any]]) -> str:
    pct = lambda x: f"{x * 100:+.2f}"  # noqa: E731
    lines = [
        "# H3 — Chọn kỹ năng theo ngân sách giờ",
        "",
        "**Giả thuyết:** chọn kỹ năng theo gain/cost (greedy) hoặc nghiệm tối ưu knapsack cho mức tăng coverage "
        "trên JD held-out lớn hơn chọn theo tần suất, ở cùng ngân sách giờ.",
        "",
        f"- Dữ liệu: {result['n_roles']} role đủ mẫu, {result['n_profiles']} hồ sơ mô phỏng (lấy từ JD train), "
        "tách train/held-out theo `duplicate_cluster_id`.",
        f"- Vi phạm ngân sách: **{result['total_violations']}** trên {result['n_records']} lần chọn.",
        "- Giờ học là trung vị thời lượng công bố của khóa học (`learning_hours.v2`), không phải thời gian thành thạo.",
        "",
        "## Kết quả theo ngân sách (điểm % coverage held-out)",
        "",
        "| Ngân sách | Frequency | Gain only | Greedy | Exact | Exact − Frequency (CI 95%) | Thắng/Hoà/Thua | H3 |",
        "|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for r in result["by_budget"]:
        m, d = r["methods"], r["vs_frequency"]["exact"]
        lines.append(
            f"| {r['budget']}h | {pct(m['frequency']['mean_heldout_gain'])} | {pct(m['gain_only']['mean_heldout_gain'])} | "
            f"{pct(m['greedy']['mean_heldout_gain'])} | {pct(m['exact']['mean_heldout_gain'])} | "
            f"{pct(d['mean_diff'])} [{pct(d['ci95'][0])}, {pct(d['ci95'][1])}] | {d['win']}/{d['tie']}/{d['loss']} | {r['h3_verdict']} |"
        )
    lines += [
        "",
        "## Ablation: mọi kỹ năng cùng 20 giờ",
        "",
        "Khi chi phí như nhau, lợi thế còn lại chỉ đến từ việc dùng gain thật thay cho tần suất.",
        "",
        "| Ngân sách | Exact − Frequency (CI 95%) | H3 |",
        "|---:|---|---|",
    ]
    for r in uniform["by_budget"]:
        d = r["vs_frequency"]["exact"]
        lines.append(f"| {r['budget']}h | {pct(d['mean_diff'])} [{pct(d['ci95'][0])}, {pct(d['ci95'][1])}] | {r['h3_verdict']} |")
    lines += ["", "## Theo role (ngân sách 24h)", "", "| Role | Frequency | Exact | Chênh |", "|---|---:|---:|---:|"]
    for r in per_role:
        lines.append(f"| {r['role']} | {pct(r['frequency'])} | {pct(r['exact'])} | {pct(r['exact_minus_frequency'])} |")
    lines += [
        "",
        "## Giới hạn",
        "",
        "- Hồ sơ người dùng là mô phỏng từ JD, chưa phải hồ sơ sinh viên thật.",
        "- Số giờ là độ dài khóa học, chưa đối chiếu với thời gian học thật; kỹ năng ít khóa học dùng trung vị của nhóm.",
        "- Chưa có dữ liệu tiên quyết được kiểm chứng nên không đánh giá dependency-aware optimization.",
        "- Coverage là độ bao phủ kỹ năng được nhắc trong JD, không phải năng lực hay xác suất trúng tuyển.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--dictionary", type=Path, default=DEFAULT_DICTIONARY)
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    parser.add_argument("--costs", type=Path, default=DEFAULT_COSTS)
    parser.add_argument("--min-jds", type=int, default=30)
    parser.add_argument("--profiles-per-role", type=int, default=30)
    parser.add_argument("--seed", type=int, default=4930)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports/evaluation")
    args = parser.parse_args(argv)

    ctx = load_context(input_csv=args.input, dictionary_path=args.dictionary,
                       taxonomy_path=args.taxonomy, min_jds=args.min_jds)
    assumptions = load_cost_assumptions(args.costs)
    main_run = run_experiment(ctx, assumptions=assumptions, profiles_per_role=args.profiles_per_role, seed=args.seed)
    uniform = run_experiment(ctx, assumptions=assumptions, profiles_per_role=args.profiles_per_role,
                             seed=args.seed, uniform_cost=20)
    per_role = _per_role(main_run["_records"], 24)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    public = {k: v for k, v in main_run.items() if not k.startswith("_")}
    result = {
        "hypothesis": "H3: budget-aware selection (greedy / exact knapsack) gives a larger held-out coverage gain than frequency top-k at the same hour budget.",
        "design": {"budgets": list(BUDGETS), "methods": list(METHODS), "split_by": "duplicate_cluster_id",
                   "test_frac": 0.3, "seed": args.seed, "profiles_per_role": args.profiles_per_role,
                   "cost_version": assumptions["version"], "cost_status": assumptions["status"],
                   "dictionary_version": ctx.meta.get("dictionary_version"),
                   "taxonomy_version": ctx.meta.get("taxonomy_version")},
        **public,
        "per_role_budget_24": per_role,
        "uniform_cost_ablation": {k: v for k, v in uniform.items() if k == "by_budget"},
    }
    (args.out_dir / "h3_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.out_dir / "H3_REPORT.md").write_text(_markdown(public, uniform, per_role), encoding="utf-8")
    _chart(public, args.out_dir / "h3_budget_curve.png")
    for r in public["by_budget"]:
        d = r["vs_frequency"]["exact"]
        print(f"budget {r['budget']:>3}h  exact-freq {d['mean_diff']*100:+.2f}pp  CI [{d['ci95'][0]*100:+.2f}, {d['ci95'][1]*100:+.2f}]  {r['h3_verdict']}")
    print(f"violations: {public['total_violations']}  -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
