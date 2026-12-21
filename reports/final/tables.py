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
(G / "numbers.tex").write_text("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in M.items()))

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
rob.append("\\midrule")
for base in ("role_frequency", "cooccurrence"):
    for met in ("hit5", "mrr"):
        a = S["next"]["paired"][f"{base}:{met}"]; b = S["next_strict"]["paired"][f"{base}:{met}"]
        rob.append(row(f"Gợi ý: PageRank$\\times$nhu cầu $-$ {NM[base].lower()}, {'Hit@5' if met=='hit5' else 'MRR'}",
                       f"{sg(a['diff'],1)} {ci(a['ci'],1)}", f"{sg(b['diff'],1)} {ci(b['ci'],1)}"))
(G / "tab_robust.tex").write_text(
    "\\begin{tabularx}{\\linewidth}{@{}L rr@{}}\\toprule\n\\thead{Đại lượng (điểm \\%)} & \\thead{Khử trùng gốc} & \\thead{Gộp JD gần trùng} \\\\ \\midrule\n"
    + "\n".join(rob) + "\n\\bottomrule\\end{tabularx}\n")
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
