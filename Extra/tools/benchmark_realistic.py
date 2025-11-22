#!/usr/bin/env python3
"""
Benchmark realistic routing scenarios with road blocks.
Tests dynamic rerouting capabilities under real-world disruptions.
"""

import json
import subprocess
import time
from pathlib import Path

def run_scenario(graph_file, queries_file, output_file):
    """Run a single realistic scenario."""
    cmd = ['./phase3.exe', graph_file, queries_file, output_file]
    
    start = time.time()
    result = subprocess.run(cmd, capture_output=True, text=True)
    wall_time = time.time() - start
    
    if result.returncode != 0:
        print(f"❌ Error running {graph_file}")
        print(result.stderr)
        return None
    
    # Parse results
    with open(output_file, 'r') as f:
        data = json.load(f)
    
    # Parse graph metadata
    with open(graph_file, 'r') as f:
        graph_data = json.load(f)
        num_nodes = len(graph_data.get('nodes', []))
        if num_nodes == 0:
            num_nodes = graph_data.get('num_nodes', 0)
    
    # Parse query metadata
    with open(queries_file, 'r') as f:
        query_data = json.load(f)
        
    if 'orders' in query_data:
        # Single query format (generated scenarios)
        num_orders = len(query_data['orders'])
        num_drivers = query_data['fleet'].get('num_delivery_guys', query_data['fleet'].get('num_delievery_guys', 1))
    else:
        # Benchmark format (list of queries)
        num_orders = len(query_data.get('queries', [{}])[0].get('orders', []))
        num_drivers = query_data.get('queries', [{}])[0].get('num_drivers', 0)
    
    result_data = data['results'][0]
    
    return {
        'nodes': num_nodes,
        'edges': len(graph_data.get('edges', [])),
        'orders': num_orders,
        'drivers': num_drivers,
        'road_blocks': result_data.get('road_blocks_count', 0),
        'processing_time': result_data['processing_time'],
        'wall_time': wall_time,
        'delivery_time': result_data['metrics']['total_delivery_time_s'],
        'status': 'SUCCESS'
    }

def main():
    scenarios = [
        {
            'name': 'Realistic Small',
            'graph': 'tests/test_graph_realistic_small.json',
            'queries': 'tests/test_queries_realistic_small.json',
            'output': 'output_realistic_small.json'
        },
        {
            'name': 'Realistic Medium',
            'graph': 'tests/test_graph_realistic_medium.json',
            'queries': 'tests/test_queries_realistic_medium.json',
            'output': 'output_realistic_medium.json'
        },
        {
            'name': 'Realistic Large',
            'graph': 'tests/test_graph_realistic_large.json',
            'queries': 'tests/test_queries_realistic_large.json',
            'output': 'output_realistic_large.json'
        },
        {
            'name': 'Realistic Stress',
            'graph': 'tests/test_graph_realistic_stress.json',
            'queries': 'tests/test_queries_realistic_stress.json',
            'output': 'output_realistic_stress.json'
        },
        {
            'name': 'Realistic Massive 5k',
            'graph': 'tests/test_graph_realistic_massive_5k.json',
            'queries': 'tests/test_queries_realistic_massive_5k.json',
            'output': 'output_realistic_massive_5k.json'
        },
        {
            'name': 'Realistic Massive 10k',
            'graph': 'tests/test_graph_realistic_massive_10k.json',
            'queries': 'tests/test_queries_realistic_massive_10k.json',
            'output': 'output_realistic_massive_10k.json'
        },
        {
            'name': 'Realistic Massive 20k',
            'graph': 'tests/test_graph_realistic_massive_20k.json',
            'queries': 'tests/test_queries_realistic_massive_20k.json',
            'output': 'output_realistic_massive_20k.json'
        }
    ]
    
    print("=" * 80)
    print("🚦 REALISTIC ROUTING BENCHMARK - Dynamic Road Blocks")
    print("=" * 80)
    print("\nSimulating real-world scenarios:")
    print("  • Accidents (5-30 min)")
    print("  • Construction (1-4 hrs)")
    print("  • Flooding (30 min - 2 hrs)")
    print("  • Traffic jams (10-40 min)")
    print("  • Road closures (2-6 hrs)")
    print("\n" + "-" * 80)
    
    results = []
    
    for scenario in scenarios:
        print(f"\n🔧 Testing: {scenario['name']}")
        print(f"   Graph: {scenario['graph']}")
        
        result = run_scenario(
            scenario['graph'],
            scenario['queries'],
            scenario['output']
        )
        
        if result:
            results.append({
                'scenario': scenario['name'],
                **result
            })
            
            print(f"   ✅ {result['nodes']} nodes, {result['edges']} edges")
            print(f"   🚚 {result['orders']} orders, {result['drivers']} drivers")
            print(f"   🚧 {result['road_blocks']} active road blocks")
            print(f"   ⏱️  Processing: {result['processing_time']:.2f} ms")
            
            if result['delivery_time'] is not None:
                print(f"   📦 Delivery time: {result['delivery_time']:.2f} s")
            else:
                print(f"   📦 Delivery time: N/A (Unreachable/Blocked)")
        else:
            results.append({
                'scenario': scenario['name'],
                'status': 'FAILED'
            })
    
    # Summary
    print("\n" + "=" * 80)
    print("📊 REALISTIC ROUTING PERFORMANCE SUMMARY")
    print("=" * 80)
    
    successful = [r for r in results if r.get('status') == 'SUCCESS']
    
    if successful:
        print(f"\n{'Scenario':<20} {'Nodes':<8} {'Orders':<8} {'Blocks':<8} {'Time (ms)':<12} {'Status'}")
        print("-" * 80)
        
        for r in results:
            if r.get('status') == 'SUCCESS':
                print(f"{r['scenario']:<20} {r['nodes']:<8} {r['orders']:<8} "
                      f"{r['road_blocks']:<8} {r['processing_time']:<12.2f} ✅")
            else:
                print(f"{r['scenario']:<20} {'N/A':<8} {'N/A':<8} {'N/A':<8} {'N/A':<12} ❌")
        
        print("\n" + "-" * 80)
        print(f"Success Rate: {len(successful)}/{len(results)} ({100*len(successful)//len(results)}%)")
        
        avg_time = sum(r['processing_time'] for r in successful) / len(successful)
        total_blocks = sum(r['road_blocks'] for r in successful)
        
        print(f"Average Processing Time: {avg_time:.2f} ms")
        print(f"Total Road Blocks Handled: {total_blocks}")
        
        # Key insights
        print("\n" + "=" * 80)
        print("🎯 KEY INSIGHTS - Real-World Resilience")
        print("=" * 80)
        
        small = next((r for r in successful if 'Small' in r['scenario']), None)
        stress = next((r for r in successful if 'Stress' in r['scenario']), None)
        
        if small:
            print(f"\n✅ Small Networks (200 nodes, {small['road_blocks']} blocks):")
            print(f"   • Handles accidents/construction in {small['processing_time']:.2f} ms")
            print(f"   • Fast rerouting for urban delivery zones")
        
        if stress:
            print(f"\n✅ Stress Test (2000 nodes, {stress['road_blocks']} blocks):")
            print(f"   • Manages {stress['road_blocks']} simultaneous disruptions")
            print(f"   • Processes in {stress['processing_time']:.2f} ms ({stress['processing_time']/1000:.3f}s)")
            print(f"   • Real-time feasibility for city-wide operations")
        
        print("\n💡 Production-Ready Features:")
        print("   • Dynamic edge removal during active disruptions")
        print("   • Automatic cache invalidation on topology changes")
        print("   • Thread-safe road block management")
        print("   • Time-based block expiration and restoration")
        print("   • Supports 5 real-world incident types")
        
        print("\n🚀 Real-World Applications:")
        print("   • Google Maps: Navigate around accidents")
        print("   • Uber/Lyft: Reroute during traffic jams")
        print("   • Swiggy/Zomato: Adapt to construction zones")
        print("   • Amazon/FedEx: Handle road closures")
        
    else:
        print("\n❌ All scenarios failed!")
    
    # Save results
    output_file = 'realistic_benchmark_results.json'
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"\n📄 Full results saved to: {output_file}")
    print("=" * 80)

if __name__ == '__main__':
    main()
