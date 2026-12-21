"""Two robustness analyses for the report -> gen/extra.json.

1. Cost sensitivity of H3. The learning hours are typical course lengths, not a fact about a learner, so we perturb them and
   re-run the H3 experiment on the *same* profiles and splits:
   * random: every skill's cost is multiplied by its own factor drawn log-uniformly from
     [0.5, 2] (rounded, >= 1 h), 200 draws;
   * one-at-a-time: one cost category at a time is halved or doubled.
   Scaling *all* costs by one factor is not tested: it is the same as relabelling the budgets.
2. Error analysis of JDs with no extracted skill: every such JD is put in the first matching
   cause (rules below, fixed before counting), and a random sample of 60 is read by hand to
   check the rules (reports/final/gen/err_sample.csv, column `manual`).

    python reports/final/extra.py            # from the repository root
"""
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "reports/final")
from analysis import holm, sign_flip_p  # noqa: E402
from src.skillgap.context import load_context  # noqa: E402
from src.skillgap.h3_experiment import run_experiment  # noqa: E402
from src.skillgap.optimizer import DEFAULT_COSTS, TEAM_COSTS_V1, load_cost_assumptions, resolve_costs  # noqa: E402

G = Path("reports/final/gen"); SEED = 4930; N_DRAWS = 200
BUDGETS = (8, 16, 24, 40, 80)


def role_diffs(res):
    r = pd.DataFrame(res["_records"])
    p = r.pivot_table(index=["budget", "role", "profile"], columns="method", values="heldout_gain")
    out = {}
    for b, g in p.groupby(level=0):
        rm = (g["exact"] - g["frequency"]).groupby(level=1).mean().values
        out[int(b)] = (float(rm.mean()), sign_flip_p(rm))
    return out


_CTX = None   # set before the pool starts; every worker inherits or rebuilds it


def _init_worker():
    global _CTX
    _CTX = load_context()


def _run_costs(assumptions):
    return role_diffs(run_experiment(_CTX, assumptions=assumptions, n_boot=50))


def alt_costs(ctx):
    """H3 on the same profiles and splits with the second, independently written cost table (src/decision)."""
    t = json.loads(Path("configs/skills/skill_learning_costs.v1.json").read_text())
    a = {"schema_version": "1.0", "cost_version": t["cost_table_version"], "unit": "hours", "by_category": {},
         "by_skill": {s["canonical_name"]: int(s["hours"]) for s in t["skills"] if s.get("hours")}}
    d = role_diffs(run_experiment(ctx, assumptions=a, n_boot=50)); ph = holm([d[b][1] for b in BUDGETS])
    return {"n_costed": len(a["by_skill"]),
            "rows": [{"budget": b, "diff": d[b][0], "p": d[b][1], "p_holm": ph[i]} for i, b in enumerate(BUDGETS)]}


def team_costs_v1(ctx):
    """H3 with the team's former estimate (hours guessed per category), kept for comparison."""
    d = role_diffs(run_experiment(ctx, assumptions=load_cost_assumptions(TEAM_COSTS_V1), n_boot=50))
    ph = holm([d[b][1] for b in BUDGETS])
    return {"rows": [{"budget": b, "diff": d[b][0], "p": d[b][1], "p_holm": ph[i]} for i, b in enumerate(BUDGETS)]}


def sensitivity(ctx, workers=max(1, (os.cpu_count() or 2) - 2)):
    base = load_cost_assumptions(DEFAULT_COSTS)
    skills = sorted(ctx.meta["skill_meta"])
    costs, _, _ = resolve_costs(skills, ctx.meta["skill_meta"], base)
    rng = np.random.default_rng(SEED); jobs = [base]
    for _ in range(N_DRAWS):
        f = np.exp(rng.uniform(np.log(0.5), np.log(2), len(costs)))
        jobs.append({**base, "by_skill": {s: max(1, int(round(c * k))) for (s, c), k in zip(sorted(costs.items()), f)}})
    cats = sorted({(ctx.meta["skill_meta"][s] or {}).get("category") for s in costs} - {None})
    oat = []
    for cat in cats:
        n_sk = sum((ctx.meta["skill_meta"][s] or {}).get("category") == cat for s in costs)
        for k in (0.5, 2.0):
            bc = {c: max(1, int(round(v * k))) if c == cat else v for c, v in base["by_category"].items()}
            bs = {s: max(1, int(round(v * k))) if (ctx.meta["skill_meta"].get(s) or {}).get("category") == cat else v
                  for s, v in base["by_skill"].items()}
            jobs.append({**base, "by_category": bc, "by_skill": bs})
            oat.append({"category": cat, "n_skills": n_sk, "factor": k})
    with ProcessPoolExecutor(workers, initializer=_init_worker) as pool:
        res = list(pool.map(_run_costs, jobs))
    ref, draws = res[0], []
    for d in res[1:N_DRAWS + 1]:
        ph = holm([d[b][1] for b in BUDGETS])
        draws.append({b: {"diff": d[b][0], "p": d[b][1], "p_holm": ph[i]} for i, b in enumerate(BUDGETS)})
    for row, d in zip(oat, res[N_DRAWS + 1:]):
        row.update({str(b): d[b][0] for b in BUDGETS})
    summ = []
    for b in BUDGETS:
        x = np.array([d[b]["diff"] for d in draws]); ph = np.array([d[b]["p_holm"] for d in draws])
        o = [r[str(b)] for r in oat]
        summ.append({"budget": b, "ref": ref[b][0], "median": float(np.median(x)),
                     "q05": float(np.percentile(x, 5)), "q95": float(np.percentile(x, 95)),
                     "share_pos": float((x > 0).mean()), "share_sig": float((ph < 0.05).mean()),
                     "oat_min": float(min(o)), "oat_max": float(max(o))})
    return {"n_draws": N_DRAWS, "summary": summ, "oat": oat,
            "draws": {str(b): [d[b]["diff"] for d in draws] for b in BUDGETS}}


# ---------- error analysis -------------------------------------------------------------------
OUT_SCOPE = r"camera|graphic|đồ h[oọ]a|đồ ho[ạa]|illustrat|animation|video|quay dựng|telesale|\bsales\b|kinh doanh|kế toán|" \
            r"marketing|revit|autocad|kết cấu|structural|xây dựng|cơ khí|\bbim\b|phiên dịch|communicator|content|công trình"
MISSING = {  # names in JDs that dictionary 0.3.0 has no entry for (or rejects without context)
    "ETL": r"\betl\b", "Machine learning": r"machine learning|\bml\b|học máy",
    "Deep learning": r"deep learning", "Spark (bare)": r"(?<!apache )\bspark\b", "Revit": r"\brevit\b",
    "ERP": r"\berp\b", "CRM": r"\bcrm\b", "Firewall": r"firewall|tường lửa", "SEO": r"\bseo\b",
}
GENERIC_IT = r"mạng|network|server|máy chủ|máy tính|phần cứng|hardware|máy in|hệ thống|thiết bị"
CAUSES = ["short", "out_of_scope", "missing_tool", "generic_it", "no_tool"]


def classify(title, text):
    t = text.lower() if isinstance(text, str) else ""; ti = title.lower() if isinstance(title, str) else ""
    if len(t) < 400: return "short", []
    if re.search(OUT_SCOPE, ti): return "out_of_scope", []
    hits = [k for k, rx in MISSING.items() if re.search(rx, t)]
    if hits: return "missing_tool", hits
    if re.search(GENERIC_IT, t): return "generic_it", []
    return "no_tool", []


def errors(df):
    z = df[df.extracted_skill_count == 0].copy()
    lab = [classify(a, b) for a, b in zip(z.title, z.jd_text)]
    z["cause"] = [c for c, _ in lab]; z["tools"] = [h for _, h in lab]
    # how often each missing tool is named in zero-skill JDs (any cause) and in the whole corpus
    tl = z.jd_text.fillna("").str.lower(); al = df.jd_text.fillna("").str.lower()
    tools = sorted(({"tool": k, "zero": int(tl.str.contains(rx).sum()), "all": int(al.str.contains(rx).sum())}
                    for k, rx in MISSING.items()), key=lambda x: -x["zero"])
    # JDs that would get >= 1 skill if the five most frequent missing tools were added
    top5 = [t["tool"] for t in tools[:5]]
    rescued = int(tl.str.contains("|".join(f"(?:{MISSING[k]})" for k in top5)).sum())
    by_role = (z.groupby("primary_role").size() / df.groupby("primary_role").size()).dropna()
    f = G / "err_sample.csv"
    manual = pd.read_csv(f).set_index("jd_id")["manual"].dropna() if f.exists() else None
    # The sample was read by hand once (60 JDs). When the dictionary changes, JDs that now have a skill
    # drop out and the rest keep their hand label: still a random sample of today's zero-skill JDs.
    pick = z[z.jd_id.isin(manual.index)] if manual is not None and len(manual) else z.sample(60, random_state=SEED)
    samp = pick[["jd_id", "source_id", "primary_role", "title", "cause", "jd_text"]].copy()
    samp["tools"] = [", ".join(x) for x in z.loc[samp.index, "tools"]]
    samp["jd_text"] = samp.jd_text.str.slice(0, 600)
    if manual is not None:
        samp["manual"] = samp.jd_id.map(manual)
    samp.to_csv(f, index=False)
    agree = None
    if manual is not None and samp["manual"].notna().all():
        agree = {"n": int(len(samp)), "agree": int((samp.cause == samp.manual).sum()),
                 "manual_counts": samp.manual.value_counts().to_dict()}
    return {"n_zero": int(len(z)), "n": int(len(df)),
            "causes": {c: int((z.cause == c).sum()) for c in CAUSES},
            "by_source": {s: {c: int(((g.cause == c)).sum()) for c in CAUSES} for s, g in z.groupby("source_id")},
            "len_median": {"zero": float(z.jd_text.fillna("").str.len().median()),
                           "other": float(df[df.extracted_skill_count > 0].jd_text.fillna("").str.len().median())},
            "zero_rate_by_role": {k: float(v) for k, v in by_role.sort_values(ascending=False).items()},
            "tools": tools, "top5": top5, "rescued_top5": rescued, "manual_check": agree}


def main():
    ctx = load_context()
    out = {"errors": errors(ctx.df), "alt_costs": alt_costs(ctx), "team_v1": team_costs_v1(ctx)}
    print(out["alt_costs"])
    print(json.dumps(out["errors"], ensure_ascii=False)[:1500], flush=True)
    if "--errors-only" not in sys.argv:
        out["sensitivity"] = sensitivity(ctx)
        print(json.dumps(out["sensitivity"]["summary"], indent=0))
    else:
        old = json.loads((G / "extra.json").read_text()) if (G / "extra.json").exists() else {}
        if "sensitivity" in old: out["sensitivity"] = old["sensitivity"]
    (G / "extra.json").write_text(json.dumps(out, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main()
