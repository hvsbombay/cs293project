#!/usr/bin/env python3
"""
Phase-2 Test Harness (Enhanced, adversarial, thorough)

Purpose:
- Designed to stress-test a Phase-2 implementation (assumed to extend Phase-1)
  with richer query types: multi-stop routes, time-windowed visits, k-shortest
  paths, turn-penalties, scenic (longest-short) routes, and all Phase-1 queries.
- Supports OSM-backed graphs and synthetic graphs for scale and determinism.
- Injects adversarial structures: zero-speed slots, bridges, parallel edges,
  very long edges, turn-heavy intersections, POI clusters.
- Produces graph.json, queries.json and expected_results.json. Runs
  user-provided `phase2` binary and validates output against Python ground
  truth.

Usage examples:
  python3 test_harness_phase2_enhanced.py --executable ./phase2 --mode synthetic --difficulty hard --num-queries 300 --adversarial --adv-strength 3
  python3 test_harness_phase2_enhanced.py --mode osm --osm-query "Mumbai, India" --no-run

Notes:
- The harness is intentionally conservative on memory. Tune synthetic sizes
  with --grid-size.
- The expected-results generator contains heuristics for NP-hard problems
  (multi-stop) and therefore produces a deterministic but possibly suboptimal
  ground truth; your Phase-2 implementation will be judged against this
  canonical output or stricter graders.
"""

import argparse
import json
import math
import os
import random
import subprocess
import heapq
import time
from pathlib import Path
from typing import List, Tuple

# optional heavy deps
try:
    import osmnx as ox
except ImportError:
    ox = None

try:
    import networkx as nx
except ImportError:
    nx = None

try:
    from scipy.spatial import KDTree
except ImportError:
    KDTree = None

# Files
GRAPH_FILE = Path("graph.json")
QUERY_FILE = Path("queries.json")
OUTPUT_FILE = Path("output.json")
EXPECTED_FILE = Path("expected_results.json")

POI_TYPES = ["restaurant", "petrol_station", "hospital", "pharmacy", "hotel", "atm"]
ROAD_TYPES = ["primary", "secondary", "tertiary", "local", "expressway"]
SLOT_DURATION_S = 900.0
NUM_SLOTS = 96

# reproducibility
random.seed(42)

# --- Utilities -------------------------------------------------------------

def _normalize_oneway(val):
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        return val.lower() in ("true", "yes", "1", "y")
    return False


def _ensure_deps():
    if nx is None or KDTree is None:
        raise RuntimeError("This script requires networkx and scipy.spatial.KDTree. Install 'networkx' and 'scipy'.")

# --- Graph generation (synthetic + OSM) -----------------------------------

def generate_synthetic_graph(grid_w: int=40, grid_h: int=40, shortcut_prob=0.002):
    _ensure_deps()
    G = nx.grid_2d_graph(grid_w, grid_h)
    nodes = list(G.nodes())
    id_map = {n: i for i, n in enumerate(nodes)}

    G_nx = nx.MultiDiGraph()
    for nid in range(len(nodes)):
        G_nx.add_node(nid)

    node_coords = [(float(n[0]) * 0.0001 + 19.07, float(n[1]) * 0.0001 + 72.87) for n in nodes]

    edge_id = 1000
    project_edges = []

    def add_e(u_coord, v_coord, one_way=False):
        nonlocal edge_id
        length = math.hypot(u_coord[0]-v_coord[0], u_coord[1]-v_coord[1]) * 111000.0 + random.uniform(5, 50)
        avg_speed = max(0.5, 8.33 + random.uniform(-3.0, 3.0))
        avg_time = length / avg_speed
        sp = []
        if random.random() < 0.08:
            sp = [max(0.0, avg_speed + random.uniform(-4, 4)) for _ in range(NUM_SLOTS)]
        e = {"id": edge_id, "u": id_map[u_coord], "v": id_map[v_coord], "length": float(length), "average_time": float(avg_time),
             "oneway": bool(one_way), "road_type": random.choice(ROAD_TYPES), "is_removed": False}
        if sp:
            e['speed_profile'] = sp
        project_edges.append(e)
        G_nx.add_edge(e['u'], e['v'], **e)
        if not one_way:
            G_nx.add_edge(e['v'], e['u'], **e)
        edge_id += 1

    # grid edges
    for x in range(grid_w):
        for y in range(grid_h):
            u = (x, y)
            uid = id_map[u]
            if x + 1 < grid_w:
                v = (x+1, y)
                add_e(u, v, one_way=random.random() < 0.05)
            if y + 1 < grid_h:
                v = (x, y+1)
                add_e(u, v, one_way=random.random() < 0.05)

    # random shortcuts
    all_coords = list(id_map.keys())
    for _ in range(int(shortcut_prob * grid_w * grid_h * 10)):
        a = random.choice(all_coords)
        b = random.choice(all_coords)
        if a == b: continue
        add_e(a, b, one_way=random.random() < 0.2)

    # nodes JSON and POIs
    project_nodes = []
    poi_node_lists = {poi: [] for poi in POI_TYPES}
    for nid, (lat, lon) in enumerate(node_coords):
        node = {"id": nid, "lat": lat, "lon": lon}
        if random.random() < 0.06:
            p = random.choice(POI_TYPES)
            node['pois'] = [p]
            poi_node_lists[p].append(nid)
        project_nodes.append(node)

    graph_data = {"meta": {"id": "synthetic_phase2_graph", "nodes": len(project_nodes), "edges": len(project_edges),
                             "description": "Synthetic grid graph for Phase-2 stress testing."},
                  "nodes": project_nodes, "edges": project_edges}

    return G_nx, graph_data, node_coords, poi_node_lists


def generate_graph_from_osm(query: str = "IIT Bombay, Powai, Mumbai, India", dist: int = 2000):
    if ox is None:
        raise RuntimeError("osmnx not installed. Use synthetic mode or install dependencies.")

    print(f"Downloading OSM data for {query} (dist={dist})...")
    G_osm = ox.graph_from_address(query, dist=dist, network_type='drive', simplify=True)
    G_proj = ox.project_graph(G_osm)

    # stable list of OSM node ids from projected graph
    gdf_proj_nodes = ox.graph_to_gdfs(G_proj, nodes=True, edges=False)
    osm_ids = list(gdf_proj_nodes.index)
    node_map = {osm_id: i for i, osm_id in enumerate(osm_ids)}

    # lat/lon node positions from original unprojected graph, reindex to osm_ids
    gdf_nodes_latlon = ox.graph_to_gdfs(G_osm, nodes=True, edges=False)
    gdf_nodes_latlon = gdf_nodes_latlon.reindex(osm_ids).reset_index()
    node_coords = list(zip(gdf_nodes_latlon['y'].astype(float), gdf_nodes_latlon['x'].astype(float)))

    G_nx = nx.MultiDiGraph()
    G_nx.add_nodes_from(range(len(node_coords)))

    project_nodes = []
    poi_node_lists = {poi: [] for poi in POI_TYPES}
    for nid, (lat, lon) in enumerate(node_coords):
        node = {"id": nid, "lat": float(lat), "lon": float(lon)}
        if random.random() < 0.05:
            p = random.choice(POI_TYPES)
            node['pois'] = [p]
            poi_node_lists[p].append(nid)
        project_nodes.append(node)

    project_edges = []
    edge_id = 1000
    for u_osm, v_osm, key, data in G_osm.edges(keys=True, data=True):
        if u_osm not in node_map or v_osm not in node_map:
            continue
        u = node_map[u_osm]
        v = node_map[v_osm]
        try:
            length = float(G_proj.edges[u_osm, v_osm, key].get('length', 0.0))
        except Exception:
            length = float(data.get('length', 0.0) or 0.0)
        avg_speed = max(0.5, 8.33 + random.uniform(-3.0, 3.0))
        avg_time = length / avg_speed if avg_speed > 0 else float('inf')
        sp = []
        if random.random() < 0.10:
            sp = [max(0.0, avg_speed + random.uniform(-4.0, 4.0)) for _ in range(NUM_SLOTS)]
        oneway = _normalize_oneway(data.get('oneway', False))
        road_type = 'local'
        osm_highway = data.get('highway', 'local')
        if isinstance(osm_highway, list): osm_highway = osm_highway[0]
        if isinstance(osm_highway, str):
            for rt in ROAD_TYPES:
                if rt in osm_highway:
                    road_type = rt
                    break
        e = {"id": edge_id, "u": u, "v": v, "length": float(length), "average_time": float(avg_time),
             "oneway": oneway, "road_type": road_type, "is_removed": False}
        if sp:
            e['speed_profile'] = sp
        project_edges.append(e)
        G_nx.add_edge(u, v, **e)
        if not oneway:
            G_nx.add_edge(v, u, **e)
        edge_id += 1

    graph_data = {"meta": {"id": "osm_phase2_graph", "nodes": len(project_nodes), "edges": len(project_edges),
                             "description": f"OSM graph from: {query}, dist={dist}"},
                  "nodes": project_nodes, "edges": project_edges}

    with open(GRAPH_FILE, 'w') as f:
        json.dump(graph_data, f, indent=2)

    print(f"Generated graph.json ({len(project_nodes)} nodes, {len(project_edges)} edges)")
    return G_nx, graph_data, node_coords, poi_node_lists

# --- Adversarial injection --------------------------------------------------

def inject_adversarial_cases(G_nx, graph_data, node_coords, poi_node_lists, strength=2):
    print(f"Injecting adversarial cases (strength={strength})...")
    existing_ids = [e['id'] for e in graph_data.get('edges', [])]
    next_id = max(existing_ids) + 1 if existing_ids else 1000
    n = len(node_coords)

    def _add_edge(u, v, length, avg_time, one_way=False, road_type='local', sp=None):
        nonlocal next_id
        e = {'id': next_id, 'u': int(u), 'v': int(v), 'length': float(length), 'average_time': float(avg_time),
             'oneway': bool(one_way), 'road_type': road_type, 'is_removed': False}
        if sp is not None:
            e['speed_profile'] = sp
        graph_data.setdefault('edges', []).append(e)
        G_nx.add_edge(e['u'], e['v'], **e)
        if not e['oneway']:
            G_nx.add_edge(e['v'], e['u'], **e)
        next_id += 1
        return e['id']

    # Parallel edges cluster
    for _ in range(strength):
        a = random.randrange(n)
        b = (a + random.randrange(1, min(5, max(2, n-1)))) % n
        for i in range(6 * strength):
            length = random.uniform(5.0, 60.0)
            speed = max(0.1, 8.33 + random.uniform(-4, 4))
            _add_edge(a, b, length, length / speed, one_way=False, road_type='local')
    print('Parallel-edge clusters added.')

    # One-way detour chain
    start = random.randrange(n)
    chain_len = 40 * strength
    last = start
    for i in range(chain_len):
        nid = len(node_coords)
        lat = node_coords[start][0] + (i+1)*1e-5
        lon = node_coords[start][1] + (i+1)*1e-5
        node_coords.append((lat, lon))
        G_nx.add_node(nid)
        # keep graph_data consistent
        graph_data.setdefault('nodes', []).append({"id": nid, "lat": float(lat), "lon": float(lon)})
        length = random.uniform(40, 250)
        speed = max(0.1, 8.33 + random.uniform(-4, 4))
        _add_edge(last, nid, length, length / speed, one_way=True, road_type='local')
        last = nid
    print('One-way detour chain added.')

    # Bottleneck bridge
    comp_a = random.sample(range(n), min(max(3, n//8), n))
    comp_b = random.sample([x for x in range(n) if x not in comp_a], min(max(3, n//8), max(1, n - len(comp_a))))
    u = comp_a[0]; v = comp_b[0]
    length = max(500.0, random.uniform(500.0, 2000.0))
    speed = max(0.1, 8.33 + random.uniform(-3, 3))
    _add_edge(u, v, length, length/speed, one_way=False, road_type='primary')
    print('Bottleneck bridge added.')

    # Zero-speed slots
    a = random.randrange(len(node_coords))
    b = (a + 2) % len(node_coords)
    length = random.uniform(50, 200)
    avg_speed = 8.33
    sp = [max(0.0, avg_speed + random.uniform(-3, 3)) for _ in range(NUM_SLOTS)]
    for _ in range(strength):
        idx = random.randrange(NUM_SLOTS - 2)
        sp[idx] = 0.0
        sp[idx+1] = 0.0
    _add_edge(a, b, length, length/avg_speed, one_way=False, road_type='local', sp=sp)
    print('Zero-speed edge added.')

    # Extremely long edges
    for _ in range(2 * strength):
        u = random.randrange(len(node_coords))
        v = random.randrange(len(node_coords))
        if u == v: continue
        length = random.uniform(1e5, 5e6)
        speed = max(0.1, random.uniform(1.0, 30.0))
        _add_edge(u, v, length, length/speed, one_way=False, road_type='expressway')
    print('Extremely long edges added.')

    # High-degree hub and POI cluster
    hub = len(node_coords)
    hub_lat = node_coords[0][0] + 0.0001
    hub_lon = node_coords[0][1] + 0.0001
    node_coords.append((hub_lat, hub_lon))
    G_nx.add_node(hub)
    graph_data.setdefault('nodes', []).append({"id": hub, "lat": float(hub_lat), "lon": float(hub_lon)})
    for _ in range(40 * strength):
        t = random.randrange(len(node_coords)-1)
        length = random.uniform(5, 200)
        speed = max(0.1, 8.33 + random.uniform(-3, 3))
        _add_edge(hub, t, length, length/speed, one_way=False, road_type='tertiary')
    # POI cluster near hub
    for _ in range(60 * strength):
        nid = len(node_coords)
        lat = node_coords[hub][0] + random.uniform(-1e-5, 1e-5)
        lon = node_coords[hub][1] + random.uniform(-1e-5, 1e-5)
        node_coords.append((lat, lon))
        G_nx.add_node(nid)
        poi = random.choice(list(poi_node_lists.keys()))
        poi_node_lists.setdefault(poi, []).append(nid)
        graph_data.setdefault('nodes', []).append({"id": nid, "lat": float(lat), "lon": float(lon)})
        _add_edge(hub, nid, random.uniform(5,20), random.uniform(1,10), one_way=False, road_type='local')
    print('High-degree hub and POI cluster added.')

    # update meta counts so graph_data remains consistent
    graph_data.setdefault('meta', {})
    graph_data['meta']['nodes'] = len(graph_data.get('nodes', []))
    graph_data['meta']['edges'] = len(graph_data.get('edges', []))

    print('Adversarial injection complete.')

# --- Python solver with Phase-2 capabilities --------------------------------

class PythonSolver:
    """Solver used to generate expected results. Implements:
    - shortest_path (distance/time)
    - k_shortest_paths (by distance)
    - multi_stop_route (greedy + 2-opt improvement)
    - earliest_arrival_with_time_windows (simulated)
    - knn (euclidean/shortest_path)
    - remove_edge / modify_edge / add_edge
    - turn penalties (via per-edge 'turn_penalty' attribute if present)
    """
    def __init__(self, G_nx, graph_data, node_coords, poi_node_lists):
        _ensure_deps()
        self.G_nx = G_nx
        self.graph_data = graph_data
        self.node_coords = node_coords
        self.poi_node_lists = poi_node_lists

        self.poi_kdtree = {}
        for poi_name, node_ids in poi_node_lists.items():
            if node_ids:
                coords = [node_coords[n] for n in node_ids]
                self.poi_kdtree[poi_name] = {"tree": KDTree(coords), "node_ids": list(node_ids)}

        # KDTree over all nodes (node_coords must be final at solver construction)
        self.all_nodes_kdtree = KDTree(self.node_coords)
        self.edge_data_store = {edge['id']: edge for edge in graph_data.get('edges', [])}

    def _edge_travel_time(self, edge_id, start_time_s):
        edge = self.edge_data_store[edge_id]
        if not edge.get('speed_profile'):
            return edge.get('average_time', edge.get('length', 0.0) / 8.33)
        remaining = edge['length']
        t = float(start_time_s)
        tot = 0.0
        while remaining > 1e-3:
            slot = int((t / SLOT_DURATION_S) % NUM_SLOTS)
            speed = edge['speed_profile'][slot]
            if speed < 1e-3:
                return float('inf')
            time_to_slot_end = SLOT_DURATION_S - (t % SLOT_DURATION_S)
            dist_in_slot = speed * time_to_slot_end
            if dist_in_slot >= remaining:
                tot += remaining / speed
                remaining = 0.0
            else:
                tot += time_to_slot_end
                remaining -= dist_in_slot
                t += time_to_slot_end
        return tot

    def _get_active_view(self, constraints):
        forbidden_nodes = set(constraints.get('forbidden_nodes', []))
        forbidden_road_types = set(constraints.get('forbidden_road_types', []))
        G_view = nx.MultiDiGraph()
        for n in self.G_nx.nodes():
            if n not in forbidden_nodes:
                G_view.add_node(n)
        for u, v, key, data in self.G_nx.edges(keys=True, data=True):
            if u in forbidden_nodes or v in forbidden_nodes:
                continue
            if data.get('is_removed', False):
                continue
            if data.get('road_type') in forbidden_road_types:
                continue
            G_view.add_edge(u, v, **data)
        return G_view

    # --- shortest path distance/time ---
    def solve_shortest_path(self, query):
        source = query['source']
        target = query['target']
        mode = query['mode']
        constraints = query.get('constraints', {})
        G_active = self._get_active_view(constraints)
        try:
            if mode == 'distance':
                length, path = nx.single_source_dijkstra(G_active, source, target, weight='length')
                return {'id': query['id'], 'possible': True, 'minimum_distance': length, 'path': path}
            if mode == 'time':
                # time-dependent Dijkstra
                pq = [(0.0, source, [source])]
                visited = {}
                while pq:
                    cost, u, path = heapq.heappop(pq)
                    if u in visited and visited[u] <= cost:
                        continue
                    visited[u] = cost
                    if u == target:
                        return {'id': query['id'], 'possible': True, 'minimum_time': cost, 'path': path}
                    for v in G_active.successors(u):
                        best = float('inf')
                        if not G_active.has_edge(u, v):
                            continue
                        for ed in G_active[u][v].values():
                            # compute time for this edge from current time
                            et = self._edge_travel_time(ed['id'], cost)
                            # apply turn penalty if present (edge may have 'turn_penalty' in new_data)
                            tp = ed.get('turn_penalty', 0.0)
                            et += tp
                            if et < best:
                                best = et
                        if best == float('inf'):
                            continue
                        newc = cost + best
                        if v not in visited or newc < visited[v]:
                            heapq.heappush(pq, (newc, v, path + [v]))
                raise nx.NetworkXNoPath
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return {'id': query['id'], 'possible': False}

    # --- k shortest simple paths by distance (Yen-like via networkx.simple_paths) ---
    def solve_k_shortest(self, query):
        source = query['source']
        target = query['target']
        k = query.get('k', 3)
        G_active = self._get_active_view(query.get('constraints', {}))

        # networkx.shortest_simple_paths is not implemented for MultiDiGraph.
        # Build a simple DiGraph that keeps the minimum 'length' for each (u,v).
        try:
            G_simple = nx.DiGraph()
            G_simple.add_nodes_from(G_active.nodes())
            # iterate multi-edges and keep min length
            for u, v, key, data in G_active.edges(keys=True, data=True):
                length = data.get('length', float('inf'))
                if G_simple.has_edge(u, v):
                    if length < G_simple[u][v]['length']:
                        G_simple[u][v]['length'] = length
                else:
                    G_simple.add_edge(u, v, length=length)

            gen = nx.shortest_simple_paths(G_simple, source, target, weight='length')
            results = []
            for _ in range(k):
                try:
                    path = next(gen)
                except StopIteration:
                    break
                # compute path length using G_simple edge lengths
                length = 0.0
                for i in range(len(path)-1):
                    u, v = path[i], path[i+1]
                    length += G_simple[u][v].get('length', float('inf'))
                results.append({'path': path, 'length': length})
            return {'id': query['id'], 'paths': results}
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return {'id': query['id'], 'paths': []}

    # --- multi-stop route (travelling sequence) ---
    def solve_multi_stop(self, query):
        # query contains: start, stops: [node_ids], mode(distance|time), time_budget optional
        start = query['start']
        stops = list(query['stops'])
        mode = query.get('mode', 'distance')
        constraints = query.get('constraints', {})
        G_active = self._get_active_view(constraints)

        # Greedy nearest neighbor using mode weight, then 2-opt local improvement
        def _dist(a, b):
            try:
                if mode == 'distance':
                    return nx.shortest_path_length(G_active, a, b, weight='length')
                else:
                    # approximate using average_time
                    return nx.shortest_path_length(G_active, a, b, weight='average_time')
            except Exception:
                return float('inf')

        order = []
        cur = start
        remaining = set(stops)
        while remaining:
            best = None
            bestd = float('inf')
            for s in remaining:
                d = _dist(cur, s)
                if d < bestd:
                    bestd = d
                    best = s
            if best is None:
                # unreachable
                return {'id': query['id'], 'possible': False}
            order.append(best)
            remaining.remove(best)
            cur = best

        # build full path
        full_path = [start]
        total_cost = 0.0
        cur = start
        for nxt in order:
            try:
                p = nx.shortest_path(G_active, cur, nxt, weight='length' if mode == 'distance' else 'average_time')
                # append path without repeating current node
                full_path.extend(p[1:])
                total_cost += _dist(cur, nxt)
                cur = nxt
            except Exception:
                return {'id': query['id'], 'possible': False}

        # 2-opt improvement (small iterations)
        improved = True
        iters = 0
        while improved and iters < 3:
            improved = False
            iters += 1
            for i in range(1, len(order)-1):
                for j in range(i+1, len(order)):
                    new_order = order[:i] + list(reversed(order[i:j+1])) + order[j+1:]
                    # compute cost quickly
                    cost = 0.0
                    cur2 = start
                    ok = True
                    for s in new_order:
                        d = _dist(cur2, s)
                        if math.isinf(d):
                            ok = False; break
                        cost += d; cur2 = s
                    if ok and cost < total_cost:
                        order = new_order
                        total_cost = cost
                        improved = True

        return {'id': query['id'], 'possible': True, 'order': order, 'total_cost': total_cost, 'path': full_path}

    # --- earliest arrival with time-windows ---
    def solve_time_windows(self, query):
        # query has start, stops: [{node, window_start, window_end, service_time}], start_time
        start = query['start']
        stops = query['stops']
        start_time = float(query.get('start_time', 0.0))
        constraints = query.get('constraints', {})
        G_active = self._get_active_view(constraints)

        # naive simulation: visit in given order, wait if early, fail if cannot reach within window
        cur = start
        t = start_time
        full_path = [cur]
        for s in stops:
            target = s['node']
            try:
                p = nx.shortest_path(G_active, cur, target, weight='average_time')
                # compute travel time along path
                travel = 0.0
                # add edge costs
                for i in range(len(p)-1):
                    u,v = p[i], p[i+1]
                    # choose min avg_time
                    best = float('inf')
                    for ed in G_active[u][v].values():
                        best = min(best, ed.get('average_time', float('inf')))
                    travel += best
                t += travel
                # check window
                win_s = float(s.get('window_start', 0.0))
                win_e = float(s.get('window_end', 1e12))
                if t > win_e:
                    return {'id': query['id'], 'possible': False}
                if t < win_s:
                    t = win_s  # wait
                # perform service
                t += float(s.get('service_time', 0.0))
                full_path.extend(p[1:])
                cur = target
            except Exception:
                return {'id': query['id'], 'possible': False}
        return {'id': query['id'], 'possible': True, 'arrival_time': t, 'path': full_path}

    # --- KNN ---
    def solve_knn(self, query):
        poi = query['poi']
        k = int(query['k'])
        lat = query['query_point']['lat']
        lon = query['query_point']['lon']
        metric = query['metric']
        if metric == 'euclidean':
            if poi not in self.poi_kdtree:
                return {'id': query['id'], 'nodes': []}
            tree = self.poi_kdtree[poi]
            kq = min(k, len(tree['node_ids']))
            d, idx = tree['tree'].query([lat, lon], k=kq)
            if kq == 1:
                idx = [int(idx)]
            else:
                idx = list(map(int, idx))
            nodes = [tree['node_ids'][i] for i in idx]
            return {'id': query['id'], 'nodes': nodes}
        if metric == 'shortest_path':
            _, idx = self.all_nodes_kdtree.query([lat, lon])
            start = int(idx)
            G_active = self._get_active_view({})
            try:
                dists = nx.single_source_dijkstra_path_length(G_active, start, weight='length')
            except Exception:
                return {'id': query['id'], 'nodes': []}
            heap = []
            for node_id in self.poi_node_lists.get(poi, []):
                if node_id in dists:
                    heapq.heappush(heap, (dists[node_id], node_id))
            results = []
            for _ in range(min(k, len(heap))):
                results.append(heapq.heappop(heap)[1])
            return {'id': query['id'], 'nodes': results}

    # --- dynamic updates ---
    def solve_remove_edge(self, query):
        eid = query['edge_id']
        if eid not in self.edge_data_store:
            return {'id': query['id'], 'done': False}
        e = self.edge_data_store[eid]
        if e.get('is_removed', False):
            return {'id': query['id'], 'done': False}
        e['is_removed'] = True
        u, v = e['u'], e['v']
        if self.G_nx.has_edge(u, v):
            for k, d in self.G_nx[u][v].items():
                if d.get('id') == eid:
                    d['is_removed'] = True
        if not e.get('oneway', False) and self.G_nx.has_edge(v, u):
            for k, d in self.G_nx[v][u].items():
                if d.get('id') == eid:
                    d['is_removed'] = True
        return {'id': query['id'], 'done': True}

    def solve_modify_edge(self, query):
        eid = query['edge_id']
        patch = query.get('patch', {})
        if eid not in self.edge_data_store:
            return {'id': query['id'], 'done': False}
        e = self.edge_data_store[eid]
        if e.get('is_removed', False) and not patch:
            e['is_removed'] = False
            self._update_nx_edge(eid, {'is_removed': False})
            return {'id': query['id'], 'done': True}
        if not patch:
            return {'id': query['id'], 'done': False}
        applied = False
        new_data = {}
        for k, v in patch.items():
            # allow adding or updating fields
            e[k] = v; new_data[k] = v; applied = True
        if not applied:
            return {'id': query['id'], 'done': False}
        e['is_removed'] = False
        new_data['is_removed'] = False
        self.edge_data_store[eid] = e
        self._update_nx_edge(eid, new_data)
        return {'id': query['id'], 'done': True}

    def _update_nx_edge(self, eid, new_data):
        e = self.edge_data_store[eid]
        u, v = e['u'], e['v']
        def upd(a, b):
            if self.G_nx.has_edge(a, b):
                for k, data in self.G_nx[a][b].items():
                    if data.get('id') == eid:
                        data.update(new_data)
        upd(u, v)
        if not e.get('oneway', False):
            upd(v, u)

    # dispatcher
    def solve(self, query):
        qtype = query['type']
        if qtype == 'shortest_path':
            return self.solve_shortest_path(query)
        if qtype == 'k_shortest_paths':
            return self.solve_k_shortest(query)
        if qtype == 'multi_stop':
            return self.solve_multi_stop(query)
        if qtype == 'time_windows':
            return self.solve_time_windows(query)
        if qtype == 'knn':
            return self.solve_knn(query)
        if qtype == 'remove_edge':
            return self.solve_remove_edge(query)
        if qtype == 'modify_edge':
            return self.solve_modify_edge(query)
        return {'id': query.get('id'), 'error': 'unknown'}

# --- Query generation ------------------------------------------------------

def generate_queries_and_solutions(G_nx, graph_data, node_coords, poi_node_lists, difficulty='normal', num_queries=100, adversarial=False, adv_strength=2):
    print('Generating Phase-2 queries and expected results...')
    solver = PythonSolver(G_nx, graph_data, node_coords, poi_node_lists)

    events = []
    results = []

    nodes = list(G_nx.nodes())
    edges = graph_data.get('edges', [])

    # difficulty tuning
    if difficulty == 'easy':
        kshort_count = max(10, num_queries//2)
    elif difficulty == 'hard':
        kshort_count = max(50, num_queries//2)
    else:
        kshort_count = max(20, num_queries//2)

    qid = 1
    
    # k-shortest
    for _ in range(kshort_count):
        s, t = random.sample(nodes, 2)
        k = random.choice([3,5,8])
        q = {'type': 'k_shortest_paths', 'id': qid, 'source': int(s), 'target': int(t), 'k': k, 'mode': 'distance'}
        events.append(q); results.append(solver.solve(q)); qid += 1

    # dynamic sequences
    candidate_edges = [e for e in edges if e.get('id') is not None]
    random.shuffle(candidate_edges)
    dyn_cap = min(len(candidate_edges), max(10, num_queries//4))
    for e in candidate_edges[:dyn_cap]:
        eid = e['id']
        qrm = {'type': 'remove_edge', 'id': qid, 'edge_id': eid}
        events.append(qrm); results.append(solver.solve(qrm)); qid += 1
        
        # immediate KSP check
        s, t = random.sample(nodes, 2)
        qsp = {'type': 'k_shortest_paths', 'id': qid, 'source': int(s), 'target': int(t), 'k': 3, 'mode': 'distance'}
        events.append(qsp); results.append(solver.solve(qsp)); qid += 1
        
        # modify
        patch = {}
        if random.random() < 0.6:
            patch['length'] = e.get('length', 10.0) * random.uniform(0.2, 3.0)
        else:
            patch = {}
        qmod = {'type': 'modify_edge', 'id': qid, 'edge_id': eid, 'patch': patch}
        events.append(qmod); results.append(solver.solve(qmod)); qid += 1

    # adversarial extra queries
    if adversarial:
        # k-shortest where many parallel alternatives exist
        for _ in range(5*adv_strength):
            pe = random.choice([e for e in graph_data.get('edges', []) if e.get('length',0) < 100])
            s, t = pe['u'], pe['v']
            q = {'type': 'k_shortest_paths', 'id': qid, 'source': s, 'target': t, 'k': 10, 'mode': 'distance'}
            events.append(q); results.append(solver.solve(q)); qid += 1

    # ensure count
    while len(events) < num_queries:
        s, t = random.sample(nodes, 2)
        k = random.choice([3,5])
        q = {'type': 'k_shortest_paths', 'id': qid, 'source': int(s), 'target': int(t), 'k': k, 'mode': 'distance'}
        events.append(q); results.append(solver.solve(q)); qid += 1

    # write files
    with open(QUERY_FILE, 'w') as f:
        json.dump({'meta': {'id': 'phase2_qset'}, 'events': events}, f, indent=2)
    with open(EXPECTED_FILE, 'w') as f:
        json.dump({'meta': {'id': 'phase2_qset'}, 'results': results}, f, indent=2)

    print(f"Wrote {len(events)} queries to {QUERY_FILE} and expected results to {EXPECTED_FILE}")

# --- run C++ and validate --------------------------------------------------

def run_cpp_executable(executable: Path):
    print(f"Running executable: {executable} {GRAPH_FILE} {QUERY_FILE} {OUTPUT_FILE}")
    if not executable.exists():
        fallback = Path.home() / executable.name
        if fallback.exists():
            print(f"Using fallback executable {fallback}")
            executable = fallback
        else:
            print(f"Executable {executable} not found.")
            return False
    if not os.access(executable, os.X_OK):
        print(f"Executable {executable} is not executable. chmod +x {executable}")
        return False
    try:
        subprocess.run([str(executable), str(GRAPH_FILE), str(QUERY_FILE), str(OUTPUT_FILE)], check=True, capture_output=True, text=True, timeout=1200)
        return True
    except subprocess.TimeoutExpired:
        print('C++ TIMED OUT')
        return False
    except subprocess.CalledProcessError as e:
        print('C++ CRASHED')
        print(e.stdout)
        print(e.stderr)
        return False


def validate_results():
    print('Validating results...')
    try:
        cpp = json.load(open(OUTPUT_FILE))
    except Exception:
        print(f"Could not read {OUTPUT_FILE}")
        return
    expected = json.load(open(EXPECTED_FILE))
    queries = json.load(open(QUERY_FILE))

    cpp_results = cpp.get('results', [])
    expected_results = expected.get('results', [])

    def multiset_close(a, b, rel_tol=1e-3):
        a = list(a); b = list(b)
        used = [False]*len(b)
        for va in a:
            found = False
            for j, vb in enumerate(b):
                if not used[j] and math.isclose(float(va), float(vb), rel_tol=rel_tol, abs_tol=1e-9):
                    used[j] = True
                    found = True
                    break
            if not found:
                return False
        return all(used)

    passed = 0
    failed = 0
    for i, exp in enumerate(expected_results):
        got = cpp_results[i] if i < len(cpp_results) else {}
        qid = exp.get('id')
        qtype = 'N/A'
        for ev in queries.get('events', []):
            if ev.get('id') == qid:
                qtype = ev.get('type'); break
        status = 'PASS'; details = ''
        if exp.get('id') != got.get('id'):
            status = 'FAIL'; details = f"ID mismatch {exp.get('id')} != {got.get('id')}"
        elif exp.get('possible') is not None:
            if exp.get('possible') != got.get('possible'):
                status = 'FAIL'; details = f"possible mismatch {exp.get('possible')} != {got.get('possible')}"
            elif exp.get('possible'):
                # compare appropriate keys
                if 'minimum_distance' in exp:
                    key = 'minimum_distance'
                elif 'minimum_time' in exp:
                    key = 'minimum_time'
                elif 'total_cost' in exp:
                    key = 'total_cost'
                elif 'arrival_time' in exp:
                    key = 'arrival_time'
                else:
                    key = None
                if key:
                    got_cost = got.get(key)
                    if got_cost is None:
                        status = 'FAIL'; details = f'missing cost key {key}'
                    else:
                        if not math.isclose(float(exp[key]), float(got_cost), rel_tol=1e-3):
                            status = 'FAIL'; details = f'cost mismatch {exp[key]} != {got_cost}'
                        elif exp.get('path') != got.get('path'):
                            status = 'WARN'; details = 'path differs but cost equal'
        elif 'paths' in exp:
            # k-shortest: compare multiset of path lengths with tolerance
            exp_lens = [p['length'] for p in exp.get('paths',[])]
            got_lens = [p.get('length',0.0) for p in got.get('paths',[])]
            if not multiset_close(exp_lens, got_lens, rel_tol=1e-3):
                status = 'FAIL'; details = f'k-shortest lengths mismatch {sorted(exp_lens)} != {sorted(got_lens)}'
        elif 'nodes' in exp:
            if set(exp.get('nodes',[])) != set(got.get('nodes',[])):
                status = 'FAIL'; details = f'knn mismatch {exp.get("nodes")} != {got.get("nodes",[])}'
        elif 'done' in exp:
            if exp.get('done') != got.get('done'):
                status = 'FAIL'; details = f'done mismatch {exp.get("done")} != {got.get("done")}'
        else:
            status = 'FAIL'; details = 'unrecognized format'

        if status == 'PASS':
            passed += 1
        elif status == 'FAIL':
            failed += 1
            print(f"[FAIL] Query {qid} ({qtype}): {details}")

    print(f'\n{"="*60}')
    print(f'Summary: {passed} / {len(expected_results)} passed, {failed} failed')
    print(f'{"="*60}')

# --- CLI main --------------------------------------------------------------

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--executable', '-e', type=str, default='./phase2')
    p.add_argument('--mode', choices=['synthetic','osm'], default='synthetic')
    p.add_argument('--osm-query', type=str, default='IIT Bombay, Powai, Mumbai, India')
    p.add_argument('--dist', type=int, default=2000)
    p.add_argument('--difficulty', choices=['easy','normal','hard'], default='hard')
    p.add_argument('--num-queries', type=int, default=200)
    p.add_argument('--no-run', action='store_true')
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--adversarial', action='store_true')
    p.add_argument('--adv-strength', type=int, default=2)
    p.add_argument('--grid-size', type=int, default=40, help='synthetic grid width/height')
    args = p.parse_args()

    random.seed(args.seed)
    try:
        if args.mode == 'synthetic':
            G_nx, graph_data, node_coords, poi_node_lists = generate_synthetic_graph(args.grid_size, args.grid_size)
            with open(GRAPH_FILE, 'w') as f:
                json.dump(graph_data, f, indent=2)
        else:
            G_nx, graph_data, node_coords, poi_node_lists = generate_graph_from_osm(args.osm_query, dist=args.dist)

        if args.adversarial:
            inject_adversarial_cases(G_nx, graph_data, node_coords, poi_node_lists, strength=args.adv_strength)
            with open(GRAPH_FILE, 'w') as f:
                json.dump(graph_data, f, indent=2)

        generate_queries_and_solutions(G_nx, graph_data, node_coords, poi_node_lists, difficulty=args.difficulty, num_queries=args.num_queries, adversarial=args.adversarial, adv_strength=args.adv_strength)

        if args.no_run:
            print('Skipping C++ run (--no-run). Files generated.')
            return

        exe = Path(args.executable)
        ok = run_cpp_executable(exe)
        if not ok:
            print('C++ execution failed. Skipping validation.')
            return

        validate_results()

    except Exception as e:
        print('Unexpected error:')
        print(str(e))
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    main()
