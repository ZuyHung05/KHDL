"""Pooled review for H1: frozen candidates, blind API, scoring."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.skillgap import labeling as L
from src.skillgap import review as R
from src.skillgap.api import create_app

from test_labeling import _ctx


def _setup(tmp_path: Path):
    ctx = _ctx(tmp_path)
    b = L.sample_batch(ctx.df, n=6, overlap=0, annotators=["a"])
    b["split"] = {j: "test" for j in b["split"]}
    j0 = b["assignments"]["a"][0]
    labels = {(j0, "a"): {"skills": ["Python", "Kotlin"], "other_skills": [], "role": "Backend"}}
    return ctx, b, j0, R.build_pool(ctx.df, b, {}, labels)


def test_pool_shows_only_skills_with_a_quote(tmp_path: Path) -> None:
    ctx, b, j0, pool = _setup(tmp_path)
    assert pool["n_jds"] == 6
    item = next(i for i in pool["items"] if i["jd_id"] == j0)
    c = next(c for c in item["candidates"] if c["skill"] == "Python")
    assert "human_first_pass" in c["sources"] and c["quotes"][0][1].lower() == "python"
    assert [d["skill"] for d in pool["dropped_not_in_text"]] == ["Kotlin"]     # not in the text


def test_quotes_merge_overlapping_places() -> None:
    q = R._quotes("make sure Java and Java", [(0, 4), (10, 14), (19, 23)], width=3)
    assert [x[1] for x in q] == ["make", "Java", "Java"] and q[0][0] == ""


def test_review_roundtrip_and_scores(tmp_path: Path) -> None:
    ctx, b, j0, pool = _setup(tmp_path)
    lab = tmp_path / "labels"
    lab.mkdir()
    (lab / "batch.json").write_text(json.dumps(b), encoding="utf-8")
    (lab / R.POOL_PATH.name).write_text(json.dumps(pool), encoding="utf-8")
    with TestClient(create_app(context=ctx, label_dir=lab)) as c:
        assert c.get("/review").status_code == 200
        view = c.get(f"/api/review/jd/{j0}").json()
        assert "sources" not in json.dumps(view)                                # blind to who proposed it
        names = [x["skill"] for x in view["candidates"]]
        assert c.post("/api/review", json={"jd_id": j0, "accepted": names[:1]}).status_code == 422   # must judge all
        assert c.post("/api/review", json={"jd_id": j0, "accepted": names, "added": ["Nope"]}).status_code == 422
        ok = c.post("/api/review", json={"jd_id": j0, "accepted": names[1:], "rejected": names[:1], "seconds": 9})
        assert ok.status_code == 200
        assert sum(i["done"] for i in c.get("/api/review/task").json()["items"]) == 1
    res = R.evaluate(ctx.df, pool, R.load_decisions(lab / R.DECISIONS_PATH.name), n_boot=50)
    m = res["test"]["methods"]["alias"]
    assert res["reviewed_jds"] == 1 and m["fp"] == 1 and m["fn"] == 0
    assert res["verdict"] == "insufficient_data"
