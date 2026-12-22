"""So khớp nghề: kết quả phụ thuộc bao nhiêu vào lần chia tập ngẫu nhiên.
Chạy 20 lần chia cho dữ liệu gốc và dữ liệu đã gộp tin gần trùng; lần chia 4930 còn chạy với kỹ năng đã bỏ phần phúc lợi
(giữ nguyên tập học và tập kiểm tra).    python reports/final/splits.py  -> reports/final/gen/cache_splits.json
"""
import json, sys
from multiprocessing import get_context
import numpy as np, pandas as pd
sys.path[:0] = [".", "reports/final"]
import benefits as BN
G = {}

def one(job):
    kind, seed = job; A, ctx, df, new, strict = G["x"]; I = A.I
    base = strict if kind == "strict" else df
    pool = base[(base.primary_role != "unknown") & (base.extracted_skill_count >= 2)]
    cnt = pool.primary_role.value_counts(); pool = pool[pool.primary_role.isin(cnt[cnt >= 30].index)]
    train, test = I._split(pool, seed, test_frac=0.2); test = test.sample(n=min(600, len(test)), random_state=seed)
    if kind == "benefits":
        ok = new.index[new.extracted_skill_count >= 1]
        train, test = new.loc[train.index.intersection(ok)], new.loc[[i for i in test.index if i in set(ok)]]
    prof = A.build_role_profiles(train, ctx.taxonomy, min_jds=18); rid = {n: v["role_id"] for n, v in prof.items()}
    hit = {m: [] for m in ("baseline_overlap", "weighted_structural")}
    for xs, role in zip(test.skill_list, test.primary_role):
        for m in hit:
            c = A.match_roles_explore(list(xs), train, prof, ctx.alias_lookup, min_jds=18, top_k=1, method=m)["role_candidates"]
            hit[m].append(float(bool(c) and c[0]["role_id"] == rid.get(role)))
    a, b = (np.array(hit[m]) for m in hit)
    return {"kind": kind, "seed": seed, "n": len(a), "base": a.mean(), "struct": b.mean(), "diff": (b - a).mean()}

def init(): A, ctx, df, new = BN.corpus(); G["x"] = (A, ctx, df, new, strict_of(A, df))
def strict_of(A, df):
    raw = pd.read_csv("datasets/eligible_jds.csv", usecols=["jd_id", "jd_text"])
    root = dict(zip(raw.jd_id.astype(str), map(str, A.near_dup_roots(raw.jd_text.tolist()))))
    s = df.copy(); s["duplicate_cluster_id"] = s.jd_id.astype(str).map(root); return s

if __name__ == "__main__":
    init(); seeds = [4930] + list(range(1, 20))      # nạp một lần, tiến trình con dùng chung bộ nhớ
    jobs = [("benefits", 4930)] + [(k, s) for s in seeds for k in ("orig", "strict")]
    with get_context("fork").Pool(6) as p: r = list(p.imap_unordered(one, jobs, chunksize=1))
    json.dump(r, open("reports/final/gen/cache_splits.json", "w"), default=float)
    d = pd.DataFrame(r); print(d[d.seed == 4930].round(4).to_string())
    for k, g in d.groupby("kind"): print(k, len(g), "TB", round(g["diff"].mean()*100, 2), "sd", round(g["diff"].std()*100, 2), "min", round(g["diff"].min()*100, 2), "max", round(g["diff"].max()*100, 2), "base", round(g.base.mean(), 4), "struct", round(g.struct.mean(), 4))
    w = d[d.kind != "benefits"].pivot(index="seed", columns="kind", values="diff"); q = (w.strict - w.orig)*100
    print("strict trừ orig: TB", round(q.mean(), 2), "sd", round(q.std(), 2), "se", round(q.std()/len(q)**.5, 2)); print((w*100).round(1).T.to_string())
