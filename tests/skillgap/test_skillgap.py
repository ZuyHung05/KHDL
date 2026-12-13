"""Offline unit tests for Person 4 Tasks 1-2 (Multi-role Fit & Skill Gap).

Uses the same toy corpus and loader as Person 2's mining tests (see
tests/mining/test_mining.py) so coverage math is consistent across persons.
Expected values below are verified by hand:
  - Backend JDs ({1,2}) have skill sets [SQL,Docker,Git] each.
  - Software Engineering = {Backend:3 pos, Frontend:1 pos} over its 3 JDs.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.mining.loader import load_jds, load_role_taxonomy
from src.mining.role_matching import build_role_profiles
from src.skillgap.family_fit import fit_families, fit_user_families
from src.skillgap.gap import compute_skill_gap
from src.skillgap.whatif import simulate_whatif

TAXONOMY = load_role_taxonomy()


def _write_sample_csv(path: Path) -> None:
    rows = [
        {"jd_id": "1", "primary_role": "Backend", "role_family": "Software Engineering", "seniority_norm": "junior", "location_norm": '["ho_chi_minh"]', "skills": "SQL; Docker", "duties": "Build backend APIs with SQL and Docker", "requirements": "Git", "jd_text": ""},
        {"jd_id": "2", "primary_role": "Backend", "role_family": "Software Engineering", "seniority_norm": "intern", "location_norm": '["ha_noi"]', "skills": "SQL", "duties": "Develop services with SQL", "requirements": "Docker and Git", "jd_text": ""},
        {"jd_id": "3", "primary_role": "Frontend", "role_family": "Software Engineering", "seniority_norm": "fresher", "location_norm": '["ho_chi_minh"]', "skills": "React; TypeScript", "duties": "Build UI with React, TypeScript", "requirements": "Git", "jd_text": ""},
        {"jd_id": "4", "primary_role": "Data Analyst/BI", "role_family": "Data & AI", "seniority_norm": "junior", "location_norm": '["da_nang"]', "skills": "SQL; Python", "duties": "Analyze data with SQL and Python", "requirements": "", "jd_text": ""},
        {"jd_id": "5", "primary_role": "Data Engineer", "role_family": "Data & AI", "seniority_norm": "senior", "location_norm": '["ha_noi"]', "skills": "Python; Docker", "duties": "Build pipelines with Python, Docker", "requirements": "SQL", "jd_text": ""},
        # Unknown role must never join a family fit.
        {"jd_id": "6", "primary_role": "unknown", "role_family": "unknown", "seniority_norm": "", "location_norm": '[]', "skills": "", "duties": "Software role", "requirements": "", "jd_text": ""},
    ]
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")


def _load(tmp_path: Path):
    csv = tmp_path / "sample.csv"
    _write_sample_csv(csv)
    df, meta = load_jds(csv, skill_source="dictionary")
    profiles = build_role_profiles(df, TAXONOMY, min_jds=1)
    return df, meta, profiles


# --- Task 1: Multi-role / family fit ----------------------------------------

def test_fit_families_pools_roles_by_family(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    res = fit_families(df, profiles, meta["taxonomy"], min_jds=1)
    assert res["status"] == "ok"

    families = {f["family"] for f in res["families"]}
    assert "Software Engineering" in families
    assert "Data & AI" in families
    assert "unknown" not in families

    sw = next(f for f in res["families"] if f["family"] == "Software Engineering")
    assert sw["n_total"] == 3 and sw["n_with_skills"] == 3
    assert sw["data_status"] == "sufficient"
    assert set(sw["roles"]) == {"Backend", "Frontend"}
    # Pooled demand over 3 JDs: SQL & Docker in 2/3, Git in 3/3.
    assert sw["skill_demand"]["Git"] == 1.0
    assert sw["skill_demand"]["SQL"] == round(2 / 3, 4)


def test_fit_user_families_ranks_coverage_and_reports_basis(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    res = fit_user_families(["Python"], df, profiles, meta["alias_lookup"], meta["taxonomy"], min_jds=1)

    assert res["status"] == "ok"
    assert res["user_skills_canonical"] == ["Python"]
    # Data & AI: JDs [SQL,Python],[Python,Docker,SQL] -> (1/2 + 1/3)/2 = 0.4167.
    da = next(f for f in res["families"] if f["family"] == "Data & AI")
    assert da["coverage"] == round((0.5 + 1 / 3) / 2, 4)
    assert da["n_with_skills"] == 2
    assert da["missing_top_skills"][0] == "SQL"

    sw = next(f for f in res["families"] if f["family"] == "Software Engineering")
    assert sw["coverage"] == 0.0


def test_fit_user_families_no_skills_not_declared(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    res = fit_user_families([], df, profiles, meta["alias_lookup"], meta["taxonomy"], min_jds=1)
    assert any("not_declared" in w for w in res["warnings"])
    assert all(f["coverage"] == 0.0 for f in res["families"])


# --- Task 2: Skill Gap -------------------------------------------------------

def test_skill_gap_backend_matched_missing_evidence(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    g = compute_skill_gap(
        ["SQL"], "Backend", df, profiles, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=1,
    )
    assert g["data_status"] == "sufficient"
    assert g["basis"]["n_total"] == 2
    assert g["coverage"] == round(1 / 3, 4)
    assert [m["skill"] for m in g["matched_skills"]] == ["SQL"]
    assert {m["skill"] for m in g["missing_skills"]} == {"Git", "Docker"}
    # Evidence JD IDs point at the two Backend JDs.
    git_evidence = next(m["evidence_jd_ids"] for m in g["missing_skills"] if m["skill"] == "Git")
    assert set(git_evidence) == {"1", "2"}


def test_skill_gap_family_level_and_user_unmeasured(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    # Python covers Data & AI; Git is a top gap.
    g = compute_skill_gap(
        ["Python"], "Data & AI", df, profiles, meta["alias_lookup"], meta["taxonomy"],
        target_kind="family", min_jds=1,
    )
    assert g["data_status"] == "sufficient"
    assert g["coverage"] == round((0.5 + 1 / 3) / 2, 4)
    assert "SQL" in {m["skill"] for m in g["missing_skills"]}

    # Empty user set -> not_declared warning, and gaps flagged as unmeasured, not 'lacks skill'.
    empty = compute_skill_gap(
        [], "Backend", df, profiles, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=1,
    )
    assert any("not_declared" in w for w in empty["warnings"])
    assert any("unmeasured" in w for w in empty["warnings"])
    assert empty["coverage"] == 0.0


def test_skill_gap_insufficient_data_flagged(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    # min_jds above the cohort size -> insufficient_data, not a made-up gap.
    g = compute_skill_gap(
        ["SQL"], "Backend", df, profiles, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=10,
    )
    assert g["data_status"] == "insufficient_data"


# --- Task 3: What-if simulator --------------------------------------------------

def test_whatif_marginal_gain_and_tc07_no_fake(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    # Backend JDs {1,2} each = [SQL, Docker, Git]. user=[SQL] -> cov (1/3).
    w = simulate_whatif(
        ["SQL"], ["Docker"], "Backend", df, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=1,
    )
    assert w["coverage_before"] == round(1 / 3, 4)
    assert w["coverage_after"] == round(2 / 3, 4)      # [SQL,Docker] full overlap -> 2/3 each
    assert w["marginal_gain"] == round(1 / 3, 4)

    # TC07: add a skill that is already declared -> no gain, no negative.
    w2 = simulate_whatif(
        ["SQL"], ["SQL"], "Backend", df, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=1,
    )
    assert w2["already_declared"] == ["SQL"]
    assert w2["coverage_before"] == w2["coverage_after"]
    assert w2["marginal_gain"] == 0.0
    assert w2["per_skill"][0]["gain"] == 0.0


def test_whatif_not_demanded_and_empty_gain_zero(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    # React is not demanded in Backend cohort {1,2} -> gain 0 even if added.
    w = simulate_whatif(
        ["SQL"], ["React"], "Backend", df, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=1,
    )
    assert w["not_demanded_by_cohort"] == ["React"]
    assert w["marginal_gain"] == 0.0
    assert w["per_skill"][0]["gain"] == 0.0

    # Empty skill set declared -> coverage_before 0, add Docker covers 1/3 of each
    # Backend JD ([SQL,Docker,Git]) over 2 JDs => 1/3.
    w2 = simulate_whatif(
        [], ["Docker"], "Backend", df, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=1,
    )
    assert any("not_declared" in x for x in w2["warnings"])
    assert w2["coverage_before"] == 0.0
    assert w2["coverage_after"] == round(1 / 3, 4)
    assert w2["marginal_gain"] == round(1 / 3, 4)


def test_whatif_insufficient_data(tmp_path: Path) -> None:
    df, meta, profiles = _load(tmp_path)
    w = simulate_whatif(
        ["SQL"], ["Docker"], "Backend", df, meta["alias_lookup"], meta["taxonomy"],
        target_kind="role", min_jds=10,
    )
    assert w["data_status"] == "insufficient_data"
