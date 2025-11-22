import json
import subprocess
import os
import sys
from pathlib import Path

def load_json(path):
    try:
        with open(path, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading {path}: {e}")
        return None

def compare_results(actual, expected, phase):
    if not actual or not expected:
        return False, "Missing data"
    
    actual_results = {r['id']: r for r in actual.get('results', [])}
    expected_results = {r['id']: r for r in expected.get('results', [])}
    
    passed = 0
    failed = 0
    missing = 0
    
    details = []
    
    for eid, exp_res in expected_results.items():
        if eid not in actual_results:
            missing += 1
            details.append(f"ID {eid}: Missing in actual output")
            continue
            
        act_res = actual_results[eid]
        
        # Comparison logic depends on query type, but we can check common fields
        match = True
        reason = ""
        
        # Check distance/length if present
        if 'minimum_distance' in exp_res and 'minimum_distance' in act_res:
            if abs(exp_res['minimum_distance'] - act_res['minimum_distance']) > 1e-3:
                match = False
                reason = f"Dist mismatch: Exp {exp_res['minimum_distance']}, Act {act_res['minimum_distance']}"
        
        # Check path if present
        if 'path' in exp_res and 'path' in act_res:
            # If paths are different, check if distances are same (multiple shortest paths)
            if exp_res['path'] != act_res['path']:
                dist_match = False
                if 'minimum_distance' in exp_res and 'minimum_distance' in act_res:
                     if abs(exp_res['minimum_distance'] - act_res['minimum_distance']) < 1e-3:
                         dist_match = True
                
                if not dist_match:
                    match = False
                    reason += f" Path mismatch (and dist diff)"
                else:
                    # Warn but pass
                    # reason += f" Path diff but dist same"
                    pass
        
        # Check KNN nodes
        if 'nodes' in exp_res and 'nodes' in act_res:
            if exp_res['nodes'] != act_res['nodes']:
                # Check if it's just a tie-breaking issue
                # We need to know the distances of these nodes to verify.
                # But the output usually just has node IDs for KNN.
                # If we don't have distances in output, we can't verify ties easily without the graph.
                # However, usually KNN output in this project is just a list of IDs.
                
                # Let's assume it's a mismatch for now, but maybe print the diff
                match = False
                reason += f" KNN nodes mismatch: Exp {exp_res['nodes'][:3]}..., Act {act_res['nodes'][:3]}..."
                
        if match:
            passed += 1
        else:
            failed += 1
            details.append(f"ID {eid}: Failed. {reason}")
            
    return True, f"Passed: {passed}, Failed: {failed}, Missing: {missing}", details

def run_test(phase_exe, graph_file, query_file, expected_file):
    print(f"Running {phase_exe} with {graph_file} and {query_file}...")
    
    output_file = "temp_output.json"
    
    cmd = [phase_exe, graph_file, query_file, output_file]
    
    try:
        # Capture stderr to avoid cluttering output
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"Execution failed: {result.stderr}")
            return
            
        actual = load_json(output_file)
        expected = load_json(expected_file)
        
        success, summary, details = compare_results(actual, expected, phase_exe)
        print(summary)
        if "Failed: 0" not in summary or "Missing: 0" not in summary:
             # Print first few failures
             for d in details[:10]:
                 print(f"  {d}")
             if len(details) > 10:
                 print(f"  ... and {len(details)-10} more failures")
                 
    except Exception as e:
        print(f"Test failed with exception: {e}")
    finally:
        if os.path.exists(output_file):
            os.remove(output_file)

def main():
    base_dir = "Testcases"
    
    tests = [
        # Phase 1
        ("Phase-1/phase1.exe", "graph.json", "queries.json", "output.json"),
        ("Phase-1/phase1.exe", "graph1.json", "queries1.json", "output1.json"),
        ("Phase-1/phase1.exe", "graph2.json", "queries2.json", "output2.json"),
        ("Phase-1/phase1.exe", "input.json", "queries3.json", "output_expected.json"),
        
        # Phase 2
        ("Phase-2/phase2.exe", "graph_test.json", "queries_test.json", "out_test.json"),
        ("Phase-2/phase2.exe", "graph22.json", "queries22.json", "output_og.json"),
        ("Phase-2/phase2.exe", "graph_p21.json", "queries_p21.json", "prabhat_output.json"),
    ]
    
    for exe, graph, query, expected in tests:
        g_path = os.path.join(base_dir, graph)
        q_path = os.path.join(base_dir, query)
        e_path = os.path.join(base_dir, expected)
        
        if not os.path.exists(g_path) or not os.path.exists(q_path) or not os.path.exists(e_path):
            print(f"Skipping {graph}+{query}: Files not found")
            continue
            
        run_test(f".\\{exe}", g_path, q_path, e_path)
        print("-" * 40)

if __name__ == "__main__":
    main()
