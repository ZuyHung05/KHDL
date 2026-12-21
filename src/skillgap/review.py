"""Pooled human review for H1: the annotator judges candidate skills instead of searching for them.

Why: the first pass (free labeling, one annotator) missed most skills written in the text, so it
could not measure precision. Here every test JD comes with a frozen candidate pool, the union of the
three H1 extractors, the LLM reference and the first-pass human labels, and a person accepts, rejects
or leaves open each candidate after reading its quotes. The page never says who proposed a candidate.

Limits to report with any number from this file: precision is judged directly, but a skill that no
source proposed is only found if the annotator adds it, so recall is relative to the pool.

``python -m src.skillgap.review pool``      write datasets/labels/review_pool.json (once, then frozen)
``python -m src.skillgap.review evaluate``  score H1 on the reviewed JDs -> reports/mining/h1_review_metrics.json
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, ROOT, load_skill_dictionary
from . import labeling
from .llm_annotator import sha256
from .llm_reference import load_reference

POOL_PATH = labeling.LABEL_DIR / "review_pool.json"
DECISIONS_PATH = labeling.LABEL_DIR / "review_decisions.jsonl"
VERDICTS = ("accepted", "rejected", "unsure")


def _quotes(text: str, spans: list[tuple[int, int]], width: int = 80, limit: int = 3) -> list[list[str]]:
    """[before, match, after] around the first ``limit`` places, skipping places already in view."""
    out, end = [], -1
    for a, b in sorted(set(spans)):
        if a < end:
            continue
        lo, hi = max(0, a - width), min(len(text), b + width)
        out.append([("…" if lo else "") + " ".join(text[lo:a].split()) + (" " if a and text[a - 1].isspace() else ""),
                    text[a:b],
                    (" " if b < len(text) and text[b].isspace() else "") + " ".join(text[b:hi].split()) + ("…" if hi < len(text) else "")])
        end = hi
        if len(out) == limit:
            break
    return out


def build_pool(df: pd.DataFrame, batch: dict[str, Any], reference: dict[str, dict[str, Any]],
               labels: dict[tuple[str, str], dict[str, Any]], *,
               dictionary_path: Path = DEFAULT_DICTIONARY) -> dict[str, Any]:
    extractors, vocab = labeling.build_extractors(dictionary_path)
    data, compiled, _, _ = load_skill_dictionary(dictionary_path)
    patterns: dict[str, list[re.Pattern]] = defaultdict(list)
    for pat, skill, _a in compiled:
        patterns[skill["canonical_name"]].append(pat)
    rows = df.assign(jd_id=df["jd_id"].astype(str)).drop_duplicates("jd_id").set_index("jd_id")
    items, dropped = [], []
    for ids in batch["assignments"].values():
        for j in ids:
            if batch["split"][j] != "test" or j not in rows.index or any(i["jd_id"] == j for i in items):
                continue
            text = labeling.jd_text(rows.loc[j])
            ref = reference.get(j) or {}
            src: dict[str, set[str]] = defaultdict(set)
            for m, fn in extractors.items():
                for s in fn(text):
                    src[s].add(m)
            for s in [*ref.get("skills", []), *ref.get("uncertain_skills", [])]:
                src[s].add("llm")
            for (jid, _), r in labels.items():
                if jid == j:
                    for s in r["skills"]:
                        src[s].add("human_first_pass")
            cands = []
            for s, who in src.items():
                # the keyword baseline matches the bare name (e.g. the C of "C++"), so show that place too
                name = re.compile(r"(?<![\w])" + re.escape(s) + r"(?![\w])", re.I)
                spans = [m.span() for p in (*patterns[s], name) for m in p.finditer(text)]
                quote = (ref.get("evidence") or {}).get(s)
                if quote and (k := text.find(quote)) >= 0:
                    spans.append((k, k + len(quote)))
                if s not in vocab or not spans:      # nothing in the text to show or judge
                    dropped.append({"jd_id": j, "skill": s, "sources": sorted(who)})
                    continue
                cands.append((min(spans), {"skill": s, "sources": sorted(who), "quotes": _quotes(text, spans)}))
            items.append({"jd_id": j, "text_sha256": sha256(text),
                          "candidates": [c for _, c in sorted(cands, key=lambda x: (x[0], x[1]["skill"]))]})
    return {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "dictionary_version": data.get("dictionary_version"),
            "sources": [*extractors, "llm", "human_first_pass"], "order": "position of first mention in the text",
            "n_jds": len(items), "n_candidates": sum(len(i["candidates"]) for i in items),
            "dropped_not_in_text": dropped, "items": items}


def load_pool(path: Path = POOL_PATH) -> dict[str, Any] | None:
    return labeling.load_batch(path)


def append_decision(rec: dict[str, Any], path: Path = DECISIONS_PATH) -> dict[str, Any]:
    out = {"jd_id": rec["jd_id"], "annotator": rec["annotator"],
           **{k: sorted(set(rec.get(k) or [])) for k in (*VERDICTS, "added")},
           "seconds": rec.get("seconds"), "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(out, ensure_ascii=False) + "\n")
    return out


def load_decisions(path: Path = DECISIONS_PATH) -> dict[tuple[str, str], dict[str, Any]]:
    return labeling.load_labels(path)


def evaluate(df: pd.DataFrame, pool: dict[str, Any], decisions: dict[tuple[str, str], dict[str, Any]], *,
             dictionary_path: Path = DEFAULT_DICTIONARY, n_boot: int = 2000, seed: int = 4930) -> dict[str, Any]:
    """H1 on reviewed JDs. ``unsure`` candidates are left out on both sides. One annotator only."""
    who = sorted({a for _, a in decisions})
    if not who:
        return {"status": "pending_review", "reviewed_jds": 0}
    if len(who) > 1:
        raise ValueError(f"expected one reviewer, found {who}")
    rows = df.assign(jd_id=df["jd_id"].astype(str)).drop_duplicates("jd_id").set_index("jd_id")
    gold, stale = {}, []
    for it in pool["items"]:
        d = decisions.get((it["jd_id"], who[0]))
        if d is None:
            continue
        if it["text_sha256"] != sha256(labeling.jd_text(rows.loc[it["jd_id"]])):
            stale.append(it["jd_id"])
            continue
        gold[it["jd_id"]] = {"skills": set(d["accepted"]) | set(d["added"]), "uncertain": set(d["unsure"])}
    sc = labeling.score_extractors(gold, rows, {j: "test" for j in gold}, dictionary_path=dictionary_path,
                                   n_boot=n_boot, seed=seed)
    ds = [d for (j, _), d in decisions.items() if j in gold]
    return {"status": "evaluated", "reviewed_jds": len(gold), "pool_jds": pool["n_jds"], "stale_jds_skipped": stale,
            "annotator": who[0], "pool_sources": pool["sources"],
            "decisions": {k: sum(len(d[k]) for d in ds) for k in (*VERDICTS, "added")},
            "median_seconds_per_jd": float(pd.Series([d["seconds"] for d in ds], dtype=float).median()),
            "caveat": "One annotator judged a candidate pool that includes the evaluated extractors and an LLM; "
                      "recall is relative to that pool.",
            "primary_metric": "micro F1, in-dictionary skills, vs. pooled human review", "seed": seed, "n_boot": n_boot,
            "test": sc["per_method"]["test"], "bootstrap_ci95_f1": sc["bootstrap_ci95_f1"],
            "bootstrap_ci95_f1_diff": sc["bootstrap_ci95_f1_diff"], "verdict": sc["verdict"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("pool", "evaluate"))
    ap.add_argument("--force", action="store_true", help="replace an existing pool")
    ap.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    args = ap.parse_args(argv)
    if args.cmd == "pool" and POOL_PATH.exists() and not args.force:
        ap.error(f"{POOL_PATH} exists; the pool is frozen once review starts (--force to replace).")
    df = labeling._load_df(args.input)
    if args.cmd == "pool":
        pool = build_pool(df, labeling.load_batch(), load_reference(), labeling.load_labels())
        POOL_PATH.write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{pool['n_jds']} JD, {pool['n_candidates']} ứng viên, bỏ {len(pool['dropped_not_in_text'])} không có trong bài")
        return 0
    pool = load_pool()
    if not pool:
        raise SystemExit("Chưa có review_pool.json (chạy: python -m src.skillgap.review pool).")
    res = evaluate(df, pool, load_decisions())
    if res["status"] != "evaluated":
        print("Chưa có tin nào được duyệt.")
        return 0
    out = ROOT / "reports/mining/h1_review_metrics.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"đã duyệt {res['reviewed_jds']}/{res['pool_jds']} JD, {res['decisions']}")
    for m, v in res["test"]["methods"].items():
        print(f"  {m:9s} P={v['precision']:.3f} R={v['recall']:.3f} F1={v['f1']:.3f} CI={res['bootstrap_ci95_f1'].get(m)}")
    print(f"  {res['bootstrap_ci95_f1_diff']} -> {res['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
