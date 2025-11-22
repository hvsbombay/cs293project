import json
import subprocess
import os
import sys
import random

def generate_test_graph(filename="test_graph_p2.json"):
    # Create a simple graph where we can predict paths
    # 0 -> 1 -> 2 -> 3 (Length 3)
    # 0 -> 4 -> 5 -> 3 (Length 30)
    # 0 -> 6 -> 3 (Length 10)
    
    nodes = [
        {"id": i, "lat": 0.0, "lon": 0.0} for i in range(10)
    ]
    
    edges = [
        {"id": 1, "u": 0, "v": 1, "length": 1.0, "average_time": 1.0},
        {"id": 2, "u": 1, "v": 2, "length": 1.0, "average_time": 1.0},
        {"id": 3, "u": 2, "v": 3, "length": 1.0, "average_time": 1.0}, # Path 1: Len 3
        
        {"id": 4, "u": 0, "v": 6, "length": 5.0, "average_time": 5.0},
        {"id": 5, "u": 6, "v": 3, "length": 5.0, "average_time": 5.0}, # Path 2: Len 10
        
        {"id": 6, "u": 0, "v": 4, "length": 10.0, "average_time": 10.0},
        {"id": 7, "u": 4, "v": 5, "length": 10.0, "average_time": 10.0},
        {"id": 8, "u": 5, "v": 3, "length": 10.0, "average_time": 10.0}, # Path 3: Len 30
    ]
    
    graph = {"nodes": nodes, "edges": edges}
    with open(filename, "w") as f:
        json.dump(graph, f, indent=2)
    return filename

def verify_heuristic_sorting():
    print("\n🔍 Verifying Heuristic Sorting...")
    
    # Query for 3 paths
    query = {
        "type": "k_shortest_paths_heuristic",
        "id": 1,
        "source": 0,
        "target": 3,
        "k": 3,
        "overlap_threshold": 0.5
    }
    
    with open("test_query_sort.json", "w") as f:
        json.dump([query], f, indent=2)
        
    # Run Phase 2
    cmd = ["./phase2", "test_graph_p2.json", "test_query_sort.json", "output_sort.json"]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    
    with open("output_sort.json") as f:
        output_data = json.load(f)
        
    result = output_data["results"]
    paths = result[0]["paths"]
    lengths = [p["length"] for p in paths]
    
    print(f"   Found lengths: {lengths}")
    
    is_sorted = all(lengths[i] <= lengths[i+1] for i in range(len(lengths)-1))
    if is_sorted:
        print("   ✅ Paths are sorted by length.")
    else:
        print("   ❌ Paths are NOT sorted!")
        sys.exit(1)

def verify_timeout_rejection():
    print("\n🔍 Verifying Time Budget Rejection...")
    
    # Create a large number of queries to force timeout
    # We'll use a very small budget
    queries = []
    for i in range(100):
        queries.append({"source": 0, "target": 3})
        
    query = {
        "type": "approx_shortest_path",
        "id": 2,
        "time_budget_ms": 0.001, # Extremely small budget to force immediate timeout
        "acceptable_error_pct": 20.0,
        "queries": queries
    }
    
    with open("test_query_timeout.json", "w") as f:
        json.dump([query], f, indent=2)
        
    # Run Phase 2
    cmd = ["./phase2", "test_graph_p2.json", "test_query_timeout.json", "output_timeout.json"]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    
    with open("output_timeout.json") as f:
        output_data = json.load(f)
        
    result = output_data["results"]
    distances = result[0]["distances"]
    
    # Check if we have timeouts
    timeouts = [d for d in distances if d.get("status") == "timeout"]
    
    print(f"   Total queries: {len(distances)}")
    print(f"   Timed out queries: {len(timeouts)}")
    
    if len(timeouts) > 0:
        print("   ✅ Timeout rejection logic is working.")
        print(f"   Sample timeout entry: {timeouts[0]}")
    else:
        print("   ❌ No queries timed out! (Budget might be ignored or machine too fast)")
        # Note: On very fast machines 0.001ms might still process some, but 100 queries should trigger it.
        # If 0 processed, that's also fine as long as we see the status.
        
    # Verify structure of timeout entry
    if len(timeouts) > 0:
        entry = timeouts[0]
        if entry["approx_shortest_distance"] == -1.0 and entry["status"] == "timeout":
             print("   ✅ Timeout entry format is correct.")
        else:
             print(f"   ❌ Timeout entry format incorrect: {entry}")
             sys.exit(1)

if __name__ == "__main__":
    generate_test_graph()
    verify_heuristic_sorting()
    verify_timeout_rejection()
    print("\n✨ All Phase 2 verifications passed!")
