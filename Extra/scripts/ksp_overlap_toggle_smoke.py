import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "test_graph_p2.json"
PHASE2 = ROOT / "phase2.exe"

queries_false = {
    "meta": {"ksp_count_self_in_overlap_penalty": False},
    "events": [
        {
            "id": "q_false",
            "type": "k_shortest_paths_heuristic",
            "source": 0,
            "target": 3,
            "k": 3,
            "overlap_threshold": 50.0
        }
    ]
}

queries_true = {
    "meta": {"ksp_count_self_in_overlap_penalty": True},
    "events": [
        {
            "id": "q_true",
            "type": "k_shortest_paths_heuristic",
            "source": 0,
            "target": 3,
            "k": 3,
            "overlap_threshold": 50.0
        }
    ]
}

qf = ROOT / "tests" / "ksp_toggle_queries_false.json"
qt = ROOT / "tests" / "ksp_toggle_queries_true.json"
outf = ROOT / "tests" / "ksp_toggle_output_false.json"
outt = ROOT / "tests" / "ksp_toggle_output_true.json"

with open(qf, "w") as f:
    json.dump(queries_false, f, indent=2)
with open(qt, "w") as f:
    json.dump(queries_true, f, indent=2)

# Run phase2 with false
cmd = [str(PHASE2), str(GRAPH), str(qf), str(outf)]
print("Running:", " ".join(cmd))
res = subprocess.run(cmd, capture_output=True, text=True)
if res.returncode != 0:
    print("phase2 failed (false):", res.stderr)
    sys.exit(2)

# Run phase2 with true
cmd = [str(PHASE2), str(GRAPH), str(qt), str(outt)]
print("Running:", " ".join(cmd))
res = subprocess.run(cmd, capture_output=True, text=True)
if res.returncode != 0:
    print("phase2 failed (true):", res.stderr)
    sys.exit(2)

with open(outf) as f:
    of = json.load(f)
with open(outt) as f:
    ot = json.load(f)

# Extract paths (first result)
def extract_paths(output_json):
    results = output_json.get("results", [])
    if not results:
        return []
    paths = results[0].get("paths", [])
    return [[p.get("path", []) for p in paths]]

paths_false = extract_paths(of)
paths_true = extract_paths(ot)

print("Paths with toggle=false:", paths_false)
print("Paths with toggle=true :", paths_true)

if paths_false != paths_true:
    print("SUCCESS: Path selections differ between toggle settings.")
    sys.exit(0)
else:
    print("NOTE: Path selections are identical for both settings.")
    sys.exit(0)
