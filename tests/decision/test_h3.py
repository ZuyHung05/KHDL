"""Unit tests for H3 evaluation pipeline and leak-free protocol."""
from __future__ import annotations

import pandas as pd

from src.decision.data_loader import load_skill_dictionary
from src.decision.h3_experiment import run_h3_experiment


def _synthetic_h3_corpus(n_clusters: int = 50) -> pd.DataFrame:
    rows = []
    for i in range(n_clusters):
        skills = ["Docker", "PostgreSQL", "Git"] if i % 2 == 0 else ["Docker", "Redis", "CI/CD", "Agile"]
        if i % 5 == 0:
            skills = ["Python", "PostgreSQL", "Linux", "Agile", "Scrum"]
        rows.append({
            "jd_id": f"syn_{i}",
            "primary_role": "Backend",
            "role_family": "Software Engineering",
            "seniority_norm": "junior",
            "location_list": ["ha_noi"],
            "duplicate_cluster_id": f"clus_{i // 2}",
            "skill_list": skills,
            "skill_set": frozenset(skills),
            "extracted_skill_count": len(skills),
        })
    return pd.DataFrame(rows)


def test_h3_pipeline_zero_leakage_and_zero_violations():
    df = _synthetic_h3_corpus(80)
    _, _, skill_meta, alias_lookup = load_skill_dictionary()
    costs = {
        "Docker": {"hours": 12.0},
        "PostgreSQL": {"hours": 14.0},
        "Git": {"hours": 6.0},
        "Redis": {"hours": 8.0},
        "CI/CD": {"hours": 12.0},
        "Agile": {"hours": 6.0},
        "Scrum": {"hours": 6.0},
        "Linux": {"hours": 16.0},
        "Python": {"hours": 28.0},
    }
    res = run_h3_experiment(
        df,
        alias_lookup,
        costs,
        skill_meta=skill_meta,
        budgets=(12.0, 24.0),
        min_train_jds=15,
        min_test_jds=10,
        seed=4930,
    )
    assert res["split_info"]["cluster_overlap_leakage"] == 0
    assert res["main_results"]["n_trials"] > 0
    assert res["main_results"]["total_constraint_violations"] == 0
    assert "technical_skills_only" in res["ablations"]
    assert "cost_perturbation_25pct" in res["ablations"]
