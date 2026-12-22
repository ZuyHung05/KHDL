"""Vector figures for the report, drawn from gen/stats.json.  python reports/final/figures.py"""
import json
from pathlib import Path
import numpy as np
import matplotlib as mpl
import matplotlib.ticker
mpl.use("pdf")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

D = Path("reports/final"); S = json.loads((D / "gen/stats.json").read_text()); FIG = D / "fig"; FIG.mkdir(exist_ok=True)
C = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
mpl.rcParams.update({
    "font.family": "Arial", "font.size": 9.6, "axes.titlesize": 10, "axes.labelsize": 9.6,
    "axes.edgecolor": INK2, "axes.linewidth": 0.6, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 8.6, "ytick.labelsize": 8.6,
    "xtick.major.width": 0.5, "ytick.major.width": 0.5, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": False, "grid.color": GRID, "grid.linewidth": 0.5,
    "legend.frameon": False, "legend.fontsize": 8.6, "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "mathtext.fontset": "stixsans",
})
W1, W2 = 3.4, 6.3          # one column / full text width, inches
SRC = {"tinix": "Tinix (HF)", "it_job_posting": "IT Job Posting", "data_job_analysis": "Data Job Analysis",
       "vietjobs": "VietJobs", "dpl_evaluation": "DPL eval.", "topcv": "TopCV", "itviec": "ITviec"}
SRC_ORDER = ["tinix", "it_job_posting", "data_job_analysis", "vietjobs", "dpl_evaluation", "topcv", "itviec"]
SRC_C = dict(zip(SRC_ORDER, C))
vn = lambda x, d=1: f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
class _Comma(mpl.ticker.ScalarFormatter):          # dấu thập phân kiểu Việt: 0,5 thay vì 0.5
    def __call__(self, x, pos=None): return super().__call__(x, pos).replace(".", ",")
def save(fig, name):
    for ax in fig.axes:
        for axis in (ax.xaxis, ax.yaxis):
            if type(axis.get_major_formatter()) is mpl.ticker.ScalarFormatter: axis.set_major_formatter(_Comma())
    fig.savefig(FIG / f"{name}.pdf"); plt.close(fig); print("fig", name)

corp = S["corpus"]; ins = S["insights"]

# 1. Corpus composition: role x source (stacked), sorted by size -----------------------------------
roles = [r for r, _ in sorted(corp["roles"].items(), key=lambda x: -x[1]) if r != "unknown"]
fig, ax = plt.subplots(figsize=(W2, 3.54))
left = np.zeros(len(roles))
for s in SRC_ORDER:
    v = np.array([corp["role_source"].get(r, {}).get(s, 0) for r in roles], float)
    ax.barh(roles, v, left=left, color=SRC_C[s], height=0.72, label=SRC[s], edgecolor="white", linewidth=0.4)
    left += v
for i, t in enumerate(left): ax.text(t + 8, i, vn(t, 0), va="center", fontsize=8.2, color=INK2)
ax.invert_yaxis(); ax.set_xlabel("Số JD"); ax.xaxis.grid(True); ax.set_axisbelow(True)
ax.legend(ncol=7, loc="lower left", bbox_to_anchor=(-0.02, 1.0), handlelength=0.9, columnspacing=0.9, handletextpad=0.35, fontsize=7.8)
ax.tick_params(axis="y", length=0)
save(fig, "corpus_roles")

# 2. Skills per JD by source (box) + zero-skill share -------------------------------------------
fig, (a1, a2) = plt.subplots(1, 2, figsize=(W2, 2.71), gridspec_kw={"width_ratios": [2.3, 1], "wspace": 0.08}, sharey=True)
order = sorted(SRC_ORDER, key=lambda s: np.median(corp["skills_per_jd"][s]))
data = [corp["skills_per_jd"][s] for s in order]
bp = a1.boxplot(data, vert=False, widths=0.55, patch_artist=True, showfliers=False, whis=(5, 95),
                medianprops=dict(color=INK, linewidth=1.1), whiskerprops=dict(color=INK2, linewidth=0.6),
                capprops=dict(color=INK2, linewidth=0.6), boxprops=dict(linewidth=0))
for p, s in zip(bp["boxes"], order): p.set_facecolor(SRC_C[s]); p.set_alpha(0.85)
for i, x in enumerate(data): a1.plot(np.mean(x), i + 1, marker="D", ms=3, color="white", mec=INK, mew=0.6, zorder=3)
a1.set_yticks(range(1, len(order) + 1), [f"{SRC[s]}  (n={vn(len(corp['skills_per_jd'][s]),0)})" for s in order])
a1.set_xlabel("Số kỹ năng trích được mỗi JD"); a1.set_title("(a) Phân bố theo nguồn")
a1.xaxis.grid(True); a1.set_axisbelow(True); a1.tick_params(axis="y", length=0)
z = [np.mean(np.array(x) == 0) * 100 for x in data]
a2.barh(range(1, len(order) + 1), z, color=[SRC_C[s] for s in order], height=0.55)
for i, v in enumerate(z): a2.text(v + 1.5, i + 1, vn(v, 0) + "%", va="center", fontsize=8.2)
a2.set_xlim(0, 95); a2.set_xlabel("% JD không có kỹ năng"); a2.set_title("(b) Tỷ lệ JD rỗng"); a2.tick_params(axis="y", length=0)
save(fig, "density")

# 3. Salary by role (P10–P90 line, Q1–Q3 box, median tick) -----------------------------------
sal = ins["salary"]; rs = sorted(sal["roles"], key=lambda r: r["median"])
fig, ax = plt.subplots(figsize=(W2, 3.66))
for i, r in enumerate(rs):
    ax.plot([r["p10"], r["p90"]], [i, i], color="#9dbfe9", lw=1.2, solid_capstyle="round")
    ax.add_patch(plt.Rectangle((r["q1"], i - 0.3), r["q3"] - r["q1"], 0.6, color=C[0], lw=0, zorder=2))
    ax.plot([r["median"]] * 2, [i - 0.3, i + 0.3], color="white", lw=1.6, zorder=3)
    ax.text(r["p90"] + 0.8, i, f"{vn(r['median'])}  (n={vn(r['n'],0)})", va="center", fontsize=8.2, color=INK2)
ax.axvline(sal["median"], color=INK2, lw=0.6, ls=(0, (3, 2)))
ax.text(sal["median"] + 0.4, len(rs) - 0.15, f"trung vị chung {vn(sal['median'])}", fontsize=7.9, color=INK2, va="center")
ax.set_yticks(range(len(rs)), [r["role"] for r in rs]); ax.tick_params(axis="y", length=0)
ax.set_xlabel("Lương quảng cáo (triệu VND/tháng, điểm giữa khoảng)"); ax.set_xlim(0, max(r["p90"] for r in rs) + 11)
ax.xaxis.grid(True); ax.set_axisbelow(True); ax.set_ylim(-0.7, len(rs) + 0.15)
save(fig, "salary")

# 4. Trend: share of mentions, rising vs falling (small multiples) ---------------------------------
tr = ins["trend"]; yrs = tr["years"]
fig, axs = plt.subplots(1, 3, figsize=(W2, 2.83), gridspec_kw={"wspace": 0.85, "width_ratios": [1, 1, 0.8]})
for ax, key, title in ((axs[0], "rising", "(a) Tăng nhất quán"), (axs[1], "falling", "(b) Giảm nhất quán")):
    ends = []
    for j, s_ in enumerate(tr[key][:5]):
        y = np.array(s_["share"]) * 100
        ax.plot(yrs, y, color=C[j], lw=1.5, marker="o", ms=2.8, mec="white", mew=0.5, zorder=3)
        nm = {"Amazon Web Services": "AWS", "Microsoft Azure": "Azure"}.get(s_["skill"], s_["skill"])
        ends.append([y[-1], f"{nm} ×{vn(s_['ratio'],2)}", C[j]])
    lo, hi = ax.get_ylim(); gap = (hi - lo) * 0.085; ends.sort(key=lambda e: e[0]); prev = -1e9
    for e in ends:
        yy = max(e[0], prev + gap); prev = yy
        ax.plot([yrs[-1] + 0.08, yrs[-1] + 0.3], [e[0], yy], color=e[2], lw=0.5)
        ax.text(yrs[-1] + 0.35, yy, e[1], fontsize=7.4, va="center", color=INK)
    ax.set_ylim(lo, max(hi, prev + gap / 2))
    ax.set_title(title); ax.set_xticks(yrs, [f"'{str(y)[2:]}" if y % 2 == 0 else "" for y in yrs]); ax.set_xlim(yrs[0] - 0.3, yrs[-1] + 2.6)
    ax.yaxis.grid(True); ax.set_axisbelow(True); ax.spines["bottom"].set_bounds(yrs[0], yrs[-1])
axs[0].set_ylabel("% trong mọi lần nhắc kỹ năng")
a = axs[2]; a.bar(yrs, tr["skills_per_jd"], color=C[6], width=0.62)
for x, v, n in zip(yrs, tr["skills_per_jd"], tr["jds"]): a.text(x, v + 0.12, vn(v, 1), ha="center", fontsize=7)
a.set_title("(c) Kỹ năng / JD"); a.set_xticks(yrs, [f"'{str(y)[2:]}" if y % 2 == 0 else "" for y in yrs]); a.set_ylim(0, max(tr["skills_per_jd"]) * 1.2)
save(fig, "trend")

# 5. Heatmap role x skill ----------------------------------------------------------------------
hm = ins["heatmap"]; M = np.array(hm["matrix"]) * 100
cmap = LinearSegmentedColormap.from_list("seq", ["#ffffff", "#cfe2f8", "#7fb2ee", "#257de0", "#0d3f86"])
fig, ax = plt.subplots(figsize=(W2, 4.25))
im = ax.imshow(M, cmap=cmap, vmin=0, vmax=max(60, M.max()), aspect="auto")
for i in range(M.shape[0]):
    for j in range(M.shape[1]):
        if M[i, j] >= 30: ax.text(j, i, f"{M[i,j]:.0f}", ha="center", va="center", fontsize=7.0,
                                  color="white" if M[i, j] > 45 else INK)
ax.set_xticks(range(len(hm["skills"])), hm["skills"], rotation=45, ha="left", rotation_mode="anchor")
ax.xaxis.tick_top(); ax.set_yticks(range(len(hm["roles"])), hm["roles"])
ax.tick_params(length=0); [s.set_visible(False) for s in ax.spines.values()]
ax.set_xticks(np.arange(-.5, M.shape[1]), minor=True); ax.set_yticks(np.arange(-.5, M.shape[0]), minor=True)
ax.grid(which="minor", color="white", lw=0.8); ax.tick_params(which="minor", length=0)
cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.015); cb.outline.set_visible(False); cb.ax.tick_params(labelsize=6.5, length=2)
cb.set_label("% JD của nghề nhắc kỹ năng", fontsize=8.4)
save(fig, "heatmap")

# 6. H3: Exact − Frequency with role-clustered CI, two split keys --------------------------------
fig, (a1, a2) = plt.subplots(1, 2, figsize=(W2, 2.77), gridspec_kw={"wspace": 0.28})
for k, (key, lab, off) in enumerate((("h3", "Khử trùng gốc", -1.6), ("h3_strict", "Gộp thêm JD gần trùng", 1.6))):
    rows = S[key]["rows"]; b = np.array([r["budget"] for r in rows])
    d = np.array([r["diff"] for r in rows]) * 100; lo = np.array([r["ci_role"][0] for r in rows]) * 100; hi = np.array([r["ci_role"][1] for r in rows]) * 100
    a2.errorbar(b * (1 + off / 100 * 4), d, yerr=[d - lo, hi - d], fmt="o", ms=3.6, color=C[k], ecolor=C[k], elinewidth=1,
                capsize=2, label=lab, mec="white", mew=0.5)
a2.axhline(0, color=INK2, lw=0.6); a2.set_xscale("log"); a2.set_xticks([8, 16, 24, 40, 80], ["8", "16", "24", "40", "80"])
a2.minorticks_off(); a2.set_xlabel("Ngân sách (giờ)"); a2.set_ylabel("Tối ưu − Tần suất (điểm %)")
a2.set_title("(b) Chênh lệch, CI 95% gom theo nghề"); a2.set_ylim(top=4.0); a2.legend(loc="upper left"); a2.yaxis.grid(True); a2.set_axisbelow(True)
rows = S["h3"]["rows"]; b = [r["budget"] for r in rows]
for j, (m, lab) in enumerate((("frequency", "Tần suất"), ("gain_only", "Lợi ích"), ("greedy", "Tham lam"), ("exact", "Tối ưu (DP)"))):
    a1.plot(b, [r[m] * 100 for r in rows], marker="o", ms=2.8, lw=1.3, color=[INK2, C[3], C[2], C[0]][j], label=lab,
            ls="--" if m == "frequency" else "-", mec="white", mew=0.4)
a1.set_xticks([8, 16, 24, 40, 80], ["8", "16", "24", "40", "80"]); a1.minorticks_off()
a1.set_xlabel("Ngân sách (giờ)"); a1.set_ylabel("Độ phủ tăng trên JD giữ lại (điểm %)")
a1.set_title("(a) Mức tăng trung bình"); a1.legend(loc="upper left"); a1.yaxis.grid(True); a1.set_axisbelow(True)
save(fig, "h3")

# 7. Next-skill: MRR and Hit@5 with CIs, two split keys -------------------------------------------
NAMES = {"frequency": "Tần suất chung", "role_frequency": "Tần suất theo nghề", "cooccurrence": "Đồng xuất hiện",
         "ppr": "PageRank", "ppr_role": "PageRank × nhu cầu"}
ms = list(NAMES)
fig, axs = plt.subplots(1, 2, figsize=(W2, 2.36), gridspec_kw={"wspace": 0.08}, sharey=True)
for ax, met, title in ((axs[0], "hit5", "(a) Hit@5"), (axs[1], "mrr", "(b) MRR")):
    for k, (key, lab, dy) in enumerate((("next", "Khử trùng gốc", -0.14), ("next_strict", "Gộp JD gần trùng", 0.14))):
        for i, m in enumerate(ms):
            v = S[key]["methods"][m]; ci = v[met + "_ci"]
            ax.errorbar(v[met], i + dy, xerr=[[v[met] - ci[0]], [ci[1] - v[met]]], fmt="o", ms=3.4, color=C[k],
                        elinewidth=1, capsize=1.8, mec="white", mew=0.5, label=lab if i == 0 else None)
    ax.set_title(title); ax.xaxis.grid(True); ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
axs[0].set_yticks(range(len(ms)), [NAMES[m] for m in ms]); axs[0].invert_yaxis()
h, l = axs[0].get_legend_handles_labels(); fig.legend(h, l, loc="lower center", ncol=2, bbox_to_anchor=(0.55, -0.1))
save(fig, "next_skill")

# 8. Bridge skills: betweenness vs frequency rank ---------------------------------------------
br = ins["bridges"]["skills"]
fig, ax = plt.subplots(figsize=(W1 + 0.4, 2.71))
y = np.arange(len(br))[::-1]
ax.barh(y, [r["betweenness"] for r in br], color=C[0], height=0.62)
for yy, r in zip(y, br):
    ax.text(r["betweenness"] + 0.003, yy, f"hạng tần suất #{r['freq_rank']}", va="center", fontsize=7.7,
            color=C[1] if r["freq_rank"] > 15 else INK2, fontweight="bold" if r["freq_rank"] > 15 else "normal")
ax.set_yticks(y, [r["skill"] for r in br]); ax.tick_params(axis="y", length=0)
ax.set_xlabel("Betweenness (chuẩn hoá)"); ax.set_xlim(0, max(r["betweenness"] for r in br) * 1.45)
ax.xaxis.grid(True); ax.set_axisbelow(True)
save(fig, "bridges")

# 9. Clusters: SVD projection coloured by dominant role family + purity ---------------------------
cl = ins["clusters"]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(W2, 2.95), gridspec_kw={"width_ratios": [1, 1.25], "wspace": 0.62})
cs = sorted(cl["clusters"], key=lambda c: -c["n"]); top = [c["cluster"] for c in cs[:7]]
pts = cl["points"]
for c in set(p["c"] for p in pts):
    xy = np.array([(p["x"], p["y"]) for p in pts if p["c"] == c])
    col = C[top.index(c)] if c in top else "#c8c8c8"
    a1.scatter(xy[:, 0], xy[:, 1], s=2.2, color=col, lw=0, alpha=0.75 if c in top else 0.45, rasterized=True)
a1.set_xticks([]); a1.set_yticks([]); a1.set_xlabel("SVD 1"); a1.set_ylabel("SVD 2")
a1.set_title(f"(a) Chiếu 2 chiều, mẫu {vn(len(pts),0)} JD")
ABBR = {"Amazon Web Services": "AWS", "Microsoft SQL Server": "SQL Server", "Cisco Networking": "Cisco", "Windows Server": "Win Server",
        "Microsoft Office": "MS Office", "Oracle Database": "Oracle"}
lab = [" + ".join(ABBR.get(s, s) for s in c["top_skills"][:2]) for c in cs]
y = np.arange(len(cs))[::-1]
a2.barh(y, [c["purity"] * 100 for c in cs], color=[C[top.index(c["cluster"])] if c["cluster"] in top else "#c8c8c8" for c in cs], height=0.66)
for yy, c in zip(y, cs): a2.text(103, yy, c["dominant_role"], va="center", fontsize=7.1, color=INK2)
a2.text(103, len(cs) - 0.2, "nghề đa số", fontsize=7.1, color=INK2, fontweight="bold")
a2.axvline(60, color=INK2, lw=0.6, ls=(0, (3, 2)))
a2.set_yticks(y, lab, fontsize=7.1); a2.tick_params(axis="y", length=0); a2.set_xlim(0, 100); a2.set_ylim(-0.6, len(cs) + 0.4)
a2.spines["right"].set_visible(False)
a2.set_xlabel("% JD của nghề chiếm đa số"); a2.set_title(f"(b) Độ thuần từng cụm (NMI = {vn(cl['nmi'],2)})")
save(fig, "clusters")

# 10. H2 proxy: paired differences ------------------------------------------------------------------
fig, ax = plt.subplots(figsize=(W1 + 0.4, 2.24))
lbl = {"r1": "Recall@1", "r3": "Recall@3", "r5": "Recall@5", "ndcg5": "NDCG@5"}
for k, (key, lab, dy) in enumerate((("h2", "Khử trùng gốc", -0.13), ("h2_strict", "Gộp JD gần trùng", 0.13))):
    for i, m in enumerate(lbl):
        v = S[key]["metrics"][m]; d = v["diff"] * 100; lo, hi = (x * 100 for x in v["diff_ci"])
        ax.errorbar(d, i + dy, xerr=[[d - lo], [hi - d]], fmt="o", ms=3.4, color=C[k], elinewidth=1, capsize=1.8,
                    mec="white", mew=0.5, label=lab if i == 0 else None)
ax.axvline(0, color=INK2, lw=0.6); ax.set_yticks(range(4), list(lbl.values())); ax.invert_yaxis(); ax.tick_params(axis="y", length=0)
ax.set_xlabel("Có cấu trúc − Đếm trùng (điểm %)"); ax.legend(loc="lower right", fontsize=7.8); ax.xaxis.grid(True); ax.set_axisbelow(True)
save(fig, "h2")

# 11. Cost sensitivity (H3) and 12. error analysis ------------------------------------------------
X = json.loads((D / "gen/extra.json").read_text())
if "sensitivity" in X:
    sv = X["sensitivity"]; bs = [r["budget"] for r in sv["summary"]]
    fig, ax = plt.subplots(figsize=(W2, 2.6))
    data = [np.array(sv["draws"][str(b)]) * 100 for b in bs]
    bp = ax.boxplot(data, positions=range(len(bs)), widths=0.42, whis=(5, 95), showfliers=False, patch_artist=True,
                    medianprops=dict(color=INK, lw=1.1), boxprops=dict(facecolor=C[0] + "40", edgecolor=C[0], lw=0.8),
                    whiskerprops=dict(color=C[0], lw=0.8), capprops=dict(color=C[0], lw=0.8))
    rng = np.random.default_rng(0)
    for i, d in enumerate(data):
        ax.scatter(i + rng.uniform(-0.17, 0.17, len(d)), d, s=3, color=C[0], alpha=0.25, lw=0, zorder=1)
    ax.scatter(range(len(bs)), [r["ref"] * 100 for r in sv["summary"]], marker="D", s=26, color=C[1], zorder=4,
               edgecolor="white", lw=0.8, label="Bảng chi phí gốc")
    for i, r in enumerate(sv["summary"]):
        ax.plot([i + 0.3, i + 0.3], [r["oat_min"] * 100, r["oat_max"] * 100], color=C[2], lw=2.2, solid_capstyle="round",
                label="Đổi từng nhóm ×0,5 / ×2" if i == 0 else None)
    ax.axhline(0, color=INK2, lw=0.6, ls=(0, (3, 2)))
    ax.set_xticks(range(len(bs)), [f"{b} giờ" for b in bs]); ax.set_ylabel("Tối ưu − Tần suất (điểm %)")
    ax.yaxis.grid(True); ax.set_axisbelow(True)
    ax.legend(loc="upper left", handletextpad=0.4)
    save(fig, "sens")

E = X["errors"]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(W2, 2.5), gridspec_kw={"width_ratios": [1.25, 1], "wspace": 0.75})
CL = {"short": "Bị cắt ngắn", "out_of_scope": "Ngoài phần mềm", "missing_tool": "Thiếu trong từ điển",
      "generic_it": "IT mô tả chung", "no_tool": "Chỉ yêu cầu chung"}
srcs = sorted(E["by_source"], key=lambda s: -sum(E["by_source"][s].values()))
left = np.zeros(len(srcs))
for j, c in enumerate(CL):
    v = np.array([E["by_source"][s][c] for s in srcs])
    a1.barh(range(len(srcs)), v, left=left, color=C[j], height=0.62, edgecolor="white", lw=0.6, label=CL[c]); left += v
a1.set_yticks(range(len(srcs)), [SRC[s] for s in srcs]); a1.invert_yaxis()
a1.set_xlabel("Số JD không có kỹ năng"); a1.set_title("(a) Nguyên nhân theo nguồn")
a1.legend(loc="lower right", fontsize=7.6, handlelength=1, handletextpad=0.4, labelspacing=0.3)
a1.xaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda x, _: vn(x, 0)))
tl = E["tools"][:10]
a2.barh(range(len(tl)), [t["zero"] for t in tl], color=C[6], height=0.62)
for i, t in enumerate(tl): a2.text(t["zero"] + 8, i, vn(t["zero"], 0), va="center", fontsize=7.6, color=INK2)
a2.set_yticks(range(len(tl)), [{"Spark (bare)": "Spark (đứng riêng)"}.get(t["tool"], t["tool"]) for t in tl]); a2.invert_yaxis()
a2.set_xlabel("Số JD rỗng có nêu công cụ"); a2.set_title("(b) Công cụ chưa có trong từ điển")
a2.set_xlim(0, max(t["zero"] for t in tl) * 1.2)
save(fig, "errors")

# 13. Dictionary vs ML skill extraction: F1 with 95% CI on two label sets ---------------------------
ML = json.loads((D / "gen/cache_ml.json").read_text())
order = [("keyword", "Từ khóa"), ("alias", "Thêm alias"), ("proposed", "Đề xuất (alias + ngữ cảnh)"),
         ("jobbert_dict", "JobBERT, tên theo từ điển"), ("jobbert_emb", "JobBERT, tên theo embedding"),
         ("trained_dict", "Mô hình tự huấn luyện, tên theo từ điển"), ("trained_emb", "Mô hình tự huấn luyện, tên theo embedding"),
         ("union", "Hợp: đề xuất + mô hình tự huấn luyện")]
fig, ax = plt.subplots(figsize=(W2, 3.1))
y = np.arange(len(order))[::-1]
for k, (lab, col, dy) in enumerate((("human", C[0], 0.17), ("llm", C[1], -0.17))):
    m = ML[lab]["methods"]
    f = np.array([m[o]["f1"] for o, _ in order]); lo = np.array([m[o]["f1_ci"][0] for o, _ in order]); hi = np.array([m[o]["f1_ci"][1] for o, _ in order])
    ax.errorbar(f, y + dy, xerr=[f - lo, hi - f], fmt="o", ms=4.2, color=col, elinewidth=1.1, capsize=2,
                label=("Nhãn người lần 4 (%d JD)" if lab == "human" else "Nhãn tham chiếu LLM (%d JD)") % ML[lab]["n_jds"])
    for xi, yi in zip(hi, y + dy): ax.text(xi + 0.002, yi, vn(f[list(y + dy).index(yi)], 3), va="center", fontsize=7.4, color=col)
ax.axhspan(4.5, 7.5, color="#f3f3f3", zorder=0)
ax.axvline(ML["human"]["methods"]["proposed"]["f1"], color=C[0], lw=0.6, ls=":")
ax.axvline(ML["llm"]["methods"]["proposed"]["f1"], color=C[1], lw=0.6, ls=":")
ax.set_yticks(y); ax.set_yticklabels([l for _, l in order])
ax.set_xlim(0.76, 0.995); ax.xaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: vn(v, 3))); ax.set_xlabel("F1 (CI 95%, bootstrap theo JD)")
ax.text(0.763, 7.25, "Từ điển", fontsize=8, color=INK2, va="center"); ax.text(0.763, 4.25, "ML", fontsize=8, color=INK2, va="center")
ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, handletextpad=0.3, columnspacing=1.5)
ax.grid(axis="x"); ax.set_axisbelow(True)
save(fig, "ml_compare")
