"""Person 4 Task 4 — Dashboard & Evidence View (M12).

Pure presentation: reads the immutable JSON artifacts written by run.py (Tasks 1-3)
and renders matplotlib PNG charts for people who are not data scientists. Every chart
carries its title, sample basis (|J| / |J+|), filter scope, unit and a missing-data
notice; no number is recomputed here, so figures always match the pipeline that wrote
them. JD evidence for the top gaps is reproduced in the accompanying report markdown.
"""
from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Validated categorical slot hues for the four families (dataviz reference palette).
FAMILY_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]
TEXT_INK = "#191919"
SECONDARY_INK = "#666666"
GRID = "#e7e7e7"
GOOD = "#0aac23"
WARN = "#f18a59"
SERIOUS = "#dc3c3d"


def _load(out_dir: Path) -> dict[str, Any]:
    def _read(name: str) -> dict:
        return __import__("json").loads((out_dir / name).read_text(encoding="utf-8"))
    return {
        "t1": _read("t1_family_fit.json"),
        "t2": _read("t2_skill_gap.json"),
        "t3": _read("t3_whatif.json"),
    }


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def render_dashboard(out_dir: Path, demo_user: list[str], demo_role: str) -> list[Path]:
    """Render all dashboard charts as PNGs; returns the saved paths."""
    data = _load(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    saved.append(_chart_family_overview(data, out_dir))
    saved.append(_chart_user_family_coverage(data, demo_user, out_dir))
    saved.append(_chart_family_skill_demand(data, out_dir))
    saved.append(_chart_role_gap(data, demo_role, out_dir))
    saved.append(_chart_whatif(data, demo_role, out_dir))
    return saved


def _chart_family_overview(data: dict[str, Any], out_dir: Path) -> Path:
    """Bar: |J+| per family with |J| and missing-skill notice (Nhiệm vụ 4: so sánh nhóm nghề)."""
    overview = data["t1"]["overview"]
    fams = list(reversed(overview["families"]))  # largest last for horizontal bars
    names = [f["family"] for f in fams]
    n_pos = [f["n_with_skills"] for f in fams]
    n_total = [f["n_total"] for f in fams]
    missing = [f["missing_skill_pct"] for f in fams]
    colors = [FAMILY_COLORS[i % len(FAMILY_COLORS)] for i in range(len(fams))]

    fig, ax = plt.subplots(figsize=(9, 5))
    bars = ax.barh(names, n_pos, color=colors)
    ax.bar_label(bars, padding=3, fontsize=9)
    for i, bar in enumerate(bars):
        ax.text(bar.get_width() + ax.get_xlim()[1] * 0.02, bar.get_y() + bar.get_height() / 2,
                f"|J|={n_total[i]:,} · thiếu skill {missing[i]:.0f}%", va="center", fontsize=8, color=SECONDARY_INK)
    ax.set_xlim(0, max(n_pos) * 1.35)
    ax.set_xlabel("Số JD có kỹ năng (|J+|)")
    ax.set_title("Coverage theo 4 nhóm nghề — mẫu đủ dữ liệu")
    ax.xaxis.grid(True, color=GRID, linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    p = out_dir / "dash_family_overview.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return p


def _chart_user_family_coverage(data: dict[str, Any], demo_user: list[str], out_dir: Path) -> Path:
    """Bar: user coverage per family, annotated |J+| (Nhiệm vụ 1: multi-role fit ranking)."""
    user_fams = list(reversed(data["t1"]["user_families"]["families"]))
    names = [f["family"] for f in user_fams]
    cov = [f["coverage"] for f in user_fams]
    n_pos = [f["n_with_skills"] for f in user_fams]
    colors = [GOOD if f["data_status"] == "sufficient" else SERIOUS for f in user_fams]

    fig, ax = plt.subplots(figsize=(9, 4.5))
    bars = ax.barh(names, cov, color=colors)
    ax.bar_label(bars, fmt="%.1f%%", padding=3, fontsize=9)
    for bar, n in zip(bars, n_pos):
        ax.text(bar.get_width() + 0.01, bar.get_y() + bar.get_height() / 2,
                f"|J+|={n:,}", va="center", fontsize=8, color=SECONDARY_INK)
    ax.set_xlim(0, 1.0)
    ax.set_xlabel("Coverage của user (% trên |J+| của nhóm)")
    ax.set_title(f"Kỹ năng [{', '.join(demo_user)}] khớp với 4 nhóm nghề")
    ax.xaxis.grid(True, color=GRID, linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    p = out_dir / "dash_user_family_coverage.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return p


def _chart_family_skill_demand(data: dict[str, Any], out_dir: Path) -> Path:
    """Small multiples: top demanded skills per family (nhu cầu kỹ năng theo nhóm)."""
    overview = data["t1"]["overview"]
    fams = overview["families"]
    n = len(fams)
    fig, axes = plt.subplots(2, 2, figsize=(13, 7))
    axes_flat = list(axes.flat)
    for ax, fam in zip(axes_flat, fams):
        top = fam.get("top_skills", [])[:7]
        if not top:
            ax.axis("off")
            ax.set_title(f"{fam['family']} — chưa đủ dữ liệu")
            continue
        skills = [t["skill"] for t in reversed(top)]
        cov = [t["coverage"] for t in reversed(top)]
        ax.barh(skills, [c * 100 for c in cov], color=SECONDARY_INK)
        for bar, c in zip(ax.patches, reversed(cov)):
            ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height() / 2, _pct(c),
                    va="center", fontsize=8, color=SECONDARY_INK)
        ax.set_xlim(0, max([c * 100 for c in cov]) * 1.25)
        ax.set_xlabel("Xuất hiện trong |J+|", fontsize=8)
        status = "đủ mẫu" if fam["data_status"] == "sufficient" else "thiếu mẫu"
        ax.set_title(f"{fam['family']} (|J+|={fam['n_with_skills']:,} · {status})", fontsize=10)
        ax.xaxis.grid(True, color=GRID, linewidth=0.6, alpha=0.7)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    for ax in axes_flat[n:]:
        ax.axis("off")
    fig.suptitle("Nhu cầu kỹ năng theo 4 nhóm nghề (top 7)", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    p = out_dir / "dash_family_skill_demand.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return p


def _chart_role_gap(data: dict[str, Any], demo_role: str, out_dir: Path) -> Path:
    """Bar: top missing skills by demand for the demo role (Nhiệm vụ 2: skill gap)."""
    role = data["t2"]["role"]
    missing = role.get("missing_skills", [])[:8]
    basis = role["basis"]
    covered_meta = [m["skill"] for m in role.get("matched_skills", [])]

    if role["data_status"] != "sufficient" or not missing:
        # Insufficient data -> show a notice instead of fabricating a gap chart.
        fig, ax = plt.subplots(figsize=(9, 3.5))
        ax.text(0.5, 0.55, "Không đủ dữ liệu để đánh giá gap", ha="center", fontsize=13,
                transform=ax.transAxes, color=SERIOUS)
        ax.text(0.5, 0.35, f"|J|={basis['n_total']:,} · |J+|={basis['n_with_skills']:,} (ngưỡng đủ mẫu không đạt)",
                ha="center", fontsize=9, transform=ax.transAxes, color=SECONDARY_INK)
        ax.axis("off")
        ax.set_title(f"Skill Gap — {demo_role}")
        fig.tight_layout()
        p = out_dir / "dash_role_gap.png"
        fig.savefig(p, dpi=160, bbox_inches="tight")
        plt.close(fig)
        return p

    skills = [m["skill"] for m in reversed(missing)]
    demand = [m["demand"] for m in reversed(missing)]
    fig, ax = plt.subplots(figsize=(9, max(5, 0.5 * len(skills))))
    bars = ax.barh(skills, [d * 100 for d in demand], color=SECONDARY_INK)
    for bar, m in zip(bars, reversed(missing)):
        ax.text(bar.get_width() + 1, bar.get_y() + bar.get_height() / 2, f"{_pct(m['demand'])} · {len(m['evidence_jd_ids'])} JD",
                va="center", fontsize=8, color=SECONDARY_INK)
    ax.set_xlim(0, max(demand) * 100 * 1.3)
    ax.set_xlabel("Nhu cầu (% JD có kỹ năng trong |J+|)")
    ax.set_title(f"{demo_role} — kỹ năng còn thiếu (đã có {len(covered_meta)}: {', '.join(covered_meta)})")
    ax.xaxis.grid(True, color=GRID, linewidth=0.6, alpha=0.7)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    p = out_dir / "dash_role_gap.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return p


def _chart_whatif(data: dict[str, Any], demo_role: str, out_dir: Path) -> Path:
    """What-if: coverage before → after + per-skill marginal gain (Nhiệm vụ 3)."""
    w = data["t3"]["result"]
    before, after, gain = w["coverage_before"], w["coverage_after"], w["marginal_gain"]
    per = [p for p in w.get("per_skill", []) if p["gain"] > 0]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    # Left: before/after.
    labels = ["Trước", "Sau"]
    vals = [before * 100, after * 100]
    bars = ax1.bar(labels, vals, color=[SECONDARY_INK, GOOD], width=0.55)
    ax1.bar_label(bars, fmt="%.1f%%", padding=3)
    ax1.set_ylim(0, max(vals) * 1.25)
    ax1.set_title(f"{demo_role} — coverage trước/sau")
    ax1.text(0.5, -0.12, f"+{_pct(gain)} khi bổ sung: {', '.join(w['skills_to_add'])}",
             transform=ax1.transAxes, ha="center", fontsize=9, color=GOOD)
    for s in ("top", "right"):
        ax1.spines[s].set_visible(False)

    # Right: per-skill marginal gain.
    if per:
        skills = [p["skill"] for p in reversed(per)]
        gains = [p["gain"] * 100 for p in reversed(per)]
        ax2.barh(skills, gains, color=GOOD)
        ax2.bar_label(ax2.containers[0], fmt="%.1f%%", padding=3)
        ax2.set_xlim(0, max(gains) * 1.3)
        ax2.set_title("Lợi ích từng kỹ năng bổ sung")
        ax2.xaxis.grid(True, color=GRID, linewidth=0.6, alpha=0.7)
        ax2.set_axisbelow(True)
    else:
        ax2.text(0.5, 0.5, "Không có kỹ năng sinh gain", ha="center", va="center", transform=ax2.transAxes, color=SECONDARY_INK)
        ax2.axis("off")
    for s in ("top", "right"):
        ax2.spines[s].set_visible(False)

    fig.suptitle("What-if — mô phỏng bổ sung kỹ năng (nguồn: |J+|; không phải xác suất trúng tuyển)", fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    p = out_dir / "dash_whatif.png"
    fig.savefig(p, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return p


def render_report(out_dir: Path, demo_user: list[str], demo_role: str, charts: list[Path]) -> Path:
    """Write a markdown report surface the dashboard with evidence and disclaimers (M12)."""
    data = _load(out_dir)
    role = data["t2"]["role"]
    w = data["t3"]["result"]
    lines = [
        "# Báo cáo Person 4 — Skill Gap Analysis & Dashboard",
        "",
        "## 1. Multi-role Fit (4 nhóm nghề)",
        f"- Kỹ năng user: **{', '.join(demo_user)}**.",
    ]
    for fam in data["t1"]["user_families"]["families"]:
        status = "đủ mẫu" if fam["data_status"] == "sufficient" else "thiếu mẫu"
        lines.append(f"- **{fam['family']}** — coverage `{_pct(fam['coverage'])}` · |J+|={fam['n_with_skills']:,} ({status}); missing top: {', '.join(fam['missing_top_skills'][:4])}.")
    lines += [
        "",
        "## 2. Skill Gap & Evidence",
        f"- Target: **{demo_role}** · |J|={role['basis']['n_total']:,} · |J+|={role['basis']['n_with_skills']:,} · coverage `{_pct(role['coverage'])}`.",
        "- Kỹ năng đã khớp: " + (", ".join(m["skill"] for m in role["matched_skills"]) or "—"),
        "- Kỹ năng còn thiếu (kèm JD minh chứng):",
    ]
    if role["data_status"] == "sufficient":
        for m in role.get("missing_skills", [])[:10]:
            lines.append(f"  - **{m['skill']}** (demand `{_pct(m['demand'])}`) — ví dụ JD: {', '.join(m['evidence_jd_ids'][:2])}…")
    else:
        lines.append(f"  - Không đủ dữ liệu để đánh giá gap (|J+|={role['basis']['n_with_skills']:,} < ngưỡng).")
    lines += [
        "",
        "## 3. What-if",
        f"- {demo_role}: coverage `{_pct(w['coverage_before'])}` → `{_pct(w['coverage_after'])}`; bổ sung `{', '.join(w['skills_to_add'])}` → +`{_pct(w['marginal_gain'])}`.",
        "",
        "## 4. Biểu đồ dashboard",
    ]
    for c in charts:
        lines.append(f"- `{c.name}`")
    lines += [
        "",
        "_Mọi coverage là độ bao phủ kỹ năng tự khai báo lên yêu cầu trong |J+|, không phải năng lực đã kiểm chứng hay xác suất trúng tuyển._",
    ]
    p = out_dir / "P4_REPORT.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def render_html_dashboard(
    out_dir: Path,
    demo_user: list[str],
    demo_role: str,
    charts: list[Path],
) -> Path:
    """Write an interactive, self-contained HTML dashboard (light mode).

    No PNGs and no matplotlib at render time: the JSON artifacts (Tasks 1-3) are
    inlined directly into the page and every chart is drawn in the browser by
    Chart.js, so there is no `image_url` fetch and nothing to render server-side.
    The page holds real interactivity: a family selector, a live what-if skill
    toggler (recomputes coverage from the embedded per-skill gains), and hover
    tooltips throughout. Committed to a single light theme.

    The four family hues are the dataviz reference categorical slots 1-4
    (#257de0, #f47230, #00b894, #f2a600) — validated 4-slot CVD-safe with the
    relief rule satisfied by direct labels + the table view.
    """
    data = _load(out_dir)
    t1, t2, t3 = data["t1"], data["t2"], data["t3"]
    role, w = t2["role"], t3["result"]

    def j(v: Any) -> str:
        return json.dumps(v, ensure_ascii=False)

    def esc(t: str) -> str:
        return html.escape(t, quote=True)

    # Light-mode token set + validated categorical family colors (slots 1-4).
    page = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Skill Gap Dashboard</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
  :root {{
    color-scheme: light;
    --bg:#f5f6f8; --card:#ffffff; --ink:#16181d; --muted:#6b7280;
    --line:#e8eaf0; --accent:#257de0; --accent-ink:#ffffff;
    --good:#0aac23; --good-soft:#e7f8ec; --warn:#f18a59; --warn-soft:#fdeee5;
    --serious:#dc3c3d; --serious-soft:#fbe9e9; --neutral-soft:#eef1f5;
    --f1:#257de0; --f2:#f47230; --f3:#00b894; --f4:#f2a600;
    --radius:14px; --shadow:0 1px 2px rgba(22,24,29,.06),0 8px 24px -18px rgba(22,24,29,.18);
  }}
  * {{ box-sizing:border-box; }}
  html,body {{ margin:0; }}
  body {{ background:var(--bg); color:var(--ink);
    font-family:"Inter",-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
    line-height:1.55; font-size:15px;
    padding-left:max(16px,env(safe-area-inset-left,0px));
    padding-right:max(16px,env(safe-area-inset-right,0px)); }}
  .wrap {{ max-width:1080px; margin:0 auto; }}

  header {{ padding:26px 0 6px; }}
  .eyebrow {{ font-size:12px; font-weight:600; letter-spacing:.14em; text-transform:uppercase;
    color:var(--accent); margin:0 0 8px; }}
  h1 {{ font-family:"Space Grotesk",-apple-system,"Segoe UI",Roboto,sans-serif;
    font-size:30px; line-height:1.15; margin:0; letter-spacing:-.02em; text-wrap:balance; }}
  .sub {{ color:var(--muted); margin:10px 0 0; max-width:60ch; }}
  .chips {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; }}
  .chip {{ font-size:12.5px; padding:4px 11px; border-radius:999px; background:var(--neutral-soft);
    color:var(--ink); font-weight:500; }}
  .chip b {{ font-weight:700; }}

  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin-top:22px; }}
  .kpi {{ background:var(--card); border:1px solid var(--line); border-radius:var(--radius);
    padding:16px 18px; box-shadow:var(--shadow); }}
  .kpi .k {{ font-size:11.5px; color:var(--muted); text-transform:uppercase; letter-spacing:.08em;
    font-weight:600; }}
  .kpi .v {{ font-size:26px; font-weight:700; margin-top:6px; font-variant-numeric:tabular-nums;
    font-family:"Space Grotesk",sans-serif; }}
  .kpi .v small {{ font-size:14px; color:var(--muted); font-weight:600; }}
  .kpi .delta {{ font-size:12.5px; margin-top:4px; }}
  .good {{ color:var(--good); }} .warn {{ color:var(--warn); }} .serious {{ color:var(--serious); }}

  .card {{ background:var(--card); border:1px solid var(--line); border-radius:var(--radius);
    padding:22px; margin-top:20px; box-shadow:var(--shadow); }}
  .card-head {{ display:flex; align-items:baseline; justify-content:space-between; gap:12px;
    flex-wrap:wrap; }}
  .card h2 {{ margin:0; font-size:18px; font-family:"Space Grotesk",sans-serif; letter-spacing:-.01em; }}
  .card .hint {{ font-size:12.5px; color:var(--muted); }}

  /* Family selector pills */
  .family-selector {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:8px; }}
  .fm-pill {{ appearance:none; border:1px solid var(--line); background:#fff; color:var(--ink);
    padding:7px 14px; border-radius:999px; font-size:13px; font-weight:600; cursor:pointer;
    transition:all .15s ease; }}
  .fm-pill:hover {{ border-color:var(--accent); }}
  .fm-pill.active {{ color:#fff; border-color:transparent; }}

  .grid2 {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:16px; }}
  .chart-box {{ min-width:0; }}
  .chart-box h3 {{ font-size:13px; margin:2px 0 4px; color:var(--ink); }}
  .chart-box .cap {{ font-size:12px; color:var(--muted); margin:0 0 8px; }}
  canvas {{ max-width:100%; }}
  .full {{ grid-column:1 / -1; }}

  table {{ width:100%; border-collapse:collapse; font-size:13.5px; margin-top:14px; }}
  th,td {{ text-align:right; padding:9px 10px; border-bottom:1px solid var(--line); }}
  th {{ color:var(--muted); font-weight:600; font-size:11.5px; text-transform:uppercase;
    letter-spacing:.06em; }}
  td:first-child,th:first-child {{ text-align:left; }}
  td.left {{ text-align:left; }}
  .muted {{ color:var(--muted); }}
  .status {{ padding:1px 9px; border-radius:999px; font-size:11.5px; font-weight:600; }}
  .status.sufficient {{ background:var(--good-soft); color:var(--good); }}
  .status.insufficient {{ background:var(--serious-soft); color:var(--serious); }}
  svg.bar {{ display:inline-block; width:13px; height:13px; border-radius:3px; vertical-align:-2px; margin-right:7px; }}
  .table-wrap {{ overflow-x:auto; }}

  /* What-if skill toggler */
  .toggle-row {{ display:flex; flex-wrap:wrap; gap:10px; margin-top:14px; }}
  .tgl {{ display:inline-flex; align-items:center; gap:8px; border:1px solid var(--line);
    background:#fff; border-radius:999px; padding:6px 13px; cursor:pointer; font-size:13px;
    font-weight:600; user-select:none; transition:all .12s ease; }}
  .tgl .box {{ width:18px; height:18px; border-radius:5px; border:2px solid var(--muted);
    display:inline-flex; align-items:center; justify-content:center; font-size:12px; color:#fff;
    transition:all .12s ease; }}
  .tgl.on {{ background:var(--accent); border-color:var(--accent); color:#fff; }}
  .tgl.on .box {{ border-color:#fff; background:transparent; }}
  .whatif-result {{ display:flex; gap:28px; flex-wrap:wrap; margin-top:18px; align-items:flex-end; }}
  .wi-meter {{ flex:1; min-width:220px; }}
  .wi-big {{ font-size:30px; font-weight:700; font-family:"Space Grotesk",sans-serif;
    font-variant-numeric:tabular-nums; }}
  .wi-track {{ height:10px; border-radius:999px; background:var(--neutral-soft); overflow:hidden; margin-top:8px; }}
  .wi-fill {{ height:100%; border-radius:999px; background:var(--accent); transition:width .3s ease; }}
  .wi-gain {{ font-size:13px; color:var(--muted); margin-top:6px; }}

  .note {{ font-size:12.5px; color:var(--muted); border-top:1px solid var(--line);
    padding-top:14px; margin:26px 0 40px; }}
  @media (max-width:720px) {{ .grid2 {{ grid-template-columns:1fr; }} h1 {{ font-size:25px; }} }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <p class="eyebrow">Skill-gap analysis · Person 4</p>
    <h1>Skill Gap Dashboard</h1>
    <p class="sub">Mọi coverage là độ bao phủ của các kỹ năng tự khai báo lên yêu cầu trong mẫu JD
      (|J+| = JD có kỹ năng), không phải năng lực đã kiểm chứng, và không phải xác suất trúng tuyển.</p>
    <div class="chips">
      <span class="chip">User <b>{esc(', '.join(demo_user))}</b></span>
      <span class="chip">Target role <b>{esc(demo_role)}</b></span>
      <span class="chip">Nguồn <b>JD enabled</b></span>
    </div>
  </header>

  <section class="kpis">
    <div class="kpi"><div class="k">Nhóm nghề đủ mẫu</div><div class="v">{len(t1['overview']['sufficient_families'])}<small> / {len(t1['overview']['families'])}</small></div></div>
    <div class="kpi"><div class="k">Coverage · {esc(demo_role)}</div><div class="v">{_pct(role['coverage'])}</div></div>
    <div class="kpi"><div class="k">JD có kỹ năng ({esc(demo_role)})</div><div class="v">{role['basis']['n_with_skills']:,}<small> / {role['basis']['n_total']:,}</small></div></div>
    <div class="kpi"><div class="k">What-if +gain</div><div class="v good">{_pct(w['marginal_gain'])}</div><div class="delta muted">khi bổ sung {esc(', '.join(w['skills_to_add']))}</div></div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>Multi-role fit · 4 nhóm nghề</h2>
      <span class="hint">Coverage của user theo từng nhóm — bấm pill để đổi nhóm hiển thị</span>
    </div>
    <div class="family-selector" id="familySelector"></div>
    <div class="grid2">
      <div class="chart-box">
        <h3>Coverage theo nhóm nghề</h3>
        <p class="cap">User skills vs. yêu cầu trong |J+| của nhóm</p>
        <div style="position:relative;height:300px"><canvas id="famCovChart"></canvas></div>
      </div>
      <div class="chart-box">
        <h3>Kỹ năng được yêu cầu nhất</h3>
        <p class="cap" id="topSkillsCap">Top 8 · trên |J+| của nhóm đang chọn</p>
        <div style="position:relative;height:300px"><canvas id="topSkillsChart"></canvas></div>
      </div>
    </div>
    <div class="table-wrap">
      <table id="famTable">
        <thead><tr><th>Nhóm nghề</th><th>Coverage</th><th>|J+|</th><th>|J|</th><th>Dữ liệu</th><th class="left">Kỹ năng còn thiếu (top)</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>Skill gap · {esc(demo_role)}</h2>
      <span class="hint">Đã khớp {len(role.get('matched_skills', []))} kỹ năng</span>
    </div>
    <div class="grid2">
      <div class="chart-box">
        <h3>Kỹ năng còn thiếu theo nhu cầu</h3>
        <p class="cap">Nhu cầu = % JD có kỹ năng trong |J+| · mã màu theo ngưỡng</p>
        <div style="position:relative;height:340px"><canvas id="gapChart"></canvas></div>
      </div>
      <div class="chart-box">
        <h3>Đã khớp vs. còn thiếu</h3>
        <p class="cap">Phân bổ theo số kỹ năng</p>
        <div style="position:relative;height:340px"><canvas id="matchChart"></canvas></div>
      </div>
    </div>
    <div class="table-wrap">
      <table id="gapTable">
        <thead><tr><th>Kỹ năng còn thiếu</th><th>Nhu cầu</th><th>#JD</th><th class="left">Ví dụ JD</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>What-if · {esc(demo_role)}</h2>
      <span class="hint">Bật/tắt kỹ năng để mô phỏng — re-compute coverage ngay tại trình duyệt</span>
    </div>
    <div class="toggle-row" id="wiToggles"></div>
    <div class="whatif-result">
      <div class="chart-box" style="flex:1;min-width:280px">
        <h3>Coverage thay đổi khi thêm kỹ năng</h3>
        <div style="position:relative;height:320px"><canvas id="wiChart"></canvas></div>
      </div>
      <div class="wi-meter">
        <div style="font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.08em;font-weight:600">Coverage sau</div>
        <div class="wi-big" id="wiFinal">0%</div>
        <div class="wi-track"><div class="wi-fill" id="wiFill" style="width:0%"></div></div>
        <div class="wi-gain" id="wiGain"></div>
      </div>
    </div>
    <div class="table-wrap">
      <table id="wiTable">
        <thead><tr><th>Kỹ năng bổ sung</th><th>Lợi ích (marginal gain)</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </section>

  <p class="note">File tự chứa: dữ liệu JSON và biểu đồ Chart.js được nhúng trong trang; mở bằng trình duyệt là đủ, không cần server. Nhóm nghề: màu là slot 1–4 của bảng danh mục (Data &amp; AI, Infrastructure &amp; Security, QA &amp; Business, Software Engineering).</p>
</div>

<script>
(function(){{
"use strict";
var T1 = {j(t1)}, T2 = {j(t2)}, T3 = {j(t3)};
var role = T2.role, w = T3.result;
var demoUser = T1.demo_user_skills || T2.role.user_skills || [];
var demoRole = T1.demo_target_role || role.target;
var FAMILIES = T1.overview.families;
var USER_FAMS = T1.user_families.families;
var FAM_COLORS = getComputedStyle(document.documentElement).getPropertyValue('--f1').trim() || '#257de0';
var COLORS = [getCSS('--f1','#257de0'), getCSS('--f2','#f47230'), getCSS('--f3','#00b894'), getCSS('--f4','#f2a600')];
var INK = getCSS('--ink','#16181d'), MUTED = getCSS('--muted','#6b7280'), LINE = getCSS('--line','#e8eaf0'), BG = getCSS('--card','#ffffff');
var GOOD = getCSS('--good','#0aac23'), WARN = getCSS('--warn','#f18a59'), SERIOUS = getCSS('--serious','#dc3c3d');

function getCSS(v,d){{ var x = getComputedStyle(document.documentElement).getPropertyValue(v).trim(); return x || d; }}
function pct(x){{ return (x*100).toFixed(1) + '%'; }}
function esc(s){{ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}
function labelColor(){{ return INK; }}

Chart.defaults.font.family = getCSS('__f','Inter, -apple-system, Segoe UI, Roboto, sans-serif') || 'Inter, -apple-system, sans-serif';
Chart.defaults.font.size = 12;
Chart.defaults.color = MUTED;
Chart.defaults.borderColor = LINE;

function baseOpts(sortOfFlex){{ return {{
  responsive:true, maintainAspectRatio:false,
  plugins:{{ legend:{{ display:false }},
    tooltip:{{ backgroundColor:'#1c2027', titleColor:'#fff', bodyColor:'#e5e7eb',
      padding:10, cornerRadius:8, displayColors:false,
      callbacks:{{ label: function(c){{ return c.parsed ?? c.label; }} }} }} }},
  scales:{{ x:{{ grid:{{ display:false }} }},
    y:{{ grid:{{ color:LINE, drawBorder:false }} }} }}
}}; }}

// ---------- 1. Family selector & charts ----------
var selectedFam = 0;
function famIndex(name){{ for (var i=0;i<FAMILIES.length;i++) if (FAMILIES[i].family===name) return i; return 0; }}
function renderFamilySelector(){{
  var el = document.getElementById('familySelector'); el.innerHTML = '';
  FAMILIES.forEach(function(f,i){{
    var b = document.createElement('button');
    b.type='button'; b.className='fm-pill'+(i===selectedFam?' active':'');
    b.style.background = i===selectedFam ? COLORS[i%4] : '#fff';
    b.textContent = f.family;
    b.onclick = function(){{ selectedFam=i; renderFamilySelector(); drawFamilyCharts(); }};
    el.appendChild(b);
  }});
}}
function drawFamilyCharts(){{
  var fam = FAMILIES[selectedFam];
  var uf = USER_FAMS.filter(function(x){{return x.family===fam.family;}})[0];
  // Coverage across families (all), highlight selected
  var covLabels = FAMILIES.map(function(x){{return x.family;}});
  var covVals = FAMILIES.map(function(x){{ var u=USER_FAMS.filter(function(y){{return y.family===x.family;}})[0]||{{coverage:0}}; return +(u.coverage*100).toFixed(1); }});
  var covColors = FAMILIES.map(function(_,i){{ return i===selectedFam ? COLORS[i%4] : 'transparent'; }});
  makeChart('famCovChart', {{
    type:'bar',
    data:{{ labels:covLabels, datasets:[{{ data:covVals, backgroundColor: covColors, borderColor:FAMILIES.map(function(_,i){{return i===selectedFam?COLORS[i%4]:LINE;}}), borderWidth:1, borderRadius:6 }}] }},
    options:Object.assign(baseOpts(), {{ scales:{{ y:{{ beginAtZero:true, max:100, ticks:{{ callback:function(v){{return v+'%';}} }}, grid:{{color:LINE}} }}, x:{{ grid:{{display:false}}, ticks:{{ color:function(c){{ return c.index===selectedFam?COLORS[selectedFam%4]:MUTED; }} }} }} }} }})
  }});
  // Top skills for selected family (horizontal bar), sequential shading
  var tops = (fam.top_skills||[]).slice(); var dem = fam.skill_demand || {{}};
  var labels=[], vals=[], alphas=[];
  var items = tops.length ? tops.map(function(t){{return {{name:t.skill, v:t.coverage}};}})
    : Object.keys(dem).map(function(k){{return {{name:k, v:dem[k]}};}}).sort(function(a,b){{return b.v-a.v;}}).slice(0,8);
  items.reverse().forEach(function(it,i){{ labels.push(it.name); vals.push(Math.round(it.v*1000)/10); alphas.push(1 - i*0.09); }});
  document.getElementById('topSkillsCap').textContent = 'Top ' + items.length + ' · trên |J+| của ' + fam.family;
  makeChart('topSkillsChart', {{
    type:'bar',
    data:{{ labels:labels, datasets:[{{ data:vals, backgroundColor:HEXa(COLORS[selectedFam%4], alphas), borderRadius:5 }}] }},
    options:Object.assign(baseOpts(), {{ indexAxis:'y', plugins:{{ legend:{{display:false}}, tooltip:chartPct() }},
      scales:{{ x:{{ beginAtZero:true, ticks:{{callback:function(v){{return v+'%';}}}}, grid:{{color:LINE}} }}, y:{{ grid:{{display:false}} }} }} }})
  }});
}}
function HEXa(hex,a){{ var o=hex.slice(1); if(o.length===3)o=o.split('').map(function(c){{return c+c;}}).join(''); var n=parseInt(o,16); var r=(n>>16)&255,g=(n>>8)&255,b=n&255; return 'rgba('+r+','+g+','+b+','+a+')'; }}
function chartPct(){{ return {{
  backgroundColor:'#1c2027', titleColor:'#fff', bodyColor:'#e5e7eb', padding:10, cornerRadius:8, displayColors:false,
  callbacks:{{ label:function(c){{ var v=c.parsed.y!=null?c.parsed.y:(c.parsed.x!=null?c.parsed.x:c.raw); return (v!=null?v:'')+'%'; }} }}
}}; }}
var _charts = {{}};
function makeChart(id, cfg){{ if(_charts[id]) _charts[id].destroy(); _charts[id] = new Chart(document.getElementById(id), cfg); return _charts[id]; }}

// ---------- 2. Gap chart ----------
function drawGapChart(){{
  var missing = (role.missing_skills||[]).slice(0,10).reverse();
  var labels=[], vals=[], colors=[];
  missing.forEach(function(m){{ labels.push(m.skill); var v=Math.round(m.demand*1000)/10; vals.push(v); colors.push(v>=40?SERIOUS:(v>=25?WARN:GOOD)); }});
  makeChart('gapChart', {{
    type:'bar',
    data:{{ labels:labels, datasets:[{{ data:vals, backgroundColor:colors, borderRadius:5 }}] }},
    options:Object.assign(baseOpts(), {{ indexAxis:'y', plugins:{{ legend:{{display:false}}, tooltip:chartPct() }},
      scales:{{ x:{{ beginAtZero:true, ticks:{{callback:function(v){{return v+'%';}}}}, grid:{{color:LINE}} }}, y:{{grid:{{display:false}}}} }} }})
  }});
  // donut: matched vs missing
  makeChart('matchChart', {{
    type:'doughnut',
    data:{{ labels:['Đã khớp','Còn thiếu'], datasets:[{{ data:[ (role.matched_skills||[]).length, role.missing_skills?role.missing_skills.length:0 ],
      backgroundColor:[GOOD, MUTED], borderColor:BG, borderWidth:3, hoverOffset:6 }}] }},
    options:{{ responsive:true, maintainAspectRatio:false, cutout:'62%',
      plugins:{{ legend:{{ position:'bottom', labels:{{ color:INK, usePointStyle:true, padding:14, boxWidth:8 }} }},
        tooltip:{{ backgroundColor:'#1c2027', titleColor:'#fff', bodyColor:'#e5e7eb' }} }} }}
  }});
}}

// ---------- 3. What-if ----------
var added = (w.skills_to_add||[]).slice(); // currently toggled on
function renderWiToggles(){{
  var el=document.getElementById('wiToggles'); el.innerHTML='';
  (w.per_skill||[]).forEach(function(p){{
    var on = added.indexOf(p.skill)>=0;
    var t=document.createElement('button'); t.type='button'; t.className='tgl'+(on?' on':'');
    var box=document.createElement('span'); box.className='box'; box.textContent= on?'✓':'';
    t.appendChild(box); t.appendChild(document.createTextNode(p.skill));
    t.onclick=function(){{ if(on){{ added.splice(added.indexOf(p.skill),1); }} else {{ added.push(p.skill); }} drawWhatIf(); renderWiToggles(); }};
    el.appendChild(t);
  }});
}}
function drawWhatIf(){{
  var per=w.per_skill||[]; var map={{}}; per.forEach(function(p){{map[p.skill]=p.gain;}});
  var after = w.coverage_before;
  per.forEach(function(p){{ if(added.indexOf(p.skill)>=0) after += p.gain; }});
  after = Math.min(after, 1);
  var gain = after - w.coverage_before;
  document.getElementById('wiFinal').textContent = pct(after);
  document.getElementById('wiFill').style.width = (after*100)+'%';
  document.getElementById('wiGain').innerHTML = added.length
    ? '+' + pct(gain) + ' so với gốc (' + pct(w.coverage_before) + ' → <b>' + pct(after) + '</b>)'
    : 'So với gốc ' + pct(w.coverage_before) + ' · chưa bổ sung gì';
  var labels=['Trước','Sau'], vals=[w.coverage_before*100, after*100];
  makeChart('wiChart', {{
    type:'bar',
    data:{{ labels:labels, datasets:[{{ data:vals, backgroundColor:[MUTED, GOOD], borderRadius:6, maxBarThickness:70 }}] }},
    options:Object.assign(baseOpts(), {{ scales:{{ y:{{ beginAtZero:true, max:100, ticks:{{callback:function(v){{return v+'%';}}}}, grid:{{color:LINE}} }}, x:{{grid:{{display:false}}}} }} }})
  }});
  // body of per-skill table is rebuilt by renderTables; just refresh value
  document.getElementById('wiFinal').dataset.after = after;
}}

// ---------- Tables ----------
function renderTables(){{
  // families table
  var fbody = document.querySelector('#famTable tbody'); fbody.innerHTML='';
  USER_FAMS.forEach(function(uf,i){{
    var fam=FAMILIES[i], tr=document.createElement('tr');
    var status = uf.data_status==='sufficient' ? '<span class="status sufficient">đủ mẫu</span>' : '<span class="status insufficient">thiếu mẫu</span>';
    tr.innerHTML = '<td><span class="bar" style="background:'+COLORS[i%4]+'"></span>'+esc(uf.family)+'</td>'
      +'<td><b>'+pct(uf.coverage)+'</b></td>'
      +'<td>'+uf.n_with_skills.toLocaleString()+'</td>'
      +'<td class="muted">'+uf.n_total.toLocaleString()+'</td>'
      +'<td>'+status+'</td>'
      +'<td class="left muted">'+ (uf.missing_top_skills||[]).slice(0,4).map(esc).join(', ') || '—' +'</td>';
    fbody.appendChild(tr);
  }});
  // gap table
  var gbody = document.querySelector('#gapTable tbody'); gbody.innerHTML='';
  (role.missing_skills||[]).forEach(function(m){{
    var tr=document.createElement('tr');
    tr.innerHTML = '<td class="left"><b>'+esc(m.skill)+'</b></td>'
      +'<td>'+pct(m.demand)+'</td>'
      +'<td>'+ (m.evidence_jd_ids?m.evidence_jd_ids.length:0) +'</td>'
      +'<td class="left muted">'+ (m.evidence_jd_ids||[]).slice(0,2).join(', ') +'…</td>';
    gbody.appendChild(tr);
  }});
  // whatif table
  var wbody = document.querySelector('#wiTable tbody'); wbody.innerHTML='';
  (w.per_skill||[]).forEach(function(p){{
    if(!(p.gain>0)) return;
    var tr=document.createElement('tr');
    tr.innerHTML = '<td class="left"><b>'+esc(p.skill)+'</b></td><td class="good">+'+pct(p.gain)+'</td>';
    wbody.appendChild(tr);
  }});
}}

// ---------- boot ----------
renderFamilySelector(); drawFamilyCharts(); drawGapChart(); renderWiToggles(); drawWhatIf(); renderTables();
}})();
</script>
</body>
</html>
"""
    out = out_dir / "P4_DASHBOARD.html"
    out.write_text(page, encoding="utf-8")
    return out
