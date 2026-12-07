"""Association rule mining (Apriori) for skill co-occurrence across IT roles."""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any

import pandas as pd


def mine_frequent_itemsets(
    transactions: list[set[str]],
    *,
    min_support: float = 0.03,
    min_count: int = 5,
    max_len: int = 3,
) -> tuple[int, dict[frozenset[str], int]]:
    """Exact Apriori frequent itemset mining up to max_len."""
    non_empty = [frozenset(t) for t in transactions if t]
    n = len(non_empty)
    if n == 0:
        return 0, {}

    threshold = max(min_count, int(min_support * n + 1e-9))
    item_counts: Counter[str] = Counter()
    for t in non_empty:
        item_counts.update(t)

    freq: dict[frozenset[str], int] = {}
    current = {
        frozenset([item]): cnt
        for item, cnt in item_counts.items()
        if cnt >= threshold
    }
    freq.update(current)

    k = 2
    while current and k <= max_len:
        prev_sets = sorted(current.keys(), key=lambda s: tuple(sorted(s)))
        candidates: set[frozenset[str]] = set()
        for i in range(len(prev_sets)):
            for j in range(i + 1, len(prev_sets)):
                union = prev_sets[i] | prev_sets[j]
                if len(union) == k:
                    # Apriori pruning: all (k-1)-subsets must be frequent.
                    if all(frozenset(sub) in current for sub in combinations(union, k - 1)):
                        candidates.add(union)
        if not candidates:
            break
        cand_counts: Counter[frozenset[str]] = Counter()
        for t in non_empty:
            if len(t) < k:
                continue
            for c in candidates:
                if c.issubset(t):
                    cand_counts[c] += 1
        current = {c: cnt for c, cnt in cand_counts.items() if cnt >= threshold}
        freq.update(current)
        k += 1

    return n, freq


def generate_rules(
    n: int,
    freq: dict[frozenset[str], int],
    *,
    min_confidence: float = 0.30,
    min_lift: float = 1.05,
) -> list[dict[str, Any]]:
    """Generate association rules A -> B from frequent itemsets."""
    if n == 0 or not freq:
        return []
    rules: list[dict[str, Any]] = []
    for itemset, count_ab in freq.items():
        if len(itemset) < 2:
            continue
        support_ab = count_ab / n
        items = sorted(itemset)
        for r in range(1, len(items)):
            for ant_tuple in combinations(items, r):
                ant = frozenset(ant_tuple)
                cons = itemset - ant
                count_a = freq.get(ant)
                count_b = freq.get(cons)
                if not count_a or not count_b:
                    continue
                support_a = count_a / n
                support_b = count_b / n
                confidence = count_ab / count_a
                lift = confidence / support_b if support_b > 0 else 0.0
                if confidence < min_confidence or lift < min_lift:
                    continue
                leverage = support_ab - (support_a * support_b)
                rules.append({
                    "antecedents": " + ".join(sorted(ant)),
                    "consequents": " + ".join(sorted(cons)),
                    "antecedent_len": len(ant),
                    "consequent_len": len(cons),
                    "pair_count": count_ab,
                    "n_transactions": n,
                    "support": round(support_ab, 4),
                    "support_antecedent": round(support_a, 4),
                    "support_consequent": round(support_b, 4),
                    "confidence": round(confidence, 4),
                    "lift": round(lift, 4),
                    "leverage": round(leverage, 4),
                })
    rules.sort(key=lambda x: (-x["lift"], -x["confidence"], -x["support"], x["antecedents"], x["consequents"]))
    return rules


def mine_rules_by_role(
    df: pd.DataFrame,
    *,
    min_support: float = 0.03,
    min_count: int = 5,
    min_confidence: float = 0.30,
    min_lift: float = 1.05,
    max_len: int = 3,
) -> pd.DataFrame:
    """Mine association rules globally across target roles and per individual role."""
    all_rows: list[dict[str, Any]] = []

    slices: list[tuple[str, pd.DataFrame]] = [("ALL_TARGET_ROLES", df)]
    for role, group in df.groupby("primary_role", sort=True):
        slices.append((str(role), group))

    for scope, sub in slices:
        txs = [set(xs) for xs in sub["skill_list"] if xs]
        n, freq = mine_frequent_itemsets(
            txs,
            min_support=min_support,
            min_count=min_count,
            max_len=max_len,
        )
        rules = generate_rules(n, freq, min_confidence=min_confidence, min_lift=min_lift)
        for rule in rules:
            all_rows.append({"scope": scope, **rule})

    cols = [
        "scope", "antecedents", "consequents", "antecedent_len", "consequent_len",
        "pair_count", "n_transactions", "support", "support_antecedent",
        "support_consequent", "confidence", "lift", "leverage",
    ]
    return pd.DataFrame(all_rows, columns=cols)


def plot_top_rules(rules_df: pd.DataFrame, out_path: Path, top_n: int = 15) -> Path | None:
    """Plot top association rules by Lift for ALL_TARGET_ROLES."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    sub = rules_df[rules_df["scope"] == "ALL_TARGET_ROLES"].head(top_n)
    if sub.empty:
        return None
    sub_rev = sub.iloc[::-1]
    labels = [f"{a} → {c}" for a, c in zip(sub_rev["antecedents"], sub_rev["consequents"])]
    fig, ax = plt.subplots(figsize=(10, max(4.5, 0.4 * len(sub))))
    bars = ax.barh(labels, sub_rev["lift"], color="#d68c45")
    ax.bar_label(bars, fmt="%.2f", padding=3, fontsize=8)
    ax.axvline(1.0, color="#666666", linestyle="--", linewidth=1, label="Ngưỡng độc lập (Lift = 1.0)")
    ax.set_xlim(0, max(sub_rev["lift"].max() * 1.18, 1.5))
    ax.set_xlabel("Lift")
    ax.set_title(f"Top {len(sub)} luật kết hợp kỹ năng có Lift cao nhất")
    ax.legend(loc="lower right")
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return out_path
