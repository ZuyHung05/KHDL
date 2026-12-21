"""Unit tests for M09 Budget-aware Optimizer and M06 Skill Graph."""
from __future__ import annotations

import pandas as pd
import pytest

from src.decision.data_loader import load_decision_jds, load_learning_costs, load_skill_dictionary
from src.decision.optimizer import optimize_learning_plan, validate_prerequisites
from src.decision.skill_graph import build_skill_graph, compute_cooccurrence_edges, get_related_skills


def _knapsack_trap_df() -> pd.DataFrame:
    """Construct toy Backend corpus where Exact beats Greedy under B=24h, and Greedy beats Frequency.

    Skills in corpus:
    - 'Python' (known by user)
    - 'PostgreSQL' (frequent in 3/3 JDs, but tiny gain because JDs are long; or expensive cost 24h)
    - 'Docker': in 3 JDs with single skill gain 0.30, cost 15h (ratio 0.020/h)
    - 'Redis': in 2 JDs with single skill gain 0.22, cost 12h (ratio 0.01833/h)
    - 'CI/CD': in 2 JDs with single skill gain 0.22, cost 12h (ratio 0.01833/h)
    Let's craft 4 JDs explicitly so exact hand calculation holds!
    """
    # Let user know 'Python'.
    # jd1: {Python, Docker} -> Docker gain = (1/2)/4 = 0.125
    # jd2: {Python, Docker} -> Docker gain = 0.125  => total Docker = 0.25 (2 JDs)
    # Wait, let's make 10 JDs or 6 JDs with clean numbers:
    # jd1: {Docker} -> +1.0 / 5 = 0.20 (let's use 5 JDs, user knows Python)
    # Better: use 10 JDs:
    # - Docker appears in 3 JDs of size 1: {Docker} -> gain = 3 * 1/10 = 0.30. Cost = 15h (ratio 0.020)
    # - Redis appears in 2 JDs of size 1 + 1 JD of size 5: {Redis} x2, {Redis, A, B, C, D} x1 -> gain = 2.2/10 = 0.22. Cost = 12h (ratio 0.01833)
    # - CI/CD appears in 2 JDs of size 1 + 1 JD of size 5: {CI/CD} x2, {CI/CD, A, B, C, D} x1 -> gain = 0.22. Cost = 12h (ratio 0.01833)
    # - PostgreSQL appears in 4 JDs of size 5: gain = 4 * 0.2 / 10 = 0.08. Cost = 24h (highest JD count = 4!)
    rows = []
    specs = [
        (["Docker"], "d1"),
        (["Docker"], "d2"),
        (["Docker"], "d3"),
        (["Redis"], "r1"),
        (["Redis"], "r2"),
        (["Redis", "PostgreSQL", "Git", "Linux", "Nginx"], "r3"),
        (["CI/CD"], "c1"),
        (["CI/CD"], "c2"),
        (["CI/CD", "PostgreSQL", "Git", "Linux", "Nginx"], "c3"),
        (["PostgreSQL", "Git", "Linux", "Nginx", "Jira"], "p1"),
        (["PostgreSQL", "Git", "Linux", "Nginx", "Jira"], "p2"),
    ]
    for i, (sk, cid) in enumerate(specs):
        rows.append({
            "jd_id": f"toy_{i}",
            "primary_role": "Backend",
            "role_family": "Software Engineering",
            "seniority_norm": "junior",
            "location_list": ["ha_noi"],
            "duplicate_cluster_id": cid,
            "skill_list": sk,
            "skill_set": frozenset(sk),
            "extracted_skill_count": len(sk),
        })
    return pd.DataFrame(rows)


def test_m09_exact_beats_greedy_and_greedy_beats_frequency():
    df = _knapsack_trap_df()
    _, _, skill_meta, alias_lookup = load_skill_dictionary()
    # PostgreSQL appears in 4 JDs (highest freq!), cost=24h -> Frequency baseline picks only PostgreSQL (gain ~0.0727)
    # Docker appears in 3 JDs, cost=15h, gain=3/11=0.2727 (ratio=0.01818)
    # Redis & CI/CD each gain=(2 + 0.2)/11 = 0.20, cost=12h (ratio=0.01667)
    # Under B=24h:
    # - Frequency picks PostgreSQL (24h, gain=0.0727)
    # - Greedy picks Docker (15h, gain=0.2727; remaining 9h fits nothing)
    # - Exact picks Redis + CI/CD (24h, gain=0.4000)
    costs = {
        "PostgreSQL": {"hours": 24.0},
        "Docker": {"hours": 15.0},
        "Redis": {"hours": 12.0},
        "CI/CD": {"hours": 12.0},
    }
    res = optimize_learning_plan(
        ["Python"],
        df,
        "Backend",
        alias_lookup,
        learning_costs=costs,
        budget_hours=24.0,
        skill_meta=skill_meta,
        min_jds=5,
    )
    assert res["status"] == "ok"
    m_freq = res["methods"]["frequency_baseline"]
    m_greedy = res["methods"]["greedy_gain_per_cost"]
    m_exact = res["methods"]["exact_knapsack"]

    assert m_freq["constraint_violations"] == []
    assert m_greedy["constraint_violations"] == []
    assert m_exact["constraint_violations"] == []

    assert m_freq["selected_skills"] == ["PostgreSQL"]
    assert m_greedy["selected_skills"] == ["Docker"]
    assert set(m_exact["selected_skills"]) == {"Redis", "CI/CD"}
    assert m_exact["coverage_gain"] > m_greedy["coverage_gain"] > m_freq["coverage_gain"]


def test_tc08_zero_budget_returns_empty():
    df = _knapsack_trap_df()
    _, _, _, alias_lookup = load_skill_dictionary()
    res = optimize_learning_plan(
        ["Python"],
        df,
        "Backend",
        alias_lookup,
        learning_costs={"Docker": {"hours": 12.0}},
        budget_hours=0.0,
        min_jds=5,
    )
    assert res["recommended_skill_set"] == []
    assert res["total_hours"] == 0.0
    assert res["expected_coverage_gain"] == 0.0


def test_tc09_unknown_cost_not_zero_and_fallback_coverage_only():
    df = _knapsack_trap_df()
    _, _, _, alias_lookup = load_skill_dictionary()

    # Git/Linux/Nginx/Jira have no cost -> MUST be in excluded_unknown_cost_skills, NOT treated as 0h
    res = optimize_learning_plan(
        ["Python"],
        df,
        "Backend",
        alias_lookup,
        learning_costs={"Docker": {"hours": 12.0}},
        budget_hours=12.0,
        min_jds=5,
    )
    assert res["mode"] == "budget"
    assert res["recommended_skill_set"] == ["Docker"]
    assert "Git" in res["excluded_unknown_cost_skills"]
    assert "Git" not in res["recommended_skill_set"]

    # When NO costs exist, must fall back to coverage_only cleanly
    res_no_cost = optimize_learning_plan(
        ["Python"],
        df,
        "Backend",
        alias_lookup,
        learning_costs={},
        budget_hours=24.0,
        min_jds=5,
    )
    assert res_no_cost["mode"] == "coverage_only"
    assert res_no_cost["total_hours"] is None
    assert len(res_no_cost["recommended_skill_set"]) > 0


def test_tc10_prerequisite_cycle_and_valid_dag():
    ok, cyc = validate_prerequisites({"Docker": ["Linux"], "Linux": ["Docker"]})
    assert not ok
    assert len(cyc) >= 2

    df = _knapsack_trap_df()
    _, _, _, alias_lookup = load_skill_dictionary()
    res_cyc = optimize_learning_plan(
        ["Python"],
        df,
        "Backend",
        alias_lookup,
        learning_costs={"Docker": {"hours": 10.0}, "Linux": {"hours": 10.0}},
        budget_hours=24.0,
        prerequisites={"Docker": ["Linux"], "Linux": ["Docker"]},
        min_jds=5,
    )
    assert res_cyc["status"] == "prerequisite_error"
    assert res_cyc["error"] == "prerequisite_cycle_detected"

    # Valid DAG: Docker requires Linux -> under B=24h (Linux 10h + Docker 15h = 25h > 24h), Docker CANNOT be selected without Linux!
    res_dag = optimize_learning_plan(
        ["Python"],
        df,
        "Backend",
        alias_lookup,
        learning_costs={"Linux": {"hours": 10.0}, "Docker": {"hours": 15.0}, "Redis": {"hours": 12.0}},
        budget_hours=24.0,
        prerequisites={"Docker": ["Linux"]},
        min_jds=5,
    )
    for m in res_dag["methods"].values():
        assert m["constraint_violations"] == []
        assert "Docker" not in m["selected_skills"]


def test_tc14_budget_change_recomputes():
    df = _knapsack_trap_df()
    _, _, _, alias_lookup = load_skill_dictionary()
    costs = {"Docker": {"hours": 15.0}, "Redis": {"hours": 12.0}, "CI/CD": {"hours": 12.0}}
    r12 = optimize_learning_plan(["Python"], df, "Backend", alias_lookup, learning_costs=costs, budget_hours=12.0, min_jds=5)
    r24 = optimize_learning_plan(["Python"], df, "Backend", alias_lookup, learning_costs=costs, budget_hours=24.0, min_jds=5)
    assert r12["total_hours"] <= 12.0
    assert r24["total_hours"] <= 24.0
    assert r24["expected_coverage_gain"] > r12["expected_coverage_gain"]


def test_m06_skill_graph_hand_calculated_metrics():
    # 4 transactions:
    # j1: {Python, SQL, Docker}
    # j2: {Python, SQL}
    # j3: {Python, Docker}
    # j4: {SQL, Git}
    # N = 4. Python=3, SQL=3, Docker=2, Git=1.
    # Pair (Python, Docker): co_count=2, support=0.5, conf(Python->Docker)=2/3, conf(Docker->Python)=1.0,
    #   lift = 0.5 / (0.75 * 0.5) = 4/3 = 1.3333
    sets = [
        frozenset({"Python", "SQL", "Docker"}),
        frozenset({"Python", "SQL"}),
        frozenset({"Python", "Docker"}),
        frozenset({"SQL", "Git"}),
    ]
    n, counts, edges = compute_cooccurrence_edges(
        sets, jd_ids=["j1", "j2", "j3", "j4"], min_skill_jds=2, min_edge_weight=2, min_lift=1.0
    )
    assert n == 4
    assert "Git" not in counts
    edge_map = {frozenset((e["skill_a"], e["skill_b"])): e for e in edges}
    pd_edge = edge_map[frozenset(("Python", "Docker"))]
    assert pd_edge["co_count"] == 2
    assert pd_edge["support"] == pytest.approx(0.5, abs=1e-6)
    assert pd_edge["lift"] == pytest.approx(4 / 3, abs=1e-4)
    assert pd_edge["relation_type"] == "co_occurs_with"
    assert pd_edge["evidence_jd_ids"] == ["j1", "j3"]

    G, summary = build_skill_graph(sets, jd_ids=["j1", "j2", "j3", "j4"], min_skill_jds=2, min_edge_weight=2, min_lift=1.0)
    assert summary["relation_types_present"] == ["co_occurs_with"]
    rel = get_related_skills(G, "Docker")
    assert rel[0]["skill"] == "Python"
    assert rel[0]["confidence"] == 1.0
    assert rel[0]["relation_type"] == "co_occurs_with"


def test_real_dataset_smoke_optimizer_and_graph():
    df, meta = load_decision_jds()
    costs = load_learning_costs()
    res = optimize_learning_plan(
        ["Python", "SQL", "Git"],
        df,
        "Backend",
        meta["alias_lookup"],
        learning_costs=costs,
        budget_hours=24.0,
        taxonomy=meta["taxonomy"],
        skill_meta=meta["skill_meta"],
        meta=meta,
    )
    assert res["status"] == "ok"
    assert res["total_hours"] <= 24.0
    assert res["expected_coverage_gain"] > 0.0
    for m in res["methods"].values():
        assert m["constraint_violations"] == []

    backend = df[(df["primary_role"] == "Backend") & (df["extracted_skill_count"] > 0)]
    G, summary = build_skill_graph(
        backend["skill_set"].tolist(),
        meta["skill_meta"],
        jd_ids=backend["jd_id"].tolist(),
        min_skill_jds=5,
        min_edge_weight=5,
        min_lift=1.0,
    )
    assert summary["nodes_count"] > 10
    assert summary["edges_count"] > 10
    assert len(get_related_skills(G, "Docker")) > 0
