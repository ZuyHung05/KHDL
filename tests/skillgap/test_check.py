"""Single-annotator Có/Không check: blind API, traps, repeats and role accuracy."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.skillgap import check as K
from src.skillgap.api import create_app

from test_labeling import _ctx


def _pool() -> dict:
    q = [["Biết ", "Python", " là lợi thế"]]
    items = [
        {"id": "s1", "kind": "skill", "jd_id": "j1", "skill": "Python", "quotes": q, "title": "Dev", "sources": ["llm"]},
        {"id": "s2", "kind": "skill", "jd_id": "j1", "skill": "Java", "quotes": q, "title": "Dev", "sources": ["alias"]},
        {"id": "t1", "kind": "skill", "jd_id": "j1", "skill": "Kotlin", "quotes": q, "title": "Dev", "trap": True,
         "expected": "no", "shown_mention": "Python"},
        {"id": "r1", "kind": "skill", "jd_id": "j1", "skill": "Python", "quotes": q, "title": "Dev", "repeat_of": "s1"},
        {"id": "o1", "kind": "role", "jd_id": "j2", "title": "Backend Developer", "snippet": "Java", "role": "Backend",
         "role_confidence": "high_heuristic"},
        {"id": "o2", "kind": "role", "jd_id": "j3", "title": "Tester", "snippet": "QA", "role": "Backend",
         "role_confidence": "title_heuristic"},
        {"id": "t2", "kind": "role", "jd_id": "j4", "title": "iOS Developer", "snippet": "Swift", "role": "Cloud",
         "role_confidence": "high_heuristic", "trap": True, "expected": "no", "true_role": "Mobile"},
    ]
    return {"roles": ["Backend", "Cloud", "Mobile", "QA/Testing", K.NOT_A_ROLE], "text_sha256": {}, "items": items}


def test_public_view_hides_traps_repeats_and_sources() -> None:
    for item in _pool()["items"]:
        view = K.public(item)
        assert not {"trap", "expected", "repeat_of", "sources", "shown_mention", "true_role"} & set(view)


def test_kappa_and_wilson() -> None:
    assert K.kappa([("yes", "yes"), ("no", "no")]) == 1.0
    assert K.kappa([("yes", "no"), ("no", "yes")]) == -1.0
    assert K.kappa([("unsure", "yes")]) is None
    lo, hi = K.wilson(8, 10)
    assert 0.4 < lo < 0.8 < hi < 1


def test_repeats_land_after_their_original() -> None:
    import random
    items = [{"id": str(i)} for i in range(100)]
    out = K._place_repeats(items, [{"id": "r", "repeat_of": "3"}], random.Random(1))
    assert out.index(next(x for x in out if x["id"] == "r")) >= 3 + K.MIN_GAP


def test_check_roundtrip_and_quality(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    lab = tmp_path / "labels"
    lab.mkdir()
    pool = _pool()
    (lab / K.POOL_PATH.name).write_text(json.dumps(pool), encoding="utf-8")
    with TestClient(create_app(context=ctx, label_dir=lab)) as c:
        assert c.get("/check").status_code == 200
        task = c.get("/api/check/task").json()
        assert "trap" not in json.dumps(task) and "repeat_of" not in json.dumps(task)
        assert c.post("/api/check", json={"id": "nope", "answer": "yes"}).status_code == 404
        assert c.post("/api/check", json={"id": "o2", "answer": "no"}).status_code == 422     # needs the right role
        for i, a, r in [("s1", "yes", None), ("s2", "no", None), ("t1", "no", None), ("r1", "yes", None),
                        ("o1", "yes", None), ("o2", "no", "QA/Testing"), ("t2", "yes", None)]:
            assert c.post("/api/check", json={"id": i, "answer": a, "role": r, "seconds": 3}).status_code == 200
        assert len(c.get("/api/check/task").json()["answers"]) == 7
    res = K.evaluate(ctx.df, pool, K.load_decisions(lab / K.DECISIONS_PATH.name))
    q = res["quality"]
    assert q["skill"]["trap_catch_rate"] == 1.0 and q["skill"]["repeat_kappa"] is not None
    assert q["role"]["trap_catch_rate"] == 0.0 and not q["role"]["usable"]    # missed the only role trap
    r = res["roles"]
    assert r["judged"] == 2 and r["accuracy"] == 0.5
    assert r["corrections"] == [{"shown": "Backend", "correct": "QA/Testing", "n": 1}]
