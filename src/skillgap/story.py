"""Data story (Person 4 · M12) — what the corpus says, and what it cannot say.

Pure, read-only aggregations over the same ``SkillGapContext.df`` the dashboard uses,
organised as six findings, each with the numbers behind it and a one-line takeaway
computed from those numbers (never hard-coded, so it stays true when the corpus is
refreshed):

1. ``source_bias``     — role mix per source, and how the role ranking moves when
                          the largest single-domain source is left out;
2. ``funnel``          — how many JDs survive each usability filter, down to the
                          entry-level JDs a student actually cares about;
3. ``completeness``    — which fields are missing (dates, seniority, links…);
4. ``core_vs_niche``   — skills demanded across most roles vs. skills that mark
                          one role (lift = role demand / overall demand);
5. ``diminishing``     — marginal held-out coverage per learning hour (from the
                          H3 artifact, if present);
6. ``metric_caveat``   — coverage gain vs. how many skills a role's JDs list: roles
                          the dictionary barely covers look deceptively "easy";
7. ``skill_pairs``     — a presentational preview of co-mentioned skill pairs
                          (support / confidence / lift). The research artifact for
                          association rules belongs to Người 2; this is a demo view.

Nothing is written; every block carries its sample basis ``n``.
"""
from __future__ import annotations

import json
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any

import pandas as pd

from .context import SkillGapContext

_ROOT = Path(__file__).resolve().parents[2]
H3_PATH = _ROOT / "reports/evaluation/h3_results.json"

SOURCE_LABELS = {
    "it_job_posting": "IT Job Posting (GitHub)",
    "data_job_analysis": "Data Job Analysis · dataset ngành Data",
    "dpl_evaluation": "DPL evaluation",
    "topcv": "TopCV (crawl)",
    "itviec": "ITviec (crawl)",
    "tinix": "Tinix · Hugging Face",
    "vietjobs": "VietJobs · VinUni",
}
ENTRY = {"intern", "fresher", "junior"}


def _vn(n: int) -> str:
    """Vietnamese thousands separator: 4467 -> '4.467'."""
    return f"{int(n):,}".replace(",", ".")


def _vf(x: float, d: int = 2) -> str:
    """Vietnamese decimal: 0.67 -> '0,67'."""
    return f"{x:.{d}f}".replace(".", ",")


def _r(x: float, k: int = 4) -> float:
    return round(float(x), k)


# --------------------------------------------------------------------------- #
# 1. Source bias
# --------------------------------------------------------------------------- #
def source_bias(df: pd.DataFrame, *, top_roles: int = 10) -> dict[str, Any]:
    known = df[df["primary_role"] != "unknown"]
    sources = known["source_id"].value_counts()
    dominant = str(sources.index[0]) if len(sources) else None

    counts_all = known["primary_role"].value_counts()
    roles = counts_all.head(top_roles).index.tolist()
    by_source = (
        known[known["primary_role"].isin(roles)]
        .groupby(["primary_role", "source_id"]).size().unstack(fill_value=0)
    )
    rows = []
    for role in roles:
        parts = by_source.loc[role].to_dict() if role in by_source.index else {}
        rows.append({"role": role, "total": int(counts_all[role]),
                     "by_source": {k: int(v) for k, v in parts.items() if v}})

    def ranking(frame: pd.DataFrame) -> dict[str, int]:
        vc = frame["primary_role"].value_counts()
        return {r: i + 1 for i, r in enumerate(vc.index)}

    rank_all = ranking(known)
    without = known[known["source_id"] != dominant] if dominant else known
    rank_wo = ranking(without)
    counts_wo = without["primary_role"].value_counts()
    shift = [{
        "role": r,
        "rank_all": rank_all.get(r),
        "rank_without": rank_wo.get(r),
        "n_all": int(counts_all.get(r, 0)),
        "n_without": int(counts_wo.get(r, 0)),
        "share_from_dominant": _r(1 - counts_wo.get(r, 0) / counts_all[r]) if counts_all.get(r) else 0.0,
    } for r in counts_all.head(top_roles).index]

    top_all = counts_all.index[0] if len(counts_all) else None
    top_wo = counts_wo.index[0] if len(counts_wo) else None
    dom_share = sources.iloc[0] / sources.sum() if len(sources) else 0
    if top_all and top_wo and top_all != top_wo:
        takeaway = (f"{dom_share:.0%} JD có nghề rõ đến từ một nguồn duy nhất: {SOURCE_LABELS.get(dominant, dominant)}. "
                    f"Bỏ nguồn này, nghề nhiều tin nhất đổi từ {top_all} sang {top_wo}: thứ hạng nghề phản ánh "
                    "cách lấy mẫu nhiều hơn là thị trường.")
    else:
        takeaway = (f"{dom_share:.0%} JD có nghề rõ đến từ {SOURCE_LABELS.get(dominant, dominant)}; "
                    f"{top_all} vẫn dẫn đầu khi bỏ nguồn này.")
    return {
        "n": int(len(known)),
        "sources": [{"source_id": s, "label": SOURCE_LABELS.get(s, s), "n": int(c)} for s, c in sources.items()],
        "dominant_source": dominant,
        "roles": rows,
        "rank_shift": shift,
        "takeaway": takeaway,
    }


# --------------------------------------------------------------------------- #
# 2. Funnel and 3. completeness
# --------------------------------------------------------------------------- #
def funnel(df: pd.DataFrame) -> dict[str, Any]:
    has_sk = df["extracted_skill_count"] > 0
    known = df["primary_role"] != "unknown"
    entry = df["seniority_norm"].isin(ENTRY)
    steps = [
        ("JD hợp lệ (IT, Việt Nam)", len(df)),
        ("Trích được ≥1 kỹ năng", int(has_sk.sum())),
        ("… và có nghề rõ ràng", int((has_sk & known).sum())),
        ("… và ghi rõ cấp intern/fresher/junior", int((has_sk & known & entry).sum())),
    ]
    last = steps[-1][1]
    return {
        "n": int(len(df)),
        "steps": [{"label": l, "n": int(v), "share": _r(v / max(len(df), 1))} for l, v in steps],
        "takeaway": (f"Từ {_vn(len(df))} JD hợp lệ chỉ còn {_vn(last)} JD ({last / max(len(df), 1):.0%}) vừa có kỹ năng, "
                     "vừa có nghề, vừa ghi rõ là vị trí cho người mới — lượng bằng chứng thật sự dành cho sinh viên "
                     "nhỏ hơn nhiều so với con số tổng."),
    }


def _present(series: pd.Series, unknown_values: tuple = ("", "unknown", "[]", "nan")) -> float:
    s = series.dropna().astype(str).str.strip()
    return float((~s.isin(unknown_values)).sum()) / max(len(series), 1)


def completeness(df: pd.DataFrame) -> dict[str, Any]:
    fields = [
        ("posted_at", "Ngày đăng tin", "Không thể nói về xu hướng theo thời gian"),
        ("seniority_norm", "Cấp độ (intern … senior)", "Khó lọc riêng vị trí cho người mới"),
        ("source_url", "Link tin gốc", "Một phần bằng chứng không bấm mở được"),
        ("company", "Tên công ty", "Không trả lời được 'công ty nào đang tuyển'"),
        ("primary_role", "Nghề chính", "JD unknown không tham gia so sánh nghề"),
        ("location_norm", "Địa điểm", "Phần lớn đã biết; còn lại giữ unknown, không đoán"),
    ]
    rows = []
    for col, label, impact in fields:
        if col not in df.columns:
            share = 0.0
        elif col == "location_norm":
            share = float(df["location_list"].apply(lambda xs: bool([x for x in (xs or []) if x != "unknown"])).mean())
        else:
            share = _present(df[col])
        rows.append({"field": col, "label": label, "present": _r(share), "impact": impact})
    rows.sort(key=lambda r: r["present"])
    worst = rows[0]
    return {
        "n": int(len(df)),
        "fields": rows,
        "has_salary": "salary" in df.columns,
        "takeaway": ((f"Không JD nào có '{worst['label']}'" if worst["present"] == 0 else
                      f"'{worst['label']}' chỉ có ở {worst['present']:.0%} JD")
                     + (" và bộ dữ liệu không có lương" if "salary" not in df.columns else "") + " — "
                     "hai câu hỏi sinh viên quan tâm nhất (lương, tin còn mới không) hiện chưa trả lời được."),
    }


# --------------------------------------------------------------------------- #
# 4. Core vs niche skills
# --------------------------------------------------------------------------- #
def core_vs_niche(df: pd.DataFrame, *, min_jds: int = 30, core_threshold: float = 0.15,
                  min_role_count: int = 10) -> dict[str, Any]:
    pos = df[(df["primary_role"] != "unknown") & (df["extracted_skill_count"] > 0)]
    overall = Counter()
    for xs in pos["skill_list"]:
        overall.update(set(xs))
    n_all = len(pos)
    overall_share = {s: c / n_all for s, c in overall.items()} if n_all else {}

    roles = [r for r, n in pos["primary_role"].value_counts().items() if n >= min_jds]
    role_demand: dict[str, dict[str, float]] = {}
    role_counts: dict[str, Counter] = {}
    for r in roles:
        sub = pos[pos["primary_role"] == r]
        c = Counter()
        for xs in sub["skill_list"]:
            c.update(set(xs))
        role_counts[r] = c
        role_demand[r] = {s: v / len(sub) for s, v in c.items()}

    core = []
    for s in overall:
        in_roles = [r for r in roles if role_demand[r].get(s, 0) >= core_threshold]
        if len(in_roles) >= 2:
            core.append({"skill": s, "n_roles": len(in_roles), "overall_share": _r(overall_share[s])})
    core.sort(key=lambda x: (-x["n_roles"], -x["overall_share"], x["skill"]))

    niche = []
    for r in roles:
        cand = [
            {"skill": s, "demand": _r(d), "lift": round(d / overall_share[s], 2), "jd_count": int(role_counts[r][s])}
            for s, d in role_demand[r].items()
            if role_counts[r][s] >= min_role_count and d >= 0.10 and d / overall_share[s] >= 1.5
        ]
        cand.sort(key=lambda x: (-x["lift"], -x["demand"]))
        niche.append({"role": r, "n": int((pos["primary_role"] == r).sum()), "skills": cand[:3]})
    niche.sort(key=lambda x: -x["n"])

    top_core = [c["skill"] for c in core[:4]]
    return {
        "n": int(n_all),
        "n_roles": len(roles),
        "core_threshold": core_threshold,
        "core": core[:12],
        "niche": niche,
        "takeaway": (f"{', '.join(top_core)} được ≥{core_threshold:.0%} JD của nhiều nghề cùng yêu cầu — học trước, "
                     "dùng được ở hầu hết lựa chọn. Kỹ năng 'đặc trưng' (lift cao) mới là thứ phân biệt nghề này với nghề khác."),
    }


# --------------------------------------------------------------------------- #
# 5. Diminishing returns and 6. metric caveat (both read the H3 artifact)
# --------------------------------------------------------------------------- #
def _load_h3(path: Path = H3_PATH) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def diminishing(h3: dict[str, Any] | None) -> dict[str, Any]:
    if not h3 or not h3.get("by_budget"):
        return {"available": False, "takeaway": "Chưa có kết quả H3 (chạy `make h3`)."}
    pts = [(0, 0.0)] + [(r["budget"], r["methods"]["exact"]["mean_heldout_gain"]) for r in h3["by_budget"]]
    segs = []
    for (b0, g0), (b1, g1) in zip(pts, pts[1:]):
        segs.append({"from": b0, "to": b1, "gain": _r(g1 - g0), "per_hour": _r((g1 - g0) / (b1 - b0), 5),
                     "cumulative": _r(g1)})
    peak = max(segs, key=lambda x: x["per_hour"])
    last = segs[-1]
    ratio = peak["per_hour"] / last["per_hour"] if last["per_hour"] > 0 else None
    note = ""
    if segs[0] is not peak:
        note = (f" Khoảng 0–{segs[0]['to']} giờ thấp hơn vì nhiều kỹ năng đáng học cần hơn {segs[0]['to']} giờ "
                "nên chưa học trọn được.")
    takeaway = (f"Mỗi giờ học đem lại nhiều coverage nhất ở khoảng {peak['from']}–{peak['to']} giờ "
                f"({_vf(peak['per_hour'] * 100)} điểm %/giờ); đến {last['from']}–{last['to']} giờ chỉ còn "
                f"{_vf(last['per_hour'] * 100)}" + (f" (giảm ~{ratio:.0f} lần)" if ratio and ratio >= 1.5 else "") +
                "." + note + " Sau vài chục giờ, nên chuyển sang kỹ năng đặc trưng hoặc làm dự án.")
    return {
        "available": True,
        "n_profiles": h3.get("n_profiles"),
        "n_roles": h3.get("n_roles"),
        "segments": segs,
        "peak": {"from": peak["from"], "to": peak["to"]},
        "takeaway": takeaway,
    }


def metric_caveat(df: pd.DataFrame, h3: dict[str, Any] | None) -> dict[str, Any]:
    pos = df[(df["primary_role"] != "unknown") & (df["extracted_skill_count"] > 0)]
    avg = pos.groupby("primary_role")["extracted_skill_count"].agg(["mean", "size"])
    gain = {r["role"]: r["exact"] for r in (h3 or {}).get("per_role_budget_24", [])}
    pts = [{"role": r, "avg_skills": _r(avg.loc[r, "mean"], 2), "n": int(avg.loc[r, "size"]),
            "gain_24h": gain.get(r)} for r in avg.index if r in gain]
    pts.sort(key=lambda p: p["avg_skills"])
    corr = None
    if len(pts) >= 4:
        s = pd.DataFrame(pts)
        # Spearman = Pearson on ranks (no scipy dependency)
        corr = round(float(s["avg_skills"].rank().corr(s["gain_24h"].rank())), 2)
    if not pts:
        return {"available": False, "points": [], "takeaway": "Chưa có kết quả H3 theo role."}
    lo, hi = pts[0], pts[-1]
    return {
        "available": True,
        "points": pts,
        "spearman": corr,
        "takeaway": (f"{lo['role']} chỉ có trung bình {_vf(lo['avg_skills'], 1)} kỹ năng/JD nên 24 giờ học đã 'phủ' "
                     f"+{lo['gain_24h'] * 100:.0f}%; {hi['role']} có {_vf(hi['avg_skills'], 1)} kỹ năng/JD nên chỉ "
                     f"+{hi['gain_24h'] * 100:.0f}%" + (f" (Spearman ρ = {_vf(corr)})" if corr is not None else "") +
                     ". Coverage cao có thể chỉ vì từ điển nhận ra ít kỹ năng của nghề đó, không phải nghề 'dễ vào'."),
    }


# --------------------------------------------------------------------------- #
# 7. Skill pairs (presentational preview)
# --------------------------------------------------------------------------- #
def skill_pairs(df: pd.DataFrame, *, min_support_count: int = 40, top: int = 12) -> dict[str, Any]:
    pos = df[df["extracted_skill_count"] > 0]
    n = len(pos)
    single: Counter = Counter()
    pair: Counter = Counter()
    for xs in pos["skill_list"]:
        s = sorted(set(xs))
        single.update(s)
        pair.update(combinations(s, 2))
    rows = []
    for (a, b), c in pair.items():
        if c < min_support_count:
            continue
        lift = (c / n) / ((single[a] / n) * (single[b] / n))
        # direction: the rarer skill predicts the more common one
        x, y = (a, b) if single[a] <= single[b] else (b, a)
        rows.append({"a": x, "b": y, "count": int(c), "support": _r(c / n), "confidence": _r(c / single[x]),
                     "lift": round(lift, 2)})
    rows.sort(key=lambda r: (-r["lift"], -r["count"]))
    rows = rows[:top]
    for r in rows:
        ex = pos[pos["skill_list"].apply(lambda xs, a=r["a"], b=r["b"]: a in xs and b in xs)].head(1)
        r["example"] = None if ex.empty else {
            "title": None if pd.isna(ex["title"].iloc[0]) else str(ex["title"].iloc[0]),
            "source_url": None if pd.isna(ex["source_url"].iloc[0]) else str(ex["source_url"].iloc[0]),
        }
    best = rows[0] if rows else None
    return {
        "n": int(n),
        "min_support_count": min_support_count,
        "pairs": rows,
        "takeaway": (f"{best['confidence']:.0%} JD nhắc {best['a']} cũng nhắc {best['b']} "
                     f"(lift {_vf(best['lift'])}): nên học theo cụm. Đây là đồng xuất hiện, không phải quan hệ tiên quyết."
                     if best else "Chưa đủ cặp kỹ năng vượt ngưỡng."),
    }


# --------------------------------------------------------------------------- #
def build_story(ctx: SkillGapContext, *, h3_path: Path = H3_PATH) -> dict[str, Any]:
    df = ctx.df
    # tolerate corpora without provenance columns (e.g. toy test sets)
    missing = [c for c in ("source_id", "title", "source_url", "company", "posted_at") if c not in df.columns]
    if missing:
        df = df.copy()
        for c in missing:
            df[c] = "unknown" if c == "source_id" else None
    h3 = _load_h3(h3_path)
    return {
        "corpus": {"n_eligible": int(len(df)), "dictionary_version": ctx.meta.get("dictionary_version"),
                   "taxonomy_version": ctx.meta.get("taxonomy_version"), "min_jds": ctx.min_jds},
        "source_bias": source_bias(df),
        "funnel": funnel(df),
        "completeness": completeness(df),
        "core_vs_niche": core_vs_niche(df, min_jds=ctx.min_jds),
        "diminishing": diminishing(h3),
        "metric_caveat": metric_caveat(df, h3),
        "skill_pairs": skill_pairs(df),
    }
