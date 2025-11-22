#!/usr/bin/env python3
"""
Generate real-world test scenarios with dynamic road blocks
Simulates accidents, construction, flooding, etc.
"""
import json
import random
import math

def generate_realistic_graph(num_nodes=1000):
    """Generate a city-like graph with realistic road network"""
    nodes = []
    side = int(math.sqrt(num_nodes))
    step = 0.001
    
    for i in range(num_nodes):
        row = i // side
        col = i % side
        lat = 19.0 + row * step + random.uniform(-0.0002, 0.0002)
        lon = 72.8 + col * step + random.uniform(-0.0002, 0.0002)
        
        # Add realistic POIs
        pois = []
        if random.random() < 0.1:
            pois.append(random.choice(["hospital", "school", "mall", "restaurant"]))
        
        nodes.append({
            "id": i,
            "lat": lat,
            "lon": lon,
            "pois": pois
        })
    
    edges = []
    edge_id = 0
    
    # Connect to nearest neighbors (grid structure)
    for i in range(num_nodes):
        row = i // side
        col = i % side
        
        neighbors = []
        if row > 0: neighbors.append(i - side)
        if row < side - 1: neighbors.append(i + side)
        if col > 0: neighbors.append(i - 1)
        if col < side - 1: neighbors.append(i + 1)
        
        # Add some diagonal connections (shortcuts)
        if row > 0 and col > 0 and random.random() < 0.3:
            neighbors.append(i - side - 1)
        if row > 0 and col < side - 1 and random.random() < 0.3:
            neighbors.append(i - side + 1)
        
        # Add highways (long-range connections)
        if random.random() < 0.05:
            target = random.randint(0, num_nodes-1)
            if target != i and target < num_nodes:
                neighbors.append(target)
        
        for n in neighbors:
            if n >= num_nodes:
                continue
            
            d_lat = nodes[i]["lat"] - nodes[n]["lat"]
            d_lon = nodes[i]["lon"] - nodes[n]["lon"]
            dist_km = math.sqrt(d_lat**2 + d_lon**2) * 111.0
            
            # Determine road type and speed
            is_highway = abs(n - i) > side + 1
            road_type = "highway" if is_highway else "local"
            speed = 60.0 if is_highway else 30.0
            
            # Some roads are slower (narrow streets)
            if not is_highway and random.random() < 0.2:
                road_type = "narrow"
                speed = 20.0
            
            time_min = (dist_km / speed) * 60.0
            
            edges.append({
                "id": edge_id,
                "u": i,
                "v": n,
                "length": dist_km,
                "average_time": time_min,
                "oneway": False,
                "road_type": road_type
            })
            edge_id += 1
    
    return {"nodes": nodes, "edges": edges}, edge_id

def generate_orders_with_time_windows(num_orders, num_nodes):
    """Generate orders with realistic time constraints"""
    orders = []
    for i in range(num_orders):
        pickup = random.randint(0, num_nodes-1)
        dropoff = random.randint(0, num_nodes-1)
        while dropoff == pickup:
            dropoff = random.randint(0, num_nodes-1)
        
        orders.append({
            "order_id": i,
            "pickup": pickup,
            "dropoff": dropoff
        })
    
    return orders

def generate_road_blocks(num_edges, num_blocks):
    """Generate realistic road block scenarios"""
    blocks = []
    
    # Types of incidents
    incident_types = [
        {"reason": "accident", "duration_range": (300, 1800)},  # 5-30 min
        {"reason": "construction", "duration_range": (3600, 14400)},  # 1-4 hours
        {"reason": "flooding", "duration_range": (1800, 7200)},  # 30min-2hr
        {"reason": "traffic_jam", "duration_range": (600, 2400)},  # 10-40 min
        {"reason": "road_closure", "duration_range": (7200, 21600)},  # 2-6 hours
    ]
    
    for i in range(num_blocks):
        incident = random.choice(incident_types)
        edge_id = random.randint(0, num_edges - 1)
        
        # Start time: during delivery operations (0-4 hours)
        start_time = random.uniform(0, 14400)
        
        # Duration based on incident type
        duration = random.uniform(incident["duration_range"][0], incident["duration_range"][1])
        
        blocks.append({
            "edge_id": edge_id,
            "start_time": start_time,
            "duration": duration,
            "reason": incident["reason"]
        })
    
    return blocks

def create_scenario(name, num_nodes, num_orders, num_drivers, num_blocks):
    """Create a complete test scenario"""
    print(f"Generating {name}...")
    
    graph, num_edges = generate_realistic_graph(num_nodes)
    orders = generate_orders_with_time_windows(num_orders, num_nodes)
    blocks = generate_road_blocks(num_edges, num_blocks)
    
    # Save graph
    with open(f"tests/test_graph_{name}.json", "w") as f:
        json.dump(graph, f, indent=2)
    
    # Save queries (with fleet info)
    query = {
        "orders": orders,
        "fleet": {
            "num_delivery_guys": num_drivers,
            "depot_node": 0
        },
        "road_blocks": blocks  # NEW: Include road blocks in query
    }
    
    with open(f"tests/test_queries_{name}.json", "w") as f:
        json.dump(query, f, indent=2)
    
    print(f"  ✓ {num_nodes} nodes, {len(graph['edges'])} edges")
    print(f"  ✓ {num_orders} orders, {num_drivers} drivers")
    print(f"  ✓ {num_blocks} road blocks")
    
    # Print block summary
    block_summary = {}
    for block in blocks:
        reason = block["reason"]
        block_summary[reason] = block_summary.get(reason, 0) + 1
    
    print(f"  Block types: {', '.join([f'{k}:{v}' for k,v in block_summary.items()])}")
    
    return True

if __name__ == "__main__":
    print("🚧 Generating Real-World Test Scenarios with Road Blocks\n")
    
    scenarios = [
        # (name, nodes, orders, drivers, blocks)
        ("realistic_small", 200, 20, 5, 3),
        ("realistic_medium", 500, 50, 10, 8),
        ("realistic_large", 1000, 100, 20, 15),
        ("realistic_stress", 2000, 150, 25, 25),
        ("realistic_massive_5k", 5000, 300, 50, 50),
        ("realistic_massive_10k", 10000, 600, 100, 100),
        ("realistic_massive_20k", 20000, 1000, 200, 200),
    ]
    
    for name, nodes, orders, drivers, blocks in scenarios:
        create_scenario(name, nodes, orders, drivers, blocks)
        print()
    
    print("✅ All real-world scenarios generated!")
    print("\nScenarios include:")
    print("  • Accidents (5-30 min duration)")
    print("  • Construction (1-4 hours)")
    print("  • Flooding (30 min-2 hours)")
    print("  • Traffic jams (10-40 min)")
    print("  • Road closures (2-6 hours)")
