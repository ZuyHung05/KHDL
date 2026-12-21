"""Tests for the data-story aggregations (Person 4 · M12).

Hand-checkable toy corpus: two sources, where one source contributes every Data
Engineer JD, so dropping it must change the role ranking.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.skillgap.api import create_app
from src.skillgap.context import load_context
from src.skillgap.story import build_story, diminishing, skill_pairs


def _row(i, role, family, source, text, seniority=""):
    return {"jd_id": str(i), "primary_role": role, "role_family": family, "source_id": source,
            "seniority_norm": seniority, "location_norm": '["ha_noi"]', "skills": "", "duties": text,
            "requirements": "", "jd_text": text, "title": f"{role} {i}", "company": None,
            "source_url": f"https://example.test/{i}" if i % 2 else None, "posted_at": None}


@pytest.fixture()
def ctx(tmp_path: Path):
    rows = []
    for i in range(6):   # Data Engineer only from the "data" source
        rows.append(_row(i, "Data Engineer", "Data & AI", "data_job_analysis", "Python SQL Spark"))
    for i in range(6, 10):   # Backend from the crawl source
        rows.append(_row(i, "Backend", "Software Engineering", "topcv", "Java Spring Boot SQL Docker", "intern" if i < 8 else ""))
    rows.append(_row(10, "unknown", "unknown", "topcv", "no skills here"))
    csv = tmp_path / "toy.csv"
    pd.DataFrame(rows).to_csv(csv, index=False, encoding="utf-8-sig")
    return load_context(input_csv=csv, min_jds=1)


def test_source_bias_ranking_changes_without_dominant_source(ctx) -> None:
    sb = build_story(ctx, h3_path=Path("/nonexistent"))["source_bias"]
    assert sb["dominant_source"] == "data_job_analysis"
    shift = {r["role"]: r for r in sb["rank_shift"]}
    assert shift["Data Engineer"]["rank_all"] == 1 and shift["Data Engineer"]["rank_without"] is None
    assert shift["Backend"]["rank_without"] == 1
    assert shift["Data Engineer"]["share_from_dominant"] == 1.0
    assert "từ 0% đến 100%" in sb["takeaway"]


def test_funnel_is_monotone_and_counts_entry_level(ctx) -> None:
    f = build_story(ctx, h3_path=Path("/nonexistent"))["funnel"]
    ns = [s["n"] for s in f["steps"]]
    assert ns[0] == 11 and ns == sorted(ns, reverse=True)
    assert ns[-1] == 2   # the two Backend interns


def test_completeness_and_missing_h3(ctx) -> None:
    story = build_story(ctx, h3_path=Path("/nonexistent"))
    fields = {f["field"]: f["present"] for f in story["completeness"]["fields"]}
    assert fields["posted_at"] == 0.0
    assert fields["source_url"] == pytest.approx(5 / 11, abs=1e-3)
    assert story["diminishing"]["available"] is False
    assert story["metric_caveat"]["available"] is False


def test_diminishing_segments_from_h3() -> None:
    h3 = {"n_profiles": 3, "n_roles": 1, "by_budget": [
        {"budget": 8, "methods": {"exact": {"mean_heldout_gain": 0.08}}},
        {"budget": 16, "methods": {"exact": {"mean_heldout_gain": 0.12}}},
    ]}
    d = diminishing(h3)
    assert [s["per_hour"] for s in d["segments"]] == [0.01, 0.005]
    assert d["segments"][-1]["cumulative"] == 0.12


def test_skill_pairs_support_confidence_lift(ctx) -> None:
    p = skill_pairs(ctx.df, min_support_count=4)
    pair = next(r for r in p["pairs"] if {r["a"], r["b"]} == {"Spring Boot", "Docker"})
    # Spring Boot and Docker always co-occur in the 4 Backend JDs out of 10 JDs with skills
    assert pair["count"] == 4 and pair["confidence"] == 1.0
    assert pair["lift"] == pytest.approx(10 / 4, rel=1e-2)


def test_story_endpoint_and_page(ctx) -> None:
    with TestClient(create_app(context=ctx)) as c:
        body = c.get("/api/story").json()
        assert set(body) >= {"source_bias", "funnel", "completeness", "core_vs_niche", "skill_pairs"}
        for page in ("/", "/app", "/story", "/research"):
            r = c.get(page)
            assert r.status_code == 200 and 'class="site"' in r.text, page
        assert "analyzeBtn" in c.get("/app").text and "analyzeBtn" not in c.get("/").text
