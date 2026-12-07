"""Offline unit tests for Person 2 mining modules."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.mining.association import generate_rules, mine_frequent_itemsets, mine_rules_by_role
from src.mining.eda import compute_eda
from src.mining.h2_experiment import run_h2
from src.mining.loader import load_jds
from src.mining.run import run_pipeline
from src.mining.skill_graph import build_skill_graph


def _write_sample_csv(path: Path) -> None:
    rows = [
        {"jd_id": "1", "primary_role": "Backend", "seniority_norm": "junior", "location_norm": '["ho_chi_minh"]', "skills": "Java; SQL; Docker", "duties": "Build backend APIs with Java, Spring Boot, SQL and Docker", "requirements": "Git experience", "jd_text": ""},
        {"jd_id": "2", "primary_role": "Backend", "seniority_norm": "intern", "location_norm": '["ha_noi"]', "skills": "Java; SQL", "duties": "Develop Java and Spring Boot services with SQL", "requirements": "Docker and Git", "jd_text": ""},
        {"jd_id": "3", "primary_role": "Backend", "seniority_norm": "fresher", "location_norm": '["ho_chi_minh"]', "skills": "Java; Docker", "duties": "Backend Java Spring Boot microservices and Docker", "requirements": "SQL", "jd_text": ""},
        {"jd_id": "4", "primary_role": "Frontend", "seniority_norm": "junior", "location_norm": '["da_nang"]', "skills": "React; TypeScript", "duties": "Build UI with React, TypeScript, HTML and CSS", "requirements": "Git", "jd_text": ""},
        {"jd_id": "5", "primary_role": "Frontend", "seniority_norm": "", "location_norm": '["ho_chi_minh"]', "skills": "React; TypeScript", "duties": "Frontend React TypeScript and CSS", "requirements": "HTML", "jd_text": ""},
        {"jd_id": "6", "primary_role": "Frontend", "seniority_norm": "senior", "location_norm": '["ha_noi"]', "skills": "React; TypeScript", "duties": "Lead React TypeScript HTML CSS architecture", "requirements": "", "jd_text": ""},
        {"jd_id": "7", "primary_role": "QA/Testing", "seniority_norm": "junior", "location_norm": '["ho_chi_minh"]', "skills": "Selenium; SQL", "duties": "Automated testing with Selenium and Postman", "requirements": "SQL", "jd_text": ""},
        {"jd_id": "8", "primary_role": "Data Analyst/BI", "seniority_norm": "fresher", "location_norm": '[]', "skills": "Python; SQL", "duties": "Analyze data using Python, SQL, Power BI", "requirements": "Excel", "jd_text": ""},
        {"jd_id": "9", "primary_role": "Cloud", "seniority_norm": "senior", "location_norm": '["ha_noi"]', "skills": "AWS", "duties": "Cloud AWS", "requirements": "", "jd_text": ""},
    ]
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")


def test_loader_dictionary_and_csv_modes(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    _write_sample_csv(csv_path)

    df_dict, meta_dict = load_jds(csv_path, skill_source="dictionary")
    assert meta_dict["total_eligible_jds"] == 9
    assert meta_dict["filtered_jds"] == 8  # excludes Cloud
    assert "Spring Boot" in df_dict.loc[0, "skill_list"]
    assert df_dict["is_entry_level"].sum() == 6

    df_csv, meta_csv = load_jds(csv_path, skill_source="csv")
    assert meta_csv["filtered_jds"] == 8
    assert df_csv.loc[0, "skill_list"] == ["Java", "SQL", "Docker"]


def test_eda_and_association_rules(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    _write_sample_csv(csv_path)
    df, meta = load_jds(csv_path, skill_source="dictionary")

    eda = compute_eda(df, meta["skill_meta"])
    assert eda["summary"]["total_jds"] == 8
    assert eda["summary"]["role_counts"]["Backend"] == 3
    be_cov = eda["role_skill_df"]
    be_sql = be_cov[(be_cov["primary_role"] == "Backend") & (be_cov["scope"] == "all") & (be_cov["skill"] == "SQL")]
    assert float(be_sql["coverage_pct"].iloc[0]) == 100.0

    txs = [set(xs) for xs in df["skill_list"]]
    n, freq = mine_frequent_itemsets(txs, min_support=0.25, min_count=2, max_len=2)
    assert n == 8
    rules = generate_rules(n, freq, min_confidence=0.5, min_lift=1.1)
    assert any(r["antecedents"] == "React" and r["consequents"] == "TypeScript" for r in rules)

    rules_df = mine_rules_by_role(df, min_support=0.25, min_count=2, min_confidence=0.5, min_lift=1.0)
    assert not rules_df.empty


def test_skill_graph_h2_and_pipeline(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    _write_sample_csv(csv_path)
    df, meta = load_jds(csv_path, skill_source="dictionary")
    txs = [set(xs) for xs in df["skill_list"]]

    G, stats = build_skill_graph(txs, meta["skill_meta"], min_skill_jds=2, min_edge_weight=2, seed=42)
    assert stats["nodes"] >= 5
    assert stats["edges"] >= 4
    assert stats["n_communities"] >= 2

    h2 = run_h2(txs, G, stats, meta["skill_meta"], min_skill_jds=2, min_edge_weight=2, n_permutations=10, n_bootstraps=5, seed=42)
    assert h2["hypothesis"] == "H2"
    assert "null_model_comparison" in h2
    assert "stability" in h2

    out_dir = tmp_path / "out"
    res = run_pipeline(
        input_csv=csv_path,
        out_dir=out_dir,
        min_support=0.25,
        min_rule_count=2,
        min_confidence=0.5,
        min_lift=1.05,
        min_skill_jds=2,
        min_edge_weight=2,
        n_permutations=10,
        n_bootstraps=5,
        seed=42,
    )
    assert res["filtered_jds"] == 8
    for expected in (
        "jd_skills_extracted.csv",
        "eda_summary.json",
        "eda_role_distribution.csv",
        "role_skill_coverage.csv",
        "association_rules.csv",
        "skill_graph.json",
        "skill_communities.csv",
        "h2_results.json",
        "H2_REPORT.md",
    ):
        assert (out_dir / expected).is_file(), f"Missing {expected}"
    graph_payload = json.loads((out_dir / "skill_graph.json").read_text(encoding="utf-8"))
    assert "nodes" in graph_payload and "links" in graph_payload
