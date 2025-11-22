import json
import random
import math

def generate_large_graph(num_nodes=10000, num_edges_factor=3):
    nodes = []
    # Generate nodes in a grid-like fashion with some noise to simulate a city
    # Lat/Lon around Mumbai (19.0, 72.8)
    side = int(math.sqrt(num_nodes))
    step = 0.001 # approx 100m
    
    for i in range(num_nodes):
        row = i // side
        col = i % side
        lat = 19.0 + row * step + random.uniform(-0.0002, 0.0002)
        lon = 72.8 + col * step + random.uniform(-0.0002, 0.0002)
        nodes.append({
            "id": i,
            "lat": lat,
            "lon": lon,
            "pois": []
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
        
        # Add some random long-range connections (highways)
        if random.random() < 0.05:
            target = random.randint(0, num_nodes-1)
            if target != i and target < len(nodes):
                neighbors.append(target)
                
        for n in neighbors:
            if n >= len(nodes):
                continue
            # Calculate distance
            d_lat = nodes[i]["lat"] - nodes[n]["lat"]
            d_lon = nodes[i]["lon"] - nodes[n]["lon"]
            dist_km = math.sqrt(d_lat**2 + d_lon**2) * 111.0
            
            speed = 30.0 # km/h
            if abs(n - i) > side + 1: speed = 60.0 # Highway
            
            time_min = (dist_km / speed) * 60.0
            
            edges.append({
                "id": edge_id,
                "u": i,
                "v": n,
                "length": dist_km,
                "average_time": time_min,
                "oneway": False,
                "road_type": "highway" if speed > 40 else "local"
            })
            edge_id += 1
            
    return {"nodes": nodes, "edges": edges}

def generate_queries(num_orders=1000, num_drivers=50, num_nodes=10000):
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
        
    return {
        "orders": orders,
        "fleet": {
            "num_delivery_guys": num_drivers,
            "depot_node": 0
        }
    }

if __name__ == "__main__":
    test_scenarios = [
        # (nodes, orders, drivers, name_suffix)
        (5000, 50, 10, "5k_50"),
        (10000, 100, 20, "10k_100"),
        (10000, 200, 30, "10k_200"),
        (15000, 150, 25, "15k_150"),
        (20000, 250, 40, "20k_250"),
    ]
    
    for nodes, orders, drivers, suffix in test_scenarios:
        print(f"Generating {nodes} node graph with {orders} orders...")
        graph = generate_large_graph(nodes)
        with open(f"benchmark_graph_{suffix}.json", "w") as f:
            json.dump(graph, f, indent=2)
            
        queries = generate_queries(orders, drivers, nodes)
        with open(f"benchmark_queries_{suffix}.json", "w") as f:
            json.dump(queries, f, indent=2)
        print(f"  ✓ Saved benchmark_{suffix}")
        
    print("\n✅ All massive test datasets generated!")
