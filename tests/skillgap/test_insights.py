"""Market insights: salary, normalised trend, graph centrality, PPR, clustering (Person 4)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.skillgap import insights as I


def _df(rows: list[tuple[str, str, list[str]]]) -> pd.DataFrame:
    return pd.DataFrame([{"jd_id": j, "primary_role": r, "skill_list": s, "extracted_skill_count": len(s),
                          "source_id": "a" if int(j) % 2 else "b"} for j, r, s in rows])


def test_salary_uses_median_and_quartiles() -> None:
    df = _df([(str(i), "Backend", ["Java"]) for i in range(40)])
    market = pd.DataFrame({"jd_id": [str(i) for i in range(40)], "source_id": "tinix", "salary_status": "parsed",
                           "salary_unit": "million_vnd", "salary_min": [10.0] * 39 + [200.0], "salary_max": [20.0] * 39 + [200.0]})
    out = I.salary_by_role(df, market, min_n=30)
    assert out["available"] and out["roles"][0]["median"] == 15.0
    assert out["mean"] > out["median"] and out["skew"] > 0


def test_salary_without_market_is_unavailable() -> None:
    assert I.salary_by_role(_df([("1", "Backend", ["Java"])]), None)["available"] is False


def test_trend_normalises_by_mentions() -> None:
    # every JD gets longer each year; "Old" keeps a constant count, so its share falls
    rows, years = [], []
    jid = 0
    for k, yr in enumerate((2022, 2023, 2024)):
        for _ in range(300):
            rows.append((str(jid), "Backend", ["Old", "New"] + [f"x{k}_{j}" for j in range(k)]))
            years.append(yr)
            jid += 1
    df = _df(rows)
    market = pd.DataFrame({"jd_id": df["jd_id"], "source_id": "tinix", "posted_year": years})
    out = I.skill_trend(df, market, min_mentions=10, min_end=5)
    assert out["available"] and out["skills_per_jd"] == [2.0, 3.0, 4.0]
    assert out["falling"][0]["skill"] in {"Old", "New"} and out["falling"][0]["ratio"] < 1


def test_ppr_is_a_distribution_and_favours_neighbours() -> None:
    sets = [["A", "B"]] * 30 + [["B", "C"]] * 30 + [["D", "E"]] * 30
    g = I.SkillGraph(sets, min_skill_jds=1, min_pair=1)
    r = g.ppr(["A"])
    assert r.sum() == pytest.approx(1.0)
    assert r[g.index["B"]] > r[g.index["D"]] == 0.0
    recs = I.recommend_next(g, ["A"], top=3)
    assert recs[0]["skill"] == "B" and recs[0]["via"] == ["A"]


def test_betweenness_marks_the_bridge() -> None:
    sets = [["A", "B"]] * 10 + [["B", "C"]] * 10 + [["C", "D"]] * 10
    g = I.SkillGraph(sets, min_skill_jds=1, min_pair=1)
    cb = g.betweenness()
    assert cb[g.index["B"]] > 0 and cb[g.index["A"]] == 0
    assert cb[g.index["B"]] == pytest.approx(cb[g.index["C"]])


def test_nmi_bounds() -> None:
    assert I._nmi([0, 0, 1, 1], ["a", "a", "b", "b"]) == pytest.approx(1.0)
    assert I._nmi([0, 1, 0, 1], ["a", "a", "b", "b"]) == pytest.approx(0.0)


def test_clusters_recover_separable_stacks() -> None:
    rows = [(str(i), "Backend", ["Java", "Spring Boot", "SQL"]) for i in range(60)]
    rows += [(str(60 + i), "Frontend", ["React", "TypeScript", "CSS"]) for i in range(60)]
    out = I.jd_clusters(_df(rows), min_skill_jds=5, min_jds=30, dims=2)
    assert out["available"] and out["nmi"] == pytest.approx(1.0)


def test_next_skill_experiment_runs_and_reports_ci() -> None:
    rng = np.random.default_rng(0)
    stacks = {"Backend": ["Java", "Spring Boot", "SQL", "Docker"], "Frontend": ["React", "TypeScript", "CSS", "Git"]}
    rows = []
    for i in range(400):
        role = "Backend" if i % 2 else "Frontend"
        rows.append((str(i), role, list(rng.choice(stacks[role], size=3, replace=False))))
    df = _df(rows)
    res = I.next_skill_experiment(df, n_boot=200)
    assert set(res["methods"]) == {"frequency", "role_frequency", "cooccurrence", "ppr", "ppr_role"}
    assert res["methods"]["ppr"]["hit5"] > res["methods"]["frequency"]["hit5"]
    assert res["diff_mrr"]["verdict"] in {"supported", "inconclusive", "not_supported"}
    # each metric is compared against the baseline that is strongest on that same metric
    for key, metric in (("diff_hit5", "hit5"), ("diff_mrr", "mrr")):
        ref = res[key]["baseline"]
        assert res["methods"][ref][metric] == max(res["methods"][m][metric] for m in ("frequency", "role_frequency", "cooccurrence"))
