#!/usr/bin/env python3
"""Compute connectivity stats for graph JSON files.

The script treats edges as undirected by default, matching the usual
"is there *any* path between nodes" interpretation of instructor guidance.
Use --respect-oneway to preserve the one-way directionality when
building adjacency (useful if you need strongly-connected stats).
"""

from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path
from typing import Dict, Iterable, Set


def load_graph(path: Path, respect_oneway: bool) -> Dict[int, Set[int]]:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    adj: Dict[int, Set[int]] = {}

    for node in data.get("nodes", []):
        node_id = int(node["id"])
        adj.setdefault(node_id, set())

    for edge in data.get("edges", []):
        u = int(edge["u"])
        v = int(edge["v"])
        oneway = bool(edge.get("oneway", False))

        adj.setdefault(u, set()).add(v)
        if not respect_oneway:
            adj.setdefault(v, set()).add(u)
        elif not oneway:
            adj.setdefault(v, set()).add(u)
        else:
            adj.setdefault(v, set())

    return adj


def connected_components(adj: Dict[int, Set[int]]) -> Iterable[Set[int]]:
    visited: Set[int] = set()

    for node in adj:
        if node in visited:
            continue

        component: Set[int] = set()
        queue: deque[int] = deque([node])
        visited.add(node)

        while queue:
            cur = queue.popleft()
            component.add(cur)
            for neighbor in adj[cur]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)

        yield component


def summarize_components(adj: Dict[int, Set[int]]) -> Dict[str, float]:
    comps = list(connected_components(adj))
    node_count = len(adj)
    if node_count == 0:
        return {
            "node_count": 0,
            "component_count": 0,
            "largest_component": 0,
            "largest_component_pct": 0.0,
            "connected_pair_pct": 0.0,
            "singleton_components": 0,
        }

    largest = max(len(c) for c in comps)
    singletons = sum(1 for c in comps if len(c) == 1)

    total_pairs = node_count * (node_count - 1) // 2
    intra_pairs = sum(len(c) * (len(c) - 1) // 2 for c in comps)
    connected_pair_pct = (
        (intra_pairs / total_pairs) * 100 if total_pairs else 100.0
    )

    return {
        "node_count": node_count,
        "component_count": len(comps),
        "largest_component": largest,
        "largest_component_pct": (largest / node_count) * 100,
        "connected_pair_pct": connected_pair_pct,
        "singleton_components": singletons,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Graph connectivity sweep")
    parser.add_argument(
        "graphs",
        nargs="+",
        type=Path,
        help="Graph JSON files to analyze",
    )
    parser.add_argument(
        "--respect-oneway",
        action="store_true",
        help="If set, only add reverse edges when the input edge is not oneway",
    )
    args = parser.parse_args()

    for graph_path in args.graphs:
        adj = load_graph(graph_path, respect_oneway=args.respect_oneway)
        stats = summarize_components(adj)
        print(f"=== {graph_path} ===")
        print(
            "Nodes: {node_count} | Components: {component_count} | "
            "Largest: {largest_component} ({largest_component_pct:.2f}%) | "
            "Singletons: {singleton_components}"
            .format(**stats)
        )
        print(
            f"Connected pair coverage: {stats['connected_pair_pct']:.4f}%"
        )
        print()


if __name__ == "__main__":
    main()
