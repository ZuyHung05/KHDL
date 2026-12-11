"""M03: Role Taxonomy & JD Role Classification evaluation and error analysis."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd


def audit_role_classification(df: pd.DataFrame, taxonomy: dict[str, Any]) -> dict[str, Any]:
    """Summarize current rule-based role assignments and sample error/unknown cases."""
    total = len(df)
    conf_counts = df["role_confidence"].value_counts().to_dict() if "role_confidence" in df.columns else {}
    unknown_cnt = int((df["primary_role"] == "unknown").sum())

    catalog_roles = set(taxonomy.get("roles_by_name", {}))
    observed_roles = set(df["primary_role"].unique()) - {"unknown"}
    unmapped = sorted(observed_roles - catalog_roles)

    # Error / review queue candidates: unknown, ambiguous, body_only_heuristic
    review_conf = {"unknown", "ambiguous_role", "ambiguous_family", "generic_title_only", "insufficient_evidence", "body_only_heuristic"}
    if "role_confidence" in df.columns:
        err_mask = (df["primary_role"] == "unknown") | (df["role_confidence"].isin(review_conf))
    else:
        err_mask = df["primary_role"] == "unknown"

    err_df = df[err_mask].copy()
    cols = [c for c in ("jd_id", "source_id", "title", "role_family", "primary_role", "role_confidence", "role_confidence_score") if c in err_df.columns]
    error_samples = err_df[cols].head(150).reset_index(drop=True)

    return {
        "taxonomy_version": taxonomy.get("taxonomy_version", "unknown"),
        "catalog_roles_count": len(catalog_roles),
        "observed_roles_count": len(observed_roles),
        "unmapped_roles": unmapped,
        "total_jds": total,
        "unknown_role_jds": unknown_cnt,
        "unknown_role_pct": round(unknown_cnt / max(total, 1) * 100.0, 2),
        "confidence_distribution": conf_counts,
        "review_queue_count": len(err_df),
        "error_samples_df": error_samples,
    }


def evaluate_role_predictions(
    gold_df: pd.DataFrame,
    *,
    gold_col: str = "manual_role",
    pred_col: str = "primary_role",
    min_support: int = 5,
) -> dict[str, Any]:
    """Compute per-role Precision, Recall, Macro F1, and confusion matrix against independent gold labels."""
    valid = gold_df[
        gold_df[gold_col].notna()
        & (gold_df[gold_col].astype(str).str.strip() != "")
    ].copy()

    if valid.empty:
        return {
            "evaluation_status": "pending_human_labels",
            "labeled_rows": 0,
            "macro_f1": None,
            "accuracy": None,
            "per_role": [],
            "confusion_matrix": {},
        }

    y_true = valid[gold_col].astype(str).str.strip().tolist()
    y_pred = valid[pred_col].fillna("unknown").astype(str).str.strip().tolist()
    labels = sorted(set(y_true) | set(y_pred))

    tp = Counter()
    fp = Counter()
    fn = Counter()
    support = Counter(y_true)
    conf_mat: dict[str, dict[str, int]] = {t: Counter() for t in labels}

    correct = 0
    for t, p in zip(y_true, y_pred):
        conf_mat[t][p] += 1
        if t == p:
            tp[t] += 1
            correct += 1
        else:
            fp[p] += 1
            fn[t] += 1

    per_role = []
    f1_for_macro = []
    for lbl in labels:
        t_pos = tp[lbl]
        f_pos = fp[lbl]
        f_neg = fn[lbl]
        prec = t_pos / (t_pos + f_pos) if (t_pos + f_pos) > 0 else 0.0
        rec = t_pos / (t_pos + f_neg) if (t_pos + f_neg) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        sup = support[lbl]
        per_role.append({
            "role": lbl,
            "support": sup,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        })
        if sup >= min_support and lbl != "unknown":
            f1_for_macro.append(f1)

    macro_f1 = sum(f1_for_macro) / len(f1_for_macro) if f1_for_macro else (
        sum(r["f1"] for r in per_role if r["support"] > 0) / max(1, sum(1 for r in per_role if r["support"] > 0))
    )

    return {
        "evaluation_status": "evaluated",
        "labeled_rows": len(valid),
        "accuracy": round(correct / len(valid), 4),
        "macro_f1": round(macro_f1, 4),
        "target_macro_f1_met": bool(macro_f1 >= 0.80),
        "per_role": per_role,
        "confusion_matrix": {k: dict(v) for k, v in conf_mat.items()},
    }
