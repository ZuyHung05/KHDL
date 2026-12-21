"""LLM reference labels for H1: credentials, prompt, resume, validation, scoring.

Every test uses a fake client: nothing here calls the network or needs a key.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from src.skillgap import labeling as L
from src.skillgap import llm_annotator as A
from src.skillgap import llm_reference as R

TEXT = "Yêu cầu: thành thạo Python và PostgreSQL (postgres). Biết Docker là lợi thế. Có kinh nghiệm QlikView."


def _resp(payload, stop="end_turn"):
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop,
                           model="claude-opus-5-5", usage=SimpleNamespace(input_tokens=10, output_tokens=5))


class FakeClient:
    """Answers from a function of (jd_id, request); records every request."""

    def __init__(self, answer):
        self.calls: list[dict] = []
        self.messages = SimpleNamespace(create=self._create)
        self._answer = answer

    def _create(self, **req):
        self.calls.append(req)
        jd_id = req["messages"][0]["content"].split("\n", 1)[0].removeprefix("jd_id: ")
        return self._answer(jd_id, req)


def good(jd_id, _req=None):
    return _resp({"jd_id": jd_id, "skills": [
        {"canonical_skill": "Python", "evidence_quote": "thành thạo Python"},
        {"canonical_skill": "PostgreSQL", "evidence_quote": "PostgreSQL (postgres)"}],
        "other_skills": [{"name": "QlikView", "evidence_quote": "kinh nghiệm QlikView"}]})


CFG = A.LLMConfig(workers=1)


# --------------------------------------------------------------------------- #
# Credentials
# --------------------------------------------------------------------------- #
def test_key_comes_only_from_project_variable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv(A.KEY_VAR, raising=False)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "not-ours")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-ours-either")
    assert A.read_api_key(tmp_path / "missing") is None
    env = tmp_path / ".env.local"
    env.write_text(f"OTHER=1\nexport {A.KEY_VAR}='from-file'\n", encoding="utf-8")
    assert A.read_api_key(env) == "from-file"
    monkeypatch.setenv(A.KEY_VAR, "from-env")
    assert A.read_api_key(env) == "from-env"


def test_client_ignores_other_anthropic_env(monkeypatch) -> None:
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://proxy.invalid")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "not-ours")
    c = A.make_client(A.LLMConfig(), "k")
    assert str(c.base_url).rstrip("/") == A.DEFAULT_BASE_URL
    assert c.api_key == "k" and c.auth_token is None


def test_env_file_is_git_ignored() -> None:
    import subprocess
    r = subprocess.run(["git", "check-ignore", "-q", ".env.local"], cwd=A.ROOT)
    assert r.returncode == 0


# --------------------------------------------------------------------------- #
# Prompt: no leakage of the systems under test
# --------------------------------------------------------------------------- #
def test_annotation_never_runs_the_extractors(tmp_path: Path, monkeypatch) -> None:
    def boom(*a, **k):
        raise AssertionError("annotator must not see extractor output")
    monkeypatch.setattr(L, "build_extractors", boom)
    monkeypatch.setattr("src.mining.loader.extract_skills", boom)
    client = FakeClient(good)
    stats = A.run({"1": TEXT}, client=client, cfg=CFG, passes=[1], raw_path=tmp_path / "raw.jsonl",
                  progress=lambda _m: None)
    assert stats["ok"] == 1
    req = client.calls[0]
    assert TEXT in req["messages"][0]["content"]
    system = req["system"][0]["text"]
    assert "- Python — programming_language" in system and "evidence_quote" in system
    assert "postgres" not in system.casefold().replace("postgresql", "")   # aliases are not listed
    assert req["output_config"]["format"]["type"] == "json_schema"


def test_passes_differ_only_in_vocabulary_order() -> None:
    v = A.vocabulary()
    s1, s2 = A.system_prompt(v, 1), A.system_prompt(v, 2)
    assert s1 != s2 and sorted(s1.splitlines()) == sorted(s2.splitlines())
    assert A.system_prompt(v, 2) == s2   # seeded: reproducible


# --------------------------------------------------------------------------- #
# Errors, resume, no duplicate calls
# --------------------------------------------------------------------------- #
def test_api_errors_are_logged_and_resumed(tmp_path: Path) -> None:
    raw = tmp_path / "raw.jsonl"
    texts = {"1": TEXT, "2": TEXT + " ", "3": TEXT + "  "}

    class Boom(Exception):
        status_code = 529

    def flaky(jd_id, _req):
        if jd_id == "2":
            raise Boom()
        if jd_id == "3":
            return _resp("not json")
        return good(jd_id)

    s1 = A.run(texts, client=FakeClient(flaky), cfg=CFG, passes=[1], raw_path=raw, progress=lambda _m: None)
    assert (s1["ok"], s1["error"]) == (1, 2)
    errs = {r["jd_id"]: r["error"] for r in A.load_raw(raw) if r["status"] == "error"}
    assert errs == {"2": "Boom 529", "3": "invalid_json"}

    again = FakeClient(good)
    s2 = A.run(texts, client=again, cfg=CFG, passes=[1], raw_path=raw, progress=lambda _m: None)
    assert s2["skipped_done"] == 1 and s2["ok"] == 2
    assert sorted(c["messages"][0]["content"].split("\n")[0] for c in again.calls) == ["jd_id: 2", "jd_id: 3"]

    third = FakeClient(good)
    assert A.run(texts, client=third, cfg=CFG, passes=[1], raw_path=raw, progress=lambda _m: None)["planned"] == 0
    assert third.calls == []


def test_changed_text_is_annotated_again(tmp_path: Path) -> None:
    raw = tmp_path / "raw.jsonl"
    A.run({"1": TEXT}, client=FakeClient(good), cfg=CFG, passes=[1], raw_path=raw, progress=lambda _m: None)
    c = FakeClient(good)
    A.run({"1": TEXT + " Thêm Kubernetes."}, client=c, cfg=CFG, passes=[1], raw_path=raw, progress=lambda _m: None)
    assert len(c.calls) == 1


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_unfinished_answers_are_errors(stop: str) -> None:
    client = FakeClient(lambda j, _r: _resp({"jd_id": j, "skills": [], "other_skills": []}, stop=stop))
    rec = A.annotate_one(client, CFG, "sys", "1", TEXT, 1)
    assert rec["status"] == "error" and rec["error"] == f"stop_reason={stop}"


def test_truncated_raw_line_is_skipped(tmp_path: Path) -> None:
    raw = tmp_path / "raw.jsonl"
    raw.write_text('{"key": "x", "status": "ok"}\n{"key": "y", "sta', encoding="utf-8")
    assert A.done_keys(A.load_raw(raw)) == {"x"}


# --------------------------------------------------------------------------- #
# Validation of one answer
# --------------------------------------------------------------------------- #
def _lookup():
    from src.mining.loader import load_skill_dictionary
    _, _, meta, lookup = load_skill_dictionary()
    return {**lookup, **{c.casefold(): c for c in meta}}


def test_clean_answer_grounding_aliases_unknown_duplicates() -> None:
    out = {"jd_id": "1", "skills": [
        {"canonical_skill": "Python", "evidence_quote": "THÀNH THẠO   python"},     # case/space-insensitive
        {"canonical_skill": "postgres", "evidence_quote": "PostgreSQL (postgres)"},  # alias -> canonical
        {"canonical_skill": "PostgreSQL", "evidence_quote": "PostgreSQL"},          # duplicate
        {"canonical_skill": "Kubernetes", "evidence_quote": "triển khai Kubernetes"},  # not in text
        {"canonical_skill": "QlikView Pro", "evidence_quote": "QlikView"},                # not in dictionary
        {"canonical_skill": 3, "evidence_quote": "x"}],                             # malformed
        "other_skills": [{"name": "docker", "evidence_quote": "Biết Docker … lợi thế"}]}  # dictionary skill
    c = R.clean_answer(out, TEXT, _lookup())
    assert c["valid"]
    assert set(c["skills"]) == {"Python", "PostgreSQL", "Docker"}
    assert [r["skill"] for r in c["rejected"]] == ["Kubernetes"]
    assert list(c["other_skills"]) == ["qlikview pro"]
    assert c["problems"] == {"malformed_item": 1, "duplicate": 1, "not_in_dictionary": 1,
                             "moved_to_dictionary": 1, "ungrounded_quote": 1}


def test_clean_answer_rejects_bad_schema() -> None:
    assert not R.clean_answer({"jd_id": "1"}, TEXT, _lookup())["valid"]
    assert not R.clean_answer(["Python"], TEXT, _lookup())["valid"]


# --------------------------------------------------------------------------- #
# Reference set and scoring
# --------------------------------------------------------------------------- #
def _two_pass_raw(tmp_path: Path, texts: dict[str, str]) -> list[dict]:
    raw = tmp_path / "raw.jsonl"

    def answer(jd_id, req):
        skills = [{"canonical_skill": "Python", "evidence_quote": "Python"}]
        if "- Python — programming_language\n- PyTorch" in req["system"][0]["text"]:  # pass 1 (alphabetical)
            skills.append({"canonical_skill": "Docker", "evidence_quote": "Docker"})
        return _resp({"jd_id": jd_id, "skills": skills, "other_skills": []})

    A.run(texts, client=FakeClient(answer), cfg=CFG, passes=[1, 2], raw_path=raw, progress=lambda _m: None)
    return A.load_raw(raw)


def test_build_reference_agreement_and_stale_text(tmp_path: Path) -> None:
    vocab = [n for n, _ in A.vocabulary()]
    assert vocab[vocab.index("Python") + 1] == "PyTorch"   # the fake's pass-1 marker holds
    texts = {"1": TEXT, "2": TEXT + " "}
    recs = _two_pass_raw(tmp_path, texts)
    rows, man = R.build_reference(recs, {**texts, "2": "đã đổi nội dung"}, passes=2, split={"1": "test"})
    assert [r["jd_id"] for r in rows] == ["1"] and man["missing_jd_ids"] == ["2"]
    r = rows[0]
    assert r["skills"] == ["Python"] and r["uncertain_skills"] == ["Docker"]
    assert r["annotation_origin"] == "llm" and r["evidence"]["Docker"] == "Docker"
    assert man["annotation_origin"] == "llm" and man["pass_agreement"]["decisions"] == len(vocab)
    assert man["prompt_version"] == A.PROMPT_VERSION and len(man["prompt_sha256"]) == 2


def test_evaluate_llm_reference_scores_and_outputs(tmp_path: Path) -> None:
    n = 8
    df = pd.DataFrame([{"jd_id": str(i), "primary_role": "Backend", "duties": TEXT, "requirements": "",
                        "jd_text": ""} for i in range(n)])
    ref = {str(i): {"jd_id": str(i), "split": "test", "skills": ["Python", "PostgreSQL", "Git"],
                    "uncertain_skills": ["Docker"], "evidence": {"Git": "—"},
                    "text_sha256": A.sha256(TEXT)} for i in range(n)}
    ref["0"]["text_sha256"] = "stale"
    res = L.evaluate_llm_reference(df, ref, n_boot=200, n_examples=5)
    assert res["labeled_jds"] == n - 1 and res["stale_jds_skipped"] == ["0"]
    p = res["test"]["methods"]["proposed"]
    # Docker is uncertain -> neither TP nor FP; Git is in the reference but not the text -> FN
    assert (p["tp"], p["fp"], p["fn"]) == (2 * (n - 1), 0, n - 1)
    assert res["verdict"] == "insufficient_data"
    assert "LLM" in res["caveat"] or "LLM" in str(res["reference"])
    assert {e["type"] for e in res["error_examples"]["proposed"]} == {"FN"}
    paths = L.write_llm_outputs(res, tmp_path)
    assert all(p.is_file() for p in paths)
    table = pd.read_csv(paths[1])
    assert list(table["method"]) == ["keyword", "alias", "proposed"]


def test_human_gold_evaluation_unchanged_by_refactor(tmp_path: Path) -> None:
    df = pd.DataFrame([{"jd_id": str(i), "primary_role": "Backend", "duties": TEXT, "requirements": "",
                        "jd_text": ""} for i in range(4)])
    labels = {(str(i), "a"): {"skills": ["Python", "PostgreSQL", "Docker"], "other_skills": [], "role": "Backend"}
              for i in range(4)}
    res = L.evaluate(df, labels, n_boot=100)
    assert res["h1"]["all"]["methods"]["proposed"]["f1"] == 1.0
