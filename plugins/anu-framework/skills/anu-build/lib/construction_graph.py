"""Topological sorting for Anu Framework series construction dependencies.

Reads a series_registry.json, builds a directed acyclic graph (DAG) from the
construction blocks, and returns a layered execution plan via Kahn's algorithm.

Edge convention: source → target means "source must be built before target"
(source is upstream, target is downstream consumer).
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path


def load_registry(path: Path) -> dict:
    """Load and return a series_registry.json file.

    Raises FileNotFoundError or json.JSONDecodeError on bad input.
    """
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parent_series(subseries_id: str, registry: dict) -> str | None:
    """Find the parent series ID that owns a given subseries.

    Walks every series in the registry and checks whether the subseries_id
    exists as a key in that series's ``subseries`` map, or equals the series
    ID itself (base output column convention).
    """
    series_map: dict = registry.get("series", {})
    for series_id, series_obj in series_map.items():
        if subseries_id == series_id:
            return series_id
        subs = series_obj.get("subseries", {})
        if subseries_id in subs:
            return series_id
    return None


def _extract_step_edges(step: dict) -> list[tuple[str, str]]:
    """Extract (source, target) dependency pairs from a single construction step.

    Supports all documented op shapes that declare inputs → output:
      - reindex, reindex_to_match, rescale: input → output
      - splice, calculate, combine, aggregate: inputs[] → output
      - reindex_to_match also has match_to → output
    """
    edges: list[tuple[str, str]] = []
    output = step.get("output")
    if output is None:
        return edges

    if "input" in step:
        edges.append((step["input"], output))

    if "match_to" in step:
        edges.append((step["match_to"], output))

    for inp in step.get("inputs", []):
        edges.append((inp, output))

    return edges


def build_dag(registry: dict) -> tuple[dict[str, set[str]], list[dict]]:
    """Build a DAG from construction blocks across all series.

    Returns:
        adjacency: dict mapping each subseries ID to the set of subseries IDs
                   it feeds into (downstream consumers).
        edges:     list of edge dicts with ``source``, ``target``, and
                   ``cross_series`` fields.
    """
    adjacency: dict[str, set[str]] = defaultdict(set)
    edges: list[dict] = []
    all_nodes: set[str] = set()

    series_map: dict = registry.get("series", {})

    for series_id, series_obj in series_map.items():
        for sub_id in series_obj.get("subseries", {}):
            all_nodes.add(sub_id)

        for step in series_obj.get("construction", []):
            for src, tgt in _extract_step_edges(step):
                all_nodes.add(src)
                all_nodes.add(tgt)
                adjacency[src].add(tgt)

                src_parent = parent_series(src, registry)
                tgt_parent = parent_series(tgt, registry)
                cross = (
                    src_parent is not None
                    and tgt_parent is not None
                    and src_parent != tgt_parent
                )
                edges.append({
                    "source": src,
                    "target": tgt,
                    "cross_series": cross,
                })

    for node in all_nodes:
        adjacency.setdefault(node, set())

    return dict(adjacency), edges


def topo_sort(adj: dict[str, set[str]]) -> list[list[str]]:
    """Kahn's algorithm returning layers of subseries IDs.

    Each layer contains subseries whose dependencies are fully satisfied by
    earlier layers.  Raises ``ValueError`` if the graph contains a cycle.
    """
    in_degree: dict[str, int] = defaultdict(int)
    for node in adj:
        in_degree.setdefault(node, 0)
    for neighbors in adj.values():
        for neighbor in neighbors:
            in_degree[neighbor] += 1

    queue: deque[str] = deque(
        node for node, deg in in_degree.items() if deg == 0
    )
    layers: list[list[str]] = []

    while queue:
        layer = sorted(queue)
        queue.clear()
        layers.append(layer)

        for node in layer:
            for neighbor in sorted(adj.get(node, set())):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

    visited = sum(len(layer) for layer in layers)
    if visited != len(in_degree):
        missing = {n for n, d in in_degree.items() if d != 0}
        raise ValueError(
            f"Cycle detected: {len(in_degree) - visited} node(s) unreachable. "
            f"Involved nodes: {sorted(missing)}"
        )

    return layers


def _derive_parent_order(
    layers: list[list[str]], registry: dict
) -> list[str]:
    """Derive parent series processing order from the layered subseries plan.

    Returns series IDs in first-appearance order across the layers, which
    reflects topological precedence.
    """
    seen: set[str] = set()
    order: list[str] = []
    for layer in layers:
        for sub_id in layer:
            pid = parent_series(sub_id, registry)
            if pid and pid not in seen:
                seen.add(pid)
                order.append(pid)
    return order


def generate_plan(registry_path: Path) -> dict:
    """Full pipeline: load → build DAG → sort → return SUBSERIES_PLAN structure.

    Output conforms to schema ``subseries-plan-v1.0``.
    """
    registry = load_registry(registry_path)
    adjacency, edges = build_dag(registry)
    layers = topo_sort(adjacency)

    series_map = registry.get("series", {})
    subseries_count = sum(
        len(layer) for layer in layers
    )

    plan: dict = {
        "schema_version": "subseries-plan-v1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": registry.get("project", "unknown"),
        "series_count": len(series_map),
        "subseries_count": subseries_count,
        "layers": [
            {"layer": i, "subseries": layer}
            for i, layer in enumerate(layers)
        ],
        "edges": edges,
        "parent_series_order": _derive_parent_order(layers, registry),
    }
    return plan


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python construction_graph.py <path/to/series_registry.json>")
        sys.exit(1)

    path = Path(sys.argv[1])
    plan = generate_plan(path)
    print(json.dumps(plan, indent=2))
