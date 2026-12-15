"""Market insights (Person 4) — techniques from the IT4930 lectures applied to the shared corpus.

Every function is a pure, read-only aggregation over ``SkillGapContext.df`` (plus the market side
table for salary/year), returns its sample basis ``n`` and a takeaway computed from its own numbers.

=====================  ==========================================  ==========================
Block                  Technique                                   Lecture
=====================  ==========================================  ==========================
``salary_by_role``     median / quartiles, skewness, box plot      L4 (location, skew), L5–6
``skill_trend``        run-sequence over years, normalised share   L4 (run-sequence), L5–6
``source_density``     box plot of skills per JD by source         L4 (box plot, outliers)
``role_heatmap``       role × skill demand matrix                  L5–6 (heatmap)
``jd_clusters``        cosine + truncated SVD + k-means, NMI       L4 (clustering, PCA/SVD)
``bridge_skills``      weighted betweenness centrality (Brandes)   L10–11 (centrality)
``recommend_next``     personalised PageRank on the skill graph    L10–11 (PageRank)
=====================  ==========================================  ==========================

``python -m src.skillgap.insights`` runs the held-out link-prediction experiment for the PageRank
recommender (hide one skill of each held-out JD, recover it from the others) against frequency
baselines, and writes ``reports/evaluation/next_skill_results.json``. Only numpy is used.
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
MARKET_PATH = _ROOT / "datasets/enrichment/market_fields.csv"
NEXT_SKILL_PATH = _ROOT / "reports/evaluation/next_skill_results.json"


def _r(x: float, k: int = 4) -> float:
    return round(float(x), k)


def _vf(x: float, d: int = 1) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def _n(x: int) -> str:
    return f"{int(x):,}".replace(",", ".")


def _known(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["primary_role"] != "unknown"]


def load_market(path: Path = MARKET_PATH) -> pd.DataFrame | None:
    try:
        return pd.read_csv(path)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return None


# --------------------------------------------------------------------------- #
# 1. Salary by role (median, not mean — the distribution is right-skewed)
# --------------------------------------------------------------------------- #
def salary_by_role(df: pd.DataFrame, market: pd.DataFrame | None, *, min_n: int = 30) -> dict[str, Any]:
    if market is None or market.empty:
        return {"available": False, "reason": "Không có bảng lương (datasets/enrichment/market_fields.csv)."}
    m = market[(market["salary_status"] == "parsed") & (market["salary_unit"] == "million_vnd")].copy()
    m["mid"] = m[["salary_min", "salary_max"]].mean(axis=1, skipna=True)
    m = m.dropna(subset=["mid"]).merge(df[["jd_id", "primary_role"]], on="jd_id")
    if m.empty:
        return {"available": False, "reason": "Không có tin nào có lương đọc được."}
    roles = []
    for role, g in _known(m).groupby("primary_role"):
        if len(g) < min_n:
            continue
        q = g["mid"].quantile([0.1, 0.25, 0.5, 0.75, 0.9])
        roles.append({"role": role, "n": int(len(g)), "p10": _r(q[0.1], 1), "q1": _r(q[0.25], 1),
                      "median": _r(q[0.5], 1), "q3": _r(q[0.75], 1), "p90": _r(q[0.9], 1)})
    roles.sort(key=lambda r: r["median"])
    mean, med, skew = float(m["mid"].mean()), float(m["mid"].median()), float(m["mid"].skew())
    lo, hi = roles[0], roles[-1]
    return {
        "available": True, "n": int(len(m)), "unit": "triệu VND/tháng (điểm giữa khoảng lương)",
        "sources": sorted(m["source_id"].astype(str).unique().tolist()),
        "mean": _r(mean, 1), "median": _r(med, 1), "skew": _r(skew, 2), "min_n": min_n, "roles": roles,
        "takeaway": (f"Lương lệch phải (trung bình {_vf(mean)} triệu nhưng trung vị {_vf(med)} triệu, skewness "
                     f"{_vf(skew, 2)}) nên dùng trung vị. Trung vị cao nhất ở {hi['role']} ({_vf(hi['median'])} triệu), "
                     f"thấp nhất ở {lo['role']} ({_vf(lo['median'])} triệu) — chỉ tính tin có ghi lương, chủ yếu từ hai "
                     "bộ công khai, nên đây là mức lương được quảng cáo, không phải lương thực nhận."),
    }


# --------------------------------------------------------------------------- #
# 2. Skill trend by year — share of all skill mentions, because JDs got longer
# --------------------------------------------------------------------------- #
def skill_trend(df: pd.DataFrame, market: pd.DataFrame | None, *, source: str = "tinix", min_year_n: int = 300,
                min_mentions: int = 60, min_end: int = 10, top: int = 5) -> dict[str, Any]:
    if market is None or market.empty:
        return {"available": False, "reason": "Không có năm đăng."}
    y = market[market["source_id"] == source][["jd_id", "posted_year"]].dropna()
    d = df.merge(y, on="jd_id")
    d = d[d["extracted_skill_count"] > 0]
    years = sorted(int(v) for v, n in d["posted_year"].value_counts().items() if n >= min_year_n)
    if len(years) < 3:
        return {"available": False, "reason": "Không đủ năm có dữ liệu."}
    d = d[d["posted_year"].isin(years)]
    per_year = {}
    for yr in years:
        g = d[d["posted_year"] == yr]
        c = Counter(s for xs in g["skill_list"] for s in set(xs))
        per_year[yr] = {"n": int(len(g)), "mentions": int(sum(c.values())), "counts": c}
    total = Counter()
    for v in per_year.values():
        total.update(v["counts"])
    first, last = years[0], years[-1]

    def share(s: str, yr: int) -> float:          # +0.5 smoothing keeps rare-in-one-year skills finite
        v = per_year[yr]
        return (v["counts"].get(s, 0) + 0.5) / v["mentions"]

    def steps(s: str) -> list[int]:                # sign of each year-to-year change in share
        sh = [share(s, yr) for yr in years]
        return [int(np.sign(b - a)) for a, b in zip(sh, sh[1:])]

    need = len(years) - 2                          # consistent in all but at most one step
    ends = lambda s: min(per_year[first]["counts"].get(s, 0), per_year[last]["counts"].get(s, 0))
    cand = [s for s, n in total.items() if n >= min_mentions and ends(s) >= min_end]
    early, late = years[:2], years[-2:]           # pooled ends: one odd year cannot drive the ratio

    def pooled(s: str, yrs: list[int]) -> float:
        return (sum(per_year[y]["counts"].get(s, 0) for y in yrs) + 0.5) / sum(per_year[y]["mentions"] for y in yrs)

    change = {s: math.log(pooled(s, late) / pooled(s, early)) for s in cand}
    rising = sorted((s for s in cand if change[s] > 0 and steps(s).count(1) >= need), key=lambda s: -change[s])[:top]
    falling = sorted((s for s in cand if change[s] < 0 and steps(s).count(-1) >= need), key=lambda s: change[s])[:top]
    emerging = sorted((s for s, n in total.items() if per_year[first]["counts"].get(s, 0) < 5
                       and per_year[last]["counts"].get(s, 0) >= 30), key=lambda s: -per_year[last]["counts"][s])[:top]
    unstable = sorted((s for s in cand if abs(change[s]) > math.log(2) and s not in rising and s not in falling),
                      key=lambda s: -abs(change[s]))[:top]

    def series(s: str) -> dict[str, Any]:
        return {"skill": s, "ratio": _r(math.exp(change[s]), 2),
                "share": [_r(per_year[yr]["counts"].get(s, 0) / per_year[yr]["mentions"]) for yr in years],
                "raw": [_r(per_year[yr]["counts"].get(s, 0) / per_year[yr]["n"]) for yr in years]}

    spj = [per_year[yr]["mentions"] / per_year[yr]["n"] for yr in years]
    if not rising and not falling:
        return {"available": False, "reason": "Không có kỹ năng nào đổi nhất quán qua các năm."}
    moves = []
    if rising:
        r0 = series(rising[0])
        moves.append(f"{r0['skill']} tăng {_vf(r0['ratio'], 1)} lần")
    if falling:
        f0 = series(falling[0])
        moves.append(f"{f0['skill']} chỉ còn {_vf(f0['ratio'], 2)} lần")
    return {
        "available": True, "source": source, "years": years, "n": int(len(d)),
        "jds": [per_year[yr]["n"] for yr in years], "skills_per_jd": [_r(x, 2) for x in spj],
        "rising": [series(s) for s in rising], "falling": [series(s) for s in falling],
        "emerging": [{"skill": s, "counts": [per_year[yr]["counts"].get(s, 0) for yr in years]} for s in emerging],
        "unstable": [series(s) for s in unstable],
        "takeaway": (f"Số kỹ năng mỗi tin tăng từ {_vf(spj[0], 2)} ({first}) lên {_vf(spj[-1], 2)} ({last}), nên tỷ lệ tin "
                     "nhắc gần như kỹ năng nào cũng 'tăng'. Tính theo tỷ trọng trong mọi lần nhắc kỹ năng: "
                     f"{', '.join(moves)} "
                     f"(so {early[0]}–{early[1]} với {late[0]}–{late[1]}). "
                     f"Chỉ giữ kỹ năng đổi cùng chiều qua gần như mọi năm; "
                     + (f"{len(unstable)} kỹ năng đổi mạnh nhưng không đều (như {unstable[0]}) được tách riêng vì có thể "
                        "do cách thu thập từng năm, không phải thị trường. " if unstable else "")
                     + f"Chỉ dùng một nguồn ({source}) để không lẫn thay đổi do trộn nguồn."),
    }


# --------------------------------------------------------------------------- #
# 3. Skills per JD by source (box plot) — where the dictionary under-reads
# --------------------------------------------------------------------------- #
def source_density(df: pd.DataFrame, labels: dict[str, str] | None = None) -> dict[str, Any]:
    labels = labels or {}
    if "source_id" not in df.columns or df.empty:
        return {"available": False, "reason": "Không có cột nguồn."}
    rows = []
    for src, g in df.groupby("source_id"):
        c = g["extracted_skill_count"].astype(float)
        q = c.quantile([0.25, 0.5, 0.75, 0.9])
        rows.append({"source_id": src, "label": labels.get(src, src), "n": int(len(g)), "zero_share": _r((c == 0).mean()),
                     "q1": _r(q[0.25], 1), "median": _r(q[0.5], 1), "q3": _r(q[0.75], 1), "p90": _r(q[0.9], 1),
                     "max": int(c.max())})
    rows.sort(key=lambda r: (r["median"], -r["zero_share"]))
    if len(rows) < 2:
        return {"available": False, "reason": "Chỉ có một nguồn."}
    c = df["extracted_skill_count"].astype(float)
    worst = rows[0]
    return {
        "available": True, "n": int(len(df)), "sources": rows, "skew": _r(c.skew(), 2), "over_30": int((c > 30).sum()),
        "takeaway": (f"{worst['label']}: {worst['zero_share']:.0%} tin không trích được kỹ năng nào (trung vị "
                     f"{_vf(worst['median'], 0)}), trong khi nguồn tốt nhất có trung vị {_vf(rows[-1]['median'], 0)}. "
                     "Chênh lệch này đến từ văn bản (tiếng Việt, đã biến đổi) và độ phủ của từ điển, không phải thị trường — "
                     "đây là gốc của bẫy coverage."),
    }


# --------------------------------------------------------------------------- #
# 4. Role × skill heatmap
# --------------------------------------------------------------------------- #
def role_heatmap(df: pd.DataFrame, *, min_jds: int = 30, top_skills: int = 18) -> dict[str, Any]:
    pos = _known(df[df["extracted_skill_count"] > 0])
    roles = [r for r, n in pos["primary_role"].value_counts().items() if n >= min_jds]
    if not roles:
        return {"available": False, "reason": "Không có nghề đủ mẫu."}
    demand = {}
    for r in roles:
        sub = pos[pos["primary_role"] == r]
        c = Counter(s for xs in sub["skill_list"] for s in set(xs))
        demand[r] = {s: v / len(sub) for s, v in c.items()}
    # skills that matter to some role: rank by max demand across roles
    best = Counter()
    for r in roles:
        for s, v in demand[r].items():
            best[s] = max(best[s], v)
    skills = [s for s, _ in best.most_common(top_skills)]
    matrix = [[_r(demand[r].get(s, 0.0), 3) for s in skills] for r in roles]
    return {"available": True, "n": int(len(pos)), "roles": roles, "skills": skills, "matrix": matrix,
            "takeaway": "Ô đậm cả hàng ngang là kỹ năng nền; ô đậm lẻ loi là kỹ năng đặc trưng của một nghề."}


# --------------------------------------------------------------------------- #
# Skill co-occurrence graph (shared by 5, 6, 7)
# --------------------------------------------------------------------------- #
class SkillGraph:
    """Undirected weighted co-occurrence graph. Edge weight = cosine of the two skills' JD sets
    (co-count / sqrt(n_i n_j)), so ubiquitous skills do not swallow every random walk."""

    def __init__(self, skill_sets: Iterable[Iterable[str]], *, min_skill_jds: int = 20, min_pair: int = 5):
        sets = [set(s) for s in skill_sets if s]
        n = Counter(s for xs in sets for s in xs)
        self.nodes = sorted(s for s, c in n.items() if c >= min_skill_jds)
        self.index = {s: i for i, s in enumerate(self.nodes)}
        self.freq = np.array([n[s] for s in self.nodes], dtype=float)
        pair = Counter()
        for xs in sets:
            ids = sorted(self.index[s] for s in xs if s in self.index)
            pair.update(combinations(ids, 2))
        k = len(self.nodes)
        self.co = np.zeros((k, k))
        for (i, j), c in pair.items():
            if c >= min_pair:
                self.co[i, j] = self.co[j, i] = c
        norm = np.sqrt(np.outer(self.freq, self.freq))
        self.w = np.divide(self.co, norm, out=np.zeros_like(self.co), where=norm > 0)
        deg = self.w.sum(axis=0)
        self.P = np.divide(self.w, deg, out=np.zeros_like(self.w), where=deg > 0)   # column-stochastic (dangling = 0)
        self.n_jds = len(sets)

    def ppr(self, seeds: Iterable[str], *, alpha: float = 0.85, iters: int = 50, tol: float = 1e-9) -> np.ndarray:
        """Personalised PageRank: random walk on the skill graph that teleports back to the user's skills."""
        ids = [self.index[s] for s in seeds if s in self.index]
        k = len(self.nodes)
        if not ids or k == 0:
            return np.zeros(k)
        v = np.zeros(k)
        v[ids] = 1.0 / len(ids)
        r = v.copy()
        for _ in range(iters):
            nxt = alpha * (self.P @ r)
            nxt += (1.0 - nxt.sum()) * v            # dangling mass and teleport both return to the seeds
            if np.abs(nxt - r).sum() < tol:
                r = nxt
                break
            r = nxt
        return r

    def betweenness(self) -> np.ndarray:
        """Brandes' algorithm on the weighted graph, distance = 1 / cosine weight."""
        k = len(self.nodes)
        adj = [[(j, 1.0 / self.w[i, j]) for j in np.nonzero(self.w[i])[0]] for i in range(k)]
        cb = np.zeros(k)
        for s in range(k):
            stack, pred = [], [[] for _ in range(k)]
            sigma, dist = np.zeros(k), np.full(k, np.inf)
            sigma[s], dist[s] = 1.0, 0.0
            heap = [(0.0, s)]
            done = np.zeros(k, dtype=bool)
            while heap:
                d, v = heapq.heappop(heap)
                if done[v]:
                    continue
                done[v] = True
                stack.append(v)
                for w, length in adj[v]:
                    nd = d + length
                    if nd < dist[w] - 1e-12:
                        dist[w], sigma[w], pred[w] = nd, sigma[v], [v]
                        heapq.heappush(heap, (nd, w))
                    elif abs(nd - dist[w]) <= 1e-12:
                        sigma[w] += sigma[v]
                        pred[w].append(v)
            delta = np.zeros(k)
            while stack:
                w = stack.pop()
                for v in pred[w]:
                    delta[v] += sigma[v] / sigma[w] * (1.0 + delta[w])
                if w != s:
                    cb[w] += delta[w]
        cb /= 2.0                                    # undirected: each pair counted twice
        scale = (k - 1) * (k - 2) / 2.0
        return cb / scale if scale > 0 else cb


def build_graph(df: pd.DataFrame, **kw: Any) -> SkillGraph:
    return SkillGraph(df.loc[df["extracted_skill_count"] > 0, "skill_list"], **kw)


# --------------------------------------------------------------------------- #
# 5. Bridge skills (betweenness)
# --------------------------------------------------------------------------- #
def bridge_skills(df: pd.DataFrame, graph: SkillGraph, *, min_jds: int = 30, top: int = 10,
                  role_threshold: float = 0.10) -> dict[str, Any]:
    if len(graph.nodes) < 3 or not (graph.w > 0).any():
        return {"available": False, "reason": "Đồ thị kỹ năng quá nhỏ."}
    cb = graph.betweenness()
    pos = _known(df[df["extracted_skill_count"] > 0])
    roles = [r for r, n in pos["primary_role"].value_counts().items() if n >= min_jds]
    demand = {}
    for r in roles:
        sub = pos[pos["primary_role"] == r]
        c = Counter(s for xs in sub["skill_list"] for s in set(xs))
        demand[r] = {s: v / len(sub) for s, v in c.items()}
    order = np.argsort(-cb)[:top]
    freq_rank = {s: i + 1 for i, s in enumerate(sorted(graph.nodes, key=lambda s: -graph.freq[graph.index[s]]))}
    rows = []
    for i in order:
        if cb[i] <= 0 and rows:
            break
        s = graph.nodes[i]
        in_roles = sorted((r for r in roles if demand[r].get(s, 0) >= role_threshold), key=lambda r: -demand[r][s])
        rows.append({"skill": s, "betweenness": _r(cb[i]), "freq_rank": freq_rank[s], "jd_count": int(graph.freq[i]),
                     "roles": in_roles[:6], "n_roles": len(in_roles)})
    if len(rows) < 2:
        return {"available": False, "reason": "Không có kỹ năng cầu nối."}
    surprise = [r for r in rows if r["freq_rank"] > 15]
    extra = (f" {surprise[0]['skill']} chỉ đứng thứ {surprise[0]['freq_rank']} về tần suất nhưng là cầu nối quan trọng."
             if surprise else "")
    return {
        "available": True, "n_nodes": len(graph.nodes), "n_edges": int((graph.w > 0).sum() // 2), "skills": rows,
        "takeaway": (f"{rows[0]['skill']} và {rows[1]['skill']} nằm trên nhiều đường ngắn nhất giữa các cụm kỹ năng nhất: "
                     "học chúng mở đường sang nhiều nghề khi muốn chuyển hướng." + extra),
    }


# --------------------------------------------------------------------------- #
# 6. JD clusters — cosine + truncated SVD + k-means, compared with the role labels
# --------------------------------------------------------------------------- #
def _kmeans(X: np.ndarray, k: int, rng: np.random.Generator, iters: int = 60) -> np.ndarray:
    centers = [X[rng.integers(len(X))]]
    for _ in range(1, k):                                      # k-means++ seeding
        d2 = np.min(((X[:, None, :] - np.array(centers)[None]) ** 2).sum(-1), axis=1)
        centers.append(X[rng.choice(len(X), p=d2 / d2.sum())])
    C = np.array(centers)
    labels = np.zeros(len(X), dtype=int)
    for it in range(iters):
        new = ((X[:, None, :] - C[None]) ** 2).sum(-1).argmin(1)
        if it and np.array_equal(new, labels):
            break
        labels = new
        for j in range(k):
            if (labels == j).any():
                C[j] = X[labels == j].mean(0)
    return labels


def _nmi(a: Iterable, b: Iterable) -> float:
    a, b = list(a), list(b)
    n = len(a)
    ca, cb, cab = Counter(a), Counter(b), Counter(zip(a, b))
    mi = sum(c / n * math.log(c * n / (ca[x] * cb[y])) for (x, y), c in cab.items())
    ha = -sum(c / n * math.log(c / n) for c in ca.values())
    hb = -sum(c / n * math.log(c / n) for c in cb.values())
    return mi / math.sqrt(ha * hb) if ha > 0 and hb > 0 else 0.0


def jd_clusters(df: pd.DataFrame, *, k: int | None = None, dims: int = 24, min_skills: int = 2,
                min_skill_jds: int = 20, min_jds: int = 30, seed: int = 4930, purity_ok: float = 0.6) -> dict[str, Any]:
    d = df[df["extracted_skill_count"] >= min_skills].reset_index(drop=True)
    vocab_c = Counter(s for xs in d["skill_list"] for s in set(xs))
    vocab = sorted(s for s, c in vocab_c.items() if c >= min_skill_jds)
    idx = {s: i for i, s in enumerate(vocab)}
    X = np.zeros((len(d), len(vocab)))
    for r, xs in enumerate(d["skill_list"]):
        for s in set(xs):
            if s in idx:
                X[r, idx[s]] = 1.0
    keep = X.sum(1) > 0
    d, X = d[keep].reset_index(drop=True), X[keep]
    known0 = d["primary_role"] != "unknown"
    n_roles = sum(1 for _, n in d.loc[known0, "primary_role"].value_counts().items() if n >= min_jds)
    if len(vocab) < 3 or n_roles < 2 or len(d) < 10 * (k or n_roles):
        return {"available": False, "reason": "Không đủ tin để gom cụm."}
    idf = np.log(len(X) / (1 + X.sum(0)))
    X = X * idf
    X /= np.linalg.norm(X, axis=1, keepdims=True)                # cosine geometry
    U, S, _ = np.linalg.svd(X - X.mean(0), full_matrices=False)  # truncated SVD = PCA on centred rows
    dims = min(dims, len(S))
    Z = U[:, :dims] * S[:dims]
    explained = float((S[:dims] ** 2).sum() / (S ** 2).sum())
    known = d["primary_role"] != "unknown"
    roles = [r for r, n in d.loc[known, "primary_role"].value_counts().items() if n >= min_jds]
    k = k or len(roles)
    labels = _kmeans(Z, k, np.random.default_rng(seed))
    d = d.assign(cluster=labels)
    kn = d[d["primary_role"].isin(roles)]
    nmi = _nmi(kn["cluster"], kn["primary_role"])
    clusters = []
    for c, g in d.groupby("cluster"):
        sc = Counter(s for xs in g["skill_list"] for s in set(xs))
        gk = g[g["primary_role"].isin(roles)]
        dom, dom_n = (gk["primary_role"].value_counts().index[0], int(gk["primary_role"].value_counts().iloc[0])) if len(gk) else ("—", 0)
        clusters.append({"cluster": int(c), "n": int(len(g)), "n_known": int(len(gk)),
                         "n_unknown": int((g["primary_role"] == "unknown").sum()),
                         "top_skills": [s for s, _ in sc.most_common(5)],
                         "dominant_role": dom, "purity": _r(dom_n / len(gk), 3) if len(gk) else 0.0})
    clusters.sort(key=lambda c: -c["n"])
    dup = Counter(c["dominant_role"] for c in clusters)
    multi = [r for r, c in dup.most_common() if c >= 2]
    stack_hint = (", ".join(["+".join(c["top_skills"][:2]) for c in clusters if c["dominant_role"] == multi[0]][:3])
                  + f" — đều có nghề chính là {multi[0]}") if multi else "các cụm"
    unk = int((d["primary_role"] == "unknown").sum())
    unk_ok = sum(c["n_unknown"] for c in clusters if c["purity"] >= purity_ok and c["n_known"] >= 30)
    pure = sum(1 for c in clusters if c["purity"] >= purity_ok and c["n_known"] >= 30)
    return {
        "available": True, "n": int(len(d)), "k": k, "dims": dims, "explained": _r(explained, 3), "nmi": _r(nmi, 3),
        "n_unknown": unk, "unknown_suggestable": unk_ok, "purity_ok": purity_ok, "clusters": clusters,
        "points": [{"x": _r(Z[i, 0], 3), "y": _r(Z[i, 1], 3), "c": int(labels[i])}
                   for i in np.random.default_rng(seed).choice(len(Z), size=min(1500, len(Z)), replace=False)],
        "takeaway": (f"Gom {_n(len(d))} JD (≥{min_skills} kỹ năng) thành {k} cụm chỉ dựa trên kỹ năng: NMI với nhãn nghề chỉ "
                     f"{_vf(nmi, 2)}, {pure}/{k} cụm có một nghề chiếm ≥{purity_ok:.0%}. Cụm tách theo <i>bộ công nghệ</i> "
                     f"(như {stack_hint}) hơn là theo nghề: cùng một nghề dùng nhiều stack, và cùng một stack phục vụ nhiều nghề. "
                     f"Vì vậy cụm chỉ gợi ý được nghề cho {_n(unk_ok)}/{_n(unk)} JD 'unknown' — không dùng để thay nhãn."),
    }


# --------------------------------------------------------------------------- #
# 7. Next-skill recommendation (personalised PageRank) + held-out experiment
# --------------------------------------------------------------------------- #
def role_demand(df: pd.DataFrame, role: str | None) -> dict[str, float]:
    pos = df[df["extracted_skill_count"] > 0]
    if role:
        pos = pos[pos["primary_role"] == role]
    c = Counter(s for xs in pos["skill_list"] for s in set(xs))
    return {s: v / max(len(pos), 1) for s, v in c.items()}


def recommend_next(graph: SkillGraph, user_skills: Iterable[str], *, demand: dict[str, float] | None = None,
                   top: int = 6) -> list[dict[str, Any]]:
    """Skills close to what the user already has (PPR), optionally weighted by the target role's demand."""
    have = set(user_skills)
    r = graph.ppr(have)
    if not r.any():
        return []
    out = []
    for i in np.argsort(-r):
        s = graph.nodes[i]
        if s in have or r[i] <= 0:
            continue
        score = float(r[i]) * (demand.get(s, 0.0) + 0.01 if demand is not None else 1.0)
        via = [h for h in have if h in graph.index and graph.co[graph.index[h], i] > 0]
        via.sort(key=lambda h: -graph.w[graph.index[h], i])
        out.append({"skill": s, "score": score, "ppr": _r(r[i], 5),
                    "demand": _r(demand.get(s, 0.0)) if demand is not None else None, "via": via[:2],
                    "co_jds": int(max((graph.co[graph.index[h], i] for h in via), default=0))})
    out.sort(key=lambda x: -x["score"])
    for x in out:
        x["score"] = _r(x["score"], 6)
    return out[:top]


def _split(df: pd.DataFrame, seed: int, test_frac: float = 0.3) -> tuple[pd.DataFrame, pd.DataFrame]:
    key = "duplicate_cluster_id" if "duplicate_cluster_id" in df.columns else "jd_id"
    keys = sorted(df[key].astype(str).unique())
    rng = np.random.default_rng(seed)
    test = set(rng.choice(keys, size=int(len(keys) * test_frac), replace=False))
    mask = df[key].astype(str).isin(test)
    return df[~mask], df[mask]


def _rank_of(target: str, scores: dict[str, float], exclude: set[str]) -> int | None:
    if target not in scores:
        return None
    t = scores[target]
    return 1 + sum(1 for s, v in scores.items() if s not in exclude and s != target and v > t)


def next_skill_experiment(df: pd.DataFrame, *, seed: int = 4930, min_skills: int = 3, n_boot: int = 2000) -> dict[str, Any]:
    """Hide one skill per held-out JD and recover it from the rest (link prediction).

    Methods: global frequency, target-role frequency, co-occurrence sum, PPR, PPR × role demand.
    All statistics come from the training split only; split by duplicate cluster."""
    pos = df[df["extracted_skill_count"] > 0]
    train, test = _split(pos, seed)
    graph = build_graph(train)
    glob = role_demand(train, None)
    by_role = {r: role_demand(train, r) for r in train["primary_role"].unique() if r != "unknown"}
    rng = np.random.default_rng(seed + 1)
    rows = test[test["extracted_skill_count"] >= min_skills]
    methods = ("frequency", "role_frequency", "cooccurrence", "ppr", "ppr_role")
    ranks = {m: [] for m in methods}
    for xs, role in zip(rows["skill_list"], rows["primary_role"]):
        sk = sorted(set(xs))
        h = sk[rng.integers(len(sk))]
        q = set(sk) - {h}
        rd = by_role.get(role, glob)
        pr = graph.ppr(q)
        pr_d = {graph.nodes[i]: float(pr[i]) for i in range(len(graph.nodes))}
        qi = [graph.index[s] for s in q if s in graph.index]
        co = graph.co[qi].sum(0) if qi else np.zeros(len(graph.nodes))
        scores = {
            "frequency": glob,
            "role_frequency": rd,
            "cooccurrence": {graph.nodes[i]: float(co[i]) for i in range(len(graph.nodes))},
            "ppr": pr_d,
            "ppr_role": {s: v * (rd.get(s, 0.0) + 0.01) for s, v in pr_d.items()},
        }
        for m in methods:
            ranks[m].append(_rank_of(h, scores[m], q))

    def metrics(rs: list[int | None]) -> dict[str, float]:
        return {"hit5": _r(np.mean([r is not None and r <= 5 for r in rs])),
                "hit10": _r(np.mean([r is not None and r <= 10 for r in rs])),
                "mrr": _r(np.mean([1.0 / r if r else 0.0 for r in rs]))}

    res = {m: metrics(ranks[m]) for m in methods}
    base = max(("frequency", "role_frequency", "cooccurrence"), key=lambda m: res[m]["hit5"])
    best = max(("ppr", "ppr_role"), key=lambda m: res[m]["hit5"])
    brng = np.random.default_rng(seed + 2)

    def paired(f, ref: str) -> dict[str, Any]:
        diff = np.array([f(x) for x in ranks[best]], dtype=float) - np.array([f(x) for x in ranks[ref]], dtype=float)
        idx = brng.integers(len(diff), size=(n_boot, len(diff)))
        lo, hi = np.percentile(diff[idx].mean(1), [2.5, 97.5])
        verdict = "supported" if lo > 0 else "not_supported" if hi < 0 else "inconclusive"
        return {"baseline": ref, "mean": _r(diff.mean()), "ci95": [_r(lo), _r(hi)], "verdict": verdict}

    # Each metric is compared against the baseline that is strongest *on that metric*, so a win on one
    # metric cannot come from picking a weaker reference.
    baselines = ("frequency", "role_frequency", "cooccurrence")
    base_mrr = max(baselines, key=lambda m: res[m]["mrr"])
    d_hit = paired(lambda r: float(r is not None and r <= 5), base)
    d_mrr = paired(lambda r: 1.0 / r if r else 0.0, base_mrr)
    return {
        "question": "Personalised PageRank on the skill co-occurrence graph recovers a hidden skill of a held-out JD better than frequency baselines.",
        "design": {"split_by": "duplicate_cluster_id", "test_frac": 0.3, "seed": seed, "min_skills": min_skills,
                   "n_train_jds": int(len(train)), "n_queries": int(len(rows)), "graph_nodes": len(graph.nodes),
                   "metric": "Hit@5 / Hit@10 / MRR of the hidden skill among skills the query lacks"},
        "methods": res, "best_baseline": base, "best_graph": best,
        "diff_hit5": d_hit, "diff_mrr": d_mrr,
    }


# --------------------------------------------------------------------------- #
# Assembly (used by the story page) and CLI
# --------------------------------------------------------------------------- #
def load_next_skill(path: Path = NEXT_SKILL_PATH) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def build_insights(df: pd.DataFrame, *, market: pd.DataFrame | None = None, labels: dict[str, str] | None = None,
                   graph: SkillGraph | None = None, min_jds: int = 30) -> dict[str, Any]:
    market = load_market() if market is None else market
    graph = graph or build_graph(df)
    return {
        "salary": salary_by_role(df, market, min_n=min_jds),
        "trend": skill_trend(df, market),
        "source_density": source_density(df, labels),
        "heatmap": role_heatmap(df, min_jds=min_jds),
        "clusters": jd_clusters(df, min_jds=min_jds),
        "bridges": bridge_skills(df, graph, min_jds=min_jds),
        "next_skill": load_next_skill(),
    }


def main(argv: list[str] | None = None) -> int:
    from .context import load_context

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seed", type=int, default=4930)
    p.add_argument("--out", type=Path, default=NEXT_SKILL_PATH)
    a = p.parse_args(argv)
    ctx = load_context()
    res = next_skill_experiment(ctx.df, seed=a.seed)
    res["dictionary_version"] = ctx.meta.get("dictionary_version")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    for m, v in res["methods"].items():
        print(f"{m:15s} Hit@5 {v['hit5']:.3f}  Hit@10 {v['hit10']:.3f}  MRR {v['mrr']:.3f}")
    for key in ("diff_hit5", "diff_mrr"):
        d = res[key]
        print(f"{key}: {res['best_graph']} − {d['baseline']}: {d['mean']:+.4f}  CI {d['ci95']}  {d['verdict']}")
    print("->", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
