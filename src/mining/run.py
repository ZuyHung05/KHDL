"""CLI runner for Person 2 pipeline: EDA, Association Rules, Skill Graph, and H2."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .association import mine_rules_by_role, plot_top_rules
from .eda import compute_eda, plot_eda
from .h2_experiment import plot_h2_null, run_h2
from .loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, TARGET_ROLES, export_extracted_skills, load_jds
from .skill_graph import build_skill_graph, export_graph_artifacts, plot_skill_graph

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "reports/mining"


def _write_h2_report(
    out_dir: Path,
    meta: dict[str, Any],
    eda_res: dict[str, Any],
    rules_df,
    graph_stats: dict[str, Any],
    h2_res: dict[str, Any],
) -> Path:
    s = eda_res["summary"]
    nm = h2_res["null_model_comparison"]
    boot = h2_res["stability"].get("bootstrap", {})
    lines = [
        "# Báo cáo Phân tích & Thực nghiệm H2 (Người 2)",
        "",
        "## 1. Dữ liệu đầu vào",
        f"- Nguồn JD: `{meta['dataset_path']}` (tổng {meta['total_eligible_jds']:,} JD eligible).",
        f"- Phạm vi phân tích: {s['total_jds']:,} JD ({'4 nhóm nghề trọng tâm' if meta['roles_filter'] else 'toàn bộ nhóm nghề'}), trong đó {s['jds_with_skills']:,} JD trích xuất được kỹ năng (trung bình {s['avg_skills_per_jd']} kỹ năng/JD).",
        f"- Nguồn kỹ năng: `{meta['skill_source']}` (từ điển `{meta['dictionary_version']}`).",
        f"- Số JD cấp độ Intern/Fresher/Junior: {s['entry_level_jds']:,}.",
        "",
        "## 2. Kết quả Association Rules & Skill Graph",
        f"- Tổng số luật kết hợp tìm được: {len(rules_df):,} (trong đó {int((rules_df['scope'] == 'ALL_TARGET_ROLES').sum()) if not rules_df.empty else 0:,} luật toàn cục).",
        f"- Đồ thị đồng xuất hiện kỹ năng: **{graph_stats['nodes']}** nút (kỹ năng), **{graph_stats['edges']}** cạnh, mật độ `{graph_stats['density']}`.",
        f"- Số cụm kỹ năng (Louvain Communities): **{graph_stats['n_communities']}**, Modularity = **{graph_stats['modularity']}**.",
        "",
        "| Community ID | Số kỹ năng | Cụm kỹ năng đại diện |",
        "|---:|---:|---|",
    ]
    for c in graph_stats["communities"]:
        lines.append(f"| {c['community_id']} | {c['size']} | {', '.join(c['top_skills'][:6])} |")

    lines += [
        "",
        "## 3. Kiểm chứng giả thuyết H2",
        f"- Kết luận tự động: **{'Ủng hộ H2' if h2_res['supported'] else 'Chưa đủ bằng chứng ủng hộ H2'}**.",
        f"- So sánh Modularity với mô hình ngẫu nhiên ({nm['n_permutations']} lần hoán vị): thực tế = **{nm['observed_modularity']}**, trung bình ngẫu nhiên = **{nm['null_modularity_mean']}** (std = {nm['null_modularity_std']}), z-score = **{nm['modularity_z_score']}**, p-value = **{nm['modularity_p_value']}**.",
        f"- Lift trung bình trên các cạnh đồ thị: thực tế = **{nm['observed_mean_lift']}** (ngẫu nhiên = {nm['null_mean_lift']}); tỷ lệ cạnh có Lift > 1.0 = **{nm.get('observed_pct_edges_lift_gt_1', 0)}%**.",
        f"- Kiểm định Fisher một phía (hiệu chỉnh FDR < 0.05) trên top 30 cặp đồng xuất hiện: **{h2_res['significant_top_pairs_count']}/30** cặp có ý nghĩa thống kê.",
        f"- Độ ổn định Bootstrap ({boot.get('n_bootstraps', 0)} lần lấy mẫu {int(boot.get('subsample_ratio', 0.8)*100)}%): Spearman PageRank = **{boot.get('pagerank_spearman_mean', 0)} ± {boot.get('pagerank_spearman_std', 0)}**, Community ARI = **{boot.get('community_ari_mean', 0)} ± {boot.get('community_ari_std', 0)}**.",
        "",
        "## 4. Hạn chế cần lưu ý",
        "- Nhãn nghề và cấp độ là nhãn quy tắc (rule-based) từ Người 1; một tỷ lệ lớn JD không ghi rõ `seniority_norm` (`unknown`).",
        "- Trích xuất kỹ năng dựa trên khớp từ khoá/alias trong `skill_dictionary.v1.json`, chưa có hiệu chuẩn Precision/Recall từ kiểm toán thủ công.",
    ]
    report_path = out_dir / "H2_REPORT.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def run_pipeline(
    *,
    input_csv: Path = DEFAULT_DATASET,
    dictionary_path: Path = DEFAULT_DICTIONARY,
    skill_source: str = "dictionary",
    all_roles: bool = False,
    out_dir: Path = DEFAULT_OUT,
    min_support: float = 0.03,
    min_rule_count: int = 5,
    min_confidence: float = 0.30,
    min_lift: float = 1.05,
    min_skill_jds: int = 5,
    min_edge_weight: int = 3,
    n_permutations: int = 40,
    n_bootstraps: int = 20,
    seed: int = 4930,
) -> dict[str, Any]:
    """Execute the full Person 2 pipeline and write all handoff artifacts."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    roles = None if all_roles else TARGET_ROLES
    df, meta = load_jds(
        input_csv,
        skill_source=skill_source,
        dictionary_path=dictionary_path,
        roles=roles,
    )
    export_extracted_skills(df, out_dir / "jd_skills_extracted.csv")

    # 1. EDA
    eda_res = compute_eda(df, meta["skill_meta"])
    (out_dir / "eda_summary.json").write_text(
        json.dumps(eda_res["summary"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    eda_res["role_dist_df"].to_csv(out_dir / "eda_role_distribution.csv", index=False, encoding="utf-8-sig")
    eda_res["role_skill_df"].to_csv(out_dir / "role_skill_coverage.csv", index=False, encoding="utf-8-sig")
    plot_eda(eda_res, out_dir)

    # 2. Association Rules
    rules_df = mine_rules_by_role(
        df,
        min_support=min_support,
        min_count=min_rule_count,
        min_confidence=min_confidence,
        min_lift=min_lift,
    )
    rules_df.to_csv(out_dir / "association_rules.csv", index=False, encoding="utf-8-sig")
    plot_top_rules(rules_df, out_dir / "association_top_rules.png")

    # 3. Skill Co-occurrence Graph
    transactions = [set(xs) for xs in df["skill_list"] if xs]
    G, graph_stats = build_skill_graph(
        transactions,
        meta["skill_meta"],
        min_skill_jds=min_skill_jds,
        min_edge_weight=min_edge_weight,
        seed=seed,
    )
    export_graph_artifacts(G, graph_stats, out_dir)
    plot_skill_graph(G, graph_stats, out_dir / "skill_graph.png")

    # 4. H2 Experiment
    h2_res = run_h2(
        transactions,
        G,
        graph_stats,
        meta["skill_meta"],
        min_skill_jds=min_skill_jds,
        min_edge_weight=min_edge_weight,
        n_permutations=n_permutations,
        n_bootstraps=n_bootstraps,
        seed=seed,
    )
    (out_dir / "h2_results.json").write_text(
        json.dumps(h2_res, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    plot_h2_null(h2_res, out_dir / "h2_null_vs_observed.png")
    _write_h2_report(out_dir, meta, eda_res, rules_df, graph_stats, h2_res)

    return {
        "out_dir": str(out_dir),
        "filtered_jds": meta["filtered_jds"],
        "jds_with_skills": meta["jds_with_skills"],
        "rules_count": len(rules_df),
        "graph_nodes": graph_stats["nodes"],
        "graph_edges": graph_stats["edges"],
        "modularity": graph_stats["modularity"],
        "h2_supported": h2_res["supported"],
        "h2_p_value": h2_res["null_model_comparison"]["modularity_p_value"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--dictionary", type=Path, default=DEFAULT_DICTIONARY)
    parser.add_argument("--skill-source", choices=["dictionary", "csv"], default="dictionary")
    parser.add_argument("--all-roles", action="store_true", help="Include all eligible roles instead of the 4 target roles")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--min-support", type=float, default=0.03)
    parser.add_argument("--min-rule-count", type=int, default=5)
    parser.add_argument("--min-confidence", type=float, default=0.30)
    parser.add_argument("--min-lift", type=float, default=1.05)
    parser.add_argument("--min-skill-jds", type=int, default=5)
    parser.add_argument("--min-edge-weight", type=int, default=3)
    parser.add_argument("--permutations", type=int, default=40)
    parser.add_argument("--bootstraps", type=int, default=20)
    parser.add_argument("--seed", type=int, default=4930)
    args = parser.parse_args(argv)

    summary = run_pipeline(
        input_csv=args.input,
        dictionary_path=args.dictionary,
        skill_source=args.skill_source,
        all_roles=args.all_roles,
        out_dir=args.out_dir,
        min_support=args.min_support,
        min_rule_count=args.min_rule_count,
        min_confidence=args.min_confidence,
        min_lift=args.min_lift,
        min_skill_jds=args.min_skill_jds,
        min_edge_weight=args.min_edge_weight,
        n_permutations=args.permutations,
        n_bootstraps=args.bootstraps,
        seed=args.seed,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
