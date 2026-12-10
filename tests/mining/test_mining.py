"""Offline unit tests for Person 2 (Role & Market Analyst: M03, M05, M07, H2)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.mining.eda import compute_eda
from src.mining.h2_experiment import ndcg_at_k, recall_at_k, run_h2
from src.mining.loader import canonicalize_user_skills, load_jds
from src.mining.role_eval import audit_role_classification, evaluate_role_predictions
from src.mining.role_matching import build_role_profiles, match_roles_explore
from src.mining.run import run_pipeline


def _write_sample_csv(path: Path) -> None:
    rows = [
        {"jd_id": "1", "primary_role": "Backend", "role_family": "Software Engineering", "role_confidence": "high_heuristic", "seniority_norm": "junior", "location_norm": '["ho_chi_minh"]', "skills": "SQL; Docker", "duties": "Build backend APIs with Spring Boot, SQL and Docker", "requirements": "Git experience", "jd_text": ""},
        {"jd_id": "2", "primary_role": "Backend", "role_family": "Software Engineering", "role_confidence": "high_heuristic", "seniority_norm": "intern", "location_norm": '["ha_noi"]', "skills": "SQL", "duties": "Develop Spring Boot services with SQL", "requirements": "Docker and Git", "jd_text": ""},
        {"jd_id": "3", "primary_role": "Backend", "role_family": "Software Engineering", "role_confidence": "title_heuristic", "seniority_norm": "fresher", "location_norm": '["ho_chi_minh"]', "skills": "Docker", "duties": "Backend Spring Boot microservices and Docker", "requirements": "SQL", "jd_text": ""},
        {"jd_id": "4", "primary_role": "Frontend", "role_family": "Software Engineering", "role_confidence": "high_heuristic", "seniority_norm": "junior", "location_norm": '["da_nang"]', "skills": "React; TypeScript", "duties": "Build UI with React, TypeScript, HTML and CSS", "requirements": "Git", "jd_text": ""},
        {"jd_id": "5", "primary_role": "Frontend", "role_family": "Software Engineering", "role_confidence": "title_heuristic", "seniority_norm": "", "location_norm": '["ho_chi_minh"]', "skills": "React; TypeScript", "duties": "Frontend React TypeScript and CSS", "requirements": "HTML", "jd_text": ""},
        {"jd_id": "6", "primary_role": "Frontend", "role_family": "Software Engineering", "role_confidence": "high_heuristic", "seniority_norm": "senior", "location_norm": '["ha_noi"]', "skills": "React; TypeScript", "duties": "Lead React TypeScript HTML CSS architecture", "requirements": "", "jd_text": ""},
        {"jd_id": "7", "primary_role": "DevOps/SRE", "role_family": "Infrastructure & Security", "role_confidence": "high_heuristic", "seniority_norm": "junior", "location_norm": '["ha_noi"]', "skills": "Docker; Kubernetes", "duties": "Manage Kubernetes, Terraform, CI/CD pipelines", "requirements": "Linux and Docker", "jd_text": ""},
        {"jd_id": "8", "primary_role": "Cloud", "role_family": "Infrastructure & Security", "role_confidence": "title_heuristic", "seniority_norm": "senior", "location_norm": '["ha_noi"]', "skills": "AWS", "duties": "Cloud AWS", "requirements": "", "jd_text": ""},
        {"jd_id": "9", "primary_role": "Backend", "role_family": "Software Engineering", "role_confidence": "body_only_heuristic", "seniority_norm": "", "location_norm": '[]', "skills": "", "duties": "General office support", "requirements": "", "jd_text": ""},
        {"jd_id": "10", "primary_role": "unknown", "role_family": "unknown", "role_confidence": "insufficient_evidence", "seniority_norm": "", "location_norm": '[]', "skills": "", "duties": "Software role", "requirements": "", "jd_text": ""},
    ]
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")


def test_open_taxonomy_loader_and_m05_eda(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    _write_sample_csv(csv_path)

    df, meta = load_jds(csv_path, skill_source="dictionary")
    assert meta["filtered_jds"] == 10  # open taxonomy keeps all roles including unknown and Cloud
    assert "Spring Boot" in df.loc[0, "skill_list"]
    assert df.loc[9, "seniority_norm"] == "unknown"  # TC12: unknown stays unknown

    eda = compute_eda(df, meta["skill_meta"], min_jds_for_comparison=3)
    assert "Backend" in eda["summary"]["sufficient_roles"]
    assert "Frontend" in eda["summary"]["sufficient_roles"]
    assert "Cloud" in eda["summary"]["insufficient_roles"]  # only 1 JD < 3
    assert eda["summary"]["unknown_role_jds"] == 1

    # TC03: JD 9 (Backend, 0 skills) is counted in total_jds (4) but NOT in |J+| (3)
    be_cov = eda["role_skill_df"]
    be_sql = be_cov[(be_cov["primary_role"] == "Backend") & (be_cov["scope"] == "all") & (be_cov["skill"] == "SQL")]
    assert int(be_sql["role_total_jds"].iloc[0]) == 4
    assert int(be_sql["role_jds_with_skills"].iloc[0]) == 3
    assert float(be_sql["coverage_pct"].iloc[0]) == 100.0


def test_m03_role_evaluation(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    _write_sample_csv(csv_path)
    df, meta = load_jds(csv_path)

    audit = audit_role_classification(df, meta["taxonomy"])
    assert audit["unknown_role_jds"] == 1
    assert audit["review_queue_count"] >= 2  # includes body_only_heuristic and unknown

    pending = evaluate_role_predictions(pd.DataFrame(columns=["manual_role", "primary_role"]))
    assert pending["evaluation_status"] == "pending_human_labels"
    assert pending["macro_f1"] is None

    gold = pd.DataFrame({
        "manual_role": ["Backend", "Backend", "Frontend", "Frontend"],
        "primary_role": ["Backend", "Frontend", "Frontend", "Frontend"],
    })
    res = evaluate_role_predictions(gold, min_support=1)
    assert res["evaluation_status"] == "evaluated"
    assert res["accuracy"] == 0.75
    assert 0.0 < res["macro_f1"] < 1.0


def test_m07_role_matching_and_edge_cases(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    _write_sample_csv(csv_path)
    df, meta = load_jds(csv_path)
    profiles = build_role_profiles(df, meta["taxonomy"], min_jds=3)

    assert profiles["Backend"]["data_status"] == "sufficient"
    assert profiles["Cloud"]["data_status"] == "insufficient_data"

    # Canonicalization respects context (JavaScript != Java)
    canon, unrec = canonicalize_user_skills(["js", "React", "UnknownTool123"], meta["alias_lookup"])
    assert "React" in canon
    assert "UnknownTool123" in unrec

    # TC01: Empty skills does not crash, coverage 0, warns not_declared
    empty_res = match_roles_explore([], df, profiles, meta["alias_lookup"], min_jds=3)
    assert empty_res["status"] == "ok"
    assert empty_res["role_candidates"][0]["score"] == 0.0
    assert any("not_declared" in w for w in empty_res["warnings"])
    assert any("close_scores" in w for w in empty_res["warnings"])  # TC13: both 0.0

    # Normal Explore query
    be_res = match_roles_explore(["Spring Boot", "SQL", "Docker"], df, profiles, meta["alias_lookup"], min_jds=3)
    assert be_res["role_candidates"][0]["role_name"] == "Backend"
    # TC02: Cloud & DevOps/SRE (n=1 < 3) are in insufficient_roles, never scored as sufficient
    insuff_names = {r["role_name"] for r in be_res["insufficient_roles"]}
    assert "Cloud" in insuff_names


def test_h2_metrics_and_pipeline_end_to_end(tmp_path: Path) -> None:
    assert round(ndcg_at_k(["r1", "r2"], {"r1": 3.0, "r2": 1.0}, 2), 4) == 1.0
    assert recall_at_k(["r1", "r3"], {"r1": 2.0, "r2": 1.0}, 2) == 0.5

    csv_path = tmp_path / "sample.csv"
    _write_sample_csv(csv_path)
    out_dir = tmp_path / "out"
    res = run_pipeline(input_csv=csv_path, out_dir=out_dir, min_jds=3, seed=42)
    assert res["total_jds"] == 10
    assert res["m03_eval_status"] == "pending_human_labels"

    for fname in (
        "jd_skills_extracted.csv",
        "role_error_samples.csv",
        "m03_role_evaluation.json",
        "eda_summary.json",
        "eda_role_distribution.csv",
        "role_skill_coverage.csv",
        "role_profiles.json",
        "explore_demo_example.json",
        "h2_results.json",
        "P2_REPORT.md",
    ):
        assert (out_dir / fname).is_file(), f"Missing {fname}"
