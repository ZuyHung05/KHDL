"""EDA for IT job roles, seniority, locations, and skill demand coverage."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd


def compute_eda(df: pd.DataFrame, skill_meta: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Compute role, seniority, location distributions and skill coverage per role."""
    total = len(df)
    role_counts = df["primary_role"].value_counts().to_dict()
    seniority_counts = df["seniority_norm"].value_counts().to_dict()
    entry_count = int(df["is_entry_level"].sum())

    loc_counter: Counter[str] = Counter()
    for locs in df["location_list"]:
        if not locs:
            loc_counter["unknown"] += 1
        else:
            for loc in locs:
                loc_counter[loc] += 1

    # Role x Seniority breakdown
    role_sen_rows = []
    for role, group in df.groupby("primary_role", sort=True):
        sen = group["seniority_norm"].value_counts().to_dict()
        role_sen_rows.append({
            "primary_role": role,
            "role_display": group["role_display"].iloc[0],
            "total_jds": len(group),
            "jds_with_skills": int((group["extracted_skill_count"] > 0).sum()),
            "entry_level_jds": int(group["is_entry_level"].sum()),
            "avg_skills_per_jd": round(float(group["extracted_skill_count"].mean()), 2) if len(group) else 0.0,
            "seniority_breakdown": sen,
        })
    role_dist_df = pd.DataFrame(role_sen_rows).sort_values("total_jds", ascending=False).reset_index(drop=True)

    # Skill coverage per role (both all seniorities and entry-level slice)
    coverage_rows: list[dict[str, Any]] = []

    def _add_slice(sub: pd.DataFrame, role_label: str, scope: str) -> None:
        n_jds = len(sub)
        if n_jds == 0:
            return
        counts: Counter[str] = Counter()
        for skills in sub["skill_list"]:
            counts.update(set(skills))
        for rank, (skill, cnt) in enumerate(counts.most_common(), start=1):
            meta = skill_meta.get(skill, {})
            coverage_rows.append({
                "primary_role": role_label,
                "scope": scope,
                "role_jd_count": n_jds,
                "rank": rank,
                "skill": skill,
                "skill_id": meta.get("skill_id", ""),
                "category": meta.get("category", "unknown"),
                "jd_count": cnt,
                "coverage_pct": round(cnt / n_jds * 100.0, 2),
            })

    _add_slice(df, "ALL_TARGET_ROLES", "all")
    entry_df = df[df["is_entry_level"]]
    if len(entry_df) > 0:
        _add_slice(entry_df, "ALL_TARGET_ROLES", "entry_level")

    for role, group in df.groupby("primary_role", sort=True):
        _add_slice(group, role, "all")
        sub_entry = group[group["is_entry_level"]]
        if len(sub_entry) > 0:
            _add_slice(sub_entry, role, "entry_level")

    role_skill_df = pd.DataFrame(coverage_rows)

    summary = {
        "total_jds": total,
        "jds_with_skills": int((df["extracted_skill_count"] > 0).sum()),
        "avg_skills_per_jd": round(float(df["extracted_skill_count"].mean()), 2) if total else 0.0,
        "entry_level_jds": entry_count,
        "role_counts": role_counts,
        "seniority_counts": seniority_counts,
        "location_counts": dict(loc_counter.most_common()),
        "unique_skills_observed": int(role_skill_df["skill"].nunique()) if not role_skill_df.empty else 0,
    }
    return {
        "summary": summary,
        "role_dist_df": role_dist_df,
        "role_skill_df": role_skill_df,
    }


def plot_eda(eda_result: dict[str, Any], out_dir: Path) -> list[Path]:
    """Render EDA figures to PNG files."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    role_dist = eda_result["role_dist_df"]
    role_skill = eda_result["role_skill_df"]
    loc_counts = eda_result["summary"]["location_counts"]

    # 1. Role distribution (entry-level vs other/unknown)
    if not role_dist.empty:
        fig, ax = plt.subplots(figsize=(9, 4.8))
        labels = role_dist["role_display"].tolist()[::-1]
        entry = role_dist["entry_level_jds"].tolist()[::-1]
        other = (role_dist["total_jds"] - role_dist["entry_level_jds"]).tolist()[::-1]
        ax.barh(labels, entry, color="#159f80", label="Intern / Fresher / Junior")
        bars = ax.barh(labels, other, left=entry, color="#597ca6", label="Mid / Senior / Chưa rõ cấp độ")
        for i, total_val in enumerate(role_dist["total_jds"].tolist()[::-1]):
            ax.text(total_val + max(role_dist["total_jds"]) * 0.015, i, f"{total_val:,}", va="center")
        ax.set_xlim(0, max(role_dist["total_jds"]) * 1.15)
        ax.set_xlabel("Số lượng JD")
        ax.set_title("Phân bố JD theo 4 nhóm nghề trọng tâm")
        ax.legend(loc="lower right")
        fig.tight_layout()
        p1 = out_dir / "eda_role_distribution.png"
        fig.savefig(p1, dpi=160, bbox_inches="tight")
        plt.close(fig)
        saved.append(p1)

    # 2. Top 12 skills by role
    roles = [r for r in role_dist["primary_role"].tolist() if not role_skill.empty]
    if roles:
        n_roles = len(roles)
        ncols = 2
        nrows = (n_roles + 1) // 2
        fig, axes = plt.subplots(nrows, ncols, figsize=(14, 5 * nrows))
        axes_flat = list(axes.flat) if hasattr(axes, "flat") else [axes]
        for ax, role in zip(axes_flat, roles):
            sub = role_skill[(role_skill["primary_role"] == role) & (role_skill["scope"] == "all")].head(12)
            if sub.empty:
                ax.axis("off")
                continue
            sub_rev = sub.iloc[::-1]
            bars = ax.barh(sub_rev["skill"], sub_rev["coverage_pct"], color="#2a7b9b")
            ax.bar_label(bars, fmt="%.1f%%", padding=3, fontsize=8)
            n_jds = int(sub["role_jd_count"].iloc[0])
            ax.set_xlim(0, max(sub["coverage_pct"].max() * 1.22, 10))
            ax.set_xlabel("Tỷ lệ xuất hiện trong JD (%)")
            ax.set_title(f"{role} (n={n_jds:,})")
        for ax in axes_flat[len(roles):]:
            ax.axis("off")
        fig.suptitle("Top kỹ năng được yêu cầu nhiều nhất theo từng nhóm nghề", fontsize=14)
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        p2 = out_dir / "eda_top_skills_by_role.png"
        fig.savefig(p2, dpi=160, bbox_inches="tight")
        plt.close(fig)
        saved.append(p2)

    # 3. Location distribution
    if loc_counts:
        fig, ax = plt.subplots(figsize=(8, 4.2))
        items = list(loc_counts.items())[::-1]
        bars = ax.barh([k for k, _ in items], [v for _, v in items], color="#6a8e75")
        ax.bar_label(bars, padding=4)
        ax.set_xlim(0, max(v for _, v in items) * 1.15)
        ax.set_xlabel("Số lượt nhắc địa điểm trong JD")
        ax.set_title("Phân bố địa điểm tuyển dụng (4 nhóm nghề)")
        fig.tight_layout()
        p3 = out_dir / "eda_location_distribution.png"
        fig.savefig(p3, dpi=160, bbox_inches="tight")
        plt.close(fig)
        saved.append(p3)

    return saved
