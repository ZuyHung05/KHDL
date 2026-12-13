"""Unit tests for data_loader, M08 Skill Gap, and M10 What-if Simulator."""
from __future__ import annotations

import pandas as pd
import pytest

from src.decision.data_loader import (
    canonicalize_user_skills,
    extract_skills_from_text,
    load_decision_jds,
    load_learning_costs,
    load_role_taxonomy,
    load_skill_dictionary,
    split_train_test_by_cluster,
)
from src.decision.gap import analyze_skill_gap, compute_coverage, simulate_what_if


def _toy_df() -> pd.DataFrame:
    rows = [
        {
            "jd_id": "jd_1",
            "primary_role": "Backend",
            "role_family": "Software Engineering",
            "seniority_norm": "intern",
            "location_list": ["ha_noi"],
            "duplicate_cluster_id": "c1",
            "skill_list": ["Python", "SQL", "Docker"],
            "skill_set": frozenset({"Python", "SQL", "Docker"}),
            "extracted_skill_count": 3,
        },
        {
            "jd_id": "jd_2",
            "primary_role": "Backend",
            "role_family": "Software Engineering",
            "seniority_norm": "fresher",
            "location_list": ["ho_chi_minh"],
            "duplicate_cluster_id": "c2",
            "skill_list": ["Python", "PostgreSQL"],
            "skill_set": frozenset({"Python", "PostgreSQL"}),
            "extracted_skill_count": 2,
        },
        {
            "jd_id": "jd_3",
            "primary_role": "Backend",
            "role_family": "Software Engineering",
            "seniority_norm": "unknown",
            "location_list": [],
            "duplicate_cluster_id": "c3",
            "skill_list": [],
            "skill_set": frozenset(),
            "extracted_skill_count": 0,
        },
        {
            "jd_id": "jd_4",
            "primary_role": "Cloud",
            "role_family": "Infrastructure & Security",
            "seniority_norm": "junior",
            "location_list": ["ha_noi"],
            "duplicate_cluster_id": "c4",
            "skill_list": ["Amazon Web Services", "Terraform"],
            "skill_set": frozenset({"Amazon Web Services", "Terraform"}),
            "extracted_skill_count": 2,
        },
    ]
    return pd.DataFrame(rows)


def test_hand_calculated_coverage_and_empty_jplus():
    # J+ has jd_1 (3 skills) and jd_2 (2 skills). User knows Python.
    # C(S, J+) = (1/3 + 1/2) / 2 = 5/12 = 0.416666...
    sets = [frozenset({"Python", "SQL", "Docker"}), frozenset({"Python", "PostgreSQL"}), frozenset()]
    cov = compute_coverage(["Python"], sets)
    assert cov == pytest.approx(5 / 12, rel=1e-6)

    # TC03: empty J+ must return 0.0 without ZeroDivisionError
    assert compute_coverage(["Python"], [frozenset(), frozenset()]) == 0.0
    assert compute_coverage([], sets) == 0.0


def test_tc01_empty_user_skills_no_crash():
    df = _toy_df()
    _, _, _, alias_lookup = load_skill_dictionary()
    res = analyze_skill_gap([], df, "Backend", alias_lookup, min_jds=2)
    assert res["status"] == "ok"
    assert res["coverage"] == 0.0
    assert res["cohort"]["count_total"] == 3
    assert res["cohort"]["count_eligible"] == 2
    assert res["cohort"]["count_without_skills"] == 1
    assert any("not_declared" in w for w in res["warnings"])


def test_tc02_insufficient_data_blocks_confident_score():
    df = _toy_df()
    _, _, _, alias_lookup = load_skill_dictionary()
    res = analyze_skill_gap(["Amazon Web Services"], df, "Cloud", alias_lookup, min_jds=30)
    assert res["status"] == "insufficient_data"
    assert res["coverage"] is None
    assert res["missing_skills"] == []
    assert res["cohort"]["count_eligible"] == 1


def test_tc04_tc05_and_tc12_canonicalization_and_no_default_filter():
    _, compiled, _, alias_lookup = load_skill_dictionary()
    # TC04: ambiguous 'js' must NOT blindly map to JavaScript; approved aliases map cleanly
    canon, unrec = canonicalize_user_skills(["js", "postgres", "k8s", "javascript", "unknown_xyz"], alias_lookup)
    assert canon == ["PostgreSQL", "Kubernetes", "JavaScript"]
    assert unrec == ["js", "unknown_xyz"]

    # TC05: JavaScript text must NOT falsely extract Java; v0.2 context rules handle Java, C, Go, R, REST API
    extracted = extract_skills_from_text("Build SPA with JavaScript, TypeScript, and PostgreSQL.", compiled)
    assert "JavaScript" in extracted
    assert "Java" not in extracted

    extracted_v2 = extract_skills_from_text(
        "Java, Go, Python backend with RESTful APIs; R&D team avoids C++ when learning C programming.",
        compiled,
    )
    assert {"Java", "Go", "Python", "REST API", "C"} <= set(extracted_v2)
    assert "R" not in extracted_v2
    assert "C++" in extracted_v2

    # Without explicit seniority/location filters, both ha_noi and ho_chi_minh JDs are kept (TC12)
    df = _toy_df()
    taxonomy = load_role_taxonomy()
    res_all = analyze_skill_gap(["Python"], df, "backend", alias_lookup, taxonomy=taxonomy, min_jds=2)
    assert res_all["cohort"]["count_total"] == 3
    assert res_all["cohort"]["target_seniority"] is None
    assert res_all["cohort"]["location"] is None


def test_m08_missing_skill_single_gain_and_unknown_cost():
    df = _toy_df()
    _, _, skill_meta, alias_lookup = load_skill_dictionary()
    costs = {"SQL": {"hours": 16.0}}  # Docker & PostgreSQL intentionally absent -> unknown_cost
    res = analyze_skill_gap(
        ["Python"],
        df,
        "Backend",
        alias_lookup,
        skill_meta=skill_meta,
        learning_costs=costs,
        min_jds=2,
    )
    by_skill = {m["skill"]: m for m in res["missing_skills"]}
    # PostgreSQL covers 1/2 in jd_2 and 0 in jd_1 -> avg gain = 0.25
    assert by_skill["PostgreSQL"]["single_skill_coverage_gain"] == pytest.approx(0.25, abs=1e-6)
    assert by_skill["PostgreSQL"]["cost_status"] == "unknown_cost"
    assert by_skill["PostgreSQL"]["estimated_hours"] is None

    # SQL covers 1/3 in jd_1 -> avg gain = 1/6 = 0.166667
    assert by_skill["SQL"]["single_skill_coverage_gain"] == pytest.approx(1 / 6, abs=1e-5)
    assert by_skill["SQL"]["cost_status"] == "estimated"
    assert by_skill["SQL"]["estimated_hours"] == 16.0


def test_tc07_what_if_already_known_and_new_skill():
    df = _toy_df()
    _, _, _, alias_lookup = load_skill_dictionary()

    # Adding already-known skill Python -> marginal_gain MUST be 0.0
    res_same = simulate_what_if(["Python"], ["Python"], df, "Backend", alias_lookup, min_jds=2)
    assert res_same["status"] == "ok"
    assert res_same["marginal_gain"] == 0.0
    assert res_same["already_known_skills"] == ["Python"]
    assert res_same["newly_added_skills"] == []

    # Adding PostgreSQL -> gain = +0.25 (from 5/12 to 8/12)
    res_add = simulate_what_if(["Python"], ["postgres"], df, "Backend", alias_lookup, min_jds=2)
    assert res_add["newly_added_skills"] == ["PostgreSQL"]
    assert res_add["coverage_before"] == pytest.approx(5 / 12, abs=1e-6)
    assert res_add["coverage_after"] == pytest.approx(8 / 12, abs=1e-6)
    assert res_add["marginal_gain"] == pytest.approx(0.25, abs=1e-6)


def test_tc06_cluster_split_prevents_leakage():
    rows = []
    for i in range(10):
        cid = f"cluster_{i // 2}"  # 2 JDs per cluster -> 5 clusters
        rows.append({"jd_id": f"j{i}", "duplicate_cluster_id": cid, "primary_role": "Backend"})
    df = pd.DataFrame(rows)
    train_df, test_df = split_train_test_by_cluster(df, test_ratio=0.2, seed=4930)
    train_clusters = set(train_df["duplicate_cluster_id"])
    test_clusters = set(test_df["duplicate_cluster_id"])
    assert train_clusters.isdisjoint(test_clusters)
    assert len(train_df) + len(test_df) == 10
    assert len(test_df) >= 2


def test_real_dataset_smoke_gap_and_whatif():
    df, meta = load_decision_jds()
    costs = load_learning_costs()
    res = analyze_skill_gap(
        ["Python", "SQL", "Git"],
        df,
        "Backend",
        meta["alias_lookup"],
        taxonomy=meta["taxonomy"],
        skill_meta=meta["skill_meta"],
        learning_costs=costs,
        min_jds=30,
        meta=meta,
    )
    assert res["status"] == "ok"
    assert res["cohort"]["count_eligible"] >= 300
    assert 0.0 < res["coverage"] < 1.0
    assert len(res["missing_skills"]) > 10

    sim = simulate_what_if(
        ["Python", "SQL", "Git"],
        ["Docker"],
        df,
        "Backend",
        meta["alias_lookup"],
        taxonomy=meta["taxonomy"],
        min_jds=30,
        meta=meta,
    )
    assert sim["marginal_gain"] > 0.0
