"""M05: Market EDA & Skill Demand Knowledge across open role taxonomy."""
from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Compute 95% Wilson score confidence interval for proportion k/n in [0, 100]."""
    if n <= 0:
        return 0.0, 0.0
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)


def compute_eda(
    df: pd.DataFrame,
    skill_meta: dict[str, dict[str, str]],
    *,
    min_jds_for_comparison: int = 30,
) -> dict[str, Any]:
    """Compute open-taxonomy EDA, Wilson CIs, missingness, and normalization impact."""
    total = len(df)
    known_df = df[df["primary_role"] != "unknown"]
    with_skills_df = df[df["extracted_skill_count"] > 0]

    role_counts = df["primary_role"].value_counts().to_dict()
    seniority_counts = df["seniority_norm"].value_counts().to_dict()

    loc_counter: Counter[str] = Counter()
    for locs in df["location_list"]:
        if not locs:
            loc_counter["unknown"] += 1
        else:
            for loc in locs:
                loc_counter[loc] += 1

    # Role distribution with sample sufficiency status
    role_rows = []
    for role, group in df.groupby("primary_role", sort=True):
        n_role = len(group)
        n_pos = int((group["extracted_skill_count"] > 0).sum())
        sufficient = bool(role != "unknown" and n_pos >= min_jds_for_comparison)
        role_rows.append({
            "primary_role": role,
            "role_family": group["role_family"].iloc[0],
            "total_jds": n_role,
            "jds_with_skills": n_pos,
            "missing_skill_jds": n_role - n_pos,
            "missing_skill_pct": round((n_role - n_pos) / n_role * 100.0, 2) if n_role else 0.0,
            "entry_level_jds": int(group["is_entry_level"].sum()),
            "avg_skills_per_jd": round(float(group["extracted_skill_count"].mean()), 2) if n_role else 0.0,
            "data_status": "sufficient" if sufficient else ("unknown_role" if role == "unknown" else "insufficient_data"),
        })
    role_dist_df = pd.DataFrame(role_rows).sort_values("total_jds", ascending=False).reset_index(drop=True)
    sufficient_roles = set(role_dist_df.loc[role_dist_df["data_status"] == "sufficient", "primary_role"])

    # Skill demand per cohort (denominator = |J+| = JDs with >=1 extracted skill)
    coverage_rows: list[dict[str, Any]] = []

    def _add_slice(sub: pd.DataFrame, role_label: str, scope: str, status: str) -> None:
        n_total_sub = len(sub)
        sub_pos = sub[sub["extracted_skill_count"] > 0]
        n_pos_sub = len(sub_pos)
        if n_pos_sub == 0:
            return
        counts: Counter[str] = Counter()
        for skills in sub_pos["skill_list"]:
            counts.update(set(skills))
        for rank, (skill, cnt) in enumerate(counts.most_common(), start=1):
            meta = skill_meta.get(skill, {})
            ci_low, ci_high = wilson_ci(cnt, n_pos_sub)
            coverage_rows.append({
                "primary_role": role_label,
                "scope": scope,
                "data_status": status,
                "role_total_jds": n_total_sub,
                "role_jds_with_skills": n_pos_sub,
                "rank": rank,
                "skill": skill,
                "skill_id": meta.get("skill_id", ""),
                "category": meta.get("category", "unknown"),
                "jd_count": cnt,
                "coverage_pct": round(cnt / n_pos_sub * 100.0, 2),
                "ci_95_low_pct": ci_low,
                "ci_95_high_pct": ci_high,
            })

    _add_slice(df, "ALL_ELIGIBLE", "all", "sufficient" if len(with_skills_df) >= min_jds_for_comparison else "insufficient_data")
    _add_slice(known_df, "ALL_KNOWN_ROLES", "all", "sufficient" if int((known_df["extracted_skill_count"] > 0).sum()) >= min_jds_for_comparison else "insufficient_data")

    for role, group in df.groupby("primary_role", sort=True):
        if role == "unknown":
            continue
        status = "sufficient" if role in sufficient_roles else "insufficient_data"
        _add_slice(group, str(role), "all", status)
        sub_entry = group[group["is_entry_level"]]
        if len(sub_entry) > 0:
            entry_pos = int((sub_entry["extracted_skill_count"] > 0).sum())
            entry_status = "sufficient" if entry_pos >= min_jds_for_comparison else "insufficient_data"
            _add_slice(sub_entry, str(role), "entry_level", entry_status)

    role_skill_df = pd.DataFrame(coverage_rows)

    # Impact of normalization & deduplication (M05 requirement)
    raw_counter: Counter[str] = Counter()
    norm_counter: Counter[str] = Counter()
    for xs in df["csv_skill_list"]:
        raw_counter.update(set(xs))
    for xs in df["skill_list"]:
        norm_counter.update(set(xs))
    raw_top15 = [s for s, _ in raw_counter.most_common(15)]
    norm_top15 = [s for s, _ in norm_counter.most_common(15)]
    normalization_impact = {
        "raw_csv_jds_with_skills": int((df["csv_skill_list"].apply(len) > 0).sum()),
        "normalized_jds_with_skills": int(len(with_skills_df)),
        "raw_unique_skills": len(raw_counter),
        "normalized_unique_skills": len(norm_counter),
        "raw_top15": [{"skill": s, "jd_count": raw_counter[s]} for s in raw_top15],
        "normalized_top15": [{"skill": s, "jd_count": norm_counter[s]} for s in norm_top15],
        "dedup_raw_records_represented": int(df["member_count"].sum()),
        "dedup_curated_groups": total,
    }

    # Evidence-backed insights (>= 3 required by M05)
    insights: list[dict[str, Any]] = []
    if not role_skill_df.empty:
        top_all = role_skill_df[(role_skill_df["primary_role"] == "ALL_ELIGIBLE") & (role_skill_df["scope"] == "all")].head(3)
        if not top_all.empty:
            top_list = [f"{r['skill']} ({r['coverage_pct']}%, n={r['jd_count']}/{r['role_jds_with_skills']})" for _, r in top_all.iterrows()]
            insights.append({
                "id": "insight_overall_top_skills",
                "statement": f"Trên toàn bộ corpus có trích xuất được kỹ năng (|J+|={len(with_skills_df):,}/{total:,}), 3 kỹ năng dẫn đầu là: {', '.join(top_list)}.",
                "evidence_jd_ids": with_skills_df["jd_id"].head(5).tolist(),
                "caveat": "Phản ánh các kỹ năng đã approved trong từ điển; một số kỹ năng trạng thái candidate chưa được tính.",
            })
    unknown_cnt = int((df["primary_role"] == "unknown").sum())
    unknown_sen = int((df["seniority_norm"] == "unknown").sum())
    insights.append({
        "id": "insight_missingness_and_unknowns",
        "statement": f"Tỷ lệ thiếu dữ liệu đáng kể: {unknown_cnt}/{total} JD ({round(unknown_cnt/max(total,1)*100,1)}%) chưa xác định primary_role (`unknown`), {unknown_sen}/{total} JD ({round(unknown_sen/max(total,1)*100,1)}%) không ghi rõ cấp độ (`seniority_norm`), và {total - len(with_skills_df)}/{total} JD không trích xuất được kỹ năng nào.",
        "evidence_jd_ids": df[df["primary_role"] == "unknown"]["jd_id"].head(5).tolist(),
        "caveat": "Không tự suy đoán giá trị thiếu; các phép tính coverage loại JD rỗng kỹ năng khỏi mẫu số |J+|.",
    })
    if len(sufficient_roles) >= 2 and not role_skill_df.empty:
        top_role_lines = []
        sample_ids = []
        for rname in sorted(sufficient_roles)[:4]:
            sub = role_skill_df[(role_skill_df["primary_role"] == rname) & (role_skill_df["scope"] == "all")].head(2)
            if not sub.empty:
                skills_str = " & ".join(f"{r['skill']} ({r['coverage_pct']}%)" for _, r in sub.iterrows())
                top_role_lines.append(f"{rname} (n+={int(sub['role_jds_with_skills'].iloc[0])}): {skills_str}")
                sample_ids.extend(df[(df["primary_role"] == rname) & (df["extracted_skill_count"] > 0)]["jd_id"].head(2).tolist())
        insights.append({
            "id": "insight_role_differentiation",
            "statement": "Nhu cầu kỹ năng phân hóa rõ theo từng nghề đủ mẫu: " + "; ".join(top_role_lines) + ".",
            "evidence_jd_ids": sample_ids[:6],
            "caveat": f"Chỉ so sánh các nhóm nghề có |J+| >= {min_jds_for_comparison}; các nhóm ít mẫu hơn được gắn nhãn insufficient_data.",
        })

    summary = {
        "total_jds": total,
        "known_role_jds": len(known_df),
        "unknown_role_jds": unknown_cnt,
        "jds_with_skills": len(with_skills_df),
        "missing_skill_rate_pct": round((total - len(with_skills_df)) / max(total, 1) * 100.0, 2),
        "avg_skills_per_jd": round(float(df["extracted_skill_count"].mean()), 2) if total else 0.0,
        "min_jds_for_comparison": min_jds_for_comparison,
        "sufficient_roles": sorted(sufficient_roles),
        "insufficient_roles": sorted(
            role_dist_df.loc[role_dist_df["data_status"] == "insufficient_data", "primary_role"].tolist()
        ),
        "role_counts": role_counts,
        "seniority_counts": seniority_counts,
        "location_counts": dict(loc_counter.most_common()),
        "normalization_impact": normalization_impact,
        "insights": insights,
    }
    return {
        "summary": summary,
        "role_dist_df": role_dist_df,
        "role_skill_df": role_skill_df,
    }


def plot_eda(eda_result: dict[str, Any], out_dir: Path) -> list[Path]:
    """Render open-taxonomy EDA charts."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    role_dist = eda_result["role_dist_df"]
    role_skill = eda_result["role_skill_df"]
    summary = eda_result["summary"]
    min_jds = summary["min_jds_for_comparison"]

    # 1. Open taxonomy role distribution
    if not role_dist.empty:
        sub = role_dist[role_dist["primary_role"] != "unknown"].iloc[::-1]
        if not sub.empty:
            fig, ax = plt.subplots(figsize=(10, max(5, 0.35 * len(sub))))
            colors = ["#159f80" if s == "sufficient" else "#e6aa52" for s in sub["data_status"]]
            bars = ax.barh(sub["primary_role"], sub["jds_with_skills"], color=colors)
            ax.bar_label(bars, padding=3, fontsize=8)
            ax.axvline(min_jds, color="#d75e61", linestyle="--", linewidth=1.2, label=f"Ngưỡng đủ mẫu (|J+| ≥ {min_jds})")
            ax.set_xlim(0, max(sub["jds_with_skills"].max() * 1.18, min_jds + 10))
            ax.set_xlabel("Số JD có trích xuất được kỹ năng (|J+|)")
            ax.set_title(f"Phân bố JD theo taxonomy nghề mở (bỏ qua {summary['unknown_role_jds']} JD unknown)")
            ax.legend(loc="lower right")
            fig.tight_layout()
            p1 = out_dir / "eda_role_distribution.png"
            fig.savefig(p1, dpi=160, bbox_inches="tight")
            plt.close(fig)
            saved.append(p1)

    # 2. Top skills for top 6 sufficient roles
    suff_roles = [r for r in role_dist.loc[role_dist["data_status"] == "sufficient", "primary_role"].tolist()][:6]
    if suff_roles and not role_skill.empty:
        nrows = (len(suff_roles) + 1) // 2
        fig, axes = plt.subplots(nrows, 2, figsize=(14, 4.5 * nrows))
        axes_flat = list(axes.flat) if hasattr(axes, "flat") else [axes]
        for ax, role in zip(axes_flat, suff_roles):
            sub = role_skill[(role_skill["primary_role"] == role) & (role_skill["scope"] == "all")].head(10)
            if sub.empty:
                ax.axis("off")
                continue
            sub_rev = sub.iloc[::-1]
            bars = ax.barh(sub_rev["skill"], sub_rev["coverage_pct"], color="#2a7b9b")
            ax.bar_label(bars, fmt="%.1f%%", padding=3, fontsize=8)
            n_pos = int(sub["role_jds_with_skills"].iloc[0])
            ax.set_xlim(0, max(sub["coverage_pct"].max() * 1.24, 10))
            ax.set_xlabel("Tỷ lệ xuất hiện (% trên |J+|)")
            ax.set_title(f"{role} (|J+|={n_pos:,})")
        for ax in axes_flat[len(suff_roles):]:
            ax.axis("off")
        fig.suptitle("Top 10 kỹ năng theo nhóm nghề đủ mẫu", fontsize=14)
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        p2 = out_dir / "eda_top_skills_by_role.png"
        fig.savefig(p2, dpi=160, bbox_inches="tight")
        plt.close(fig)
        saved.append(p2)

    # 3. Location distribution
    loc_counts = summary["location_counts"]
    if loc_counts:
        fig, ax = plt.subplots(figsize=(8, 4.2))
        items = list(loc_counts.items())[::-1]
        bars = ax.barh([k for k, _ in items], [v for _, v in items], color="#6a8e75")
        ax.bar_label(bars, padding=4)
        ax.set_xlim(0, max(v for _, v in items) * 1.15)
        ax.set_xlabel("Số lượt nhắc địa điểm")
        ax.set_title("Phân bố địa điểm trên toàn bộ JD eligible")
        fig.tight_layout()
        p3 = out_dir / "eda_location_distribution.png"
        fig.savefig(p3, dpi=160, bbox_inches="tight")
        plt.close(fig)
        saved.append(p3)

    return saved
