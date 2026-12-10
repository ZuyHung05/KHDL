"""CLI runner for Person 2 (Role & Market Analyst): M03, M05, M07 & H2."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

from .eda import compute_eda, plot_eda
from .h2_experiment import plot_h2_comparison, run_h2
from .loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, DEFAULT_TAXONOMY, export_extracted_skills, load_jds
from .role_eval import audit_role_classification, evaluate_role_predictions
from .role_matching import build_role_profiles, match_roles_explore

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "reports/mining"


def _write_p2_report(
    out_dir: Path,
    meta: dict[str, Any],
    m03_audit: dict[str, Any],
    m03_eval: dict[str, Any],
    eda_res: dict[str, Any],
    profiles: dict[str, dict[str, Any]],
    h2_res: dict[str, Any],
) -> Path:
    s = eda_res["summary"]
    norm = s["normalization_impact"]
    lines = [
        "# Báo cáo Person 2 — Role & Market Analyst (M03, M05, M07, H2)",
        "",
        "## 1. Dữ liệu & Taxonomy mở",
        f"- Nguồn JD: `{meta['dataset_path']}` (tổng **{s['total_jds']:,}** JD eligible; đại diện **{norm['dedup_raw_records_represented']:,}** bản ghi gốc trước dedup).",
        f"- Taxonomy nghề: phiên bản `{meta['taxonomy_version']}` ({m03_audit['catalog_roles_count']} nghề trong catalog; không khóa cứng 4 nghề).",
        f"- Từ điển kỹ năng: `{meta['skill_source']}` (phiên bản `{meta['dictionary_version']}`).",
        f"- Số JD trích xuất được ≥ 1 kỹ năng (`|J+|`): **{s['jds_with_skills']:,}/{s['total_jds']:,}** (thiếu kỹ năng: {s['missing_skill_rate_pct']}%).",
        f"- Ngưỡng đủ mẫu so sánh: `|J+| >= {s['min_jds_for_comparison']}` → **{len(s['sufficient_roles'])}** nghề đủ mẫu, **{len(s['insufficient_roles'])}** nghề gắn nhãn `insufficient_data`.",
        "",
        "## 2. M03 — Đánh giá phân loại nghề",
        f"- Số JD chưa rõ nghề (`unknown`): **{m03_audit['unknown_role_jds']:,}** ({m03_audit['unknown_role_pct']}%).",
        f"- Hàng đợi cần kiểm tra (`unknown` / `ambiguous` / `body_only_heuristic`): **{m03_audit['review_queue_count']:,}** JD (xuất mẫu tại `role_error_samples.csv`).",
        f"- Trạng thái đánh giá trên nhãn độc lập: `{m03_eval['evaluation_status']}`"
        + (f" (Macro F1 = **{m03_eval['macro_f1']}**, Accuracy = **{m03_eval['accuracy']}**)." if m03_eval["macro_f1"] is not None else " (chưa có file nhãn tay; giữ nguyên `None` thay vì bịa chỉ số)."),
        "",
        "## 3. M05 — EDA & Tác động chuẩn hoá",
        f"- Trước chuẩn hoá (cột `skills` regex thô): {norm['raw_csv_jds_with_skills']:,} JD có kỹ năng ({norm['raw_unique_skills']} kỹ năng duy nhất).",
        f"- Sau chuẩn hoá (`skill_dictionary.v1.json`): {norm['normalized_jds_with_skills']:,} JD có kỹ năng ({norm['normalized_unique_skills']} kỹ năng duy nhất).",
        "",
        "### Các insight chính có bằng chứng JD",
    ]
    for ins in s["insights"]:
        lines.append(f"- **{ins['id']}**: {ins['statement']} *(Caveat: {ins['caveat']})*")

    lines += [
        "",
        "## 4. M07 & H2 — Role Profiles & Role Matching (Explore Mode)",
        f"- Trạng thái H2: `{h2_res['h2_status']}` (số truy vấn đánh giá: **{h2_res.get('n_queries', 0)}**).",
    ]
    if h2_res.get("note"):
        lines.append(f"- Ghi chú khoa học: {h2_res['note']}")
    metrics = h2_res.get("metrics") or {}
    if "baseline_overlap" in metrics:
        b = metrics["baseline_overlap"]
        w = metrics["weighted_structural"]
        lines += [
            "",
            "| Phương pháp | NDCG@3 | NDCG@5 | Recall@3 | Recall@5 |",
            "|---|---:|---:|---:|---:|",
            f"| Baseline (Simple Overlap) | {b['ndcg_3']['mean']} | {b['ndcg_5']['mean']} | {b['recall_3']['mean']} | {b['recall_5']['mean']} |",
            f"| Weighted Structural (TF-IDF + Cosine) | {w['ndcg_3']['mean']} | {w['ndcg_5']['mean']} | {w['recall_3']['mean']} | {w['recall_5']['mean']} |",
        ]

    report_path = out_dir / "P2_REPORT.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def run_pipeline(
    *,
    input_csv: Path = DEFAULT_DATASET,
    dictionary_path: Path = DEFAULT_DICTIONARY,
    taxonomy_path: Path = DEFAULT_TAXONOMY,
    gold_roles_csv: Path | None = None,
    profile_intake_csv: Path | None = None,
    profile_labels_csv: Path | None = None,
    skill_source: str = "dictionary",
    out_dir: Path = DEFAULT_OUT,
    min_jds: int = 30,
    seed: int = 4930,
) -> dict[str, Any]:
    """Execute full Person 2 pipeline (M03, M05, M07, H2) and write artifacts."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df, meta = load_jds(
        input_csv,
        skill_source=skill_source,
        dictionary_path=dictionary_path,
        taxonomy_path=taxonomy_path,
        roles=None,
    )
    export_extracted_skills(df, out_dir / "jd_skills_extracted.csv")

    # M03: Role Taxonomy & Classification audit/eval
    m03_audit = audit_role_classification(df, meta["taxonomy"])
    m03_audit["error_samples_df"].to_csv(out_dir / "role_error_samples.csv", index=False, encoding="utf-8-sig")
    if gold_roles_csv and Path(gold_roles_csv).is_file():
        gold_df = pd.read_csv(gold_roles_csv, encoding="utf-8-sig")
        m03_eval = evaluate_role_predictions(gold_df)
    else:
        m03_eval = evaluate_role_predictions(pd.DataFrame(columns=["manual_role", "primary_role"]))

    m03_summary = {k: v for k, v in m03_audit.items() if k != "error_samples_df"}
    m03_summary["evaluation"] = m03_eval
    (out_dir / "m03_role_evaluation.json").write_text(
        json.dumps(m03_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # M05: Market EDA & Skill Demand Knowledge
    eda_res = compute_eda(df, meta["skill_meta"], min_jds_for_comparison=min_jds)
    (out_dir / "eda_summary.json").write_text(
        json.dumps(eda_res["summary"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    eda_res["role_dist_df"].to_csv(out_dir / "eda_role_distribution.csv", index=False, encoding="utf-8-sig")
    eda_res["role_skill_df"].to_csv(out_dir / "role_skill_coverage.csv", index=False, encoding="utf-8-sig")
    plot_eda(eda_res, out_dir)

    # M07: Role Profiles & Explore-Mode Matching Demo + H2
    profiles = build_role_profiles(df, meta["taxonomy"], min_jds=min_jds)
    (out_dir / "role_profiles.json").write_text(
        json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    demo_explore = match_roles_explore(
        ["Python", "SQL", "Git"],
        df,
        profiles,
        meta["alias_lookup"],
        min_jds=min_jds,
        top_k=5,
        method="weighted_structural",
    )
    (out_dir / "explore_demo_example.json").write_text(
        json.dumps(demo_explore, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    h2_res = run_h2(
        df,
        meta["taxonomy"],
        meta["alias_lookup"],
        profile_intake_csv=profile_intake_csv,
        profile_labels_csv=profile_labels_csv,
        min_jds=min_jds,
        seed=seed,
    )
    (out_dir / "h2_results.json").write_text(
        json.dumps(h2_res, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    plot_h2_comparison(h2_res, out_dir / "h2_role_matching_comparison.png")

    _write_p2_report(out_dir, meta, m03_audit, m03_eval, eda_res, profiles, h2_res)

    return {
        "out_dir": str(out_dir),
        "total_jds": eda_res["summary"]["total_jds"],
        "jds_with_skills": eda_res["summary"]["jds_with_skills"],
        "sufficient_roles": len(eda_res["summary"]["sufficient_roles"]),
        "insufficient_roles": len(eda_res["summary"]["insufficient_roles"]),
        "m03_eval_status": m03_eval["evaluation_status"],
        "h2_status": h2_res["h2_status"],
        "h2_queries": h2_res.get("n_queries", 0),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--dictionary", type=Path, default=DEFAULT_DICTIONARY)
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    parser.add_argument("--gold-roles", type=Path, default=None)
    parser.add_argument("--profile-intake", type=Path, default=None)
    parser.add_argument("--profile-labels", type=Path, default=None)
    parser.add_argument("--skill-source", choices=["dictionary", "csv"], default="dictionary")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--min-jds", type=int, default=30)
    parser.add_argument("--seed", type=int, default=4930)
    args = parser.parse_args(argv)

    summary = run_pipeline(
        input_csv=args.input,
        dictionary_path=args.dictionary,
        taxonomy_path=args.taxonomy,
        gold_roles_csv=args.gold_roles,
        profile_intake_csv=args.profile_intake,
        profile_labels_csv=args.profile_labels,
        skill_source=args.skill_source,
        out_dir=args.out_dir,
        min_jds=args.min_jds,
        seed=args.seed,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
