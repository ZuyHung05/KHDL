"""M06: Skill Co-occurrence Graph & Association Analysis (statistically descriptive, NOT prerequisites)."""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any, Sequence

import networkx as nx
import pandas as pd

GRAPH_DISCLAIMER = (
    "Quan hệ cạnh 'co_occurs_with' chỉ phản ánh hai kỹ năng hay xuất hiện cùng nhau trong JD, "
    "KHÔNG phải quan hệ nhân quả và KHÔNG tự suy ra thứ tự học tiên quyết (prerequisite_of)."
)


def compute_cooccurrence_edges(
    jd_skill_sets: Sequence[frozenset[str] | set[str]],
    jd_ids: Sequence[str] | None = None,
    *,
    min_skill_jds: int = 5,
    min_edge_weight: int = 3,
    min_lift: float = 1.0,
) -> tuple[int, dict[str, int], list[dict[str, Any]]]:
    """Compute support, confidence, lift, and PMI for co-occurring skill pairs over non-empty JDs."""
    pairs_iter = (
        zip(jd_ids, jd_skill_sets)
        if jd_ids is not None
        else ((f"jd_{i}", s) for i, s in enumerate(jd_skill_sets))
    )
    non_empty: list[tuple[str, list[str]]] = [
        (jid, sorted(set(s))) for jid, s in pairs_iter if s
    ]
    n = len(non_empty)
    if n == 0:
        return 0, {}, []

    node_counts: Counter[str] = Counter()
    for _, skills in non_empty:
        node_counts.update(skills)

    kept_nodes = {s for s, c in node_counts.items() if c >= min_skill_jds}
    pair_counts: Counter[tuple[str, str]] = Counter()
    pair_evidence: defaultdict[tuple[str, str], list[str]] = defaultdict(list)

    for jid, skills in non_empty:
        filtered = [s for s in skills if s in kept_nodes]
        for u, v in combinations(filtered, 2):
            pair_counts[(u, v)] += 1
            if len(pair_evidence[(u, v)]) < 5:
                pair_evidence[(u, v)].append(jid)

    edges: list[dict[str, Any]] = []
    for (u, v), co_cnt in sorted(pair_counts.items()):
        if co_cnt < min_edge_weight:
            continue
        p_uv = co_cnt / n
        p_u = node_counts[u] / n
        p_v = node_counts[v] / n
        conf_uv = co_cnt / node_counts[u]
        conf_vu = co_cnt / node_counts[v]
        lift = p_uv / (p_u * p_v) if (p_u > 0 and p_v > 0) else 0.0
        if lift < min_lift:
            continue
        pmi = math.log2(lift) if lift > 0 else 0.0
        union_cnt = node_counts[u] + node_counts[v] - co_cnt
        jaccard = co_cnt / union_cnt if union_cnt > 0 else 0.0
        edges.append({
            "skill_a": u,
            "skill_b": v,
            "relation_type": "co_occurs_with",
            "co_count": co_cnt,
            "count_a": node_counts[u],
            "count_b": node_counts[v],
            "n_transactions": n,
            "support": round(p_uv, 6),
            "confidence_a_to_b": round(conf_uv, 6),
            "confidence_b_to_a": round(conf_vu, 6),
            "lift": round(lift, 4),
            "pmi": round(pmi, 4),
            "jaccard": round(jaccard, 4),
            "evidence_jd_ids": pair_evidence[(u, v)],
        })

    edges.sort(key=lambda r: (-r["co_count"], -r["lift"], r["skill_a"], r["skill_b"]))
    return n, {s: node_counts[s] for s in sorted(kept_nodes)}, edges


def build_skill_graph(
    jd_skill_sets: Sequence[frozenset[str] | set[str]],
    skill_meta: dict[str, dict[str, str]] | None = None,
    jd_ids: Sequence[str] | None = None,
    *,
    min_skill_jds: int = 5,
    min_edge_weight: int = 3,
    min_lift: float = 1.0,
    seed: int = 4930,
) -> tuple[nx.Graph, dict[str, Any]]:
    """Build weighted NetworkX skill co-occurrence graph with Louvain communities & centrality."""
    skill_meta = skill_meta or {}
    n, kept_counts, edge_rows = compute_cooccurrence_edges(
        jd_skill_sets,
        jd_ids=jd_ids,
        min_skill_jds=min_skill_jds,
        min_edge_weight=min_edge_weight,
        min_lift=min_lift,
    )

    G = nx.Graph()
    for skill, cnt in kept_counts.items():
        meta = skill_meta.get(skill, {})
        G.add_node(
            skill,
            jd_count=cnt,
            support=round(cnt / n, 6) if n else 0.0,
            category=meta.get("category", "unknown"),
        )

    for e in edge_rows:
        G.add_edge(
            e["skill_a"],
            e["skill_b"],
            weight=e["co_count"],
            support=e["support"],
            confidence_a_to_b=e["confidence_a_to_b"],
            confidence_b_to_a=e["confidence_b_to_a"],
            lift=e["lift"],
            pmi=e["pmi"],
            jaccard=e["jaccard"],
            relation_type=e["relation_type"],
            evidence_jd_ids=e["evidence_jd_ids"],
        )

    if G.number_of_nodes() > 0 and G.number_of_edges() > 0:
        pagerank = nx.pagerank(G, weight="weight")
        weighted_deg = dict(G.degree(weight="weight"))
        deg = dict(G.degree())
        raw_comms = nx.algorithms.community.louvain_communities(G, weight="weight", seed=seed)
        modularity = float(nx.algorithms.community.modularity(G, raw_comms, weight="weight"))
    else:
        pagerank = {node: 0.0 for node in G.nodes()}
        weighted_deg = {node: 0 for node in G.nodes()}
        deg = {node: 0 for node in G.nodes()}
        raw_comms = [set(G.nodes())] if G.number_of_nodes() > 0 else []
        modularity = 0.0

    ordered_comms = sorted(
        raw_comms,
        key=lambda c: (-len(c), -max((pagerank.get(x, 0.0) for x in c), default=0.0), sorted(c)[0]),
    )
    community_summaries: list[dict[str, Any]] = []
    for cid, members in enumerate(ordered_comms):
        ranked = sorted(members, key=lambda s: (-pagerank.get(s, 0.0), -kept_counts.get(s, 0), s))
        for m in ranked:
            G.nodes[m]["community_id"] = cid
            G.nodes[m]["pagerank"] = round(pagerank.get(m, 0.0), 6)
            G.nodes[m]["weighted_degree"] = int(weighted_deg.get(m, 0))
            G.nodes[m]["degree"] = int(deg.get(m, 0))
        community_summaries.append({
            "community_id": cid,
            "size": len(ranked),
            "label": " / ".join(ranked[:3]),
            "top_skills": ranked[:10],
        })

    node_rows = [
        {
            "skill": s,
            "category": G.nodes[s].get("category", "unknown"),
            "jd_count": G.nodes[s].get("jd_count", 0),
            "support": G.nodes[s].get("support", 0.0),
            "degree": G.nodes[s].get("degree", 0),
            "weighted_degree": G.nodes[s].get("weighted_degree", 0),
            "pagerank": G.nodes[s].get("pagerank", 0.0),
            "community_id": G.nodes[s].get("community_id", -1),
        }
        for s in sorted(G.nodes(), key=lambda x: (-pagerank.get(x, 0.0), -kept_counts.get(x, 0), x))
    ]

    summary = {
        "n_transactions": n,
        "min_skill_jds": min_skill_jds,
        "min_edge_weight": min_edge_weight,
        "min_lift": min_lift,
        "nodes_count": G.number_of_nodes(),
        "edges_count": G.number_of_edges(),
        "n_communities": len(community_summaries),
        "modularity": round(modularity, 4),
        "relation_types_present": ["co_occurs_with"] if G.number_of_edges() > 0 else [],
        "communities": community_summaries,
        "nodes": node_rows,
        "edges": edge_rows,
        "disclaimer": GRAPH_DISCLAIMER,
    }
    return G, summary


def get_related_skills(G: nx.Graph, skill: str, *, top_k: int = 8) -> list[dict[str, Any]]:
    """Return top co-occurring skills for explainability in Gap/Dashboard."""
    if skill not in G:
        return []
    neighbors: list[dict[str, Any]] = []
    for nbr in G.neighbors(skill):
        edge = G[skill][nbr]
        # Confidence P(nbr | skill)
        conf = edge["confidence_a_to_b"] if edge.get("weight") and G.nodes[skill]["jd_count"] else 0.0
        # Look up directed confidence accurately using jd_count
        cnt_skill = G.nodes[skill]["jd_count"]
        conf = round(edge["weight"] / cnt_skill, 4) if cnt_skill > 0 else 0.0
        neighbors.append({
            "skill": nbr,
            "relation_type": edge.get("relation_type", "co_occurs_with"),
            "co_count": edge["weight"],
            "confidence": conf,
            "lift": edge["lift"],
            "support": edge["support"],
            "evidence_jd_ids": edge.get("evidence_jd_ids", []),
        })
    neighbors.sort(key=lambda x: (-x["co_count"], -x["lift"], x["skill"]))
    return neighbors[:top_k]


def export_graph_artifacts(summary: dict[str, Any], out_dir: Path, *, prefix: str = "skill_graph") -> dict[str, Path]:
    """Save node table, edge list, and summary JSON."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nodes_path = out_dir / f"{prefix}_nodes.csv"
    edges_path = out_dir / f"{prefix}_edges.csv"
    summary_path = out_dir / f"{prefix}_summary.json"

    pd.DataFrame(summary["nodes"]).to_csv(nodes_path, index=False, encoding="utf-8-sig")
    pd.DataFrame(summary["edges"]).to_csv(edges_path, index=False, encoding="utf-8-sig")
    compact = {k: v for k, v in summary.items() if k not in {"nodes", "edges"}}
    compact["top_nodes"] = summary["nodes"][:20]
    compact["top_edges"] = summary["edges"][:30]
    summary_path.write_text(json.dumps(compact, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"nodes": nodes_path, "edges": edges_path, "summary": summary_path}


def plot_skill_graph(G: nx.Graph, out_path: Path, *, max_nodes: int = 40, seed: int = 4930) -> Path | None:
    """Render readable co-occurrence network figure colored by Louvain community."""
    if G.number_of_nodes() == 0 or G.number_of_edges() == 0:
        return None
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    top_nodes = sorted(
        G.nodes(),
        key=lambda s: (-G.nodes[s].get("pagerank", 0.0), -G.nodes[s].get("jd_count", 0), s),
    )[:max_nodes]
    H = G.subgraph(top_nodes).copy()
    if H.number_of_edges() == 0:
        return None

    pos = nx.spring_layout(H, weight="weight", k=1.15, iterations=60, seed=seed)
    palette = ["#159f80", "#3a7bd5", "#e07a5f", "#8f62b5", "#e9a825", "#2d6a4f", "#718096"]
    node_colors = [palette[H.nodes[n].get("community_id", 0) % len(palette)] for n in H.nodes()]
    max_cnt = max((H.nodes[n].get("jd_count", 1) for n in H.nodes()), default=1)
    node_sizes = [220 + 1100 * (H.nodes[n].get("jd_count", 1) / max_cnt) for n in H.nodes()]
    max_w = max((d["weight"] for _, _, d in H.edges(data=True)), default=1)
    edge_widths = [0.6 + 2.8 * (d["weight"] / max_w) for _, _, d in H.edges(data=True)]

    fig, ax = plt.subplots(figsize=(11, 7.5))
    nx.draw_networkx_edges(H, pos, width=edge_widths, alpha=0.28, edge_color="#64748b", ax=ax)
    nx.draw_networkx_nodes(H, pos, node_color=node_colors, node_size=node_sizes, alpha=0.92, edgecolors="#ffffff", linewidths=1.2, ax=ax)
    nx.draw_networkx_labels(H, pos, font_size=8.5, font_weight="bold", ax=ax)
    ax.set_title(f"M06: Đồ thị đồng xuất hiện kỹ năng (Top {H.number_of_nodes()} nodes, {H.number_of_edges()} cạnh co_occurs_with)")
    ax.axis("off")
    fig.tight_layout()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return out_path
