"""H2 hypothesis experiments: link significance against null model and graph stability."""
from __future__ import annotations

import math
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd
from scipy.stats import fisher_exact, spearmanr

from .skill_graph import build_skill_graph


def _adjusted_rand_index(labels_a: list[int], labels_b: list[int]) -> float:
    """Compute Adjusted Rand Index without requiring scikit-learn."""
    n = len(labels_a)
    if n < 2:
        return 1.0
    contingency: dict[tuple[int, int], int] = Counter(zip(labels_a, labels_b))
    sum_comb_c = sum(v * (v - 1) // 2 for v in contingency.values())
    a_counts = Counter(labels_a)
    b_counts = Counter(labels_b)
    sum_comb_a = sum(v * (v - 1) // 2 for v in a_counts.values())
    sum_comb_b = sum(v * (v - 1) // 2 for v in b_counts.values())
    total_comb = n * (n - 1) // 2
    if total_comb == 0:
        return 1.0
    expected = (sum_comb_a * sum_comb_b) / total_comb
    max_index = 0.5 * (sum_comb_a + sum_comb_b)
    denom = max_index - expected
    if denom == 0:
        return 1.0 if sum_comb_c == expected else 0.0
    return (sum_comb_c - expected) / denom


def _bh_fdr(p_values: list[float]) -> list[float]:
    """Benjamini-Hochberg FDR adjustment."""
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adjusted = [1.0] * m
    prev = 1.0
    for rank_idx in range(m - 1, -1, -1):
        orig_idx, p = indexed[rank_idx]
        rank = rank_idx + 1
        val = min(prev, p * m / rank)
        adjusted[orig_idx] = min(1.0, val)
        prev = adjusted[orig_idx]
    return adjusted


def test_top_pairs_fisher(
    G: nx.Graph,
    n_transactions: int,
    *,
    top_k: int = 30,
) -> list[dict[str, Any]]:
    """Run one-sided Fisher exact test on top co-occurring skill pairs with FDR."""
    if G.number_of_edges() == 0 or n_transactions == 0:
        return []
    edges = sorted(G.edges(data=True), key=lambda x: (-x[2]["weight"], -x[2]["lift"], x[0], x[1]))[:top_k]
    raw_rows = []
    p_vals = []
    for u, v, d in edges:
        n_uv = int(d["weight"])
        n_u = int(G.nodes[u]["jd_count"])
        n_v = int(G.nodes[v]["jd_count"])
        a = n_uv
        b = max(0, n_u - n_uv)
        c = max(0, n_v - n_uv)
        d_cell = max(0, n_transactions - (a + b + c))
        _, p_val = fisher_exact([[a, b], [c, d_cell]], alternative="greater")
        p_vals.append(float(p_val))
        raw_rows.append({
            "skill_a": u,
            "skill_b": v,
            "co_count": n_uv,
            "count_a": n_u,
            "count_b": n_v,
            "lift": d["lift"],
            "pmi": d["pmi"],
            "p_value": float(p_val),
        })
    fdr = _bh_fdr(p_vals)
    for row, q in zip(raw_rows, fdr):
        row["p_fdr"] = round(q, 8)
        row["p_value"] = round(row["p_value"], 8)
        row["significant_0_05"] = bool(q < 0.05 and row["lift"] > 1.0)
    return raw_rows


def permutation_null_test(
    transactions: list[set[str]],
    observed_G: nx.Graph,
    observed_stats: dict[str, Any],
    skill_meta: dict[str, dict[str, str]],
    *,
    min_skill_jds: int = 5,
    min_edge_weight: int = 3,
    n_permutations: int = 40,
    seed: int = 4930,
) -> dict[str, Any]:
    """Compare observed modularity & lift against column-shuffled null corpora."""
    non_empty = [set(t) for t in transactions if t]
    n = len(non_empty)
    if n < 5 or observed_G.number_of_edges() == 0:
        return {
            "n_permutations": 0,
            "observed_modularity": observed_stats.get("modularity", 0.0),
            "null_modularity_mean": 0.0,
            "null_modularity_std": 0.0,
            "modularity_z_score": 0.0,
            "modularity_p_value": 1.0,
            "observed_mean_lift": 0.0,
            "null_mean_lift": 0.0,
            "null_modularities": [],
        }

    rng = np.random.default_rng(seed)
    kept = sorted(observed_G.nodes())
    skill_counts = {s: sum(1 for t in non_empty if s in t) for s in kept}

    observed_lifts = [d["lift"] for _, _, d in observed_G.edges(data=True)]
    obs_mean_lift = float(np.mean(observed_lifts)) if observed_lifts else 0.0
    obs_pct_lift_gt_1 = float(np.mean([x > 1.0 for x in observed_lifts])) if observed_lifts else 0.0
    obs_mod = float(observed_stats["modularity"])

    null_mods: list[float] = []
    null_mean_lifts: list[float] = []

    for p_idx in range(n_permutations):
        # Independent presence vectors per skill preserving exact marginal skill frequency.
        rand_txs: list[set[str]] = [set() for _ in range(n)]
        for s in kept:
            chosen = rng.choice(n, size=skill_counts[s], replace=False)
            for idx in chosen:
                rand_txs[int(idx)].add(s)
        g_null, s_null = build_skill_graph(
            rand_txs,
            skill_meta,
            min_skill_jds=min_skill_jds,
            min_edge_weight=min_edge_weight,
            seed=seed + p_idx + 1,
        )
        null_mods.append(float(s_null["modularity"]))
        lifts = [d["lift"] for _, _, d in g_null.edges(data=True)]
        null_mean_lifts.append(float(np.mean(lifts)) if lifts else 0.0)

    null_mod_mean = float(np.mean(null_mods))
    null_mod_std = float(np.std(null_mods, ddof=1)) if len(null_mods) > 1 else 0.0
    z_score = (obs_mod - null_mod_mean) / null_mod_std if null_mod_std > 0 else 0.0
    p_value = (1 + sum(1 for m in null_mods if m >= obs_mod)) / (n_permutations + 1)

    return {
        "n_permutations": n_permutations,
        "observed_modularity": round(obs_mod, 4),
        "null_modularity_mean": round(null_mod_mean, 4),
        "null_modularity_std": round(null_mod_std, 4),
        "modularity_z_score": round(z_score, 3),
        "modularity_p_value": round(p_value, 4),
        "observed_mean_lift": round(obs_mean_lift, 4),
        "observed_pct_edges_lift_gt_1": round(obs_pct_lift_gt_1 * 100.0, 2),
        "null_mean_lift": round(float(np.mean(null_mean_lifts)), 4),
        "null_modularities": [round(x, 4) for x in null_mods],
    }


def stability_analysis(
    transactions: list[set[str]],
    observed_G: nx.Graph,
    observed_stats: dict[str, Any],
    skill_meta: dict[str, dict[str, str]],
    *,
    min_skill_jds: int = 5,
    min_edge_weight: int = 3,
    n_bootstraps: int = 20,
    subsample_ratio: float = 0.8,
    seed: int = 4930,
) -> dict[str, Any]:
    """Evaluate PageRank & Community stability across edge thresholds and subsamples."""
    non_empty = [set(t) for t in transactions if t]
    n = len(non_empty)
    if n < 5 or observed_G.number_of_nodes() < 3:
        return {"threshold_sensitivity": [], "bootstrap": {}}

    base_pr = {n_: observed_G.nodes[n_]["pagerank"] for n_ in observed_G.nodes()}
    base_comm = {n_: observed_G.nodes[n_]["community_id"] for n_ in observed_G.nodes()}

    # 1. Threshold sensitivity
    thresholds = sorted({max(1, min_edge_weight - 1), min_edge_weight, min_edge_weight + 2, min_edge_weight + 5})
    thresh_rows = []
    for w in thresholds:
        g_t, s_t = build_skill_graph(
            non_empty, skill_meta, min_skill_jds=min_skill_jds, min_edge_weight=w, seed=seed
        )
        common = sorted(set(base_pr) & set(g_t.nodes()))
        if len(common) >= 3 and g_t.number_of_edges() > 0:
            corr, _ = spearmanr([base_pr[x] for x in common], [g_t.nodes[x]["pagerank"] for x in common])
            ari = _adjusted_rand_index([base_comm[x] for x in common], [g_t.nodes[x]["community_id"] for x in common])
        else:
            corr, ari = 0.0, 0.0
        thresh_rows.append({
            "min_edge_weight": w,
            "nodes": s_t["nodes"],
            "edges": s_t["edges"],
            "n_communities": s_t["n_communities"],
            "modularity": s_t["modularity"],
            "pagerank_spearman": round(float(0.0 if math.isnan(corr) else corr), 4),
            "community_ari": round(float(ari), 4),
        })

    # 2. Subsample / bootstrap stability
    rng = np.random.default_rng(seed)
    sample_size = max(3, int(round(n * subsample_ratio)))
    pr_corrs: list[float] = []
    aris: list[float] = []
    mods: list[float] = []
    for b_idx in range(n_bootstraps):
        idxs = rng.choice(n, size=sample_size, replace=False)
        sub_txs = [non_empty[int(i)] for i in idxs]
        g_b, s_b = build_skill_graph(
            sub_txs,
            skill_meta,
            min_skill_jds=max(2, int(round(min_skill_jds * subsample_ratio))),
            min_edge_weight=max(2, int(round(min_edge_weight * subsample_ratio))),
            seed=seed + b_idx + 100,
        )
        common = sorted(set(base_pr) & set(g_b.nodes()))
        if len(common) >= 3 and g_b.number_of_edges() > 0:
            corr, _ = spearmanr([base_pr[x] for x in common], [g_b.nodes[x]["pagerank"] for x in common])
            if not math.isnan(corr):
                pr_corrs.append(float(corr))
            aris.append(float(_adjusted_rand_index([base_comm[x] for x in common], [g_b.nodes[x]["community_id"] for x in common])))
            mods.append(float(s_b["modularity"]))

    return {
        "threshold_sensitivity": thresh_rows,
        "bootstrap": {
            "n_bootstraps": n_bootstraps,
            "subsample_ratio": subsample_ratio,
            "pagerank_spearman_mean": round(float(np.mean(pr_corrs)), 4) if pr_corrs else 0.0,
            "pagerank_spearman_std": round(float(np.std(pr_corrs)), 4) if pr_corrs else 0.0,
            "community_ari_mean": round(float(np.mean(aris)), 4) if aris else 0.0,
            "community_ari_std": round(float(np.std(aris)), 4) if aris else 0.0,
            "modularity_mean": round(float(np.mean(mods)), 4) if mods else 0.0,
        },
    }


def run_h2(
    transactions: list[set[str]],
    observed_G: nx.Graph,
    observed_stats: dict[str, Any],
    skill_meta: dict[str, dict[str, str]],
    *,
    min_skill_jds: int = 5,
    min_edge_weight: int = 3,
    n_permutations: int = 40,
    n_bootstraps: int = 20,
    seed: int = 4930,
) -> dict[str, Any]:
    """Run complete H2 hypothesis evaluation."""
    n_tx = sum(1 for t in transactions if t)
    fisher_rows = test_top_pairs_fisher(observed_G, n_tx, top_k=30)
    null_test = permutation_null_test(
        transactions,
        observed_G,
        observed_stats,
        skill_meta,
        min_skill_jds=min_skill_jds,
        min_edge_weight=min_edge_weight,
        n_permutations=n_permutations,
        seed=seed,
    )
    stability = stability_analysis(
        transactions,
        observed_G,
        observed_stats,
        skill_meta,
        min_skill_jds=min_skill_jds,
        min_edge_weight=min_edge_weight,
        n_bootstraps=n_bootstraps,
        seed=seed,
    )
    sig_pairs = sum(1 for r in fisher_rows if r["significant_0_05"])
    supported = bool(
        null_test["modularity_p_value"] < 0.05
        and null_test["observed_modularity"] > null_test["null_modularity_mean"]
        and sig_pairs > 0
    )
    return {
        "hypothesis": "H2",
        "supported": supported,
        "null_model_comparison": null_test,
        "top_pairs_fisher_fdr": fisher_rows,
        "significant_top_pairs_count": sig_pairs,
        "stability": stability,
    }


def plot_h2_null(h2_results: dict[str, Any], out_path: Path) -> Path | None:
    """Plot observed modularity vs permutation null distribution."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    null_mods = h2_results.get("null_model_comparison", {}).get("null_modularities", [])
    if not null_mods:
        return None
    obs = h2_results["null_model_comparison"]["observed_modularity"]
    p_val = h2_results["null_model_comparison"]["modularity_p_value"]

    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    ax.hist(null_mods, bins=15, color="#8fa3b8", edgecolor="#ffffff", label="Mô hình ngẫu nhiên (Permutation Null)")
    ax.axvline(obs, color="#d75e61", linewidth=2.2, linestyle="--", label=f"Quan sát thực tế (Modularity = {obs:.4f}, p = {p_val:.4f})")
    ax.set_xlabel("Modularity")
    ax.set_ylabel("Tần suất")
    ax.set_title("Kiểm chứng H2: Modularity thực tế so với phân bố ngẫu nhiên")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return out_path
