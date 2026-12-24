"""gen/stats.json -> gen/numbers.tex (macros) + gen/tab_*.tex (booktabs tables)."""
import json
from pathlib import Path
import numpy as np
D = Path("reports/final"); S = json.loads((D / "gen/stats.json").read_text()); G = D / "gen"
def f(x, d=1): return f"{x:,.{d}f}".replace(",", "X").replace(".", "{,}").replace("X", ".")
def n(x): return f"{int(x):,}".replace(",", ".")
def pp(x, d=2): return f(x * 100, d)                       # proportion -> percentage points
def sg(x, d=2): s = f(abs(x) * 100, d); return ("$+$" if x > 0 else "$-$" if x < 0 else "") + s
def ci(c, d=2, scale=100): return "[" + ";\\,".join(("$-$" if v < 0 else "") + f(abs(v) * scale, d) for v in c) + "]"
def ci3(c): return "[" + ";\\,".join(("$-$" if v < 0 else "") + f(abs(v), 3) for v in c) + "]"
def pv(p): return "$<$0{,}001" if p < 0.001 else f(p, 3)
cp = S["corpus"]; N = cp["n"]
M = {"Ncorpus": n(N), "Nraw": n(cp["raw"]), "Nunknown": n(cp["unknown"]), "Nknown": n(N - cp["unknown"]),
     "Pctunknown": f(cp["unknown"] / N * 100) + "\\%", "Pctzero": f(cp["zero_skill"] / N * 100) + "\\%",
     "Nneardup": n(cp["near_dup_extra"]), "Pctneardup": f(cp["near_dup_extra"] / N * 100) + "\\%",
     "NprofH": n(S["h3"]["n_profiles"]), "NrecH": n(S["h3"]["n_records"]), "Nviol": n(S["h3"]["violations"]),
     "Nq": n(S["next"]["n_queries"]), "NqS": n(S["next_strict"]["n_queries"]),
     "NhTwo": n(S["h2"]["n_queries"]), "NhTwoRoles": n(S["h2"]["n_roles"])}

# sources
LAB = {"tinix": ("Tinix (Hugging Face)~\\cite{tinix}", "CC BY-NC 4.0; năm 2022--26, lương"),
       "it_job_posting": ("IT Job Posting (GitHub)", "bộ công khai"),
       "data_job_analysis": ("Data Job Analysis", "văn bản đã biến đổi"),
       "vietjobs": ("VietJobs~\\cite{vietjobs}", "MIT; 07--10/2025, lương"),
       "dpl_evaluation": ("DPL evaluation", "bộ đánh giá"), "topcv": ("TopCV (crawl)", "nhóm tự thu thập"),
       "itviec": ("ITviec (crawl)", "nhóm tự thu thập")}
rows = []
for s, cnt in sorted(cp["sources"].items(), key=lambda x: -x[1]):
    x = np.array(cp["skills_per_jd"][s])
    rows.append(f"{LAB[s][0]} & {n(cnt)} & {f(cnt/N*100)} & {f(np.median(x),0)} & {f(np.mean(x==0)*100,0)} & {LAB[s][1]} \\\\")
allx = np.concatenate([np.array(v) for v in cp["skills_per_jd"].values()])
(G / "tab_sources.tex").write_text(
    "\\begin{tabularx}{\\linewidth}{@{}Lrrrr P{4.2cm}@{}}\\toprule\n"
    "\\thead{Nguồn} & \\thead{JD} & \\thead{\\%} & \\thead{Trung vị KN} & \\thead{\\% rỗng} & \\thead{Ghi chú} \\\\ \\midrule\n"
    + "\n".join(rows) + f"\n\\midrule \\textbf{{Tổng}} & \\textbf{{{n(N)}}} & 100 & {f(np.median(allx),0)} & {f(np.mean(allx==0)*100,0)} & \\\\ \\bottomrule\n\\end{{tabularx}}\n")

# H3
def h3tab(key):
    out = []
    for r in S[key]["rows"]:
        lo = r["ci_role"][0]; star = r["p_holm"] < 0.05 and lo > 0
        dd = ("\\textbf{" + sg(r['diff']) + "}") if star else sg(r['diff'])
        out.append(f"{r['budget']} & {pp(r['frequency'])} & {pp(r['gain_only'])} & {pp(r['greedy'])} & {pp(r['exact'])} & "
                   f"{dd} & {ci(r['ci_role'])} & {ci(r['ci_profile'])} & "
                   f"{pv(r['p_holm'])} & {r['roles_pos']}/{r['roles_neg']} \\\\")
    return "\n".join(out)
(G / "tab_h3.tex").write_text(
    "\\begin{tabular}{@{}r rrrr r cc r c@{}}\\toprule\n"
    "& \\multicolumn{4}{c}{\\thead{$\\Delta C$ held-out (điểm \\%)}} & \\multicolumn{5}{c}{\\thead{Tối ưu $-$ Tần suất}} \\\\ \\cmidrule(lr){2-5}\\cmidrule(l){6-10}\n"
    "\\thead{$B$ (giờ)} & \\thead{Tần suất} & \\thead{Lợi ích} & \\thead{Tham lam} & \\thead{Tối ưu} & \\thead{$\\bar d$} & \\thead{CI gom nghề} & \\thead{CI theo hồ sơ} & \\thead{$p_{\\text{Holm}}$} & \\thead{+/$-$} \\\\ \\midrule\n"
    + h3tab("h3") + "\n\\bottomrule\\end{tabular}\n")

# next-skill
NM = {"frequency": "Tần suất chung", "role_frequency": "Tần suất theo nghề", "cooccurrence": "Tổng đồng xuất hiện",
      "ppr": "Personalized PageRank", "ppr_role": "PageRank $\\times$ nhu cầu nghề"}
def nexttab(key):
    m = S[key]["methods"]; bh = max(v["hit5"] for v in m.values()); bm = max(v["mrr"] for v in m.values())
    b = lambda v, best, s: ("\\textbf{" + s + "}") if abs(v - best) < 1e-12 else s
    return "\n".join(f"{NM[k]} & {b(v['hit5'],bh,f(v['hit5'],3))} & {ci3(v['hit5_ci'])} & {f(v['hit10'],3)} & {b(v['mrr'],bm,f(v['mrr'],3))} & {ci3(v['mrr_ci'])} \\\\"
                     for k, v in m.items())
(G / "tab_next.tex").write_text(
    "\\begin{tabular}{@{}l rc r rc@{}}\\toprule\n\\thead{Phương pháp} & \\thead{Hit@5} & \\thead{CI 95\\%} & \\thead{Hit@10} & \\thead{MRR} & \\thead{CI 95\\%} \\\\ \\midrule\n"
    + nexttab("next") + "\n\\bottomrule\\end{tabular}\n")

# H2
LB = {"r1": "Recall@1", "r3": "Recall@3", "r5": "Recall@5", "ndcg5": "NDCG@5"}
def h2tab(key):
    return "\n".join(f"{LB[k]} & {f(v['base'],3)} & {f(v['struct'],3)} & {sg(v['diff'],1)} & {ci(v['diff_ci'],1)} \\\\"
                     for k, v in S[key]["metrics"].items())
(G / "tab_h2.tex").write_text(
    "\\begin{tabular}{@{}l rr rc@{}}\\toprule\n\\thead{Metric} & \\thead{Đếm trùng} & \\thead{Có cấu trúc} & \\thead{Chênh (điểm \\%)} & \\thead{CI 95\\% ghép cặp} \\\\ \\midrule\n"
    + h2tab("h2") + "\n\\bottomrule\\end{tabular}\n")

# robustness: original vs near-dup split
def row(lab, a, b): return f"{lab} & {a} & {b} \\\\"
rob = []
for ra, rb in zip(S["h3"]["rows"], S["h3_strict"]["rows"]):
    rob.append(row(f"Kế hoạch học, $B={ra['budget']}$: $\\bar d$ {{\\scriptsize[CI gom nghề]}}", f"{sg(ra['diff'])} {ci(ra['ci_role'])}", f"{sg(rb['diff'])} {ci(rb['ci_role'])}"))
rob.append("\\midrule")
for key, lab in (("h2", "So khớp nghề: Recall@1 (cấu trúc $-$ đếm)"), ):
    rob.append(row(lab, f"{sg(S['h2']['metrics']['r1']['diff'],1)} {ci(S['h2']['metrics']['r1']['diff_ci'],1)}",
                   f"{sg(S['h2_strict']['metrics']['r1']['diff'],1)} {ci(S['h2_strict']['metrics']['r1']['diff_ci'],1)}"))
import numpy as np
SP = json.loads((G / "cache_splits.json").read_text())   # splits.py: 20 lần chia tập
def spread(k): return np.array([x["diff"] * 100 for x in SP if x["kind"] == k])
for k, lab in (("orig", "SpOrig"), ("strict", "SpStrict")):
    d = spread(k); M[lab + "Mean"] = f(d.mean(), 1); M[lab + "Min"] = f(d.min(), 1); M[lab + "Max"] = f(d.max(), 1)
M["SpN"] = str(len(spread("orig"))); M["SpPos"] = str(int((spread("orig") > 0).sum()))
rob.append(row(f"So khớp nghề: Recall@1, trung bình {M['SpN']} lần chia {{\\scriptsize[thấp nhất; cao nhất]}}",
               f"{sg(spread('orig').mean()/100,1)} [{f(spread('orig').min(),1)};\\,{f(spread('orig').max(),1)}]",
               f"{sg(spread('strict').mean()/100,1)} [{f(spread('strict').min(),1)};\\,{f(spread('strict').max(),1)}]"))
W = {8: "Eight", 16: "Sixteen", 24: "TwentyFour", 40: "Forty", 80: "Eighty"}
def neg(s): return "0{,}00" if s == "-0{,}00" else s.replace("-", "$-$")
S2 = json.loads((G / "cache_splits2.json").read_text())   # splits2.py: 20 lần chia cho kế hoạch học và gợi ý
def sel(**k): return [x for x in S2 if all(x.get(a) == b for a, b in k.items())]
rows2 = []
for b in (8, 16, 24, 40, 80):
    cells = []
    for k in ("orig", "strict"):
        xs = sel(exp="h3", kind=k, budget=b); d = np.array([x["diff"] * 100 for x in xs])
        cells.append(f"{sg(d.mean()/100)} [{neg(f(d.min(),2))};\\,{neg(f(d.max(),2))}] & {int((d > 1e-9).sum())} & {sum(x['p_holm'] < .05 for x in xs)}")
        if k == "orig": M[f"PlanMean{W[b]}"] = f(d.mean(), 2); M[f"PlanPos{W[b]}"] = str(int((d > 1e-9).sum())); M[f"PlanSig{W[b]}"] = str(sum(x["p_holm"] < .05 for x in xs))
    rows2.append(f"$B={b}$ & " + " & ".join(cells) + " \\\\")
rows2.append("\\midrule")
for m, lab in (("cooccurrence:hit5", "PageRank $-$ đồng xuất hiện, Hit@5"), ("cooccurrence:mrr", "PageRank $-$ đồng xuất hiện, MRR")):
    cells = []
    for k in ("orig", "strict"):
        d = np.array([x["diff"] * 100 for x in sel(exp="next", kind=k, metric=m)])
        cells.append(f"{sg(d.mean()/100,1)} [{neg(f(d.min(),1))};\\,{neg(f(d.max(),1))}] & {int((d > 0).sum())} & ")
        if k == "orig": M["Nx" + ("Hit" if "hit" in m else "Mrr") + "Mean"] = neg(f(d.mean(), 1)); M["Nx" + ("Hit" if "hit" in m else "Mrr") + "Pos"] = str(int((d > 0).sum()))
    rows2.append(f"{lab} & " + " & ".join(cells) + " \\\\")
(G / "tab_splits.tex").write_text(
    "\\begin{tabular}{@{}l rcc rcc@{}}\\toprule\n & \\multicolumn{3}{c}{\\thead{Khử trùng gốc}} & \\multicolumn{3}{c}{\\thead{Gộp JD gần trùng}} \\\\\n"
    "\\cmidrule(lr){2-4}\\cmidrule(l){5-7}\n & \\thead{TB [thấp; cao]} & \\thead{$>0$} & \\thead{Holm} & \\thead{TB [thấp; cao]} & \\thead{$>0$} & \\thead{Holm} \\\\ \\midrule\n"
    + "\n".join(rows2) + "\n\\bottomrule\\end{tabular}\n")
BF = json.loads((G / "cache_benefits_cover.json").read_text())
M["BenJD"] = str(BF["jds_changed"]); M["BenPairs"] = n(BF["pairs"][0] - BF["pairs"][1])
rob.append("\\midrule")
for base in ("role_frequency", "cooccurrence"):
    for met in ("hit5", "mrr"):
        a = S["next"]["paired"][f"{base}:{met}"]; b = S["next_strict"]["paired"][f"{base}:{met}"]
        rob.append(row(f"Gợi ý: PageRank$\\times$nhu cầu $-$ {NM[base].lower()}, {'Hit@5' if met=='hit5' else 'MRR'}",
                       f"{sg(a['diff'],1)} {ci(a['ci'],1)}", f"{sg(b['diff'],1)} {ci(b['ci'],1)}"))
(G / "tab_robust.tex").write_text(
    "\\begin{tabularx}{\\linewidth}{@{}L rr@{}}\\toprule\n\\thead{Đại lượng (điểm \\%)} & \\thead{Khử trùng gốc} & \\thead{Gộp JD gần trùng} \\\\ \\midrule\n"
    + "\n".join(rob) + "\n\\bottomrule\\end{tabularx}\n")
(G / "numbers.tex").write_text("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in M.items()))
print(json.dumps(M, ensure_ascii=False))

# ---- extra: cost sensitivity + error analysis (gen/extra.json from extra.py) ----
X = json.loads((G / "extra.json").read_text())
if "sensitivity" in X:
    sv = X["sensitivity"]; rows = []
    for r in sv["summary"]:
        rows.append(f"{r['budget']} & {sg(r['ref'])} & {sg(r['median'])} & {ci([r['q05'], r['q95']])} & "
                    f"{f(r['share_pos'] * 100, 0)}\\% & {f(r['share_sig'] * 100, 0)}\\% & {ci([r['oat_min'], r['oat_max']])} \\\\")
    (G / "tab_sens.tex").write_text(
        "\\begin{tabular}{r r r c r r c}\\toprule\n"
        "& \\multicolumn{1}{c}{Bảng gốc} & \\multicolumn{4}{c}{Nhiễu ngẫu nhiên từng kỹ năng ($\\times$0,5--2, " + str(sv["n_draws"]) + " lần)} & Từng nhóm $\\times$0,5 / $\\times$2\\\\\n"
        "\\cmidrule(lr){2-2}\\cmidrule(lr){3-6}\\cmidrule(lr){7-7}\n"
        "\\thead{$B$ (giờ)} & \\thead{$\\bar d$} & \\thead{Trung vị} & \\thead{P5--P95} & \\thead{$\\bar d>0$} & \\thead{$p_\\text{Holm}<0{,}05$} & \\thead{Khoảng}\\\\\\midrule\n"
        + "\n".join(rows) + "\n\\bottomrule\\end{tabular}\n")
# skill extraction vs the LLM reference (reports/mining/h1_llm_metrics.json)
import csv
hr = {r["method"]: r for r in csv.DictReader(open("reports/mining/h1_llm_table.csv", encoding="utf-8-sig"))}
hn = {"keyword": "So khớp từ khóa", "alias": "Thêm alias", "proposed": "Đề xuất (alias + ngữ cảnh)"}
(G / "tab_h1.tex").write_text(
    "\\begin{tabular}{@{}l rrr c r@{}}\\toprule\n\\thead{Phương pháp} & \\thead{P} & \\thead{R} & \\thead{F1} & \\thead{CI 95\\%} & \\thead{Macro-F1} \\\\ \\midrule\n"
    + "\n".join(f"{hn[k]} & {f(float(r['precision']),3)} & {f(float(r['recall']),3)} & {f(float(r['f1']),3)} & "
                f"{ci3([float(r['f1_ci95_lo']), float(r['f1_ci95_hi'])])} & {f(float(r['macro_f1']),3)} \\\\" for k, r in hr.items())
    + "\n\\bottomrule\\end{tabular}\n")
# lần gán nhãn thứ tư: một người, có câu kiểm tra và câu hỏi lại (reports/mining/check_metrics.json; src/skillgap/check.py)
CK = json.loads(open("reports/mining/check_metrics.json", encoding="utf-8").read())
cs, cq, cr = CK["skills"], CK["quality"], CK["roles"]
(G / "tab_check.tex").write_text(
    "\\begin{tabular}{@{}l rrr c@{}}\\toprule\n\\thead{Phương pháp} & \\thead{P} & \\thead{R} & \\thead{F1} & \\thead{CI 95\\%} \\\\ \\midrule\n"
    + "\n".join(f"{hn[k]} & {f(v['precision'],3)} & {f(v['recall'],3)} & {f(v['f1'],3)} & {ci3(cs['bootstrap_ci95_f1'][k])} \\\\"
                for k, v in cs["test"]["methods"].items())
    + "\n\\bottomrule\\end{tabular}\n")
CKM = {"ChkJD": str(cs["jds_complete"]), "ChkPropFone": f(cs["test"]["methods"]["proposed"]["f1"], 3),
          "ChkPropP": f(cs["test"]["methods"]["proposed"]["precision"], 3), "ChkPropR": f(cs["test"]["methods"]["proposed"]["recall"], 3),
          "ChkKwFone": f(cs["test"]["methods"]["keyword"]["f1"], 3), "ChkAlFone": f(cs["test"]["methods"]["alias"]["f1"], 3),
          "ChkDiffKw": ci3(cs["bootstrap_ci95_f1_diff"]["proposed_minus_keyword"]),
          "ChkDiffAl": ci3(cs["bootstrap_ci95_f1_diff"]["proposed_minus_alias"]),
          "ChkLlmFone": f(cs["llm_reference_vs_human"]["f1"], 3), "ChkLlmP": f(cs["llm_reference_vs_human"]["precision"], 3),
          "ChkLlmR": f(cs["llm_reference_vs_human"]["recall"], 3),
          "ChkTrapS": f"{cq['skill']['traps_caught']}/{cq['skill']['traps_answered']}",
          "ChkTrapSci": ci3(cq["skill"]["trap_catch_ci95"]), "ChkKappaS": f(cq["skill"]["repeat_kappa"], 2),
          "ChkAgreeS": f"{round(cq['skill']['repeat_agreement'] * cq['skill']['repeats_answered'])}/{cq['skill']['repeats_answered']}",
          "ChkTrapR": f"{cq['role']['traps_caught']}/{cq['role']['traps_answered']}",
          "ChkRoleOk": str(round(cr["accuracy"] * cr["judged"])), "ChkRoleN": str(cr["judged"]),
          "ChkRoleUnsure": str(cr["unsure"]), "ChkRoleCi": ci3(cr["accuracy_ci95"]),
          "ChkTotal": str(CK["total"])}
with open(G / "numbers.tex", "a") as fh:
    fh.write("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in CKM.items()))
# từ điển so với mô hình học máy (ml_skill_ner/compare.py -> gen/cache_ml.json)
ML = json.loads((G / "cache_ml.json").read_text())
mlh, mll = ML["human"]["methods"], ML["llm"]["methods"]
mln = [("keyword", "Từ khóa"), ("alias", "Thêm alias"), ("proposed", "\\textbf{Đề xuất}"),
       ("jobbert_dict", "JobBERT + từ điển"), ("jobbert_emb", "JobBERT + embedding"),
       ("trained_dict", "Tự huấn luyện + từ điển"), ("trained_emb", "Tự huấn luyện + embedding"),
       ("union", "Hợp đề xuất và tự huấn luyện")]
def mlrow(k, lab):
    h, l = mlh[k], mll[k]
    d = "--" if k == "proposed" else f"{sg(round(h['diff_vs_proposed'], 3), 1)} {ci(h['diff_ci'], 1)}"
    return f"{lab} & {f(h['precision'],3)} & {f(h['recall'],3)} & {f(h['f1'],3)} & {d} & {f(l['f1'],3)} \\\\"
rows = [mlrow(k, lab) for k, lab in mln]
(G / "tab_ml.tex").write_text(
    "\\begin{tabular}{@{}l rrr c r@{}}\\toprule\n"
    "& \\multicolumn{4}{c}{Nhãn người lần 4 (" + str(ML["human"]["n_jds"]) + " JD)} & LLM (" + str(ML["llm"]["n_jds"]) + " JD)\\\\\n"
    "\\cmidrule(lr){2-5}\\cmidrule(l){6-6}\n"
    "\\thead{Phương pháp} & \\thead{P} & \\thead{R} & \\thead{F1} & \\thead{$\\Delta$F1 so với đề xuất (điểm), CI 95\\%} & \\thead{F1}\\\\ \\midrule\n"
    + "\n".join(rows[:3]) + "\n\\midrule\n" + "\n".join(rows[3:]) + "\n\\bottomrule\\end{tabular}\n")
with open(G / "numbers.tex", "a") as fh:
    fh.write("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in {
        "MlNovelH": str(ML["human"]["correct_found_only_by_trained"]), "MlNovelL": str(ML["llm"]["correct_found_only_by_trained"]),
        "MlTrEmbH": f(mlh["trained_emb"]["f1"], 3), "MlTrEmbDiff": ci(mlh["trained_emb"]["diff_ci"], 1),
        "MlTrDictDiff": ci(mlh["trained_dict"]["diff_ci"], 1), "MlJbDictDiff": ci(mlh["jobbert_dict"]["diff_ci"], 1),
        "MlUnionDiff": ci(mlh["union"]["diff_ci"], 1)}.items()))
if "alt_costs" in X:
    def alt(rows): return " & ".join(sg(r["diff"]) for r in rows), " & ".join(pv(r["p_holm"]) for r in rows)
    main = [{"budget": r["budget"], "diff": r["diff"], "p_holm": r["p_holm"]} for r in S["h3"]["rows"]]
    lines = []
    for lab, rows in (("Khóa học (bảng chính)", main), ("Nhóm ước lượng theo loại", X["team_v1"]["rows"]),
                      ("Nhóm ước lượng từng kỹ năng", X["alt_costs"]["rows"])):
        d, p = alt(rows)
        lines.append(f"{lab} & $\\bar d$ & {d} \\\\\n & $p_{{\\text{{Holm}}}}$ & {p} \\\\")
    (G / "tab_alt.tex").write_text(
        "\\begin{tabular}{@{}ll" + "r" * 5 + "@{}}\\toprule\n\\thead{Bảng giờ học} & & " + " & ".join(f"{r['budget']} giờ" for r in main)
        + " \\\\ \\midrule\n" + "\n".join(lines) + " \\bottomrule\\end{tabular}\n")
E = X["errors"]
CN = {"short": "Văn bản bị cắt ngắn ($<$400 ký tự)", "out_of_scope": "Việc ngoài phần mềm (theo tiêu đề)",
      "missing_tool": "Có tên công cụ nhưng thiếu trong từ điển", "generic_it": "Việc IT mô tả chung, không nêu công cụ",
      "no_tool": "Chỉ có yêu cầu chung (bằng cấp, kỹ năng mềm)"}
mc = (E.get("manual_check") or {}).get("manual_counts", {}); nm = (E.get("manual_check") or {}).get("n", 0)
rows = [f"{CN[c]} & {n(v)} & {f(v / E['n_zero'] * 100)}\\% & {(n(mc.get(c, 0)) if nm else '--')} \\\\" for c, v in E["causes"].items()]
(G / "tab_err.tex").write_text(
    "\\begin{tabular}{l r r r}\\toprule\n\\thead{Nguyên nhân (luật, theo thứ tự ưu tiên)} & \\thead{Số JD} & \\thead{\\%} & \\thead{Mẫu đọc tay ($n=" + str(nm) + "$)}\\\\\\midrule\n"
    + "\n".join(rows) + f"\n\\midrule Tổng & {n(E['n_zero'])} & 100\\% & {nm}\\\\\\bottomrule\\end{{tabular}}\n")
mk = E.get("manual_check") or {}
with open(G / "numbers.tex", "a") as fh:
    for k, v in {"Nzero": n(E["n_zero"]), "ErrAgree": f(mk.get("agree", 0) / max(1, mk.get("n", 1)) * 100, 0) + "\\%",
                 "ErrAgreeN": f"{mk.get('agree', 0)}/{mk.get('n', 0)}", "Rescued": n(E["rescued_top5"]),
                 "PctRescued": f(E["rescued_top5"] / E["n_zero"] * 100, 0) + "\\%",
                 "LenZero": n(E["len_median"]["zero"]), "LenOther": n(E["len_median"]["other"]),
                 "NDraws": str(X.get("sensitivity", {}).get("n_draws", 0))}.items():
        fh.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")

# 200 JD do Nguyễn Duy Hưng gán độc lập (reports/mining/b200_metrics.json; src/skillgap/b200.py)
BB = json.loads(open("reports/mining/b200_metrics.json", encoding="utf-8").read())
bs, br = BB["skills"], BB["roles"]
(G / "tab_b200.tex").write_text(
    "\\begin{tabular}{@{}l rrr c r@{}}\\toprule\n\\thead{Phương pháp} & \\thead{P} & \\thead{R} & \\thead{F1} & \\thead{CI 95\\%} & \\thead{Macro-F1} \\\\ \\midrule\n"
    + "\n".join(f"{hn[k]} & {f(v['precision'],3)} & {f(v['recall'],3)} & {f(v['f1'],3)} & {ci3(bs['bootstrap_ci95_f1'][k])} & {f(v['macro_f1'],3)} \\\\"
                for k, v in bs["methods"].items())
    + "\n\\bottomrule\\end{tabular}\n")
BBM = {"BbJD": str(BB["jds_found"]), "BbSkills": n(BB["skills_labeled"]),
       "BbPropFone": f(bs["methods"]["proposed"]["f1"], 3), "BbPropP": f(bs["methods"]["proposed"]["precision"], 3),
       "BbPropR": f(bs["methods"]["proposed"]["recall"], 3), "BbKwFone": f(bs["methods"]["keyword"]["f1"], 3),
       "BbDiffKw": ci3(bs["bootstrap_ci95_f1_diff"]["proposed_minus_keyword"]),
       "BbDiffAl": ci3(bs["bootstrap_ci95_f1_diff"]["proposed_minus_alias"]),
       "BbPropCi": ci3(bs["bootstrap_ci95_f1"]["proposed"]), "BbExact": str(bs["jds_equal_to_proposed"]),
       "BbRoleOk": str(br["assigned_correct"]), "BbRoleN": str(br["assigned"]), "BbRoleCi": ci3(br["assigned_accuracy_ci95"]),
       "BbRoleUnk": str(br["rule_unknown"]), "BbRoleMacro": f(br["macro_f1"], 3), "BbRoleAll": f(br["overall_accuracy"], 3)}
with open(G / "numbers.tex", "a") as fh:
    fh.write("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in BBM.items()))
