import subprocess
import os
import json
import sys

def run_command(cmd):
    print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"FAILED. Return code: {result.returncode}")
        print(f"Stderr: {result.stderr}")
        return False
    print("SUCCESS.")
    return True

def verify_json(path):
    if not os.path.exists(path):
        print(f"FAILED: Output file {path} does not exist.")
        return False
    try:
        with open(path, 'r') as f:
            json.load(f)
        print(f"SUCCESS: {path} is valid JSON.")
        return True
    except json.JSONDecodeError as e:
        print(f"FAILED: {path} is invalid JSON. {e}")
        return False

def main():
    # Clean up previous outputs
    outputs = ["output_p1_verify.json", "output_p2_verify.json", "output_p3_verify.json"]
    for f in outputs:
        if os.path.exists(f):
            os.remove(f)

    print("=== Phase 1 Verification ===")
    if not run_command(["Phase-1/phase1.exe", "graph.json", "bench_queries_p1.json", "output_p1_verify.json"]):
        sys.exit(1)
    if not verify_json("output_p1_verify.json"):
        sys.exit(1)

    print("\n=== Phase 2 Verification ===")
    if not run_command(["Phase-2/phase2.exe", "graph.json", "queries.json", "output_p2_verify.json"]):
        sys.exit(1)
    if not verify_json("output_p2_verify.json"):
        sys.exit(1)

    print("\n=== Phase 3 Verification ===")
    if not run_command(["Phase-3/phase3.exe", "demo_graph.json", "demo_query_no_blocks.json", "output_p3_verify.json"]):
        sys.exit(1)
    if not verify_json("output_p3_verify.json"):
        sys.exit(1)

    print("\nAll phases verified successfully!")

if __name__ == "__main__":
    main()
