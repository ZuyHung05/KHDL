"""Person 4 — Research/Analyst view (read-only presentation layer).

This module powers the *analyst / teacher* view (``/research``). It does not recompute
any of the team's research artifacts — per the module-ownership rule only Người 2 is
authorized to derive EDA / association rules / the skill graph, and Người 1 / Người 3
own H1 / H3. So this layer is split into two kinds of data:

* ``explorer`` — a *presentational* aggregation over the shared ``SkillGapContext.df``
  (filters by family / role / location / seniority). It feeds off the exact same
  cleaned corpus the Task 1-3 API uses, so it exposes market numbers, not research.
* ``mining`` / ``pending`` — loads the artifacts the other members drop into
  ``reports/mining`` and ``reports/evaluation``. When a file is present it is served
  as-is; when absent the FE shows an honest "chưa có dữ liệu từ module Người X" slot
  so a section lights up the moment the artifact is produced — never fabricated.

No data is written. All reads are cached per-load.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from .context import SkillGapContext

# Expected artifact filenames (owner -> file path, all read-only).
_REPORTS_ROOT = None  # resolved lazily against the repo root

MINING_ARTIFACTS: dict[str, Any] = {
    "role_profiles": {"owner": "Người 2", "desc": "Top kỹ năng & mức cầu theo vai trò (TF-IDF)."},
    "h2": {"owner": "Người 2", "desc": "Thực nghiệm H2 · role matching (NDCG/Recall)."},
    "eda": {"owner": "Người 2", "desc": "EDA · phân bố JD, độ bao phủ kỹ năng."},
}
PENDING_SLOTS: dict[str, Any] = {
    "h1": {
        "owner": "Người 1",
        "file": "h1_results.json",
        "dir": "mining",
        "title": "H1 · Context + chuẩn hoá có trích xuất kỹ năng tốt hơn keyword baseline? (F1)",
    },
    "association": {
        "owner": "Người 2",
        "file": "association_rules.json",
        "dir": "mining",
        "title": "Association rules · kỹ năng xuất hiện cùng nhau (support/confidence/lift)",
    },
    "skill_graph": {
        "owner": "Người 2",
        "file": "skill_graph.json",
        "dir": "mining",
        "title": "Skill co-occurrence graph · communities / PageRank",
    },
    "h3": {
        "owner": "Người 3 / Người 4",
        "file": "h3_results.json",
        "dir": "evaluation",
        "title": "H3 · Chọn kỹ năng theo ngân sách giờ có hơn chọn theo tần suất? (held-out coverage gain)",
    },
}


def _reports_root() -> Path:
    global _REPORTS_ROOT
    if _REPORTS_ROOT is None:
        # src/skillgap/research.py -> repo root
        _REPORTS_ROOT = Path(__file__).resolve().parents[2] / "reports"
    return _REPORTS_ROOT


# --------------------------------------------------------------------------- #
# Miner helpers
# --------------------------------------------------------------------------- #
def _read_json(path: Path) -> Any | None:
    try:
        data = path.read_text(encoding="utf-8")
    except OSError:
        return None
    import json

    try:
        return json.loads(data)
    except ValueError:
        return None


def _pick_facets(a: Any, keys: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in keys:
        if k in a:
            out[k] = a[k]
    return out


# --------------------------------------------------------------------------- #
# Provenance — dataset/dictionary quality + role-evaluation audit
# --------------------------------------------------------------------------- #
def build_provenance(ctx: SkillGapContext) -> dict[str, Any]:
    m03 = _read_json(_reports_root() / "mining" / "m03_role_evaluation.json") or {}
    return {
        "dataset": {
            "total_eligible_jds": ctx.meta.get("total_eligible_jds"),
            "jds_with_skills": ctx.meta.get("jds_with_skills"),
            "min_jds": ctx.min_jds,
            "dictionary_version": ctx.meta.get("dictionary_version"),
            "taxonomy_version": ctx.meta.get("taxonomy_version"),
            "dataset_path": str(ctx.dataset_path),
        },
        "role_audit": _pick_facets(
            m03,
            [
                "total_jds",
                "catalog_roles_count",
                "observed_roles_count",
                "unknown_role_jds",
                "unknown_role_pct",
                "confidence_distribution",
            ],
        ),
    }


# --------------------------------------------------------------------------- #
# Explorer — live, presentational aggregation over the shared corpus
# --------------------------------------------------------------------------- #
# `location_norm` is stored as a JSON list of city codes (e.g. ["da_nang","ha_noi"]).
# Map codes to readable labels for facets + filter via set-membership, not exact eq.
CITY_LABELS = {
    "ha_noi": "Hà Nội",
    "ho_chi_minh": "TP. Hồ Chí Minh",
    "da_nang": "Đà Nẵng",
    "unknown": "Không xác định",
}


def _label(code: str) -> str:
    return CITY_LABELS.get(code, code.replace("_", " ").title())


def explorer_facets(df: pd.DataFrame) -> dict[str, Any]:
    """Distinct values per filter dimension, so the FE can populate dropdowns."""
    fam = df["role_family"].dropna().astype(str)
    sen = df["seniority_norm"].dropna().astype(str)
    role = df[df["primary_role"] != "unknown"]["primary_role"].dropna().astype(str)

    loc_counter: Counter[str] = Counter()
    for lst in df["location_list"]:
        for c in set(lst or []):
            loc_counter[c] += 1
    location_codes = sorted(loc_counter)

    return {
        "family": sorted(fam.unique().tolist()),
        "location": [_label(c) for c in location_codes],
        "location_codes": location_codes,
        "seniority": sorted(sen.unique().tolist()),
        "role": sorted(role.unique().tolist()),
        "family_counts": fam.value_counts().to_dict(),
        "location_counts": {_label(c): v for c, v in loc_counter.most_common(20)},
        "seniority_counts": sen.value_counts().to_dict(),
    }


def build_explorer(
    ctx: SkillGapContext,
    *,
    family: str | None,
    role: str | None,
    location: str | None,
    seniority: str | None,
    top_n: int = 15,
) -> dict[str, Any]:
    df = ctx.df

    # reverse the label -> code for the location dimension
    label_to_code = {_label(c): c for c in CITY_LABELS}
    loc_code = None
    if location and location != "":
        loc_code = label_to_code.get(location, location)

    mask = pd.Series(True, index=df.index)
    applied: dict[str, str] = {}
    if family:
        mask &= df["role_family"].astype(str) == family
        applied["role_family"] = family
    if role:
        mask &= df["primary_role"].astype(str) == role
        applied["primary_role"] = role
    if seniority:
        mask &= df["seniority_norm"].astype(str) == seniority
        applied["seniority_norm"] = seniority
    if loc_code:
        # a JD is included if any of its (parsed) cities matches the selected code
        sel = {loc_code}
        mask &= df["location_list"].apply(lambda lst: bool(sel & set(lst or [])))
        applied["location_norm"] = _label(loc_code)

    sub = df[mask]

    pos = sub[sub["extracted_skill_count"] > 0]
    cnt: Counter[str] = Counter()
    for skills in pos["skill_list"]:
        cnt.update(set(skills))

    n_total = int(len(sub))
    n_pos = int(len(pos))
    top_skills = [
        {"skill": s, "jd_count": c, "coverage": round(c / n_pos, 4) if n_pos else 0.0}
        for s, c in cnt.most_common(top_n)
    ]
    return {
        "meta": {
            "n_total": n_total,
            "n_with_skills": n_pos,
            "missing_skill_pct": round((n_total - n_pos) / n_total * 100, 2) if n_total else 100.0,
            "filters_applied": applied,
        },
        "top_skills": top_skills,
    }


# --------------------------------------------------------------------------- #
# Live co-occurrence preview (presentational demo of the skill graph)
# --------------------------------------------------------------------------- #
def build_skill_graph_preview(
    ctx: SkillGapContext,
    *,
    family: str | None = None,
    role: str | None = None,
    min_edges: int = 2,
    top_nodes: int = 40,
    max_edges: int = 200,
) -> dict[str, Any]:
    """Build a co-occurrence graph from the shared corpus for a live demo.

    Presentational only — this is the analyst-view equivalent of the explorer,
    drawn with the same ``skillgraph.js`` renderer the real ``skill_graph.json``
    will use. It is explicitly NOT the research artifact (Người 2 owns that).
    Nodes = frequently co-occurring skills; edge weight = number of JDs that
    mention both; ``hub`` assigns each node to the strongest category family so
    the renderer can color a plausible community hint.
    """
    df = ctx.df
    if family:
        df = df[df["role_family"].astype(str) == family]
    if role:
        df = df[df["primary_role"].astype(str) == role]

    pos = df[df["extracted_skill_count"] > 0]
    jd_sets: list[set[str]] = [set(s) for s in pos["skill_list"]]

    # co-occurrence counts
    pair_counts: Counter[tuple[str, str]] = Counter()
    node_degree: Counter[str] = Counter()
    for s in jd_sets:
        for a in s:
            node_degree[a] += 1
        for a in s:
            for b in s:
                if a < b:
                    pair_counts[(a, b)] += 1
    pair_counts = Counter({k: v for k, v in pair_counts.items() if v >= min_edges})

    # node degree
    deg = node_degree
    # keep nodes by degree, but only ones that appear in at least one kept edge
    involved = {k for (a, b) in pair_counts for k in (a, b)}
    keep = set()
    for name, _ in deg.most_common(top_nodes):
        if name in involved:
            keep.add(name)

    # community hint: home family from Người 2's own role profiles.
    # For each skill, take the role where its TF-IDF is highest, then that role's
    # family. Presentational label-mapping of their artifact — not new analysis.
    fam_of_role: dict[str, str] = {}
    catalog = ctx.taxonomy
    for rname, rmeta in catalog.get("roles_by_name", {}).items():
        fam_of_role[str(rname)] = str(rmeta.get("role_family", "unknown"))
    role_profiles = {}
    _rp = _reports_root() / "mining" / "role_profiles.json"
    if _rp.is_file():
        role_profiles = _read_json(_rp) or {}
    skill_tfidf: dict[str, dict[str, float]] = {}
    for rname, rp in role_profiles.items():
        if not isinstance(rp, dict):
            continue
        for skill, score in (rp.get("skill_tfidf") or {}).items():
            skill_tfidf.setdefault(str(skill), {})[str(rname)] = float(score)

    def home_family(skill: str) -> str:
        best_role = None
        best = -1.0
        for rname, sc in skill_tfidf.get(skill, {}).items():
            if sc > best:
                best, best_role = sc, rname
        if best_role is None:
            return "unknown"
        return fam_of_role.get(best_role, "unknown")

    known_fam = sorted(x for x in catalog["families"].values() if x != "unknown")
    fam_slot = {f: i for i, f in enumerate(known_fam)}
    family_of_skill = {name: home_family(name) for name in keep}
    nodes = [
        {"id": name, "weight": node_degree[name], "community": fam_slot.get(family_of_skill[name], -1)}
        for name in sorted(keep)
    ]

    edges = [
        {"source": a, "target": b, "weight": v}
        for (a, b), v in pair_counts.items()
        if a in keep and b in keep
    ]
    edges.sort(key=lambda e: e["weight"], reverse=True)
    edges = edges[:max_edges]

    communities = [{"id": i, "name": f} for f, i in fam_slot.items()]
    return {"nodes": nodes, "edges": edges, "communities": communities, "preview": True}


# --------------------------------------------------------------------------- #
# Mining artifacts + pending slots
# --------------------------------------------------------------------------- #
def load_mining() -> dict[str, Any]:
    base = _reports_root() / "mining"
    out: dict[str, Any] = {}
    files = {
        "role_profiles": "role_profiles.json",
        "h2": "h2_results.json",
        "eda_summary": "eda_summary.json",
    }
    for key, fname in files.items():
        p = base / fname
        out[key] = {"available": p.exists(), "path": str(p), "data": _read_json(p) if p.exists() else None}

    # pending research slots keyed to files that may not exist yet
    pending = {}
    for key, spec in PENDING_SLOTS.items():
        p = _reports_root() / spec["dir"] / spec["file"]
        pending[key] = {
            "owner": spec["owner"],
            "title": spec["title"],
            "available": p.exists(),
            "expected_file": str(p),
            "data": _read_json(p) if p.exists() else None,
        }
    out["pending"] = pending
    return out
