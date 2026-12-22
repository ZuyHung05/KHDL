"""Kế hoạch học và gợi ý kỹ năng: lặp 20 lần chia tập ngẫu nhiên, cho khóa gốc và khóa gộp tin gần trùng.
    python reports/final/splits2.py  -> reports/final/gen/cache_splits2.json
Lần chia 4930 là lần chia chính của báo cáo, dùng để đối chiếu.
"""
import json, sys
from multiprocessing import get_context
import numpy as np, pandas as pd
sys.path[:0] = [".", "reports/final"]
import benefits as BN, splits as SP
G = {}

def one(job):
    exp, kind, seed = job; A, ctx, df, strict = G["x"]; d = strict if kind == "strict" else df
    A.SEED = seed; A.B = 200                          # khoảng tin cậy không dùng ở đây
    if exp == "h3":
        run = G["run"]; A.run_experiment = lambda c, **k: run(c, seed=seed, **k)
        r = A.h3(d.copy(), ctx)
        return [{"exp": exp, "kind": kind, "seed": seed, "budget": x["budget"], "diff": x["diff"], "p": x["p"],
                 "p_holm": x["p_holm"], "ci_role": x["ci_role"]} for x in r["rows"]]
    r = A.next_skill(d)
    return [{"exp": exp, "kind": kind, "seed": seed, "metric": k, "diff": v["diff"]} for k, v in r["paired"].items()]

if __name__ == "__main__":
    A, ctx, df, _ = BN.corpus(); G["x"] = (A, ctx, df, SP.strict_of(A, df)); G["run"] = A.run_experiment
    jobs = [(e, k, s) for s in [4930] + list(range(1, 20)) for e in ("h3", "next") for k in ("orig", "strict")]
    with get_context("fork").Pool(6) as p: out = [x for r in p.imap_unordered(one, jobs, chunksize=1) for x in r]
    json.dump(out, open("reports/final/gen/cache_splits2.json", "w"), default=float)
    d = pd.DataFrame(out); pd.set_option("display.width", 200)
    h = d[d.exp == "h3"].copy(); h["diff"] *= 100
    print(h.groupby(["kind", "budget"]).agg(mean=("diff", "mean"), lo=("diff", "min"), hi=("diff", "max"),
          pos=("diff", lambda x: int((x > 1e-9).sum())), sig_holm=("p_holm", lambda x: int((x < .05).sum()))).round(2))
    print(h[h.seed == 4930][["kind", "budget", "diff", "p_holm"]].round(3).to_string())
    n = d[d.exp == "next"].copy(); n["diff"] *= 100
    print(n.groupby(["kind", "metric"]).agg(mean=("diff", "mean"), lo=("diff", "min"), hi=("diff", "max"), pos=("diff", lambda x: int((x > 0).sum()))).round(2))
    print(n[n.seed == 4930].round(2).to_string())
