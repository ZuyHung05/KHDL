"""Build and analyze the Skill Co-occurrence Graph using NetworkX."""
from __future__ import annotations

import json
import math
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any

import networkx as nx
import pandas as pd


def build_skill_graph(
    transactions: list[set[str]],
    skill_meta: dict[str, dict[str, str]] | None = None,
    *,
    min_skill_jds: int = 5,
    min_edge_weight: int = 3,
    seed: int = 4930,
) -> tuple[nx.Graph, dict[str, Any]]:
    """Construct weighted co-occurrence graph and compute centrality & communities."""
    skill_meta = skill_meta or {}
    non_empty = [sorted(set(t)) for t in transactions if t]
    n = len(non_empty)

    node_counts: Counter[str] = Counter()
    for t in non_empty:
        node_counts.update(t)

    kept_nodes = {s for s, c in node_counts.items() if c >= min_skill_jds}
    pair_counts: Counter[tuple[str, str]] = Counter()
    for t in non_empty:
        filtered = [s for s in t if s in kept_nodes]
        for u, v in combinations(filtered, 2):
            pair_counts[(u, v)] += 1

    G = nx.Graph()
    for skill in sorted(kept_nodes):
        cnt = node_counts[skill]
        meta = skill_meta.get(skill, {})
        G.add_node(
            skill,
            jd_count=cnt,
            support=round(cnt / n, 4) if n else 0.0,
            category=meta.get("category", "unknown"),
        )

    for (u, v), co_cnt in sorted(pair_counts.items()):
        if co_cnt < min_edge_weight:
            continue
        p_uv = co_cnt / n
        p_u = node_counts[u] / n
        p_v = node_counts[v] / n
        lift = p_uv / (p_u * p_v) if (p_u > 0 and p_v > 0) else 0.0
        pmi = math.log2(lift) if lift > 0 else 0.0
        union_cnt = node_counts[u] + node_counts[v] - co_cnt
        jaccard = co_cnt / union_cnt if union_cnt > 0 else 0.0
        G.add_edge(
            u,
            v,
            weight=co_cnt,
            support=round(p_uv, 4),
            lift=round(lift, 4),
            pmi=round(pmi, 4),
            jaccard=round(jaccard, 4),
        )

    # Remove isolated nodes only if needed? Keep all kept_nodes so degree=0 is visible if any,
    # but compute PageRank & communities safely even on empty/disconnected graphs.
    if G.number_of_nodes() > 0 and G.number_of_edges() > 0:
        pagerank = nx.pagerank(G, weight="weight")
        weighted_deg = dict(G.degree(weight="weight"))
        deg = dict(G.degree())
        raw_comms = nx.algorithms.community.louvain_communities(G, weight="weight", seed=seed)
        modularity = float(nx.algorithms.community.modularity(G, raw_comms, weight="weight"))
    else:
        pagerank = {n_: 0.0 for n_ in G.nodes()}
        weighted_deg = {n_: 0 for n_ in G.nodes()}
        deg = {n_: 0 for n_ in G.nodes()}
        raw_comms = [set(G.nodes())] if G.number_of_nodes() > 0 else []
        modularity = 0.0

    # Deterministic community ordering: largest size first, then highest PageRank member.
    ordered_comms = sorted(
        raw_comms,
        key=lambda c: (-len(c), -max((pagerank.get(x, 0.0) for x in c), default=0.0), sorted(c)[0]),
    )
    node_to_comm: dict[str, int] = {}
    community_summaries: list[dict[str, Any]] = []
    for cid, members in enumerate(ordered_comms):
        ranked = sorted(members, key=lambda s: (-pagerank.get(s, 0.0), -node_counts[s], s))
        for m in ranked:
            node_to_comm[m] = cid
            G.nodes[m]["community_id"] = cid
            G.nodes[m]["pagerank"] = round(pagerank.get(m, 0.0), 6)
            G.nodes[m]["weighted_degree"] = int(weighted_deg.get(m, 0))
            G.nodes[m]["degree"] = int(deg.get(m, 0))
        community_summaries.append({
            "community_id": cid,
            "size": len(ranked),
            "label": " / ".join(ranked[:3]),
            "top_skills": ranked[:10],
            "all_skills": ranked,
        })

    node_rows = []
    for skill in sorted(G.nodes(), key=lambda s: (-pagerank.get(s, 0.0), -node_counts[s], s)):
        attrs = G.nodes[skill]
        node_rows.append({
            "skill": skill,
            "category": attrs.get("category", "unknown"),
            "jd_count": attrs.get("jd_count", 0),
            "support": attrs.get("support", 0.0),
            "degree": attrs.get("degree", 0),
            "weighted_degree": attrs.get("weighted_degree", 0),
            "pagerank": attrs.get("pagerank", 0.0),
            "community_id": attrs.get("community_id", -1),
        })

    stats = {
        "n_transactions": n,
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "density": round(float(nx.density(G)), 4) if G.number_of_nodes() > 1 else 0.0,
        "n_communities": len(ordered_comms),
        "modularity": round(modularity, 4),
        "communities": community_summaries,
        "node_df": pd.DataFrame(node_rows),
    }
    return G, stats


def export_graph_artifacts(G: nx.Graph, stats: dict[str, Any], out_dir: Path) -> dict[str, Path]:
    """Write skill_graph.json (for Person 4 Dashboard) and skill_communities.csv."""
    out_dir.mkdir(parents=True, exist_ok=True)
    node_df: pd.DataFrame = stats["node_df"]

    nodes_json = [
        {"id": row["skill"], **{k: row[k] for k in ("category", "jd_count", "support", "degree", "weighted_degree", "pagerank", "community_id")}}
        for _, row in node_df.iterrows()
    ]
    links_json = [
        {
            "source": u,
            "target": v,
            "weight": int(d["weight"]),
            "support": d["support"],
            "lift": d["lift"],
            "pmi": d["pmi"],
            "jaccard": d["jaccard"],
        }
        for u, v, d in sorted(G.edges(data=True), key=lambda x: (-x[2]["weight"], x[0], x[1]))
    ]
    payload = {
        "meta": {
            "n_transactions": stats["n_transactions"],
            "nodes": stats["nodes"],
            "edges": stats["edges"],
            "density": stats["density"],
            "n_communities": stats["n_communities"],
            "modularity": stats["modularity"],
        },
        "communities": stats["communities"],
        "nodes": nodes_json,
        "links": links_json,
    }
    graph_json_path = out_dir / "skill_graph.json"
    graph_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    comm_csv_path = out_dir / "skill_communities.csv"
    node_df.to_csv(comm_csv_path, index=False, encoding="utf-8-sig")
    return {"graph_json": graph_json_path, "communities_csv": comm_csv_path}


def plot_skill_graph(G: nx.Graph, stats: dict[str, Any], out_path: Path, max_nodes: int = 45) -> Path | None:
    """Visualize the top skill co-occurrence subgraph colored by community."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if G.number_of_nodes() == 0:
        return None
    node_df: pd.DataFrame = stats["node_df"]
    top_skills = node_df.head(max_nodes)["skill"].tolist()
    sub = G.subgraph(top_skills).copy()

    pos = nx.spring_layout(sub, k=0.8, weight="weight", seed=4930, iterations=60)
    palette = ["#159f80", "#2a7b9b", "#d68c45", "#a788bf", "#d75e61", "#6a8e75", "#597ca6"]
    colors = [palette[sub.nodes[n].get("community_id", 0) % len(palette)] for n in sub.nodes()]
    sizes = [max(180, sub.nodes[n].get("pagerank", 0.01) * 14000) for n in sub.nodes()]
    edge_widths = [max(0.4, min(4.0, d["weight"] / max(1, max(e[2]["weight"] for e in sub.edges(data=True))) * 4.0)) for _, _, d in sub.edges(data=True)] if sub.number_of_edges() else []

    fig, ax = plt.subplots(figsize=(13, 9))
    nx.draw_networkx_edges(sub, pos, ax=ax, alpha=0.28, width=edge_widths, edge_color="#7a869a")
    nx.draw_networkx_nodes(sub, pos, ax=ax, node_color=colors, node_size=sizes, alpha=0.9, edgecolors="#ffffff", linewidths=1.2)
    nx.draw_networkx_labels(sub, pos, ax=ax, font_size=8.5, font_weight="bold")
    ax.set_title(
        f"Đồ thị đồng xuất hiện kỹ năng (Top {sub.number_of_nodes()} kỹ năng, "
        f"{stats['n_communities']} cụm, Modularity = {stats['modularity']:.3f})",
        fontsize=13,
    )
    ax.axis("off")
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=170, bbox_inches="tight")
    plt.close(fig)
    return out_path
