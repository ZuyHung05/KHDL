"""Turn raw LLM answers (``llm_raw.jsonl``) into the H1 reference set.

For every JD and pass, the latest ``ok`` answer whose text hash still matches the
current JD text is checked:

* schema — ``skills`` / ``other_skills`` lists of objects with string fields;
* grounding — ``evidence_quote`` must occur in the JD text after light normalisation
  (Unicode NFC, case, quote/dash variants, whitespace); a label whose quote is not in the
  text is dropped (``ungrounded_quote``);
* naming — ``canonical_skill`` is mapped through the dictionary's canonical names and
  approved aliases; a name that maps to nothing is moved to ``other_skills``
  (``not_in_dictionary``); repeated skills are kept once (``duplicate``).

With two passes, a skill both passes kept is a reference positive, a skill only one pass
kept is ``uncertain`` (left out of scoring, reported as disagreement), and the
JD × skill agreement between passes is given as Cohen's kappa.

Output: ``datasets/labels/llm_gold_reference.jsonl`` (one line per JD) and
``llm_gold_reference.manifest.json`` (model, prompt version and hash, dataset hash,
dictionary version, seeds, counts, ``annotation_origin = "llm"``).
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, ROOT, load_skill_dictionary
from .labeling import LABEL_DIR, _load_df, cohen_kappa, load_batch, split_of
from .llm_annotator import (DEFAULT_MODEL, PASS_SEED, PROMPT_VERSION, RAW_PATH, LLMConfig, batch_texts,
                            load_raw, sha256)

REFERENCE_PATH = LABEL_DIR / "llm_gold_reference.jsonl"
MANIFEST_PATH = LABEL_DIR / "llm_gold_reference.manifest.json"
LABEL_NAME = "Gold-LLM Reference (nhãn tham chiếu do LLM tạo)"
CAVEAT = ("Nhãn do mô hình ngôn ngữ tạo, không phải nhãn chuyên gia hay ground truth. F1 tính trên tập này "
          "là độ khớp với tham chiếu LLM, không phải độ chính xác đã được kiểm chứng.")

_TRANS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
                        "—": "-", " ": " ", "•": " ", "·": " "})
_WS = re.compile(r"\s+")
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")


def norm(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").translate(_TRANS).casefold()
    return _WS.sub(" ", t).strip()


def grounded(quote: str, text_norm: str) -> bool:
    """The quote (or every piece of it, if the model joined pieces with an ellipsis) is in the text."""
    parts = [p for p in (norm(x) for x in _ELLIPSIS.split(quote or "")) if p]
    return bool(parts) and all(len(p) >= 2 and p in text_norm for p in parts)


def _items(value: Any, fields: tuple[str, str]) -> tuple[list[tuple[str, str]], int]:
    """Well-formed (name, quote) pairs and the number of malformed entries."""
    if not isinstance(value, list):
        return [], 1
    ok, bad = [], 0
    for it in value:
        if isinstance(it, dict) and all(isinstance(it.get(f), str) for f in fields) and it[fields[0]].strip():
            ok.append((it[fields[0]].strip(), it[fields[1]]))
        else:
            bad += 1
    return ok, bad


def clean_answer(output: Any, text: str, lookup: dict[str, str]) -> dict[str, Any]:
    """Validate one LLM answer against the JD text. ``lookup`` maps casefolded names/aliases
    to canonical names."""
    problems: Counter = Counter()
    if not isinstance(output, dict) or "skills" not in output or "other_skills" not in output:
        return {"valid": False, "skills": {}, "other_skills": {}, "rejected": [], "problems": {"bad_schema": 1}}
    tn = norm(text)
    skills: dict[str, str] = {}
    others: dict[str, dict[str, str]] = {}
    rejected: list[dict[str, str]] = []
    s_items, bad = _items(output["skills"], ("canonical_skill", "evidence_quote"))
    o_items, bad2 = _items(output["other_skills"], ("name", "evidence_quote"))
    if bad or bad2:
        problems["malformed_item"] += bad + bad2

    def add_other(name: str, quote: str) -> None:
        k = norm(name)
        if k in others:
            problems["duplicate"] += 1
        else:
            others[k] = {"name": name, "evidence_quote": quote}

    for name, quote in s_items:
        if not grounded(quote, tn):
            rejected.append({"skill": name, "reason": "ungrounded_quote", "evidence_quote": quote})
            continue
        canon = lookup.get(unicodedata.normalize("NFC", name).casefold())
        if canon is None:
            problems["not_in_dictionary"] += 1
            add_other(name, quote)
        elif canon in skills:
            problems["duplicate"] += 1
        else:
            skills[canon] = quote
    for name, quote in o_items:
        if not grounded(quote, tn):
            rejected.append({"skill": name, "reason": "ungrounded_quote", "evidence_quote": quote})
            continue
        canon = lookup.get(unicodedata.normalize("NFC", name).casefold())
        if canon is not None:  # the model put a dictionary skill under other_skills
            problems["moved_to_dictionary"] += 1
            if canon in skills:
                problems["duplicate"] += 1
            else:
                skills[canon] = quote
        else:
            add_other(name, quote)
    problems["ungrounded_quote"] += len(rejected)
    return {"valid": True, "skills": skills, "other_skills": others, "rejected": rejected,
            "problems": {k: v for k, v in problems.items() if v}}


def latest_answers(records: list[dict[str, Any]], texts: dict[str, str], model: str,
                   prompt_version: str = PROMPT_VERSION) -> dict[tuple[str, int], dict[str, Any]]:
    """Latest ok record per (jd, pass) for this model/prompt whose text hash matches today's text."""
    out: dict[tuple[str, int], dict[str, Any]] = {}
    for r in records:
        j = r.get("jd_id")
        if (r.get("status") == "ok" and j in texts and r.get("model") == model
                and r.get("prompt_version") == prompt_version and r.get("text_sha256") == sha256(texts[j])):
            out[(j, int(r["pass"]))] = r
    return out


def build_reference(records: list[dict[str, Any]], texts: dict[str, str], *, model: str = DEFAULT_MODEL,
                    passes: int = 2, split: dict[str, str] | None = None,
                    dictionary_path: Path = DEFAULT_DICTIONARY) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data, _, meta, lookup = load_skill_dictionary(dictionary_path)
    lookup = {**lookup, **{unicodedata.normalize("NFC", c).casefold(): c for c in meta}}
    vocab = sorted(meta)
    split = split or {}
    answers = latest_answers(records, texts, model)
    rows: list[dict[str, Any]] = []
    problems: Counter = Counter()
    agree_a, agree_b = [], []
    missing: list[str] = []
    for j, text in texts.items():
        cleaned = {}
        for p in range(1, passes + 1):
            r = answers.get((j, p))
            if r is not None:
                c = clean_answer(r.get("output"), text, lookup)
                problems.update(c["problems"])
                if c["valid"]:
                    cleaned[p] = (r, c)
        if len(cleaned) < passes:
            missing.append(j)
            continue
        sets = [set(cleaned[p][1]["skills"]) for p in range(1, passes + 1)]
        agreed = set.intersection(*sets)
        uncertain = set.union(*sets) - agreed
        for s in vocab:  # every JD × dictionary-skill decision, negatives included
            agree_a.append(s in sets[0]); agree_b.append(s in sets[-1])
        other_keys = set.intersection(*(set(cleaned[p][1]["other_skills"]) for p in cleaned))
        first = cleaned[1][1]
        rows.append({
            "jd_id": j, "split": split.get(j, split_of(j)),
            "skills": sorted(agreed), "uncertain_skills": sorted(uncertain),
            "evidence": {s: first["skills"].get(s) or cleaned[passes][1]["skills"][s] for s in sorted(agreed | uncertain)},
            "other_skills": sorted(first["other_skills"][k]["name"] for k in other_keys),
            "rejected": [dict(x, **{"pass": p}) for p, (_, c) in cleaned.items() for x in c["rejected"]],
            "text_sha256": sha256(text), "annotation_origin": "llm", "label_name": LABEL_NAME,
            "model": model, "served_models": sorted({cleaned[p][0].get("served_model") or model for p in cleaned}),
            "prompt_version": PROMPT_VERSION, "passes": passes,
        })

    usage: Counter = Counter()
    for r in answers.values():
        usage.update(r.get("usage") or {})
    n_pos = sum(len(r["skills"]) for r in rows)
    n_unc = sum(len(r["uncertain_skills"]) for r in rows)
    manifest = {
        "label_name": LABEL_NAME, "annotation_origin": "llm", "caveat": CAVEAT,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model, "prompt_version": PROMPT_VERSION,
        "prompt_sha256": sorted({r.get("prompt_sha256") for r in answers.values() if r.get("prompt_sha256")}),
        "effort": sorted({r.get("effort") for r in answers.values() if r.get("effort")}),
        "passes": passes, "vocabulary_order_seeds": {"1": "alphabetical", **{str(p): PASS_SEED + p for p in range(2, passes + 1)}},
        "reference_rule": ("skill is a positive if every pass kept it; kept by only some passes = uncertain, "
                           "excluded from scoring" if passes > 1 else "skills kept by the single pass"),
        "dataset_sha256": sha256("\n".join(f"{j}:{sha256(t)}" for j, t in sorted(texts.items()))),
        "dictionary_version": data.get("dictionary_version"),
        "dictionary_sha256": sha256(Path(dictionary_path).read_text(encoding="utf-8")),
        "n_jds_requested": len(texts), "n_jds_complete": len(rows), "n_jds_missing": len(missing),
        "missing_jd_ids": missing,
        "n_positive_labels": n_pos, "n_uncertain_labels": n_unc,
        "pass_agreement": ({"skill_kappa": cohen_kappa(agree_a, agree_b), "decisions": len(agree_a),
                            "agreed_share": round(n_pos / (n_pos + n_unc), 4) if n_pos + n_unc else None}
                           if passes > 1 else None),
        "validation_counts": dict(problems),
        "usage_tokens": dict(usage),
    }
    return rows, manifest


def load_reference(path: Path = REFERENCE_PATH) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[r["jd_id"]] = r
    return out


def write_reference(rows: list[dict[str, Any]], manifest: dict[str, Any], path: Path = REFERENCE_PATH,
                    manifest_path: Path = MANIFEST_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--passes", type=int, default=2, choices=(1, 2))
    args = ap.parse_args(argv)
    batch = load_batch()
    if not batch:
        raise SystemExit("Chưa có datasets/labels/batch.json.")
    texts = batch_texts(_load_df(args.input), batch)
    model = LLMConfig.from_env().model
    rows, manifest = build_reference(load_raw(RAW_PATH), texts, model=model, passes=args.passes,
                                     split=batch.get("split"))
    write_reference(rows, manifest)
    print(f"{manifest['n_jds_complete']}/{manifest['n_jds_requested']} JD có đủ {args.passes} lượt "
          f"({manifest['n_jds_missing']} thiếu) · {manifest['n_positive_labels']} nhãn dương, "
          f"{manifest['n_uncertain_labels']} không chắc · kiểm tra: {manifest['validation_counts']}")
    if manifest["pass_agreement"]:
        print(f"đồng thuận giữa 2 lượt: kappa={manifest['pass_agreement']['skill_kappa']}")
    print(f"-> {REFERENCE_PATH.relative_to(ROOT)}, {MANIFEST_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
