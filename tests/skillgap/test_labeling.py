"""Gold-label workflow: sampling, adjudication, H1 / M03 metrics, kappa and the API."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.skillgap import labeling as L
from src.skillgap.api import create_app
from src.skillgap.context import load_context

TEXT = "Requirements: Python, SQL and Docker. Experience with Git is a plus. " * 4


def _ctx(tmp_path: Path):
    rows = [{"jd_id": str(i), "primary_role": "Backend" if i % 2 else "Data Engineer",
             "role_family": "Software Engineering" if i % 2 else "Data & AI",
             "source_id": "topcv", "title": f"JD {i}", "skills": "", "duties": TEXT,
             "requirements": "", "jd_text": ""} for i in range(12)]
    csv = tmp_path / "toy.csv"
    pd.DataFrame(rows).to_csv(csv, index=False, encoding="utf-8-sig")
    return load_context(input_csv=csv, min_jds=1)


def test_metric_helpers() -> None:
    assert L.prf(8, 2, 2) == {"precision": 0.8, "recall": 0.8, "f1": 0.8}
    assert L.prf(0, 0, 0)["f1"] == 0.0
    assert L.cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    # 50% observed agreement with 50% chance agreement -> kappa 0
    assert L.cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == 0.0


def test_adjudication_majority_and_ties() -> None:
    labels = {
        ("1", "x"): {"skills": ["SQL", "Docker"], "other_skills": ["English"], "role": "Backend"},
        ("1", "y"): {"skills": ["SQL"], "other_skills": [], "role": "Data Engineer"},
        ("2", "x"): {"skills": ["Python"], "other_skills": [], "role": "Backend"},
    }
    g = L.adjudicate(labels)
    assert g["1"]["skills"] == {"SQL", "Docker"}      # ≥ half of 2 annotators
    assert g["1"]["role"] == "ambiguous"              # 1-1 tie on role
    assert g["2"]["role"] == "Backend"


def test_sample_batch_overlap_and_split(tmp_path: Path) -> None:
    df = _ctx(tmp_path).df
    b = L.sample_batch(df, n=10, overlap=4, annotators=["a", "b"])
    assert b["n"] == 10 and len(b["shared"]) == 4
    assert set(b["shared"]) <= set(b["assignments"]["a"]) & set(b["assignments"]["b"])
    assert len(b["assignments"]["a"]) + len(b["assignments"]["b"]) == 4 * 2 + 6
    assert set(b["split"].values()) <= {"dev", "test"}


def test_evaluate_extractors_and_m03(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    labels = {}
    for i in range(12):
        labels[(str(i), "a")] = {"skills": ["Python", "SQL", "Docker", "Git"], "other_skills": [],
                                 "role": "Backend" if i % 2 else "Data Engineer"}
    labels[("0", "b")] = dict(labels[("0", "a")])
    res = L.evaluate(ctx.df, labels, n_boot=200)
    m = res["h1"]["all"]["methods"]["proposed"]
    assert m["recall"] == 1.0 and m["precision"] == 1.0
    assert res["m03"]["macro_f1"] == 1.0
    assert res["agreement"]["n_jds_double_labeled"] == 1
    assert res["h1"]["verdict"] == "insufficient_data"   # < 30 test JDs: no claim


def test_label_api_roundtrip(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    lab = tmp_path / "labels"
    lab.mkdir()
    b = L.sample_batch(ctx.df, n=6, overlap=2, annotators=["a", "b"])
    (lab / "batch.json").write_text(json.dumps(b), encoding="utf-8")
    with TestClient(create_app(context=ctx, label_dir=lab)) as c:
        task = c.get("/api/label/task", params={"annotator": "a"}).json()
        assert c.get("/api/label/annotators").json() == {"annotators": ["a", "b"]}
        assert task["aliases"]["postgres"] == "PostgreSQL"
        jid = task["items"][0]["jd_id"]
        view = c.get(f"/api/label/jd/{jid}", params={"annotator": "a"}).json()
        assert "Python" in view["text"] and "skills" not in view and "primary_role" not in view   # blind
        ok = c.post("/api/label", json={"jd_id": jid, "annotator": "a", "skills": ["Python"], "role": "Backend"})
        assert ok.status_code == 200
        assert c.post("/api/label", json={"jd_id": jid, "annotator": "a", "skills": ["Nope"]}).status_code == 422
        assert c.post("/api/label", json={"jd_id": jid, "annotator": "zz"}).status_code == 422
        prog = c.get("/api/label/progress").json()
        assert prog["progress"]["a"]["done"] == 1
        assert c.get(f"/api/label/jd/{jid}", params={"annotator": "a"}).json()["previous"]["skills"] == ["Python"]
