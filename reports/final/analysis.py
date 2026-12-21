"""Every statistic in the report, computed from the corpus. Run from the repo root:
    python reports/final/analysis.py        -> reports/final/gen/stats.json
"""
from __future__ import annotations
import hashlib, itertools, json, re
from collections import defaultdict
from pathlib import Path
import numpy as np, pandas as pd
import sys; sys.path.insert(0, ".")
from src.skillgap.context import load_context
from src.skillgap.h3_experiment import run_experiment
from src.skillgap.optimizer import load_cost_assumptions, DEFAULT_COSTS
from src.skillgap import insights as I
from src.mining.role_matching import build_role_profiles, match_roles_explore

OUT = Path("reports/final/gen"); B = 10000; SEED = 4930

def near_dup_roots(texts):
    """MinHash (64 perms, word 5-grams) + LSH; merge pairs with estimated Jaccard >= 0.8."""
    rng = np.random.default_rng(0)
    a = rng.integers(1, 1 << 31, 64); b = rng.integers(0, 1 << 31, 64)
    sigs = []
    for t in texts:
        w = re.findall(r"\w+", str(t).lower())
        if len(w) < 20: sigs.append(None); continue
        h = np.array([int.from_bytes(hashlib.blake2b(" ".join(w[i:i+5]).encode(), digest_size=4).digest(), "big")
                      for i in range(len(w) - 4)], dtype=np.int64)
        sigs.append(((np.outer(h, a) + b) % 2147483647).min(0))
    par = list(range(len(texts)))
    def f(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    buckets = defaultdict(list)
    for i, s in enumerate(sigs):
        if s is None: continue
        for k in range(16): buckets[(k, s[k*4:k*4+4].tobytes())].append(i)
    for ids in buckets.values():
        for j in ids[1:]:
            if (sigs[ids[0]] == sigs[j]).mean() >= 0.8: par[f(j)] = f(ids[0])
    return [f(i) for i in range(len(texts))]

def boot_ci(x, rng):
    x = np.asarray(x, float)
    m = np.array([x[rng.integers(len(x), size=len(x))].mean() for _ in range(B)])
    return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]

def sign_flip_p(d):
    """Exact two-sided paired permutation test on per-role mean differences."""
    d = np.asarray(d, float); obs = abs(d.mean())
    signs = np.array(list(itertools.product([1, -1], repeat=len(d))), dtype=np.int8)
    return float((np.abs(signs @ d / len(d)) >= obs - 1e-15).mean())

def holm(ps):
    order = np.argsort(ps); adj = np.empty(len(ps)); run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - rank) * ps[i])); adj[i] = run
    return adj.tolist()

def h3(df, ctx):
    ctx.df = df
    res = run_experiment(ctx, assumptions=load_cost_assumptions(DEFAULT_COSTS))
    r = pd.DataFrame(res["_records"])
    p = r.pivot_table(index=["budget", "role", "profile"], columns="method", values="heldout_gain")
    rng = np.random.default_rng(SEED); rows = []
    for b, g in p.groupby(level=0):
        d = g["exact"] - g["frequency"]; rm = d.groupby(level=1).mean().values
        rows.append({"budget": int(b), **{m: float(g[m].mean()) for m in ("frequency", "gain_only", "greedy", "exact")},
                     "diff": float(d.mean()), "ci_profile": boot_ci(d.values, rng), "ci_role": boot_ci(rm, rng),
                     "p": sign_flip_p(rm), "roles_pos": int((rm > 1e-9).sum()), "roles_neg": int((rm < -1e-9).sum()),
                     "n_roles": int(len(rm))})
    for row, a in zip(rows, holm([x["p"] for x in rows])): row["p_holm"] = a
    return {"rows": rows, "n_profiles": res["n_profiles"], "n_records": res["n_records"],
            "violations": res["total_violations"]}

def next_skill(df):
    pos = df[df["extracted_skill_count"] > 0]
    train, test = I._split(pos, SEED)
    graph = I.build_graph(train)
    glob = I.role_demand(train, None)
    by_role = {r: I.role_demand(train, r) for r in train["primary_role"].unique() if r != "unknown"}
    rng = np.random.default_rng(SEED + 1)
    rows = test[test["extracted_skill_count"] >= 3]
    names = ("frequency", "role_frequency", "cooccurrence", "ppr", "ppr_role")
    ranks = {m: [] for m in names}
    for xs, role in zip(rows["skill_list"], rows["primary_role"]):
        sk = sorted(set(xs)); h = sk[rng.integers(len(sk))]; q = set(sk) - {h}
        rd = by_role.get(role, glob); pr = graph.ppr(q)
        prd = {graph.nodes[i]: float(pr[i]) for i in range(len(graph.nodes))}
        qi = [graph.index[s] for s in q if s in graph.index]
        co = graph.co[qi].sum(0) if qi else np.zeros(len(graph.nodes))
        sc = {"frequency": glob, "role_frequency": rd,
              "cooccurrence": {graph.nodes[i]: float(co[i]) for i in range(len(graph.nodes))},
              "ppr": prd, "ppr_role": {s: v * (rd.get(s, 0.0) + 0.01) for s, v in prd.items()}}
        for m in names: ranks[m].append(I._rank_of(h, sc[m], q))
    mrr = {m: np.array([1 / r if r else 0 for r in v]) for m, v in ranks.items()}
    hit = {m: np.array([float(r is not None and r <= 5) for r in v]) for m, v in ranks.items()}
    hit10 = {m: np.array([float(r is not None and r <= 10) for r in v]) for m, v in ranks.items()}
    g = np.random.default_rng(SEED + 2)
    out = {"n_train": int(len(train)), "n_queries": int(len(rows)), "n_nodes": len(graph.nodes),
           "methods": {m: {"hit5": float(hit[m].mean()), "hit5_ci": boot_ci(hit[m], g), "hit10": float(hit10[m].mean()),
                           "mrr": float(mrr[m].mean()), "mrr_ci": boot_ci(mrr[m], g)} for m in names}, "paired": {}}
    for base in ("role_frequency", "cooccurrence"):
        for nm, v in (("hit5", hit), ("mrr", mrr)):
            d = v["ppr_role"] - v[base]
            out["paired"][f"{base}:{nm}"] = {"diff": float(d.mean()), "ci": boot_ci(d, g)}
    return out

def h2(df, ctx):
    """Proxy check: held-out JD skills are the query, the JD's heuristic role is the only relevant role."""
    pool = df[(df["primary_role"] != "unknown") & (df["extracted_skill_count"] >= 2)]
    cnt = pool["primary_role"].value_counts(); pool = pool[pool["primary_role"].isin(cnt[cnt >= 30].index)]
    train, test = I._split(pool, SEED, test_frac=0.2)
    profiles = build_role_profiles(train, ctx.taxonomy, min_jds=18)
    rid = {n: v["role_id"] for n, v in profiles.items()}
    test = test.sample(n=min(600, len(test)), random_state=SEED)
    rec = {m: {"ndcg5": [], "r1": [], "r3": [], "r5": []} for m in ("baseline_overlap", "weighted_structural")}
    for xs, role in zip(test["skill_list"], test["primary_role"]):
        for m in rec:
            res = match_roles_explore(list(xs), train, profiles, ctx.alias_lookup, min_jds=18, top_k=30, method=m)
            ids = [c["role_id"] for c in res["role_candidates"]]
            k = ids.index(rid[role]) + 1 if rid[role] in ids else None
            rec[m]["ndcg5"].append(1 / np.log2(k + 1) if k and k <= 5 else 0.0)
            for n in (1, 3, 5): rec[m][f"r{n}"].append(float(bool(k and k <= n)))
    g = np.random.default_rng(SEED)
    out = {"n_queries": int(len(test)), "n_train": int(len(train)), "n_roles": int(cnt[cnt >= 30].size), "metrics": {}}
    for key in ("r1", "r3", "r5", "ndcg5"):
        a = np.array(rec["baseline_overlap"][key]); b = np.array(rec["weighted_structural"][key])
        out["metrics"][key] = {"base": float(a.mean()), "struct": float(b.mean()), "base_ci": boot_ci(a, g),
                               "struct_ci": boot_ci(b, g), "diff": float((b - a).mean()), "diff_ci": boot_ci(b - a, g)}
    return out

def main():
    ctx = load_context(); df = ctx.df.copy()
    raw = pd.read_csv("datasets/eligible_jds.csv", usecols=["jd_id", "jd_text", "member_count"])
    root = dict(zip(raw.jd_id.astype(str), map(str, near_dup_roots(raw.jd_text.tolist()))))
    strict = df.copy(); strict["duplicate_cluster_id"] = strict.jd_id.astype(str).map(root)
    assert strict.duplicate_cluster_id.notna().all()
    market = I.load_market()
    ins = I.build_insights(df, market=market)
    roles = df.primary_role.value_counts().to_dict()
    stats = {
        "corpus": {"n": int(len(df)), "raw": int(raw.member_count.sum()), "near_dup_extra": int(len(raw) - len(set(root.values()))),
                   "unknown": int(roles.get("unknown", 0)), "zero_skill": int((df.extracted_skill_count == 0).sum()),
                   "roles": {k: int(v) for k, v in roles.items()},
                   "sources": df.source_id.value_counts().to_dict(),
                   "role_source": {r: g.source_id.value_counts().to_dict() for r, g in df.groupby("primary_role")},
                   "skills_per_jd": {s: g.extracted_skill_count.tolist() for s, g in df.groupby("source_id")}},
        "insights": ins,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    def stage(name, fn):
        f = OUT / f"cache_{name}.json"
        if f.exists(): return json.loads(f.read_text())
        print(name, flush=True); v = fn(); f.write_text(json.dumps(v, default=float)); return v
    stats["next"] = stage("next", lambda: next_skill(df)); stats["next_strict"] = stage("next_strict", lambda: next_skill(strict))
    stats["h2"] = stage("h2", lambda: h2(df, ctx)); stats["h2_strict"] = stage("h2_strict", lambda: h2(strict, ctx))
    stats["h3"] = stage("h3", lambda: h3(df.copy(), ctx)); stats["h3_strict"] = stage("h3_strict", lambda: h3(strict.copy(), ctx))
    stats["h3"]["uniform"] = json.load(open("reports/evaluation/h3_results.json"))["uniform_cost_ablation"]
    (OUT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, default=float))
    brief = {k: stats[k] for k in ("next", "next_strict", "h2", "h2_strict")}
    print(json.dumps(brief)[:4000]); 
    for k in ("h3", "h3_strict"):
        for r in stats[k]["rows"]: print(k, {a: (round(b, 4) if isinstance(b, float) else b) for a, b in r.items() if a not in ("ci_profile",)})
    print(str(stats["h3"]["uniform"])[:300])
    for k, v in ins.items():
        if v: print(k, str({a: (b if not isinstance(b, list) else b[:2]) for a, b in v.items() if a != "points"})[:600])

if __name__ == "__main__":
    main()
