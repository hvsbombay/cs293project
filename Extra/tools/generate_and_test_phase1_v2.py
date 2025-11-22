#!/usr/bin/env python3
"""
generate_and_test_phase1_v2.py

Enhanced Phase-1 test harness generator.

Features:
- Generate realistic graph via osmnx (if available) with --osm-query and --osm-distance
  * --osm-query accepts either "lat,lon" (e.g. "12.97,77.59") or a place name (uses osmnx.geocode)
  * --osm-distance specifies the radius (meters) around the point to fetch
- Synthetic graph generator with many knobs (--nodes, --edge-density, etc.)
- Adversarial level: easy, medium, hard. Controls fraction and complexity of adversarial queries.
- Controls for:
    - number of queries (--num-queries)
    - distribution of KNN / shortest-path / modify/remove queries
    - probability of speed profiles, zero-speed slots, POI density
    - heavy-load mode (larger graphs / queries)
- Produces graph.json, queries.json, expected_output.json
- Optionally runs ./phase1 and compares actual output to expected (ignores processing_time)
- Comparison is tolerant to small floating-point differences and can be relaxed further with flags

Usage:
    python3 generate_and_test_phase1_v2.py --synthetic --num-queries 100 --adversarial hard
    python3 generate_and_test_phase1_v2.py --osm-query "12.9716,77.5946" --osm-distance 800 --run

Requirements:
- Python 3.8+
- Optional: osmnx for real OSM graphs (network access required)
"""
import argparse
import json
import math
import os
import random
import subprocess
import sys
import time
from collections import defaultdict
from copy import deepcopy
from typing import Dict, List, Tuple, Any

# Try importing osmnx
try:
    import osmnx as ox  # type: ignore
    OSMNX_AVAILABLE = True
except Exception:
    OSMNX_AVAILABLE = False

# -------------------------
# Constants and mappings
# -------------------------
POI_LIST = ["restaurant", "petrol station", "hospital", "pharmacy", "hotel", "atm"]
ROAD_TYPES = ["primary", "secondary", "tertiary", "local", "expressway"]
POI_TO_BIT = {p: (1 << i) for i, p in enumerate(POI_LIST)}
POI_TO_INT_ID = {p: i for i, p in enumerate(POI_LIST)}
ROAD_TO_INT = {r: i for i, r in enumerate(ROAD_TYPES)}

SLOT_DURATION_S = 900.0
NUM_SLOTS = 96

# -------------------------
# Lightweight data classes
# -------------------------
class NodeData:
    def __init__(self, nid: int, lat: float, lon: float, pois: List[str] = None):
        self.id = nid
        self.lat = lat
        self.lon = lon
        self.pois = pois or []
        self.poi_mask = 0
        for p in self.pois:
            pl = p.lower()
            if pl in POI_TO_BIT:
                self.poi_mask |= POI_TO_BIT[pl]

class EdgeData:
    def __init__(self, eid: int, u: int, v: int, length: float, average_time: float,
                 oneway: bool = False, road_type: str = "", speed_profile: List[float] = None):
        self.id = eid
        self.u = u
        self.v = v
        self.length = float(length)
        self.average_time = float(average_time)
        self.oneway = bool(oneway)
        self.road_type = road_type
        self.speed_profile = list(speed_profile) if speed_profile else []
        self.is_removed = False

# -------------------------
# Utility functions
# -------------------------
def to_lower(s: str) -> str:
    return s.lower()

def euclidean_dist_sq(lat1, lon1, lat2, lon2):
    return (lat1 - lat2) ** 2 + (lon1 - lon2) ** 2

def parse_point_string(s: str):
    """Try to parse 'lat,lon' -> (lat, lon) else return None."""
    try:
        parts = s.split(",")
        if len(parts) == 2:
            lat = float(parts[0].strip())
            lon = float(parts[1].strip())
            return (lat, lon)
    except Exception:
        return None
    return None

# -------------------------
# Time-dependent travel (mirrors C++ logic)
# -------------------------
def calculate_travel_time_python(edge: EdgeData, start_time_s: float) -> float:
    if not edge.speed_profile:
        return edge.average_time
    remaining = edge.length
    current_time = float(start_time_s)
    total = 0.0
    max_iters = NUM_SLOTS * 20
    iters = 0
    while remaining > 1e-6 and iters < max_iters:
        iters += 1
        slot = int(math.fmod(current_time / SLOT_DURATION_S, NUM_SLOTS))
        speed = edge.speed_profile[slot]
        if speed < 0.001:
            return math.inf
        time_to_next_slot = SLOT_DURATION_S - math.fmod(current_time, SLOT_DURATION_S)
        dist_in_slot = speed * time_to_next_slot
        if dist_in_slot >= remaining - 1e-12:
            total += remaining / speed
            remaining = 0.0
        else:
            total += time_to_next_slot
            remaining -= dist_in_slot
            current_time += time_to_next_slot
    if remaining > 1e-6:
        return math.inf
    return total

# -------------------------
# Dijkstra (reference)
# -------------------------
import heapq
def run_dijkstra_python(nodes: Dict[int, NodeData], edges: Dict[int, EdgeData],
                        adj: Dict[int, List[Tuple[int,int]]],
                        source: int, mode: str, constraints: Dict[str, Any]) -> Tuple[List[int], List[float]]:
    n = max(nodes.keys()) + 1
    INF = math.inf
    min_cost = [INF] * n
    parent = [-1] * n
    forbidden_nodes = set(constraints.get("forbidden_nodes", []))
    forbidden_road_types = set()
    for rt in constraints.get("forbidden_road_types", []):
        if to_lower(rt) in ROAD_TO_INT:
            forbidden_road_types.add(ROAD_TO_INT[to_lower(rt)])

    if source in forbidden_nodes:
        return parent, min_cost
    
    # Note: target check is implicitly handled by the loop (v in forbidden_nodes),
    # but for consistency with C++ which might check upfront:
    # Actually C++ checks both. If target is forbidden, we can't reach it.
    # But if source == target and forbidden, we shouldn't return success.
    # The loop won't catch source == target case if we don't enter it.
    
    min_cost[source] = 0.0
    pq = [(0.0, source)]
    while pq:
        cost, u = heapq.heappop(pq)
        if cost > min_cost[u]:
            continue
        for (v, eid) in adj.get(u, []):
            edge = edges[eid]
            if edge.is_removed:
                continue
            if v in forbidden_nodes:
                continue
            rt_int = ROAD_TO_INT.get(edge.road_type, -1)
            if rt_int in forbidden_road_types:
                continue
            if mode == "distance":
                edge_cost = edge.length
            else:
                edge_cost = calculate_travel_time_python(edge, cost)
            new_cost = cost + edge_cost
            if new_cost < min_cost[v]:
                min_cost[v] = new_cost
                parent[v] = u
                heapq.heappush(pq, (new_cost, v))
    return parent, min_cost

# -------------------------
# KNN helpers
# -------------------------
def find_nearest_node(nodes: Dict[int, NodeData], qlat: float, qlon: float) -> int:
    best = -1
    bestd = math.inf
    for nid, n in nodes.items():
        d = euclidean_dist_sq(qlat, qlon, n.lat, n.lon)
        if d < bestd:
            bestd = d
            best = nid
    return best

def knn_euclidean_python(nodes: Dict[int, NodeData], poi_str: str, qlat: float, qlon: float, k: int) -> List[int]:
    poi = to_lower(poi_str)
    if poi not in POI_TO_INT_ID:
        return []
    poi_id = POI_TO_INT_ID[poi]
    heap = []
    for nid, n in nodes.items():
        if (n.poi_mask >> poi_id) & 1:
            d = euclidean_dist_sq(qlat, qlon, n.lat, n.lon)
            if len(heap) < k:
                heapq.heappush(heap, (-d, nid))
            else:
                if d < -heap[0][0]:
                    heapq.heapreplace(heap, (-d, nid))
    res = []
    while heap:
        res.append(heapq.heappop(heap)[1])
    # C++ produces ascending order; reverse to match
    res.reverse()
    return res

def knn_shortest_path_python(nodes: Dict[int, NodeData], edges: Dict[int, EdgeData],
                            adj: Dict[int, List[Tuple[int,int]]],
                            poi_str: str, qlat: float, qlon: float, k: int) -> List[int]:
    poi = to_lower(poi_str)
    if poi not in POI_TO_INT_ID:
        return []
    poi_id = POI_TO_INT_ID[poi]
    start = find_nearest_node(nodes, qlat, qlon)
    if start == -1:
        return []
    parent, min_cost = run_dijkstra_python(nodes, edges, adj, start, "distance", {})
    INF = math.inf
    heap = []
    for nid, n in nodes.items():
        if (n.poi_mask >> poi_id) & 1:
            if min_cost[nid] != INF:
                c = min_cost[nid]
                if len(heap) < k:
                    heapq.heappush(heap, (-c, nid))
                else:
                    if c < -heap[0][0]:
                        heapq.heapreplace(heap, (-c, nid))
    res = []
    while heap:
        res.append(heapq.heappop(heap)[1])
    res.reverse()
    return res

# -------------------------
# Reference query processor
# -------------------------
def process_query_python(query: Dict[str, Any], nodes: Dict[int, NodeData],
                         edges: Dict[int, EdgeData], adj: Dict[int, List[Tuple[int,int]]]) -> Dict[str, Any]:
    qtype = query.get("type")
    if qtype == "remove_edge":
        eid = query["edge_id"]
        if eid not in edges:
            return {"id": query["id"], "done": False}
        if edges[eid].is_removed:
            return {"id": query["id"], "done": False}
        edges[eid].is_removed = True
        return {"id": query["id"], "done": True}

    if qtype == "modify_edge":
        eid = query["edge_id"]
        patch = query.get("patch", {})
        if eid not in edges:
            return {"id": query["id"], "done": False}
        e = edges[eid]
        if e.is_removed:
            e.is_removed = False
            if not patch:
                return {"id": query["id"], "done": True}
        else:
            if not patch:
                return {"id": query["id"], "done": False}
        e.length = patch.get("length", e.length)
        e.average_time = patch.get("average_time", e.average_time)
        if "speed_profile" in patch:
            e.speed_profile = list(patch["speed_profile"])
        if "road_type" in patch:
            e.road_type = patch["road_type"]
        return {"id": query["id"], "done": True}

    if qtype == "shortest_path":
        src = query["source"]
        tgt = query["target"]
        mode = query["mode"]
        constraints = query.get("constraints", {})
        parent, min_cost = run_dijkstra_python(nodes, edges, adj, src, mode, constraints)
        if min_cost[tgt] == math.inf:
            return {"id": query["id"], "possible": False}
        # reconstruct path
        p = []
        cur = tgt
        while cur != -1:
            p.append(cur)
            cur = parent[cur]
        p.reverse()
        key = "minimum_time" if mode == "time" else "minimum_distance"
        return {"id": query["id"], "possible": True, key: min_cost[tgt], "path": p}

    if qtype == "knn":
        metric = query["metric"]
        poi = query["poi"]
        k = query["k"]
        qlat = query["query_point"]["lat"]
        qlon = query["query_point"]["lon"]
        if metric == "euclidean":
            nodes_out = knn_euclidean_python(nodes, poi, qlat, qlon, k)
            return {"id": query["id"], "nodes": nodes_out}
        elif metric == "shortest_path":
            nodes_out = knn_shortest_path_python(nodes, edges, adj, poi, qlat, qlon, k)
            return {"id": query["id"], "nodes": nodes_out}
        else:
            return {"id": query["id"], "error": f"Unknown KNN metric: {metric}"}
    return {"id": query.get("id", "unknown"), "error": f"Unknown query type: {qtype}"}

# -------------------------
# Graph generators
# -------------------------
def synthesize_graph(nodes_count: int = 36, edge_extra: float = 0.25,
                     poi_density: float = 0.12, speed_profile_prob: float = 0.35,
                     zero_speed_chance: float = 0.2, seed: int = 42) -> Tuple[Dict[int, NodeData], Dict[int, EdgeData], Dict[int, List[Tuple[int,int]]]]:
    random.seed(seed)
    nodes: Dict[int, NodeData] = {}
    grid_side = int(math.sqrt(max(4, nodes_count)))
    for i in range(nodes_count):
        x = (i % grid_side) * 0.001 + random.uniform(-1e-4, 1e-4)
        y = (i // grid_side) * 0.001 + random.uniform(-1e-4, 1e-4)
        n = NodeData(i, 12.0 + x, 77.0 + y)
        if random.random() < poi_density:
            p = random.choice(POI_LIST)
            n.pois.append(p)
            n.poi_mask |= POI_TO_BIT[p]
        nodes[i] = n

    edges: Dict[int, EdgeData] = {}
    adj: Dict[int, List[Tuple[int,int]]] = defaultdict(list)
    eid = 0
    # connect grid neighbors
    for i in range(nodes_count):
        # right neighbor
        if (i + 1) % grid_side != 0:
            j = i + 1
            length = math.sqrt(euclidean_dist_sq(nodes[i].lat, nodes[i].lon, nodes[j].lat, nodes[j].lon)) * 111000.0
            avg_time = length / 10.0
            e = EdgeData(eid, i, j, length, avg_time, oneway=False, road_type=random.choice(ROAD_TYPES))
            if random.random() < speed_profile_prob:
                sp = [max(0.5, 8.0 + random.uniform(-3, 3)) for _ in range(NUM_SLOTS)]
                if random.random() < zero_speed_chance:
                    sp[random.randint(0, NUM_SLOTS-1)] = 0.0
                e.speed_profile = sp
            edges[eid] = e
            adj[i].append((j, eid))
            adj[j].append((i, eid))
            eid += 1
        # down neighbor
        if i + grid_side < nodes_count:
            j = i + grid_side
            length = math.sqrt(euclidean_dist_sq(nodes[i].lat, nodes[i].lon, nodes[j].lat, nodes[j].lon)) * 111000.0
            avg_time = length / 9.0
            e = EdgeData(eid, i, j, length, avg_time, oneway=False, road_type=random.choice(ROAD_TYPES))
            if random.random() < speed_profile_prob:
                sp = [max(0.5, 9.0 + random.uniform(-4, 4)) for _ in range(NUM_SLOTS)]
                if random.random() < zero_speed_chance:
                    sp[random.randint(0, NUM_SLOTS-1)] = 0.0
                e.speed_profile = sp
            edges[eid] = e
            adj[i].append((j, eid))
            adj[j].append((i, eid))
            eid += 1

    # add extra random edges
    extra_edges = int(nodes_count * edge_extra)
    for _ in range(extra_edges):
        a = random.randrange(nodes_count)
        b = random.randrange(nodes_count)
        if a == b:
            continue
        length = math.sqrt(euclidean_dist_sq(nodes[a].lat, nodes[a].lon, nodes[b].lat, nodes[b].lon)) * 111000.0
        avg_time = length / 9.0
        oneway = random.random() < 0.2
        e = EdgeData(eid, a, b, length, avg_time, oneway=oneway, road_type=random.choice(ROAD_TYPES))
        if random.random() < speed_profile_prob:
            sp = [max(0.5, 9.0 + random.uniform(-3, 3)) for _ in range(NUM_SLOTS)]
            if random.random() < zero_speed_chance:
                sp[random.randint(0, NUM_SLOTS-1)] = 0.0
            e.speed_profile = sp
        edges[eid] = e
        adj[a].append((b, eid))
        if not e.oneway:
            adj[b].append((a, eid))
        eid += 1

    return nodes, edges, adj

def graph_to_json(nodes: Dict[int, NodeData], edges: Dict[int, EdgeData]) -> Dict[str, Any]:
    node_list = []
    for nid, n in nodes.items():
        nj = {"id": nid, "lat": n.lat, "lon": n.lon}
        if n.pois:
            nj["pois"] = list(n.pois)
        node_list.append(nj)
    edge_list = []
    for eid, e in edges.items():
        ej = {
            "id": e.id,
            "u": e.u,
            "v": e.v,
            "length": e.length,
            "average_time": e.average_time,
            "oneway": e.oneway,
            "road_type": e.road_type
        }
        if e.speed_profile:
            ej["speed_profile"] = list(e.speed_profile)
        edge_list.append(ej)
    meta = {"nodes": len(nodes), "edges": len(edges)}
    return {"meta": meta, "nodes": node_list, "edges": edge_list}

# -------------------------
# Build adversarial queries with knobs
# -------------------------
def build_queries(nodes: Dict[int, NodeData], edges: Dict[int, EdgeData], adj: Dict[int, List[Tuple[int,int]]],
                  num_queries: int, distribution: Dict[str, float], adversarial_level: str,
                  poi_case_variation: bool = True, seed: int = 12345) -> List[Dict[str, Any]]:
    random.seed(seed)
    node_ids = list(nodes.keys())
    edge_ids = list(edges.keys())
    if not node_ids:
        return []
    queries = []
    qid = 1

    # determine fractions for adversarial behaviors depending on level
    if adversarial_level == "easy":
        remove_chance = 0.05
        modify_chance = 0.05
        time_queries_ratio = 0.15
        knn_ratio = 0.2
        hard_cases_ratio = 0.05
    elif adversarial_level == "medium":
        remove_chance = 0.12
        modify_chance = 0.12
        time_queries_ratio = 0.25
        knn_ratio = 0.25
        hard_cases_ratio = 0.15
    else:  # hard
        remove_chance = 0.25
        modify_chance = 0.25
        time_queries_ratio = 0.4
        knn_ratio = 0.35
        hard_cases_ratio = 0.4

    # convenience: small helpers to push queries
    def push(q):
        nonlocal qid
        q["id"] = str(qid)
        queries.append(q)
        qid += 1

    # majority of queries: shortest_path and knn per distribution argument
    # distribution is a dict mapping 'shortest_path', 'knn', 'remove', 'modify', 'other' to fractions
    for _ in range(num_queries):
        r = random.random()
        sp_frac = distribution.get("shortest_path", 0.5)
        knn_frac = distribution.get("knn", 0.3)
        rem_frac = distribution.get("remove", 0.05)
        mod_frac = distribution.get("modify", 0.05)
        other_frac = 1.0 - (sp_frac + knn_frac + rem_frac + mod_frac)
        if r < sp_frac:
            # shortest path
            s = random.choice(node_ids)
            t = random.choice(node_ids)
            while t == s:
                t = random.choice(node_ids)
            mode = "time" if random.random() < time_queries_ratio else "distance"
            constraints = {}
            # add some forbidden nodes / road types occasionally depending on adversarial level
            if random.random() < hard_cases_ratio:
                constraints = {}
                if random.random() < 0.6:
                    constraints["forbidden_nodes"] = [random.choice(node_ids)]
                if random.random() < 0.5:
                    constraints["forbidden_road_types"] = [random.choice(ROAD_TYPES)]
            push({"type": "shortest_path", "source": s, "target": t, "mode": mode, "constraints": constraints})
        elif r < sp_frac + knn_frac:
            # knn queries
            k = random.randint(1, 5)
            poi = random.choice(POI_LIST)
            # sometimes test capitalization edge-case
            if poi_case_variation and random.random() < 0.2:
                poi_variant = poi.capitalize()
            else:
                poi_variant = poi
            qnode = random.choice(node_ids)
            qlat = nodes[qnode].lat + random.uniform(-1e-5, 1e-5)
            qlon = nodes[qnode].lon + random.uniform(-1e-5, 1e-5)
            metric = "shortest_path" if random.random() < 0.5 else "euclidean"
            push({"type": "knn", "metric": metric, "k": k, "poi": poi_variant,
                  "query_point": {"lat": qlat, "lon": qlon}})
        elif r < sp_frac + knn_frac + rem_frac:
            # remove edge (adversarial) - sometimes attempt to remove missing id to test false cases
            if random.random() < 0.85 and edge_ids:
                eid = random.choice(edge_ids)
            else:
                eid = max(edge_ids) + 1000 if edge_ids else 9999
            push({"type": "remove_edge", "edge_id": eid})
        elif r < sp_frac + knn_frac + rem_frac + mod_frac:
            # modify edge - either restore (empty patch) or change speed/length
            if edge_ids and random.random() < 0.8:
                eid = random.choice(edge_ids)
            else:
                eid = max(edge_ids) + 2000 if edge_ids else 9998
            if random.random() < 0.5:
                # empty patch to test restore semantics
                push({"type": "modify_edge", "edge_id": eid, "patch": {}})
            else:
                patch = {}
                if random.random() < 0.6:
                    patch["length"] = edges[eid].length * random.uniform(0.6, 1.8) if eid in edges else 100.0
                if random.random() < 0.6:
                    patch["average_time"] = edges[eid].average_time * random.uniform(0.5, 2.0) if eid in edges else 10.0
                if random.random() < 0.5:
                    sp = [max(0.5, random.uniform(6.0, 12.0)) for _ in range(NUM_SLOTS)]
                    if random.random() < 0.5:
                        sp[random.randint(0, NUM_SLOTS-1)] = 0.0
                    patch["speed_profile"] = sp
                push({"type": "modify_edge", "edge_id": eid, "patch": patch})
        else:
            # other tests: unknown type, knn for missing POI, etc.
            if random.random() < 0.5:
                push({"type": "nonsense", "foo": 1})
            else:
                # knn with nonexistent poi
                qnode = random.choice(node_ids)
                push({"type": "knn", "metric": "euclidean", "k": 3, "poi": "unicorn_shop", "query_point": {"lat": nodes[qnode].lat, "lon": nodes[qnode].lon}})

    return queries

# -------------------------
# Comparator
# -------------------------
def floats_equal(a: float, b: float, rel_tol: float = 1e-6, abs_tol: float = 1e-9) -> bool:
    if a == b:
        return True
    return abs(a - b) <= max(rel_tol * max(abs(a), abs(b)), abs_tol)

def compare_results(expected: Dict[str, Any], actual: Dict[str, Any], verbose: bool = False) -> Tuple[bool, str]:
    if expected.get("meta") != actual.get("meta"):
        return False, f"meta mismatch: {expected.get('meta')} vs {actual.get('meta')}"
    exp_res = expected.get("results", [])
    act_res = actual.get("results", [])
    if len(exp_res) != len(act_res):
        return False, f"result count mismatch: expected {len(exp_res)} vs actual {len(act_res)}"
    for i, (er, ar) in enumerate(zip(exp_res, act_res)):
        erc = {k: v for k, v in er.items() if k != "processing_time"}
        arc = {k: v for k, v in ar.items() if k != "processing_time"}
        if erc.get("id") != arc.get("id"):
            return False, f"result[{i}] id mismatch: {erc.get('id')} vs {arc.get('id')}"
        if "error" in erc or "error" in arc:
            if erc.get("error") != arc.get("error"):
                return False, f"result[{i}] error mismatch: {erc.get('error')} vs {arc.get('error')}"
            continue
        if "possible" in erc:
            if erc.get("possible") != arc.get("possible"):
                return False, f"result[{i}] possible mismatch: {erc.get('possible')} vs {arc.get('possible')}"
            if not erc.get("possible", False):
                continue
        if "path" in erc:
            if erc["path"] != arc.get("path"):
                return False, f"result[{i}] path mismatch: {erc['path']} vs {arc.get('path')}"
        for k in ("minimum_time", "minimum_distance"):
            if k in erc:
                if k not in arc:
                    return False, f"result[{i}] missing {k} in actual"
                if not floats_equal(float(erc[k]), float(arc[k])):
                    return False, f"result[{i}] numeric mismatch for {k}: {erc[k]} vs {arc[k]}"
        if "nodes" in erc:
            if erc["nodes"] != arc.get("nodes"):
                return False, f"result[{i}] nodes mismatch: {erc['nodes']} vs {arc.get('nodes')}"
    return True, "ok"

# -------------------------
# Main runner
# -------------------------
def main():
    ap = argparse.ArgumentParser(description="Flexible generator + test harness for Phase-1")
    ap.add_argument("--use-osmnx", action="store_true", help="Try to use osmnx for a real-world driving graph (requires network and osmnx)")
    ap.add_argument("--osm-query", type=str, default=None, help='If using osmnx, pass "lat,lon" or place name for center (e.g. "12.97,77.59" or "Bengaluru, India")')
    ap.add_argument("--osm-distance", type=int, default=700, help="Distance in meters (radius) for osmnx graph_from_point")
    ap.add_argument("--synthetic", action="store_true", help="Force synthetic graph generation")
    ap.add_argument("--nodes", type=int, default=36, help="Nodes for synthetic generator")
    ap.add_argument("--edge-extra", type=float, default=0.25, help="Extra random edges per node fraction")
    ap.add_argument("--poi-density", type=float, default=0.12, help="Probability a node has a POI")
    ap.add_argument("--speed-profile-prob", type=float, default=0.35, help="Prob. an edge has a speed_profile")
    ap.add_argument("--zero-speed-chance", type=float, default=0.2, help="Chance a speed_profile contains a zero-speed slot")
    ap.add_argument("--num-queries", type=int, default=30, help="Number of queries to generate")
    ap.add_argument("--adversarial", choices=["easy", "medium", "hard"], default="medium", help="Adversarial level")
    ap.add_argument("--heavy-load", action="store_true", help="Create a heavier test (scales nodes & queries up)")
    ap.add_argument("--force-lower-poi", action="store_true", help="Force generated POI strings to lowercase (helps C++ mismatch if not normalized)")
    ap.add_argument("--run", action="store_true", help="Run ./phase1 and compare actual output to expected")
    ap.add_argument("--out-prefix", type=str, default="", help="Prefix for generated files")
    args = ap.parse_args()

    prefix = args.out_prefix or ""
    graph_fn = prefix + "graph.json"
    queries_fn = prefix + "queries.json"
    expected_fn = prefix + "expected_output.json"
    actual_fn = prefix + "actual_output.json"

    # Adjust sizes for heavy load
    nodes_count = args.nodes * (4 if args.heavy_load else 1)
    num_queries = args.num_queries * (3 if args.heavy_load else 1)

    # Build graph: either osmnx or synthetic
    if args.use_osmnx and OSMNX_AVAILABLE and not args.synthetic:
        try:
            if args.osm_query:
                pt = parse_point_string(args.osm_query)
                if pt is not None:
                    center_point = pt
                else:
                    center_point = ox.geocode(args.osm_query)
            else:
                # Default center (Bengaluru)
                center_point = (12.9716, 77.5946)
            print(f"Fetching OSM driving graph around {center_point} with radius {args.osm_distance} m...")
            G = ox.graph_from_point(center_point, dist=args.osm_distance, network_type="drive", simplify=True)
            # build nodes & edges
            nodes: Dict[int, NodeData] = {}
            edges: Dict[int, EdgeData] = {}
            adj: Dict[int, List[Tuple[int,int]]] = defaultdict(list)
            for nid, data in G.nodes(data=True):
                lat = data.get("y") or data.get("lat")
                lon = data.get("x") or data.get("lon")
                n = NodeData(int(nid), float(lat), float(lon))
                # random POIs
                if random.random() < args.poi_density:
                    p = random.choice(POI_LIST)
                    if args.force_lower_poi:
                        p = p.lower()
                    n.pois.append(p)
                    n.poi_mask |= POI_TO_BIT[p.lower()]
                nodes[int(nid)] = n
            eid = 0
            for u, v, k, data in G.edges(keys=True, data=True):
                length = float(data.get("length", 10.0))
                avg_speed = data.get("speed_kph", None)
                if avg_speed is None:
                    avg_speed = 40.0
                avg_time = length / (float(avg_speed) * 1000.0 / 3600.0)
                oneway = data.get("oneway", False)
                road_type = data.get("highway", random.choice(ROAD_TYPES))
                e = EdgeData(eid, int(u), int(v), length, avg_time, oneway=oneway, road_type=str(road_type))
                if random.random() < args.speed_profile_prob:
                    sp = [max(0.5, float(avg_speed) / 3.6 + random.uniform(-2, 2)) for _ in range(NUM_SLOTS)]
                    if random.random() < args.zero_speed_chance:
                        sp[random.randint(0, NUM_SLOTS-1)] = 0.0
                    e.speed_profile = sp
                edges[eid] = e
                adj[int(u)].append((int(v), eid))
                if not e.oneway:
                    adj[int(v)].append((int(u), eid))
                eid += 1
        except Exception as ex:
            print("osmnx generation failed; falling back to synthetic. Error:", ex)
            nodes, edges, adj = synthesize_graph(nodes_count, edge_extra=args.edge_extra,
                                                 poi_density=args.poi_density,
                                                 speed_profile_prob=args.speed_profile_prob,
                                                 zero_speed_chance=args.zero_speed_chance,
                                                 seed=1234)
    else:
        nodes, edges, adj = synthesize_graph(nodes_count, edge_extra=args.edge_extra,
                                             poi_density=args.poi_density,
                                             speed_profile_prob=args.speed_profile_prob,
                                             zero_speed_chance=args.zero_speed_chance,
                                             seed=1234)

    # possibly force POIs lowercase in generation to accommodate C++ without normalization
    if args.force_lower_poi:
        for n in nodes.values():
            n.pois = [p.lower() for p in n.pois]
            n.poi_mask = 0
            for p in n.pois:
                if p in POI_TO_BIT:
                    n.poi_mask |= POI_TO_BIT[p]

    # Write graph.json
    graph_json = graph_to_json(nodes, edges)
    with open(graph_fn, "w") as f:
        json.dump(graph_json, f, indent=2)
    print(f"Wrote {graph_fn} (nodes={len(nodes)} edges={len(edges)})")

    # Prepare distribution for query generation
    # More aggressive adversarial levels put more weight on remove/modify and time queries
    if args.adversarial == "easy":
        distribution = {"shortest_path": 0.6, "knn": 0.3, "remove": 0.04, "modify": 0.04}
    elif args.adversarial == "medium":
        distribution = {"shortest_path": 0.5, "knn": 0.35, "remove": 0.07, "modify": 0.08}
    else:
        distribution = {"shortest_path": 0.45, "knn": 0.35, "remove": 0.10, "modify": 0.10}

    queries = build_queries(nodes, edges, adj,
                            num_queries=num_queries,
                            distribution=distribution,
                            adversarial_level=args.adversarial,
                            poi_case_variation=True,
                            seed=42)

    queries_json = {"meta": {"nodes": len(nodes), "edges": len(edges),
                             "num_queries": len(queries)},
                    "events": queries}
    with open(queries_fn, "w") as f:
        json.dump(queries_json, f, indent=2)
    print(f"Wrote {queries_fn} (events={len(queries)})")

    # Build expected output using reference solver (mutating copy)
    nodes_ref = deepcopy(nodes)
    edges_ref = deepcopy(edges)
    adj_ref = deepcopy(adj)

    results = []
    for q in queries:
        start = time.time()
        res = process_query_python(q, nodes_ref, edges_ref, adj_ref)
        end = time.time()
        res["processing_time"] = 0.0
        results.append(res)
    expected_out = {"meta": queries_json["meta"], "results": results}
    with open(expected_fn, "w") as f:
        json.dump(expected_out, f, indent=2)
    print(f"Wrote {expected_fn}")

    if args.run:
        # Check for phase1 executable (with or without .exe extension)
        exe_path = "./phase1"
        if sys.platform == "win32" and not os.path.exists(exe_path):
            exe_path = "./phase1.exe"
            
        if not os.path.exists(exe_path):
            print(f"ERROR: {exe_path} binary not found in current directory. Build it first.")
            sys.exit(2)
            
        print(f"Running {exe_path} ...")
        proc = subprocess.run([exe_path, graph_fn, queries_fn, actual_fn], capture_output=True, text=True)
        print("phase1 stdout:")
        print(proc.stdout)
        print("phase1 stderr:")
        print(proc.stderr)
        if proc.returncode != 0:
            print("phase1 exit code:", proc.returncode)
            sys.exit(proc.returncode)
        with open(actual_fn, "r") as f:
            actual_out = json.load(f)
        with open(expected_fn, "r") as f:
            expected_out_loaded = json.load(f)
        ok, msg = compare_results(expected_out_loaded, actual_out, verbose=True)
        if ok:
            print("PASS: actual output matches expected (ignoring processing_time).")
            sys.exit(0)
        else:
            print("FAIL: outputs differ:", msg)
            # Write diagnostic outputs
            with open(prefix + "actual_output.json", "w") as f:
                json.dump(actual_out, f, indent=2)
            with open(prefix + "expected_output.json", "w") as f:
                json.dump(expected_out_loaded, f, indent=2)
            print("Wrote actual_output.json and expected_output.json for inspection.")
            sys.exit(3)
    else:
        print("Generation complete. Use --run to execute ./phase1 and compare results.")

if __name__ == "__main__":
    main()
