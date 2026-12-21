"""Offline unit tests for the skill-gap HTTP API (Person 4, interactive dashboard).

Uses the same toy corpus as ``tests/skillgap/test_skillgap.py`` but injected through
``create_app(context=...)`` so the endpoints are exercised by Starlette's TestClient
without a running server and without touching the full curated dataset. Expected
values mirror the offline helper tests (same pure functions), so the API is verified
to be a faithful, thin wrapper and nothing more.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.mining.loader import load_jds
from src.skillgap.api import create_app
from src.skillgap.context import load_context


def _write_sample_csv(path: Path) -> None:
    rows = [
        {"jd_id": "1", "primary_role": "Backend", "role_family": "Software Engineering", "seniority_norm": "junior", "location_norm": '["ho_chi_minh"]', "skills": "SQL; Docker", "duties": "Build backend APIs with SQL and Docker", "requirements": "Git", "jd_text": ""},
        {"jd_id": "2", "primary_role": "Backend", "role_family": "Software Engineering", "seniority_norm": "intern", "location_norm": '["ha_noi"]', "skills": "SQL", "duties": "Develop services with SQL", "requirements": "Docker and Git", "jd_text": ""},
        {"jd_id": "3", "primary_role": "Frontend", "role_family": "Software Engineering", "seniority_norm": "fresher", "location_norm": '["ho_chi_minh"]', "skills": "React; TypeScript", "duties": "Build UI with React, TypeScript", "requirements": "Git", "jd_text": ""},
        {"jd_id": "4", "primary_role": "Data Analyst/BI", "role_family": "Data & AI", "seniority_norm": "junior", "location_norm": '["da_nang"]', "skills": "SQL; Python", "duties": "Analyze data with SQL and Python", "requirements": "", "jd_text": ""},
        {"jd_id": "5", "primary_role": "Data Engineer", "role_family": "Data & AI", "seniority_norm": "senior", "location_norm": '["ha_noi"]', "skills": "Python; Docker", "duties": "Build pipelines with Python, Docker", "requirements": "SQL", "jd_text": ""},
        {"jd_id": "6", "primary_role": "unknown", "role_family": "unknown", "seniority_norm": "", "location_norm": '[]', "skills": "", "duties": "Software role", "requirements": "", "jd_text": ""},
    ]
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")


@pytest.fixture()
def client(tmp_path: Path):
    csv = tmp_path / "sample.csv"
    _write_sample_csv(csv)
    ctx = load_context(input_csv=csv, min_jds=1)
    app = create_app(context=ctx)
    with TestClient(app) as c:
        yield c


def test_health_reports_context(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["context"]["min_jds"] == 1
    assert body["context"]["total_eligible_jds"] == 6


def test_meta_exposes_skills_and_families(client: TestClient) -> None:
    r = client.get("/api/meta")
    assert r.status_code == 200
    body = r.json()
    assert "Software Engineering" in body["families"]
    assert "Data & AI" in body["families"]
    assert "Backend" in body["roles"]
    # Dictionary-backed canonical skill names (for autocomplete).
    for skill in ("SQL", "Python", "Docker", "Git"):
        assert skill in body["skills"]


def test_coverage_ranks_families(client: TestClient) -> None:
    r = client.post("/api/coverage", json={"skills": ["Python"]})
    assert r.status_code == 200
    data = r.json()
    assert data["user_skills_canonical"] == ["Python"]
    da = next(f for f in data["families"] if f["family"] == "Data & AI")
    # Mirrors test_fit_user_families: (0.5 + 1/3) / 2.
    assert da["coverage"] == round((0.5 + 1 / 3) / 2, 4)


def test_gap_matched_missing_evidence(client: TestClient) -> None:
    r = client.post("/api/gap", json={"skills": ["SQL"], "target": "Backend", "target_kind": "role"})
    assert r.status_code == 200
    data = r.json()
    assert data["data_status"] == "sufficient"
    assert [m["skill"] for m in data["matched_skills"]] == ["SQL"]
    assert {m["skill"] for m in data["missing_skills"]} == {"Git", "Docker"}


def test_gap_family_target(client: TestClient) -> None:
    r = client.post("/api/gap", json={"skills": ["Python"], "target": "Data & AI", "target_kind": "family"})
    assert r.status_code == 200
    assert r.json()["target_kind"] == "family"


def test_whatif_before_after_gain(client: TestClient) -> None:
    r = client.post("/api/whatif", json={"skills": ["SQL"], "add": ["Docker"], "target": "Backend", "target_kind": "role"})
    assert r.status_code == 200
    data = r.json()
    assert data["coverage_before"] == round(1 / 3, 4)
    assert data["coverage_after"] == round(2 / 3, 4)
    assert data["marginal_gain"] == round(1 / 3, 4)


def test_unknown_target_returns_insufficient(client: TestClient) -> None:
    r = client.post("/api/gap", json={"skills": ["SQL"], "target": "Nonexistent Role", "target_kind": "role"})
    assert r.status_code == 200
    # No cohort -> insufficient_data, never a fabricated positive gap.
    assert r.json()["data_status"] == "insufficient_data"


def test_invalid_target_kind_rejected(client: TestClient) -> None:
    r = client.post("/api/gap", json={"skills": ["SQL"], "target": "Backend", "target_kind": "bogus"})
    assert r.status_code == 422


def test_meta_exposes_aliases_and_role_counts(client: TestClient) -> None:
    meta = client.get("/api/meta").json()
    assert meta["aliases"].get("sql") == "SQL"
    assert meta["role_counts"]["Backend"] == 2


def test_gap_missing_skills_carry_jd_count_and_evidence(client: TestClient) -> None:
    body = client.post("/api/gap", json={"skills": ["SQL"], "target": "Backend"}).json()
    docker = next(m for m in body["missing_skills"] if m["skill"] == "Docker")
    assert docker["jd_count"] == 2
    assert [e["jd_id"] for e in docker["evidence"]] == docker["evidence_jd_ids"]


def test_plan_respects_budget_and_reports_methods(client: TestClient) -> None:
    body = client.post("/api/plan", json={"skills": ["SQL"], "target": "Backend", "budget_hours": 10}).json()
    assert body["status"] == "ok" and body["mode"] == "budget"
    assert body["plan"]["total_hours"] <= 10
    assert set(body["methods"]) == {"frequency", "greedy", "exact"}


def test_plan_rejects_invalid_budget_and_costs(client: TestClient) -> None:
    assert client.post("/api/plan", json={"skills": ["SQL"], "budget_hours": -1}).status_code == 422
    assert client.post("/api/plan", json={"skills": ["SQL"], "costs": {"Docker": 0}}).status_code == 422


def test_health_reports_loading_before_context_is_ready() -> None:
    app = create_app()          # no context injected, lifespan not started
    c = TestClient(app)         # (no `with`: the background load never starts)
    assert c.get("/api/health").json()["status"] == "loading"
    r = c.get("/api/meta")
    assert r.status_code == 503 and r.json()["detail"] == "loading"


def test_meta_has_avg_skills_per_role(client: TestClient) -> None:
    meta = client.get("/api/meta").json()
    assert meta["role_avg_skills"]["Backend"] == pytest.approx(3.0)


def test_html_pages_are_not_served_stale(client: TestClient) -> None:
    for path in ("/", "/research", "/story", "/label"):
        r = client.get(path)
        if r.status_code == 200:
            assert r.headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/api/health").headers


def test_insights_and_next_skills_endpoints(client: TestClient) -> None:
    body = client.get("/api/insights").json()
    assert {"salary", "trend", "source_density", "heatmap", "clusters", "bridges"} <= set(body)
    r = client.post("/api/next-skills", json={"skills": ["SQL"], "target": "Backend"})
    assert r.status_code == 200
    out = r.json()
    assert out["user_skills"] == ["SQL"] and isinstance(out["skills"], list)


def test_profile_text_endpoint(client: TestClient) -> None:
    r = client.post("/api/profile", json={"text": "Mình biết SQL, muốn học Docker, muốn làm backend"})
    assert r.status_code == 200
    assert (r.json()["skills"], r.json()["learn"], r.json()["role"]) == (["SQL"], ["Docker"], "Backend")
    assert client.post("/api/profile", json={"text": ""}).status_code == 422


def test_profile_uses_hosted_reader_when_set_and_falls_back(client: TestClient, monkeypatch) -> None:
    from src.skillgap import profile_llm
    calls = []

    def fake(text, roles, skills, key):
        calls.append(text)
        if "lỗi" in text:
            raise profile_llm.ReaderError("HTTP 429")
        return {"skills": ["SQL"], "learn": [], "excluded": [], "maybe": [], "role": None, "hours_per_week": None, "weeks": None}
    monkeypatch.setattr(profile_llm, "api_key", lambda: "k")
    monkeypatch.setattr(profile_llm, "read_profile", fake)
    ask = lambda **kw: client.post("/api/profile", json=kw).json()  # noqa: E731
    assert ask(text="biết SQL")["reader"] == "llm"
    failed = ask(text="biết SQL, lỗi")
    assert (failed["reader"], failed["fallback"], failed["skills"]) == ("rules", True, ["SQL"])
    assert ask(text="biết SQL", local_only=True)["reader"] == "rules" and len(calls) == 2


def test_public_pages_show_no_internal_codes_or_placeholders() -> None:
    import re
    static = Path(__file__).resolve().parents[2] / "src" / "skillgap" / "static"
    for name in ("index", "app", "story", "research"):
        text = re.sub(r"^\s*//.*$", "", (static / f"{name}.html").read_text(encoding="utf-8"), flags=re.M)
        text = re.sub(r"<h[1-6]|</h[1-6]>|\"h[1-6]\"", "", text)
        found = re.findall(r"\bH[1-3]\b|[Ss]ắp ra mắt|Đang chờ nhãn|[Bb]ản xem trước|bàn giao", text)
        assert not found, (name, found)
