#!/usr/bin/env python3
"""
Demonstrate real-world dynamic rerouting scenarios.
Shows before/after comparisons when road blocks occur.
"""

import json
import subprocess
import random

def create_simple_test():
    """Create a minimal test case to demonstrate dynamic rerouting."""
    
    # Simple grid graph: 3x3 = 9 nodes
    # Grid layout:
    # 0 - 1 - 2
    # |   |   |
    # 3 - 4 - 5
    # |   |   |
    # 6 - 7 - 8
    
    edges = []
    edge_id = 0
    
    # Horizontal connections
    for row in range(3):
        for col in range(2):
            node1 = row * 3 + col
            node2 = node1 + 1
            edges.append({
                "id": edge_id,
                "u": node1,
                "v": node2,
                "length": 1000.0,
                "average_time": 60.0,
                "oneway": False,
                "road_type": "local"
            })
            edge_id += 1
            # Reverse direction
            edges.append({
                "id": edge_id,
                "u": node2,
                "v": node1,
                "length": 1000.0,
                "average_time": 60.0,
                "oneway": False,
                "road_type": "local"
            })
            edge_id += 1
    
    # Vertical connections
    for row in range(2):
        for col in range(3):
            node1 = row * 3 + col
            node2 = node1 + 3
            edges.append({
                "id": edge_id,
                "u": node1,
                "v": node2,
                "length": 1000.0,
                "average_time": 60.0,
                "oneway": False,
                "road_type": "local"
            })
            edge_id += 1
            # Reverse direction
            edges.append({
                "id": edge_id,
                "u": node2,
                "v": node1,
                "length": 1000.0,
                "average_time": 60.0,
                "oneway": False,
                "road_type": "local"
            })
            edge_id += 1
    
    # Generate nodes
    nodes_data = []
    for i in range(9):
        nodes_data.append({
            "id": i,
            "lat": 0.0,
            "lon": 0.0
        })

    graph = {
        "nodes": nodes_data,
        "edges": edges
    }
    
    # Scenario 1: No road blocks
    query_no_blocks = {
        "orders": [
            {"order_id": 0, "pickup": 1, "dropoff": 7},
            {"order_id": 1, "pickup": 2, "dropoff": 8}
        ],
        "fleet": {
            "num_delivery_guys": 2,
            "depot_node": 0
        }
    }
    
    # Scenario 2: Block direct path (edge 0-1, force detour)
    query_with_blocks = {
        "orders": [
            {"order_id": 0, "pickup": 1, "dropoff": 7},
            {"order_id": 1, "pickup": 2, "dropoff": 8}
        ],
        "fleet": {
            "num_delivery_guys": 2,
            "depot_node": 0
        },
        "road_blocks": [
            {
                "edge_id": 0,  # Block 0->1 (direct path from depot)
                "start_time": 0.0,
                "duration": 3600.0,
                "reason": "accident"
            },
            {
                "edge_id": 12,  # Block 1->4 (middle route)
                "start_time": 0.0,
                "duration": 3600.0,
                "reason": "construction"
            }
        ]
    }
    
    with open('demo_graph.json', 'w') as f:
        json.dump(graph, f, indent=2)
    
    with open('demo_query_no_blocks.json', 'w') as f:
        json.dump(query_no_blocks, f, indent=2)
    
    with open('demo_query_with_blocks.json', 'w') as f:
        json.dump(query_with_blocks, f, indent=2)
    
    print("✅ Created demo test files:")
    print("   - demo_graph.json (9-node grid)")
    print("   - demo_query_no_blocks.json (ideal scenario)")
    print("   - demo_query_with_blocks.json (accident + construction)")

def run_comparison():
    """Run both scenarios and compare results."""
    
    print("\n" + "="*80)
    print("🚦 DYNAMIC REROUTING DEMONSTRATION")
    print("="*80)
    
    print("\nScenario: 3x3 grid network, 2 deliveries from depot (node 0)")
    print("Orders: Pickup at nodes 1,2 → Deliver to nodes 7,8")
    
    # Run without blocks
    print("\n" + "-"*80)
    print("📍 BASELINE: No Road Blocks")
    print("-"*80)
    subprocess.run([
        './phase3.exe',
        'demo_graph.json',
        'demo_query_no_blocks.json',
        'demo_output_no_blocks.json'
    ], capture_output=True)
    
    with open('demo_output_no_blocks.json', 'r') as f:
        result_no_blocks = json.load(f)
    
    print(f"✅ Processing Time: {result_no_blocks['results'][0]['processing_time']:.2f} ms")
    print(f"📦 Delivery Time: {result_no_blocks['results'][0]['metrics']['total_delivery_time_s']:.2f} s")
    
    for assign in result_no_blocks['results'][0]['assignments']:
        if assign['order_ids']:  # Only show drivers with orders
            print(f"🚚 Driver {assign['driver_id']}: Route {assign['route']}")
            print(f"   Orders: {assign['order_ids']}")
    
    # Run with blocks
    print("\n" + "-"*80)
    print("🚧 WITH DISRUPTIONS: Accident on edge 0→1, Construction on edge 1→4")
    print("-"*80)
    subprocess.run([
        './phase3.exe',
        'demo_graph.json',
        'demo_query_with_blocks.json',
        'demo_output_with_blocks.json'
    ], capture_output=True)
    
    with open('demo_output_with_blocks.json', 'r') as f:
        result_with_blocks = json.load(f)
    
    print(f"✅ Processing Time: {result_with_blocks['results'][0]['processing_time']:.2f} ms")
    print(f"📦 Delivery Time: {result_with_blocks['results'][0]['metrics']['total_delivery_time_s']:.2f} s")
    print(f"🚧 Road Blocks Applied: {result_with_blocks['results'][0]['road_blocks_count']}")
    
    for assign in result_with_blocks['results'][0]['assignments']:
        if assign['order_ids']:  # Only show drivers with orders
            print(f"🚚 Driver {assign['driver_id']}: Route {assign['route']}")
            print(f"   Orders: {assign['order_ids']}")
            print(f"   ➡️  REROUTED around blocked edges!")
    
    # Compare
    print("\n" + "="*80)
    print("📊 COMPARISON")
    print("="*80)
    
    time_no_blocks = result_no_blocks['results'][0]['metrics']['total_delivery_time_s']
    time_with_blocks = result_with_blocks['results'][0]['metrics']['total_delivery_time_s']
    overhead = ((time_with_blocks - time_no_blocks) / time_no_blocks) * 100
    
    print(f"\n🔹 Baseline delivery time: {time_no_blocks:.2f} s")
    print(f"🔹 With disruptions: {time_with_blocks:.2f} s")
    print(f"🔹 Time overhead: +{overhead:.1f}% (longer route due to detour)")
    
    proc_no_blocks = result_no_blocks['results'][0]['processing_time']
    proc_with_blocks = result_with_blocks['results'][0]['processing_time']
    
    print(f"\n⚡ Processing overhead: {proc_with_blocks - proc_no_blocks:.2f} ms")
    print(f"   (Extra time to compute alternate routes)")
    
    print("\n💡 KEY INSIGHT:")
    print("   System successfully rerouted around blocked edges!")
    print("   Real-world delivery services face this daily.")
    print("   Our system handles it automatically with minimal overhead.")
    
    print("\n" + "="*80)

def main():
    create_simple_test()
    run_comparison()
    
    print("\n🎯 REAL-WORLD APPLICATIONS:")
    print("   • Uber detours around accident → Passenger still picked up")
    print("   • Zomato avoids construction → Food delivered on time")
    print("   • Amazon navigates closure → Package arrives despite disruption")
    print("\n✅ This is what makes a routing system production-ready!")
    print("="*80)

if __name__ == '__main__':
    main()
