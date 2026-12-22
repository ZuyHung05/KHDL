"""Gán nhãn Có/Không cho một người, có tự đo chất lượng người gán.

Hai phần, mỗi câu hỏi một màn hình:
  * kỹ năng: "chữ tô đậm có phải kỹ năng X mà tin yêu cầu không?" cho mỗi ứng viên của 36 JD test
    (gộp từ ba bộ trích, nhãn LLM và lần gán đầu; trang không cho biết nguồn);
  * nghề: "tin này thuộc nghề X?" cho 100 JD ngẫu nhiên đã được luật đọc tiêu đề gán nghề.

Vì chỉ có một người gán, không đo được độ đồng thuận giữa hai người. Thay vào đó:
  * câu kiểm tra (khoảng 10%): đáp án chắc chắn là Không (hỏi tên một kỹ năng cùng nhóm không có
    trong câu trích; hoặc gắn sai nghề cho một tiêu đề rõ ràng). Đo tỉ lệ người gán bắt được;
  * câu lặp lại (khoảng 10%): hỏi lại một câu đã gặp, xen về sau. Đo kappa giữa hai lần trả lời.
Trang không phân biệt câu kiểm tra hay câu lặp với câu thật.

    python -m src.skillgap.check pool       tạo datasets/labels/check_pool.json (một lần, rồi giữ nguyên)
    python -m src.skillgap.check evaluate   chấm -> reports/mining/check_metrics.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, ROOT, load_skill_dictionary
from . import labeling, review
from .llm_annotator import sha256
from .llm_reference import load_reference

POOL_PATH = labeling.LABEL_DIR / "check_pool.json"
DECISIONS_PATH = labeling.LABEL_DIR / "check_decisions.jsonl"
METRICS_PATH = ROOT / "reports/mining/check_metrics.json"
ANSWERS = ("yes", "no", "unsure")
NOT_A_ROLE = "Không thuộc nghề nào trong danh sách"
SEED = 4930
N_ROLES = 100
TRAP_SHARE = 0.10
REPEAT_SHARE = 0.10
MIN_GAP = 40          # câu lặp cách câu gốc ít nhất chừng này câu


def _id(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:12]


def _place_repeats(items: list[dict], repeats: list[dict], rng: random.Random) -> list[dict]:
    """Chèn mỗi câu lặp vào sau câu gốc ít nhất MIN_GAP câu (hoặc cuối phần nếu phần ngắn)."""
    out = list(items)
    for r in repeats:
        k = next(i for i, x in enumerate(out) if x["id"] == r["repeat_of"])
        lo = min(k + MIN_GAP, len(out))
        out.insert(rng.randint(lo, len(out)), r)
    return out


def build_pool(df: pd.DataFrame, *, dictionary_path: Path = DEFAULT_DICTIONARY, seed: int = SEED) -> dict[str, Any]:
    rng = random.Random(seed)
    data, compiled, _, _ = load_skill_dictionary(dictionary_path)
    category = {s["canonical_name"]: s.get("category", "") for s in data["skills"]}
    rows = df.assign(jd_id=df["jd_id"].astype(str)).drop_duplicates("jd_id").set_index("jd_id")

    # ---- phần 1: kỹ năng ----
    base = review.build_pool(df, labeling.load_batch(), load_reference(), labeling.load_labels(),
                             dictionary_path=dictionary_path)
    titles = {j: (None if pd.isna(rows.loc[j].get("title")) else str(rows.loc[j].get("title"))) for j in
              (i["jd_id"] for i in base["items"])}
    real = [{"id": _id("skill", it["jd_id"], c["skill"]), "kind": "skill", "jd_id": it["jd_id"], "skill": c["skill"],
             "quotes": c["quotes"], "title": titles[it["jd_id"]], "sources": c["sources"]}
            for it in base["items"] for c in it["candidates"]]
    by_cat = defaultdict(list)
    for name, cat in category.items():
        by_cat[cat].append(name)
    traps = []
    for x in rng.sample(real, round(TRAP_SHARE * len(real))):
        text = " ".join("".join(q) for q in x["quotes"]).casefold()
        others = [s for s in by_cat[category.get(x["skill"], "")] if s != x["skill"] and s.casefold() not in text]
        if not others:
            others = [s for s in category if s != x["skill"] and s.casefold() not in text]
        ask = rng.choice(sorted(others))
        traps.append({**{k: x[k] for k in ("kind", "jd_id", "quotes", "title")}, "id": _id("trap", x["id"], ask),
                      "skill": ask, "trap": True, "expected": "no", "shown_mention": x["skill"]})
    part1 = real + traps
    rng.shuffle(part1)
    reps = [{**x, "id": _id("repeat", x["id"]), "repeat_of": x["id"]}
            for x in rng.sample(real, round(REPEAT_SHARE * len(real)))]
    part1 = _place_repeats(part1, reps, rng)

    # ---- phần 2: nghề ----
    assigned = rows[(rows["primary_role"].notna()) & (~rows["primary_role"].isin(labeling.NON_ROLES))
                    & rows["title"].notna()]
    assigned = assigned[~assigned.index.isin({i["jd_id"] for i in base["items"]})]
    pick = assigned.sample(N_ROLES, random_state=seed)
    roles = sorted(assigned["primary_role"].unique())

    def role_item(j: str, r: pd.Series, role: str, **extra: Any) -> dict[str, Any]:
        text = " ".join(labeling.jd_text(r).split())
        return {"kind": "role", "jd_id": j, "title": str(r["title"]), "snippet": text[:420] + ("…" if len(text) > 420 else ""),
                "role": role, "role_confidence": r.get("role_confidence"), **extra}

    real2 = [{"id": _id("role", j), **role_item(j, r, r["primary_role"])} for j, r in pick.iterrows()]
    clear = assigned[(assigned["role_confidence"] == "high_heuristic") & ~assigned.index.isin(pick.index)]
    traps2 = []
    for j, r in clear.sample(round(TRAP_SHARE * N_ROLES), random_state=seed + 1).iterrows():
        wrong = rng.choice([x for x in roles if x != r["primary_role"]])
        traps2.append({"id": _id("roletrap", j), **role_item(j, r, wrong), "trap": True, "expected": "no",
                       "true_role": r["primary_role"]})
    part2 = real2 + traps2
    rng.shuffle(part2)
    reps2 = [{**x, "id": _id("repeat", x["id"]), "repeat_of": x["id"]}
             for x in rng.sample(real2, round(REPEAT_SHARE * N_ROLES))]
    part2 = _place_repeats(part2, reps2, rng)

    return {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "dictionary_version": data.get("dictionary_version"), "seed": seed,
            "text_sha256": {j: sha256(labeling.jd_text(rows.loc[j])) for j in titles},
            "roles": roles + [NOT_A_ROLE],
            "counts": {"skill_real": len(real), "skill_trap": len(traps), "skill_repeat": len(reps),
                       "role_real": len(real2), "role_trap": len(traps2), "role_repeat": len(reps2)},
            "items": part1 + part2}


def public(item: dict[str, Any]) -> dict[str, Any]:
    """Những gì trang được thấy: không có cờ kiểm tra, câu gốc của câu lặp, nguồn hay đáp án."""
    keep = ("id", "kind", "jd_id", "skill", "quotes", "title", "snippet", "role")
    return {k: item[k] for k in keep if k in item}


def load_pool(path: Path = POOL_PATH) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def append_decision(rec: dict[str, Any], path: Path = DECISIONS_PATH) -> dict[str, Any]:
    out = {"id": rec["id"], "answer": rec["answer"], "role": rec.get("role"), "seconds": rec.get("seconds"),
           "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(out, ensure_ascii=False) + "\n")
    return out


def load_decisions(path: Path = DECISIONS_PATH) -> dict[str, dict[str, Any]]:
    """Câu trả lời mới nhất cho mỗi câu hỏi."""
    out: dict[str, dict[str, Any]] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                out[d["id"]] = d
    return out


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa cho hai lần trả lời Có/Không của cùng một người."""
    pairs = [(a, b) for a, b in pairs if a in ("yes", "no") and b in ("yes", "no")]
    if not pairs:
        return None
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    pa, pb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(pa[k] * pb[k] for k in ("yes", "no")) / n ** 2
    return 1.0 if pe == 1 else round((po - pe) / (1 - pe), 3)


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if not n:
        return None
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(c - h, 3), round(c + h, 3)]


def evaluate(df: pd.DataFrame, pool: dict[str, Any], dec: dict[str, dict[str, Any]], *,
             dictionary_path: Path = DEFAULT_DICTIONARY, n_boot: int = 2000, seed: int = SEED) -> dict[str, Any]:
    items = pool["items"]
    by_id = {i["id"]: i for i in items}
    res: dict[str, Any] = {"status": "evaluated" if dec else "pending", "annotators": 1,
                           "answered": sum(i["id"] in dec for i in items), "total": len(items)}
    quality = {}
    for kind in ("skill", "role"):
        traps = [i for i in items if i["kind"] == kind and i.get("trap") and i["id"] in dec]
        caught = sum(dec[i["id"]]["answer"] == "no" for i in traps)
        reps = [i for i in items if i["kind"] == kind and i.get("repeat_of") and i["id"] in dec and i["repeat_of"] in dec]
        pairs = [(dec[i["repeat_of"]]["answer"], dec[i["id"]]["answer"]) for i in reps]
        quality[kind] = {"traps_answered": len(traps), "traps_caught": caught,
                         "trap_catch_rate": round(caught / len(traps), 3) if traps else None,
                         "trap_catch_ci95": wilson(caught, len(traps)),
                         "repeats_answered": len(pairs),
                         "repeat_agreement": round(sum(a == b for a, b in pairs) / len(pairs), 3) if pairs else None,
                         "repeat_kappa": kappa(pairs),
                         "yes_rate_real": None}
        real = [i for i in items if i["kind"] == kind and not i.get("trap") and not i.get("repeat_of") and i["id"] in dec]
        if real:
            quality[kind]["yes_rate_real"] = round(sum(dec[i["id"]]["answer"] == "yes" for i in real) / len(real), 3)
        q = quality[kind]
        q["usable"] = bool(q["trap_catch_rate"] is not None and q["trap_catch_rate"] >= 0.8
                           and (q["repeat_kappa"] is None or q["repeat_kappa"] >= 0.6))
    res["quality"] = quality
    res["quality_rule"] = "Nhãn dùng được khi bắt được ít nhất 80% câu kiểm tra và kappa hai lần trả lời ít nhất 0,6."

    # ---- kỹ năng: chấm ba bộ trích trên JD đã trả lời hết ----
    rows = df.assign(jd_id=df["jd_id"].astype(str)).drop_duplicates("jd_id").set_index("jd_id")
    per_jd: dict[str, list[dict]] = defaultdict(list)
    for i in items:
        if i["kind"] == "skill" and not i.get("trap") and not i.get("repeat_of"):
            per_jd[i["jd_id"]].append(i)
    gold, stale = {}, []
    for j, its in per_jd.items():
        if not all(i["id"] in dec for i in its):
            continue
        if j not in rows.index or pool["text_sha256"].get(j) != sha256(labeling.jd_text(rows.loc[j])):
            stale.append(j)
            continue
        gold[j] = {"skills": {i["skill"] for i in its if dec[i["id"]]["answer"] == "yes"},
                   "uncertain": {i["skill"] for i in its if dec[i["id"]]["answer"] == "unsure"}}
    res["skills"] = {"jds_complete": len(gold), "jds_total": len(per_jd), "stale_jds_skipped": stale}
    if gold:
        sc = labeling.score_extractors(gold, rows, {j: "test" for j in gold}, dictionary_path=dictionary_path,
                                       n_boot=n_boot, seed=seed)
        res["skills"].update({"test": sc["per_method"]["test"], "bootstrap_ci95_f1": sc["bootstrap_ci95_f1"],
                              "bootstrap_ci95_f1_diff": sc["bootstrap_ci95_f1_diff"], "verdict": sc["verdict"],
                              "caveat": "Một người gán; recall chỉ tính trong danh sách ứng viên."})
        ref = load_reference()
        tp = fp = fn = 0
        for j, g in gold.items():
            if j in ref:
                llm = set(ref[j]["skills"]) - g["uncertain"]
                tp += len(llm & g["skills"]); fp += len(llm - g["skills"]); fn += len(g["skills"] - llm)
        if tp:
            p, r = tp / (tp + fp), tp / (tp + fn)
            res["skills"]["llm_reference_vs_human"] = {"precision": round(p, 3), "recall": round(r, 3),
                                                       "f1": round(2 * p * r / (p + r), 3)}

    # ---- nghề: độ chính xác của luật gán nghề theo tiêu đề ----
    real2 = [i for i in items if i["kind"] == "role" and not i.get("trap") and not i.get("repeat_of") and i["id"] in dec]
    judged = [i for i in real2 if dec[i["id"]]["answer"] in ("yes", "no")]
    ok = sum(dec[i["id"]]["answer"] == "yes" for i in judged)
    by_conf = defaultdict(lambda: [0, 0])
    for i in judged:
        by_conf[i.get("role_confidence") or "?"][1] += 1
        by_conf[i.get("role_confidence") or "?"][0] += dec[i["id"]]["answer"] == "yes"
    fixes = Counter((i["role"], dec[i["id"]].get("role") or "?") for i in judged if dec[i["id"]]["answer"] == "no")
    res["roles"] = {"answered": len(real2), "judged": len(judged), "unsure": len(real2) - len(judged),
                    "accuracy": round(ok / len(judged), 3) if judged else None, "accuracy_ci95": wilson(ok, len(judged)),
                    "by_confidence": {k: {"correct": a, "n": n, "accuracy": round(a / n, 3)} for k, (a, n) in by_conf.items()},
                    "corrections": [{"shown": a, "correct": b, "n": c} for (a, b), c in fixes.most_common()]}
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("pool", "evaluate"))
    ap.add_argument("--force", action="store_true", help="thay danh sách đã có")
    ap.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    args = ap.parse_args(argv)
    if args.cmd == "pool" and POOL_PATH.exists() and not args.force:
        ap.error(f"{POOL_PATH} đã có; danh sách được giữ nguyên khi đã bắt đầu gán (--force để thay).")
    df = labeling._load_df(args.input)
    if args.cmd == "pool":
        pool = build_pool(df)
        POOL_PATH.write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(pool['items'])} câu hỏi: {pool['counts']}")
        return 0
    pool = load_pool()
    if not pool:
        raise SystemExit("Chưa có check_pool.json (chạy: python -m src.skillgap.check pool).")
    res = evaluate(df, pool, load_decisions())
    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    METRICS_PATH.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"đã trả lời {res['answered']}/{res['total']}")
    for k, q in res["quality"].items():
        print(f"  {k}: bắt câu kiểm tra {q['traps_caught']}/{q['traps_answered']}, kappa lặp lại {q['repeat_kappa']}, "
              f"tỉ lệ Có {q['yes_rate_real']} -> {'dùng được' if q['usable'] else 'CHƯA dùng được'}")
    for m, v in (res["skills"].get("test") or {}).get("methods", {}).items():
        print(f"  {m:9s} P={v['precision']:.3f} R={v['recall']:.3f} F1={v['f1']:.3f}")
    r = res["roles"]
    print(f"  nghề: đúng {r['accuracy']} CI {r['accuracy_ci95']} trên {r['judged']} tin")
    print(f"-> {METRICS_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
