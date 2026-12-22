"""Từ điển so với hai mô hình ML trích kỹ năng, trên hai bộ nhãn: nhãn tham chiếu LLM (36 JD test)
và nhãn người lần 4 (34 JD test).  python reports/final/ml_skill_ner/compare.py -> reports/final/gen/cache_ml.json

Mô hình chỉ tìm đoạn chữ; tên chuẩn được đặt theo hai cách: chạy từ điển trên đoạn chữ, hoặc lấy tên gần nhất
theo embedding (multilingual-e5-small) nếu độ tương đồng vượt ngưỡng chọn trên 16 JD dev của nhãn LLM.
Kỹ năng ở trạng thái không chắc bị loại ở cả hai phía. Bootstrap theo JD, B = 2.000, seed 4930.
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, ".")
from src.skillgap import check as K
from src.skillgap.labeling import build_extractors

D = Path("reports/final/ml_skill_ner")
OUT = Path("reports/final/gen/cache_ml.json")
B, SEED = 2000, 4930
TH = {"jobbert": 0.92, "trained": 0.90}       # ngưỡng embedding, chọn trên dev (ml_skill_ner/score.py)

data = json.load(open(D / "eval.json", encoding="utf-8"))
ex, _ = build_extractors()
spans = {m: json.load(open(D / f"spans_{m}.json", encoding="utf-8")) for m in TH}
names = {m: json.load(open(D / f"spans_{m}_names.json", encoding="utf-8")) for m in TH}
text = {r["jd_id"]: r["text"] for r in data}


def by_dict(m, j):
    return set().union(*[ex["proposed"](s["text"]) for s in spans[m][j]]) if spans[m][j] else set()


def by_emb(m, j):
    return {names[m][s["text"]][0] for s in spans[m][j] if names[m][s["text"]][1] >= TH[m]}


METHODS = {
    "keyword": lambda j: ex["keyword"](text[j]),
    "alias": lambda j: ex["alias"](text[j]),
    "proposed": lambda j: ex["proposed"](text[j]),
    "jobbert_dict": lambda j: by_dict("jobbert", j),
    "jobbert_emb": lambda j: by_emb("jobbert", j),
    "trained_dict": lambda j: by_dict("trained", j),
    "trained_emb": lambda j: by_emb("trained", j),
    "union": lambda j: ex["proposed"](text[j]) | by_emb("trained", j),
}

# nhãn LLM: 36 JD test
gold = {"llm": {r["jd_id"]: (set(r["ref"]) - set(r["uncertain"]), set(r["uncertain"])) for r in data if r["split"] == "test"}}
# nhãn người lần 4: JD đã trả lời hết mọi ứng viên
pool, dec = K.load_pool(), K.load_decisions()
per = {}
for i in pool["items"]:
    if i["kind"] == "skill" and not i.get("trap") and not i.get("repeat_of"):
        per.setdefault(i["jd_id"], []).append(i)
gold["human"] = {j: ({i["skill"] for i in its if dec[i["id"]]["answer"] == "yes"},
                     {i["skill"] for i in its if dec[i["id"]]["answer"] == "unsure"})
                 for j, its in per.items() if all(i["id"] in dec for i in its) and j in text}


def counts(ref, method):
    out = []
    for j, (g, unc) in ref.items():
        p = METHODS[method](j) - unc
        out.append((len(p & g), len(p - g), len(g - p)))
    return out


def f1(c):
    tp, fp, fn = map(sum, zip(*c))
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


res = {"thresholds": TH, "B": B, "seed": SEED}
for name, ref in gold.items():
    C = {m: counts(ref, m) for m in METHODS}
    rng = random.Random(SEED)
    boots = [[rng.randrange(len(ref)) for _ in ref] for _ in range(B)]
    rows = {}
    for m, c in C.items():
        tp, fp, fn = map(sum, zip(*c))
        fs = sorted(f1([c[i] for i in b]) for b in boots)
        ds = sorted(f1([c[i] for i in b]) - f1([C["proposed"][i] for i in b]) for b in boots)
        rows[m] = {"tp": tp, "fp": fp, "fn": fn, "precision": tp / (tp + fp) if tp + fp else 0, "recall": tp / (tp + fn),
                   "f1": f1(c), "f1_ci": [fs[int(.025 * B)], fs[int(.975 * B) - 1]],
                   "diff_vs_proposed": f1(c) - f1(C["proposed"]), "diff_ci": [ds[int(.025 * B)], ds[int(.975 * B) - 1]]}
    novel = sum(len((METHODS["trained_emb"](j) & g) - METHODS["proposed"](j)) for j, (g, _) in ref.items())
    res[name] = {"n_jds": len(ref), "n_gold": sum(len(g) for g, _ in ref.values()), "methods": rows,
                 "correct_found_only_by_trained": novel}
    print(f"== {name}: {len(ref)} JD")
    for m, r in rows.items():
        print(f"  {m:13s} P={r['precision']:.3f} R={r['recall']:.3f} F1={r['f1']:.3f} "
              f"diff={r['diff_vs_proposed']:+.3f} [{r['diff_ci'][0]:+.3f};{r['diff_ci'][1]:+.3f}]")
OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("->", OUT)
