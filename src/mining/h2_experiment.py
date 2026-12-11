"""H2 experiment: Baseline Overlap vs Weighted Structural Role Matching (NDCG@K, Recall@K)."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .role_matching import build_role_profiles, match_roles_explore


def ndcg_at_k(ranked_role_ids: list[str], relevance_by_role: dict[str, float], k: int) -> float:
    """Compute NDCG@K given a ranked list of role_ids and ground-truth relevance scores."""
    if not relevance_by_role or k <= 0:
        return 0.0
    dcg = 0.0
    for idx, rid in enumerate(ranked_role_ids[:k]):
        rel = relevance_by_role.get(rid, 0.0)
        if rel > 0:
            dcg += rel / math.log2(idx + 2)
    ideal_rels = sorted((r for r in relevance_by_role.values() if r > 0), reverse=True)[:k]
    idcg = sum(rel / math.log2(idx + 2) for idx, rel in enumerate(ideal_rels))
    return (dcg / idcg) if idcg > 0 else 0.0


def recall_at_k(ranked_role_ids: list[str], relevance_by_role: dict[str, float], k: int) -> float:
    """Compute Recall@K for relevant roles (relevance > 0)."""
    relevant = {rid for rid, rel in relevance_by_role.items() if rel > 0}
    if not relevant or k <= 0:
        return 0.0
    hits = len(set(ranked_role_ids[:k]) & relevant)
    return hits / len(relevant)


def _bootstrap_ci(values: list[float], n_boot: int = 100, seed: int = 4930) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    rng = np.random.default_rng(seed)
    arr = np.array(values, dtype=float)
    means = [float(np.mean(rng.choice(arr, size=len(arr), replace=True))) for _ in range(n_boot)]
    return round(float(np.percentile(means, 2.5)), 4), round(float(np.percentile(means, 97.5)), 4)


def evaluate_role_matching_queries(
    queries: list[dict[str, Any]],
    train_df: pd.DataFrame,
    profiles: dict[str, dict[str, Any]],
    alias_lookup: dict[str, str],
    *,
    min_jds: int = 30,
    seed: int = 4930,
) -> dict[str, Any]:
    """Compare baseline_overlap vs weighted_structural across evaluation queries."""
    metrics: dict[str, dict[str, list[float]]] = {
        "baseline_overlap": {"ndcg_3": [], "ndcg_5": [], "recall_3": [], "recall_5": []},
        "weighted_structural": {"ndcg_3": [], "ndcg_5": [], "recall_3": [], "recall_5": []},
    }
    error_cases: list[dict[str, Any]] = []

    for q in queries:
        skills = q["skills"]
        rel_map = q["relevance_by_role"]
        res_base = match_roles_explore(
            skills, train_df, profiles, alias_lookup,
            min_jds=min_jds, top_k=10, method="baseline_overlap",
        )
        res_struct = match_roles_explore(
            skills, train_df, profiles, alias_lookup,
            min_jds=min_jds, top_k=10, method="weighted_structural",
        )
        ranked_base = [c["role_id"] for c in res_base["role_candidates"]]
        ranked_struct = [c["role_id"] for c in res_struct["role_candidates"]]

        for name, ranked in (("baseline_overlap", ranked_base), ("weighted_structural", ranked_struct)):
            metrics[name]["ndcg_3"].append(ndcg_at_k(ranked, rel_map, 3))
            metrics[name]["ndcg_5"].append(ndcg_at_k(ranked, rel_map, 5))
            metrics[name]["recall_3"].append(recall_at_k(ranked, rel_map, 3))
            metrics[name]["recall_5"].append(recall_at_k(ranked, rel_map, 5))

        if recall_at_k(ranked_struct, rel_map, 3) == 0.0 and len(error_cases) < 15:
            error_cases.append({
                "query_id": q.get("query_id"),
                "skills": skills,
                "expected_roles": list(rel_map),
                "predicted_top3_baseline": ranked_base[:3],
                "predicted_top3_structural": ranked_struct[:3],
            })

    summary = {}
    for method, vals in metrics.items():
        summary[method] = {}
        for k, arr in vals.items():
            ci_low, ci_high = _bootstrap_ci(arr, seed=seed)
            summary[method][k] = {
                "mean": round(float(np.mean(arr)), 4) if arr else 0.0,
                "ci_95": [ci_low, ci_high],
            }

    return {
        "n_queries": len(queries),
        "metrics": summary,
        "error_cases_sample": error_cases,
    }


def run_h2(
    df: pd.DataFrame,
    taxonomy: dict[str, Any],
    alias_lookup: dict[str, str],
    *,
    profile_intake_csv: Path | None = None,
    profile_labels_csv: Path | None = None,
    min_jds: int = 30,
    max_proxy_queries: int = 200,
    seed: int = 4930,
) -> dict[str, Any]:
    """Run H2: independent human labels if available, else exploratory held-out JD proxy check."""
    # 1. Check for independent human profile-role labels
    if profile_intake_csv and profile_labels_csv and profile_intake_csv.is_file() and profile_labels_csv.is_file():
        intake = pd.read_csv(profile_intake_csv, encoding="utf-8-sig")
        labels = pd.read_csv(profile_labels_csv, encoding="utf-8-sig")
        valid_labels = labels[labels["relevance_0_3"].notna()] if "relevance_0_3" in labels.columns else pd.DataFrame()
        if not intake.empty and not valid_labels.empty:
            import json
            queries = []
            for _, prow in intake.iterrows():
                pid = prow["profile_id"]
                sub_l = valid_labels[valid_labels["profile_id"] == pid]
                if sub_l.empty:
                    continue
                skills = json.loads(prow["skills_json"]) if isinstance(prow.get("skills_json"), str) else []
                rel_map = {str(r["role_id"]): float(r["relevance_0_3"]) for _, r in sub_l.iterrows()}
                queries.append({"query_id": pid, "skills": skills, "relevance_by_role": rel_map})
            if len(queries) >= 5:
                profiles = build_role_profiles(df, taxonomy, min_jds=min_jds)
                res = evaluate_role_matching_queries(queries, df, profiles, alias_lookup, min_jds=min_jds, seed=seed)
                base_n3 = res["metrics"]["baseline_overlap"]["ndcg_3"]["mean"]
                struct_n3 = res["metrics"]["weighted_structural"]["ndcg_3"]["mean"]
                return {
                    "hypothesis": "H2",
                    "h2_status": "evaluated_on_independent_labels",
                    "supported": bool(struct_n3 > base_n3),
                    **res,
                }

    # 2. Exploratory held-out JD proxy sanity check (NOT independent H2 validation)
    known = df[(df["primary_role"] != "unknown") & (df["extracted_skill_count"] >= 2)].copy()
    role_counts = known["primary_role"].value_counts()
    eligible_roles = set(role_counts[role_counts >= min_jds].index)
    pool = known[known["primary_role"].isin(eligible_roles)].reset_index(drop=True)

    if len(pool) < 10 or not eligible_roles:
        return {
            "hypothesis": "H2",
            "h2_status": "insufficient_data",
            "supported": None,
            "n_queries": 0,
            "metrics": {},
            "note": "Không đủ dữ liệu hoặc thiếu nhãn profile–role độc lập để đánh giá H2.",
        }

    # Deterministic 80/20 split by cluster/row index
    rng = np.random.default_rng(seed)
    indices = np.arange(len(pool))
    rng.shuffle(indices)
    split_pt = int(len(pool) * 0.8)
    train_df = pool.iloc[indices[:split_pt]].reset_index(drop=True)
    test_df = pool.iloc[indices[split_pt:]].head(max_proxy_queries).reset_index(drop=True)

    train_min_jds = max(3, int(min_jds * 0.6))
    train_profiles = build_role_profiles(train_df, taxonomy, min_jds=train_min_jds)
    roles_by_name = taxonomy.get("roles_by_name", {})

    proxy_queries = []
    for _, row in test_df.iterrows():
        rname = row["primary_role"]
        rid = roles_by_name.get(rname, {}).get("role_id", rname.lower().replace(" ", "_"))
        proxy_queries.append({
            "query_id": row["jd_id"],
            "skills": list(row["skill_list"]),
            "relevance_by_role": {rid: 1.0},
        })

    res = evaluate_role_matching_queries(
        proxy_queries, train_df, train_profiles, alias_lookup, min_jds=train_min_jds, seed=seed
    )
    return {
        "hypothesis": "H2",
        "h2_status": "exploratory_pending_independent_labels",
        "supported": None,
        "note": (
            "Chưa có bộ nhãn hồ sơ–role độc lập (profile_role_labels.csv). "
            "Kết quả dưới đây chỉ là kiểm thử thăm dò (exploratory) dùng 20% JD held-out làm proxy, "
            "không được dùng để khẳng định H2 đã được chứng minh."
        ),
        **res,
    }


def plot_h2_comparison(h2_res: dict[str, Any], out_path: Path) -> Path | None:
    """Plot NDCG@K and Recall@K comparison between baseline and weighted structural matching."""
    metrics = h2_res.get("metrics") or {}
    if not metrics or "baseline_overlap" not in metrics:
        return None

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    keys = ["ndcg_3", "ndcg_5", "recall_3", "recall_5"]
    labels = ["NDCG@3", "NDCG@5", "Recall@3", "Recall@5"]
    base_vals = [metrics["baseline_overlap"][k]["mean"] for k in keys]
    struct_vals = [metrics["weighted_structural"][k]["mean"] for k in keys]

    x = np.arange(len(keys))
    width = 0.35
    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    b1 = ax.bar(x - width / 2, base_vals, width, label="Baseline (Simple Overlap)", color="#8fa3b8")
    b2 = ax.bar(x + width / 2, struct_vals, width, label="Proposed (Weighted Structural)", color="#159f80")
    ax.bar_label(b1, fmt="%.3f", padding=3, fontsize=8)
    ax.bar_label(b2, fmt="%.3f", padding=3, fontsize=8)
    ax.set_xticks(x, labels)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("Score")
    status_tag = "Độc lập" if h2_res.get("h2_status") == "evaluated_on_independent_labels" else "Exploratory (JD held-out proxy)"
    ax.set_title(f"M07 / H2: So sánh Role Matching ({status_tag}, n={h2_res.get('n_queries', 0)})")
    ax.legend(loc="upper left")
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return out_path
