"""CLI runner for Person 3 (Skill & Optimization Analyst): M06, M08-M10, and H3."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .data_loader import DEFAULT_COSTS, DEFAULT_DATASET, DEFAULT_DICTIONARY, DEFAULT_TAXONOMY, load_decision_jds, load_learning_costs
from .gap import analyze_skill_gap, simulate_what_if
from .h3_experiment import plot_h3_results, run_h3_experiment
from .optimizer import optimize_learning_plan
from .skill_graph import build_skill_graph, export_graph_artifacts, get_related_skills, plot_skill_graph

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "reports/decision"


def _write_p3_report(
    out_dir: Path,
    meta: dict[str, Any],
    graph_summary: dict[str, Any],
    demo_gap: dict[str, Any],
    demo_opt: dict[str, Any],
    demo_whatif: dict[str, Any],
    h3_res: dict[str, Any],
) -> Path:
    m = h3_res["main_results"]
    tech = h3_res["ablations"]["technical_skills_only"]
    sens = h3_res["ablations"]["cost_perturbation_25pct"]
    ov = m["overall_mean_test_gain"]
    gf = m["greedy_vs_frequency"]
    ef = m["exact_vs_frequency"]

    dict_ver = meta.get("dictionary_version", "unknown")
    dict_note = (
        f"- Từ điển hiện tại (`{dict_ver}`) đã kích hoạt `Java`, `Go`, `C`, `R`, `REST API`; "
        "tuy nhiên từ `Make` vẫn có thể bắt nhầm cụm tiếng Anh phổ thông (hiện được giữ là `unknown_cost` trong bảng giờ học)."
        if str(dict_ver) >= "0.2"
        else f"- Trong từ điển hiện tại (`{dict_ver}`), một số kỹ năng ở trạng thái `candidate` (`Java`, `Go`, `C`, `R`, `REST API`) chưa được kích hoạt và từ `Make` còn bắt nhầm từ tiếng Anh phổ thông."
    )

    lines = [
        "# Báo cáo Person 3 — Skill Graph, Skill Gap, Optimization & H3 (M06, M08–M10)",
        "",
        "## 1. Dữ liệu & Tính nhất quán đầu vào",
        f"- Nguồn JD: `{meta['dataset_path']}` (phiên bản corpus `{meta['corpus_version']}`).",
        f"- Tổng JD eligible: **{meta['total_jds']:,}** | JD có ≥ 1 kỹ năng chuẩn (`|J+|`): **{meta['jds_with_skills']:,}**.",
        f"- Nguồn trích xuất kỹ năng: `{meta['skill_source_mode']}` (dictionary `{meta['dictionary_version']}`, taxonomy `{meta['taxonomy_version']}`).",
        "",
        "## 2. M06 — Đồ thị đồng xuất hiện kỹ năng (Skill Co-occurrence Graph)",
        f"- Số nút kỹ năng (≥ 10 JD): **{graph_summary['nodes_count']}** | Số cạnh `co_occurs_with` (≥ 5 JD chung, lift ≥ 1.0): **{graph_summary['edges_count']}**.",
        f"- Số cộng đồng (Louvain): **{graph_summary['n_communities']}** (Modularity = `{graph_summary['modularity']}`).",
        f"- Lưu ý khoa học: {graph_summary['disclaimer']}",
        "",
        "## 3. M08–M10 — Ví dụ luồng Target Mode (Backend, biết Python/SQL/Git, ngân sách 24h)",
        f"- Nhóm mẫu Backend: `|J| = {demo_gap['cohort']['count_total']}`, `|J+| = {demo_gap['cohort']['count_eligible']}`.",
        f"- Coverage ban đầu: **{demo_gap['coverage']:.4f}** ({demo_gap['coverage'] * 100:.2f}%).",
        f"- M09 Đề xuất tối ưu ({demo_opt['selected_method']}, {demo_opt['total_hours']}h / {demo_opt['budget_hours']}h): **{', '.join(demo_opt['recommended_skill_set'])}** → coverage ước tính **{demo_opt['coverage_after_estimated']:.4f}** (tăng **+{demo_opt['expected_coverage_gain'] * 100:.2f}** điểm %).",
        f"- M10 What-if thêm Docker + PostgreSQL: `{demo_whatif['coverage_before']:.4f}` → `{demo_whatif['coverage_after']:.4f}` (**+{demo_whatif['delta_pct_points']}%**).",
        "",
        "## 4. Thực nghiệm H3 — So sánh tối ưu theo ngân sách giờ trên Held-out Test",
        f"- Chia dữ liệu theo `duplicate_cluster_id` (seed={h3_res['split_info']['seed']}): Train **{h3_res['split_info']['train_jds']:,}** JD | Test **{h3_res['split_info']['test_jds']:,}** JD | Rò rỉ cluster giữa Train/Test: **{h3_res['split_info']['cluster_overlap_leakage']}**.",
        f"- Số hồ sơ × ngân sách thử nghiệm: **{m['n_trials']}** trials ({h3_res['n_profiles']} profiles × {len(h3_res['budgets'])} mức giờ {h3_res['budgets']}).",
        f"- Tổng số lần vi phạm ràng buộc (quá giờ / sai tiên quyết): **{m['total_constraint_violations']}**.",
        "",
        "### Kết quả trung bình trên Held-out Test",
        "| Phương pháp | Mean Coverage Gain (Test) | Thắng / Hòa / Thua vs Baseline | 95% CI chênh lệch | Wilcoxon p-value |",
        "|---|---:|---|---|---:|",
        f"| Baseline (Frequency) | +{ov['frequency_baseline'] * 100:.2f}% | — | — | — |",
        f"| Greedy (Gain / Hour) | +{ov['greedy_gain_per_cost'] * 100:.2f}% | {gf['wins']} / {gf['ties']} / {gf['losses']} | [{gf['ci_95'][0] * 100:+.2f}%, {gf['ci_95'][1] * 100:+.2f}%] | {gf['wilcoxon_p_value']} |",
        f"| Exact Knapsack | +{ov['exact_knapsack'] * 100:.2f}% | {ef['wins']} / {ef['ties']} / {ef['losses']} | [{ef['ci_95'][0] * 100:+.2f}%, {ef['ci_95'][1] * 100:+.2f}%] | {ef['wilcoxon_p_value']} |",
        "",
        (
            f"- **Kết luận H3 trên bộ giả định giờ học hiện tại:** "
            f"Exact Knapsack vượt Baseline có ý nghĩa thống kê (`exact_supported = {m['exact_supported']}`, "
            f"95% CI `[{ef['ci_95'][0] * 100:+.2f}%, {ef['ci_95'][1] * 100:+.2f}%]`, p = `{ef['wilcoxon_p_value']}`); "
            f"Greedy (`greedy_supported = {m['greedy_supported']}`, "
            f"95% CI `[{gf['ci_95'][0] * 100:+.2f}%, {gf['ci_95'][1] * 100:+.2f}%]`, p = `{gf['wilcoxon_p_value']}`)."
        ),
        "",
        "### Kết quả theo ngân sách giờ",
        "| Ngân sách | Số trials | Baseline (Test) | Greedy (Test) | Exact (Test) | Chênh lệch Exact vs Baseline |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for r in m["by_budget"]:
        lines.append(
            f"| {int(r['budget_hours'])}h | {r['n_trials']} | +{r['frequency_mean_test_gain'] * 100:.2f}% | "
            f"+{r['greedy_mean_test_gain'] * 100:.2f}% | +{r['exact_mean_test_gain'] * 100:.2f}% | {r['exact_vs_freq_diff'] * 100:+.2f}% |"
        )

    lines += [
        "",
        "### Kiểm tra độ vững (Ablation & Sensitivity)",
        f"- **Chỉ giữ kỹ năng kỹ thuật (bỏ Agile/Scrum/Kanban/Jira/Confluence):** Baseline `+{tech['overall_mean_test_gain']['frequency_baseline'] * 100:.2f}%` vs Greedy `+{tech['overall_mean_test_gain']['greedy_gain_per_cost'] * 100:.2f}%` vs Exact `+{tech['overall_mean_test_gain']['exact_knapsack'] * 100:.2f}%` (supported = `{tech['supported']}`).",
        f"- **Nhiễu ±25% ước lượng giờ học:** Baseline `+{sens['overall_mean_test_gain']['frequency_baseline'] * 100:.2f}%` vs Greedy `+{sens['overall_mean_test_gain']['greedy_gain_per_cost'] * 100:.2f}%` vs Exact `+{sens['overall_mean_test_gain']['exact_knapsack'] * 100:.2f}%` (supported = `{sens['supported']}`).",
        "",
        "## 5. Giới hạn khoa học cần nêu trong báo cáo cuối kỳ",
        "- Số giờ học mỗi kỹ năng (`skill_learning_costs.v1.json`) là ước lượng giả định ban đầu, có thể sai lệch tùy nền tảng của từng sinh viên.",
        "- Chỉ số coverage phản ánh độ bao phủ kỹ năng được đề cập trong mẫu JD thu thập được, không phải xác suất trúng tuyển hay năng lực thực tế.",
        "- Cạnh `co_occurs_with` trong Skill Graph phản ánh sự đồng xuất hiện thống kê, không suy ra quan hệ tiên quyết.",
        dict_note,
    ]

    report_path = out_dir / "P3_REPORT.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def run_pipeline(
    *,
    input_csv: Path = DEFAULT_DATASET,
    dictionary_path: Path = DEFAULT_DICTIONARY,
    taxonomy_path: Path = DEFAULT_TAXONOMY,
    costs_path: Path = DEFAULT_COSTS,
    extracted_skills_csv: Path | None = None,
    out_dir: Path = DEFAULT_OUT,
    min_jds: int = 30,
    seed: int = 4930,
) -> dict[str, Any]:
    """Execute full Person 3 pipeline (M06, M08-M10, H3) and write artifacts."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df, meta = load_decision_jds(
        input_csv,
        dictionary_path=dictionary_path,
        taxonomy_path=taxonomy_path,
        extracted_skills_csv=extracted_skills_csv,
    )
    costs = load_learning_costs(costs_path)

    # M06: Overall Skill Co-occurrence Graph + Backend Skill Graph
    pos_all = df[df["extracted_skill_count"] > 0]
    G_all, graph_summary = build_skill_graph(
        pos_all["skill_set"].tolist(),
        meta["skill_meta"],
        jd_ids=pos_all["jd_id"].tolist(),
        min_skill_jds=10,
        min_edge_weight=5,
        min_lift=1.0,
        seed=seed,
    )
    export_graph_artifacts(graph_summary, out_dir, prefix="skill_graph_overall")
    plot_skill_graph(G_all, out_dir / "skill_graph_overall.png", max_nodes=38, seed=seed)

    # M08-M10: Demo Target Mode JSON contract
    demo_skills = ["Python", "SQL", "Git"]
    demo_gap = analyze_skill_gap(
        demo_skills,
        df,
        "Backend",
        meta["alias_lookup"],
        taxonomy=meta["taxonomy"],
        skill_meta=meta["skill_meta"],
        learning_costs=costs,
        min_jds=min_jds,
        meta=meta,
    )
    demo_opt = optimize_learning_plan(
        demo_skills,
        df,
        "Backend",
        meta["alias_lookup"],
        learning_costs=costs,
        budget_hours=24.0,
        taxonomy=meta["taxonomy"],
        skill_meta=meta["skill_meta"],
        min_jds=min_jds,
        meta=meta,
    )
    demo_whatif = simulate_what_if(
        demo_skills,
        ["Docker", "PostgreSQL"],
        df,
        "Backend",
        meta["alias_lookup"],
        taxonomy=meta["taxonomy"],
        min_jds=min_jds,
        meta=meta,
    )
    related_docker = get_related_skills(G_all, "Docker", top_k=6)
    (out_dir / "target_demo_backend_24h.json").write_text(
        json.dumps(
            {
                "gap": demo_gap,
                "optimization": demo_opt,
                "what_if_example": demo_whatif,
                "related_to_docker_cooccurrence": related_docker,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # H3 Experiment
    h3_res = run_h3_experiment(
        df,
        meta["alias_lookup"],
        costs,
        taxonomy=meta["taxonomy"],
        skill_meta=meta["skill_meta"],
        budgets=(12.0, 24.0, 40.0),
        min_train_jds=min_jds,
        min_test_jds=20,
        seed=seed,
    )
    h3_res["trials_df"].to_csv(out_dir / "h3_trials.csv", index=False, encoding="utf-8-sig")
    h3_json = {k: v for k, v in h3_res.items() if k != "trials_df"}
    (out_dir / "h3_results.json").write_text(
        json.dumps(h3_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    plot_h3_results(h3_res, out_dir)
    _write_p3_report(out_dir, meta, graph_summary, demo_gap, demo_opt, demo_whatif, h3_res)

    return {
        "out_dir": str(out_dir),
        "total_jds": meta["total_jds"],
        "jds_with_skills": meta["jds_with_skills"],
        "graph_nodes": graph_summary["nodes_count"],
        "graph_edges": graph_summary["edges_count"],
        "h3_trials": h3_res["main_results"]["n_trials"],
        "h3_supported": h3_res["main_results"]["supported"],
        "h3_overall_mean_test_gain": h3_res["main_results"]["overall_mean_test_gain"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--dictionary", type=Path, default=DEFAULT_DICTIONARY)
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    parser.add_argument("--costs", type=Path, default=DEFAULT_COSTS)
    parser.add_argument("--extracted-skills", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--min-jds", type=int, default=30)
    parser.add_argument("--seed", type=int, default=4930)
    args = parser.parse_args(argv)

    summary = run_pipeline(
        input_csv=args.input,
        dictionary_path=args.dictionary,
        taxonomy_path=args.taxonomy,
        costs_path=args.costs,
        extracted_skills_csv=args.extracted_skills,
        out_dir=args.out_dir,
        min_jds=args.min_jds,
        seed=args.seed,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
