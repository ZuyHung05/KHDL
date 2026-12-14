"""Gold labels for H1 (skill extraction) and M03 (role classification).

Workflow
--------
1. ``sample``   — draw a stratified batch (role × source) of JDs; ``overlap`` of them are
   labeled by *every* annotator (for Cohen's kappa), the rest are split round-robin.
   A stable hash puts ~30% of JDs in ``dev`` (allowed for tuning) and the rest in
   ``test`` (frozen; report this).
2. ``/label``   — annotators label **blind**: the page shows the same text the extractor
   reads, but never the system's skills or role (no anchoring). Skills are picked from
   the dictionary; skills outside it are recorded as free text (dictionary gaps).
3. ``evaluate`` — adjudicate (majority, ties dropped for role / kept for skills),
   then compute
   * H1: micro/macro P/R/F1 for three extractors — ``keyword`` (canonical names only),
     ``alias`` (all aliases, no context rule, no longest-span) and ``proposed``
     (``extract_skills``: context rules + longest span) — with a paired bootstrap CI
     of F1(proposed) − F1(keyword) over JDs;
   * M03: ``evaluate_role_predictions`` (Người 2) on the adjudicated roles;
   * agreement: Cohen's kappa for roles and for skills (JD × skill decisions).

Labels live in ``datasets/labels/`` (tracked in Git so the team shares them):
``batch.json`` and an append-only ``gold_labels.jsonl`` (latest record per
JD × annotator wins). ``python -m src.skillgap.labeling --help``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, ROOT, extract_skills, load_jds, load_skill_dictionary
from ..mining.role_eval import evaluate_role_predictions

LABEL_DIR = ROOT / "datasets/labels"
BATCH_PATH = LABEL_DIR / "batch.json"
LABELS_PATH = LABEL_DIR / "gold_labels.jsonl"
NON_ROLES = ("unknown", "ambiguous")


def jd_text(row: pd.Series | dict) -> str:
    """Exactly the text the dictionary extractor reads (duties + requirements, else jd_text)."""
    get = row.get
    def s(v):
        return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v)
    combined = (s(get("duties")) + "\n" + s(get("requirements"))).strip()
    return combined or s(get("jd_text"))


def split_of(jd_id: str, dev_frac: float = 0.3) -> str:
    h = int(hashlib.sha256(f"gold-split:{jd_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "dev" if h < dev_frac else "test"


# --------------------------------------------------------------------------- #
# Sampling
# --------------------------------------------------------------------------- #
def sample_batch(df: pd.DataFrame, *, n: int = 120, overlap: int = 30, annotators: list[str],
                 seed: int = 4930) -> dict[str, Any]:
    """Stratified (role × source) sample; ``overlap`` JDs go to every annotator."""
    pool = df[df.apply(lambda r: len(jd_text(r)) >= 200, axis=1)].copy()
    src = pool["source_id"] if "source_id" in pool.columns else "all"
    pool["stratum"] = pool["primary_role"].astype(str) + "|" + pd.Series(src, index=pool.index).astype(str)
    rng = np.random.default_rng(seed)
    # proportional allocation with at least 1 per stratum, then trim/top-up to n
    sizes = pool["stratum"].value_counts()
    alloc = {s: max(1, round(c / len(pool) * n)) for s, c in sizes.items()}
    picked: list[str] = []
    for s, k in sorted(alloc.items()):
        ids = pool.loc[pool["stratum"] == s, "jd_id"].astype(str).tolist()
        picked += rng.choice(ids, size=min(k, len(ids)), replace=False).tolist()
    rng.shuffle(picked)
    picked = picked[:n]
    shared = picked[:overlap]
    rest = picked[overlap:]
    assign = {a: list(shared) for a in annotators}
    for i, jid in enumerate(rest):
        assign[annotators[i % len(annotators)]].append(jid)
    return {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": seed, "n": len(picked), "overlap": len(shared),
        "annotators": annotators, "shared": shared, "assignments": assign,
        "split": {j: split_of(j) for j in picked},
    }


# --------------------------------------------------------------------------- #
# Storage
# --------------------------------------------------------------------------- #
def load_batch(path: Path = BATCH_PATH) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def append_label(record: dict[str, Any], path: Path = LABELS_PATH) -> dict[str, Any]:
    rec = {
        "jd_id": str(record["jd_id"]),
        "annotator": str(record["annotator"]).strip(),
        "skills": sorted(set(record.get("skills") or [])),
        "other_skills": sorted({s.strip() for s in (record.get("other_skills") or []) if s.strip()}),
        "role": str(record.get("role") or "unknown"),
        "note": str(record.get("note") or "")[:500],
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def load_labels(path: Path = LABELS_PATH) -> dict[tuple[str, str], dict[str, Any]]:
    """Latest record per (jd_id, annotator)."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[(r["jd_id"], r["annotator"])] = r
    return out


# --------------------------------------------------------------------------- #
# Extractors compared in H1
# --------------------------------------------------------------------------- #
def build_extractors(dictionary_path: Path = DEFAULT_DICTIONARY):
    _, compiled, _, _ = load_skill_dictionary(dictionary_path)
    by_skill: dict[str, list[re.Pattern]] = defaultdict(list)
    canon: dict[str, re.Pattern] = {}
    for pattern, skill, _alias in compiled:
        name = skill["canonical_name"]
        by_skill[name].append(pattern)
        canon.setdefault(name, re.compile(r"(?<![\w])" + re.escape(name) + r"(?![\w])", re.I))

    def norm(t: str) -> str:
        return unicodedata.normalize("NFC", t or "")

    def keyword(t: str) -> set[str]:
        t = norm(t)
        return {s for s, p in canon.items() if p.search(t)}

    def alias(t: str) -> set[str]:
        t = norm(t)
        return {s for s, ps in by_skill.items() if any(p.search(t) for p in ps)}

    def proposed(t: str) -> set[str]:
        return set(extract_skills(t, compiled))

    return {"keyword": keyword, "alias": alias, "proposed": proposed}, set(by_skill)


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def cohen_kappa(a: list, b: list) -> float | None:
    if not a or len(a) != len(b):
        return None
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return round((po - pe) / (1 - pe), 4) if pe < 1 else (1.0 if po == 1 else None)


def adjudicate(labels: dict[tuple[str, str], dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Majority per JD: a skill is gold if ≥ half the annotators marked it; the role is
    the strict majority (a tie → 'ambiguous', excluded from M03)."""
    by_jd: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (jid, _a), r in labels.items():
        by_jd[jid].append(r)
    gold = {}
    for jid, recs in by_jd.items():
        k = len(recs)
        sc = Counter(s for r in recs for s in r["skills"])
        oc = Counter(s.casefold() for r in recs for s in r.get("other_skills", []))
        rc = Counter(r["role"] for r in recs).most_common()
        role = rc[0][0] if len(rc) == 1 or rc[0][1] > rc[1][1] else "ambiguous"
        gold[jid] = {"skills": {s for s, c in sc.items() if c * 2 >= k},
                     "other_skills": sorted(s for s, c in oc.items() if c * 2 >= k),
                     "role": role, "n_annotators": k}
    return gold


def _bootstrap_diff(rows: list[tuple[dict, dict]], n_boot: int, seed: int) -> tuple[float, float]:
    """Paired bootstrap over JDs of micro-F1(b) − micro-F1(a); rows hold per-JD tp/fp/fn."""
    rng = np.random.default_rng(seed)
    arr_a = np.array([[x["tp"], x["fp"], x["fn"]] for x, _ in rows], dtype=float)
    arr_b = np.array([[y["tp"], y["fp"], y["fn"]] for _, y in rows], dtype=float)

    def f1(m: np.ndarray) -> np.ndarray:
        tp, fp, fn = m[..., 0], m[..., 1], m[..., 2]
        return np.where(2 * tp + fp + fn > 0, 2 * tp / np.maximum(2 * tp + fp + fn, 1e-12), 0.0)

    idx = rng.integers(0, len(rows), size=(n_boot, len(rows)))
    diff = f1(arr_b[idx].sum(axis=1)) - f1(arr_a[idx].sum(axis=1))
    lo, hi = np.percentile(diff, [2.5, 97.5])
    return round(float(lo), 4), round(float(hi), 4)


def evaluate(df: pd.DataFrame, labels: dict[tuple[str, str], dict[str, Any]], *,
             batch: dict[str, Any] | None = None, dictionary_path: Path = DEFAULT_DICTIONARY,
             n_boot: int = 2000, seed: int = 4930) -> dict[str, Any]:
    gold = adjudicate(labels)
    if not gold:
        return {"status": "pending_human_labels", "labeled_jds": 0}
    split = (batch or {}).get("split") or {}
    rows = df.assign(jd_id=df["jd_id"].astype(str)).drop_duplicates("jd_id").set_index("jd_id")
    extractors, vocab = build_extractors(dictionary_path)

    per_method: dict[str, dict[str, Any]] = {}
    per_jd: dict[str, dict[str, dict]] = {m: {} for m in extractors}
    gaps = Counter()
    for subset in ("test", "all"):
        jids = [j for j in gold if j in rows.index and (subset == "all" or split.get(j, split_of(j)) == "test")]
        res = {}
        for m, fn in extractors.items():
            tp = fp = fne = 0
            per_skill: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
            for j in jids:
                g = gold[j]["skills"] & vocab
                pred = fn(jd_text(rows.loc[j]))
                a, b, c = len(pred & g), len(pred - g), len(g - pred)
                tp, fp, fne = tp + a, fp + b, fne + c
                for s in pred & g:
                    per_skill[s][0] += 1
                for s in pred - g:
                    per_skill[s][1] += 1
                for s in g - pred:
                    per_skill[s][2] += 1
                if subset == "test":
                    per_jd[m][j] = {"tp": a, "fp": b, "fn": c}
            macro = [prf(*v)["f1"] for v in per_skill.values() if v[0] + v[2] > 0]
            worst = sorted(((s, v) for s, v in per_skill.items() if v[1] + v[2] > 0),
                           key=lambda kv: -(kv[1][1] + kv[1][2]))[:8]
            res[m] = {**prf(tp, fp, fne), "tp": tp, "fp": fp, "fn": fne,
                      "macro_f1": round(float(np.mean(macro)), 4) if macro else None,
                      "top_errors": [{"skill": s, "fp": v[1], "fn": v[2]} for s, v in worst]}
        per_method[subset] = {"n_jds": len(jids), "methods": res}
    for j, g in gold.items():
        gaps.update(g["other_skills"])

    test_ids = list(per_jd["proposed"])
    ci = {}
    if len(test_ids) >= 5:
        for base in ("keyword", "alias"):
            ci[f"proposed_minus_{base}"] = _bootstrap_diff(
                [(per_jd[base][j], per_jd["proposed"][j]) for j in test_ids], n_boot, seed)
    t = per_method["test"]["methods"]
    h1_ci = ci.get("proposed_minus_keyword")
    verdict = ("insufficient_data" if len(test_ids) < 30 else
               "supported" if h1_ci and h1_ci[0] > 0 else
               "not_supported" if h1_ci and h1_ci[1] < 0 else "inconclusive")

    # M03 via Người 2's evaluator (adjudicated, non-ambiguous roles only)
    role_rows = [{"jd_id": j, "manual_role": g["role"], "primary_role": str(rows.loc[j, "primary_role"])}
                 for j, g in gold.items() if j in rows.index and g["role"] != "ambiguous"]
    m03 = evaluate_role_predictions(pd.DataFrame(role_rows)) if role_rows else {"evaluation_status": "pending_human_labels"}

    # agreement on JDs with ≥2 annotators (first two by name)
    by_jd: dict[str, dict[str, dict]] = defaultdict(dict)
    for (j, a), r in labels.items():
        by_jd[j][a] = r
    multi = {j: v for j, v in by_jd.items() if len(v) >= 2}
    ra, rb, sa, sb = [], [], [], []
    for j, v in multi.items():
        x, y = (v[k] for k in sorted(v)[:2])
        ra.append(x["role"]); rb.append(y["role"])
        for s in sorted(set(x["skills"]) | set(y["skills"])):
            sa.append(s in x["skills"]); sb.append(s in y["skills"])

    return {
        "status": "evaluated",
        "hypothesis": "H1: context rules + normalization (proposed) extract skills better than a keyword baseline.",
        "labeled_jds": len(gold),
        "annotators": sorted({a for _, a in labels}),
        "gold_rule": "skill gold if marked by ≥ half of annotators; role by strict majority (tie → ambiguous)",
        "h1": {"primary_metric": "micro F1 on test split (in-dictionary skills)",
               "test": per_method["test"], "all": per_method["all"],
               "bootstrap_ci95_f1_diff": ci, "verdict": verdict,
               "f1_target_0_80_met": bool(t["proposed"]["f1"] >= 0.80) if per_method["test"]["n_jds"] else None},
        "dictionary_gaps": [{"skill": s, "jds": c} for s, c in gaps.most_common(20)],
        "m03": m03,
        "agreement": {"n_jds_double_labeled": len(multi),
                      "role_kappa": cohen_kappa(ra, rb), "skill_kappa": cohen_kappa(sa, sb),
                      "skill_decisions": len(sa)},
        "_role_rows": role_rows,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _load_df(path: Path) -> pd.DataFrame:
    df, _ = load_jds(path, skill_source="dictionary")
    return df


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="create datasets/labels/batch.json")
    s.add_argument("--n", type=int, default=120)
    s.add_argument("--overlap", type=int, default=30)
    s.add_argument("--annotators", default="nguoi1,nguoi2,nguoi3,nguoi4")
    s.add_argument("--force", action="store_true", help="overwrite an existing batch")
    e = sub.add_parser("evaluate", help="write H1 / M03 / kappa reports")
    e.add_argument("--out-dir", type=Path, default=ROOT / "reports")
    for p in (s, e):
        p.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    args = ap.parse_args(argv)

    df = _load_df(args.input)
    if args.cmd == "sample":
        if BATCH_PATH.exists() and not args.force:
            ap.error(f"{BATCH_PATH} exists; pass --force to replace it (existing labels are kept).")
        b = sample_batch(df, n=args.n, overlap=args.overlap,
                         annotators=[a.strip() for a in args.annotators.split(",") if a.strip()])
        LABEL_DIR.mkdir(parents=True, exist_ok=True)
        BATCH_PATH.write_text(json.dumps(b, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"batch: {b['n']} JD, {b['overlap']} shared, per annotator: "
              + ", ".join(f"{a}={len(v)}" for a, v in b["assignments"].items()))
        return 0

    res = evaluate(df, load_labels(), batch=load_batch())
    role_rows = res.pop("_role_rows", [])
    (args.out_dir / "mining").mkdir(parents=True, exist_ok=True)
    (args.out_dir / "mining" / "h1_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if role_rows:
        pd.DataFrame(role_rows).to_csv(LABEL_DIR / "gold_roles.csv", index=False, encoding="utf-8-sig")
    if res["status"] != "evaluated":
        print("Chưa có nhãn nào.")
        return 0
    t = res["h1"]["test"]
    print(f"labeled JDs: {res['labeled_jds']} (test {t['n_jds']})")
    for m, v in t["methods"].items():
        print(f"  {m:9s} P={v['precision']:.3f} R={v['recall']:.3f} F1={v['f1']:.3f}")
    print(f"  H1 CI(proposed-keyword): {res['h1']['bootstrap_ci95_f1_diff'].get('proposed_minus_keyword')} -> {res['h1']['verdict']}")
    print(f"  M03 macro F1: {res['m03'].get('macro_f1')}  ·  kappa role={res['agreement']['role_kappa']} skill={res['agreement']['skill_kappa']}")
    print(f"-> reports/mining/h1_results.json, {LABEL_DIR / 'gold_roles.csv'} (dùng: python -m src.mining.run --gold-roles ...)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
