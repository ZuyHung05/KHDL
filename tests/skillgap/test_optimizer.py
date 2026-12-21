"""Unit tests for the budget-aware skill optimizer (M09 / H3).

Covers the spec's acceptance list: exact solver matches brute force on small
instances, no plan exceeds the budget, budget = 0 → empty plan (TC08), unknown cost
is never treated as 0 (TC09), the additive gain equals the coverage delta, and the
held-out split never separates a duplicate cluster.
"""
from __future__ import annotations

import itertools
import random
from pathlib import Path

import pandas as pd
import pytest

from src.mining.loader import load_jds, load_role_taxonomy
from src.skillgap.optimizer import (
    TEAM_COSTS_V1,
    coverage,
    load_cost_assumptions,
    plan_learning,
    resolve_costs,
    select_exact,
    select_frequency,
    select_greedy,
    skill_gains,
    split_cohort,
)

TAXONOMY = load_role_taxonomy()


def _brute_force(cands, gains, costs, budget) -> float:
    best = 0.0
    for r in range(len(cands) + 1):
        for combo in itertools.combinations(cands, r):
            if sum(costs[s] for s in combo) <= budget:
                best = max(best, sum(gains[s] for s in combo))
    return best


@pytest.mark.parametrize("seed", range(25))
def test_exact_matches_brute_force_and_respects_budget(seed: int) -> None:
    rng = random.Random(seed)
    cands = [f"s{i}" for i in range(rng.randint(1, 9))]
    gains = {s: rng.random() for s in cands}
    costs = {s: rng.randint(1, 15) for s in cands}
    budget = rng.randint(0, 40)

    exact = select_exact(cands, gains, costs, budget)
    assert sum(costs[s] for s in exact) <= budget
    assert sum(gains[s] for s in exact) == pytest.approx(_brute_force(cands, gains, costs, budget), abs=1e-6)
    for method in (select_greedy(cands, gains, costs, budget), select_frequency(cands, gains, costs, budget)):
        assert sum(costs[s] for s in method) <= budget
        assert sum(gains[s] for s in method) <= sum(gains[s] for s in exact) + 1e-9


def test_budget_zero_and_too_expensive_items() -> None:
    gains, costs = {"a": 0.5, "b": 0.2}, {"a": 10, "b": 30}
    for fn in (select_exact, select_greedy):
        assert fn(["a", "b"], gains, costs, 0) == []           # TC08
        assert fn(["a", "b"], gains, costs, 9) == []           # every item too expensive
        assert fn(["a", "b"], gains, costs, 10) == ["a"]


def test_exact_prefers_cheaper_plan_on_ties() -> None:
    gains, costs = {"a": 0.3, "b": 0.3}, {"a": 5, "b": 9}
    assert select_exact(["a", "b"], gains, costs, 9) == ["a"]


def test_additive_gain_equals_coverage_delta() -> None:
    jd_sets = [{"A", "B"}, {"A", "C", "D"}, {"B"}, {"C"}]
    user = {"A"}
    g = skill_gains(user, jd_sets)
    assert "A" not in g  # already declared skills have no gain (TC07)
    for combo in (["B"], ["C", "D"], ["B", "C", "D"]):
        delta = coverage(user | set(combo), jd_sets) - coverage(user, jd_sets)
        assert sum(g[s] for s in combo) == pytest.approx(delta)


def test_unknown_cost_is_excluded_not_zero() -> None:
    assumptions = {"version": "t", "status": "assumption_unverified",
                   "by_category": {"database": 20}, "by_skill": {}}
    meta = {"SQL": {"category": "database"}, "Mystery": {"category": "unknown"}}
    costs, src, unknown = resolve_costs(["SQL", "Mystery", "Zero"], meta, assumptions, {"Zero": 0})
    assert costs == {"SQL": 20}
    assert src["SQL"] == "assumption:category:database"
    assert unknown == ["Mystery", "Zero"]   # a 0-hour override is rejected, never "free"


def test_split_keeps_duplicate_clusters_together() -> None:
    cohort = pd.DataFrame({
        "jd_id": [str(i) for i in range(200)],
        "duplicate_cluster_id": [f"c{i // 2}" for i in range(200)],
        "skill_list": [["SQL"]] * 200,
    })
    train, test = split_cohort(cohort, test_frac=0.3, seed=1)
    assert len(train) + len(test) == 200 and len(test) > 0
    assert not set(train["duplicate_cluster_id"]) & set(test["duplicate_cluster_id"])
    # deterministic
    assert split_cohort(cohort, test_frac=0.3, seed=1)[1]["jd_id"].tolist() == test["jd_id"].tolist()


def _toy(tmp_path: Path):
    rows = [
        {"jd_id": str(i), "primary_role": "Backend", "role_family": "Software Engineering",
         "skills": "SQL; Docker", "duties": "Build APIs with SQL and Docker", "requirements": "Git", "jd_text": ""}
        for i in range(6)
    ]
    csv = tmp_path / "toy.csv"
    pd.DataFrame(rows).to_csv(csv, index=False, encoding="utf-8-sig")
    return load_jds(csv, skill_source="dictionary")


def test_plan_learning_end_to_end(tmp_path: Path) -> None:
    df, meta = _toy(tmp_path)
    res = plan_learning(["SQL"], "Backend", df, meta["alias_lookup"], TAXONOMY, meta["skill_meta"],
                        budget_hours=10, min_jds=1, assumptions=load_cost_assumptions(TEAM_COSTS_V1))
    assert res["status"] == "ok" and res["mode"] == "budget"
    plan = res["plan"]
    assert plan["total_hours"] <= 10
    assert [s["skill"] for s in plan["skills"]] == ["Git"]   # Docker (16h) does not fit; Git (6h) does
    assert plan["gain"] == pytest.approx(plan["coverage_after"] - plan["coverage_before"], abs=1e-4)
    assert all(m["within_budget"] for m in res["methods"].values())
    assert any(w.startswith("no_verified_prerequisites") for w in res["warnings"])

    # user override makes Docker affordable
    res2 = plan_learning(["SQL"], "Backend", df, meta["alias_lookup"], TAXONOMY, meta["skill_meta"],
                         budget_hours=10, cost_overrides={"docker": 4}, min_jds=1,
                         assumptions=load_cost_assumptions(TEAM_COSTS_V1))
    assert {s["skill"] for s in res2["plan"]["skills"]} == {"Docker", "Git"}
    assert {s["skill"]: s["cost_source"] for s in res2["plan"]["skills"]}["Docker"] == "user"


def test_plan_learning_budget_zero_none_and_insufficient(tmp_path: Path) -> None:
    df, meta = _toy(tmp_path)
    args = (["SQL"], "Backend", df, meta["alias_lookup"], TAXONOMY, meta["skill_meta"])
    zero = plan_learning(*args, budget_hours=0, min_jds=1)
    assert zero["plan"]["skills"] == [] and zero["plan"]["total_hours"] == 0
    ranking = plan_learning(*args, budget_hours=None, min_jds=1)
    assert ranking["mode"] == "coverage_only" and ranking["plan"] is None and ranking["candidates"]
    few = plan_learning(*args, budget_hours=24, min_jds=100)
    assert few["status"] == "insufficient_data" and few["plan"] is None


def test_sourced_hours_are_rebuilt_from_the_course_table() -> None:
    """Every hour in learning_hours.v2 must follow from the recorded courses (no hand-typed numbers)."""
    import importlib.util
    import json

    path = Path(__file__).resolve().parents[2] / "scripts/build_learning_hours.py"
    spec = importlib.util.spec_from_file_location("build_learning_hours", path)
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    courses = pd.read_csv(b.COURSES, keep_default_na=False)
    skills = json.loads(b.DICTIONARY.read_text(encoding="utf-8"))["skills"]
    assert b.build(courses, {s["canonical_name"]: s["category"] for s in skills}) == json.loads(b.OUT.read_text(encoding="utf-8"))
    assert courses["url"].str.startswith("https://www.coursera.org/learn/").all() and courses["url"].is_unique


def test_course_selection_rule() -> None:
    from scripts.build_learning_hours import select_courses

    row = lambda title, sched="10 hours to complete", mods="3 modules", url="https://www.coursera.org/learn/": {  # noqa: E731
        "title": title, "Schedule": sched, "Modules/Courses": mods, "URL": url + title.replace(" ", "-"),
        "Level": "Beginner level", "Organization": "X"}
    kept = select_courses([
        row("Introduction to Docker"), row("Docker and Python"), row("Docker Lab", mods="1 module"),
        row("Docker Track", sched="3 months (at 10 hours a week)"),
        row("Docker Project", url="https://www.coursera.org/projects/")])
    assert kept[["skill", "hours", "level"]].values.tolist() == [["Docker", 10, "Beginner"]]


def test_hours_source_is_reported_per_skill() -> None:
    a = load_cost_assumptions()
    meta = {"Docker": {"category": "containerization"}, "Helm": {"category": "containerization"}, "Odoo": {"category": "other"}}
    costs, src, unknown = resolve_costs(["Docker", "Helm", "Odoo"], meta, a)
    assert src == {"Docker": "course:skill", "Helm": "course:category:containerization"} and unknown == ["Odoo"]
