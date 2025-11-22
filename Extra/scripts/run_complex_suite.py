import json
import os
import subprocess
import sys
import time
from typing import Tuple

SUITE_OUTPUT_DIR = os.path.join("Extra", "scripts", "suite_outputs")

SUITE = [
    {
        "name": "phase1_small",
        "exe": "phase1.exe",
        "graph": "Testcases/Phase1/graph_small.json",
        "queries": "Testcases/Phase1/queries_small.json",
        "output": os.path.join(SUITE_OUTPUT_DIR, "phase1_small.json"),
        "notes": "Phase 1 curated sample covering SP + KNN + updates",
    },
    {
        "name": "phase2_small",
        "exe": "phase2.exe",
        "graph": "Testcases/Phase2/graph_small.json",
        "queries": "Testcases/Phase2/queries_small.json",
        "output": os.path.join(SUITE_OUTPUT_DIR, "phase2_small.json"),
        "notes": "Phase 2 curated sample with KSP + heuristics",
    },
    {
        "name": "phase3_complex",
        "exe": "phase3.exe",
        "graph": "Testcases/Phase3/graph_complex.json",
        "queries": "Testcases/Phase3/queries_complex.json",
        "output": os.path.join(SUITE_OUTPUT_DIR, "phase3_complex.json"),
        "notes": "Phase 3 generated complex scenarios (5 workloads)",
    },
    {
        "name": "phase3_demo_blocks",
        "exe": "phase3.exe",
        "graph": "Testcases/Phase3/demo_graph.json",
        "queries": "Testcases/Phase3/demo_query_with_blocks.json",
        "output": os.path.join(SUITE_OUTPUT_DIR, "phase3_demo.json"),
        "notes": "Phase 3 road-block stress demo",
    },
]


def count_events(path: str) -> Tuple[int, str]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return -1, "unreadable"

    if isinstance(data, list):
        return len(data), "array"

    if isinstance(data, dict):
        if "events" in data and isinstance(data["events"], list):
            return len(data["events"]), "events"
        if "orders" in data:
            return 1, "single"
    return -1, "unknown"


def ensure_output_path(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)


def run_case(case: dict) -> dict:
    ensure_output_path(case["output"])

    cmd = [case["exe"], case["graph"], case["queries"], case["output"]]
    start = time.perf_counter()
    result = subprocess.run(cmd, capture_output=True, text=True)
    duration = time.perf_counter() - start

    success = result.returncode == 0
    error = result.stderr.strip()

    json_ok = False
    if success and os.path.exists(case["output"]):
        try:
            with open(case["output"], "r", encoding="utf-8") as f:
                json.load(f)
            json_ok = True
        except json.JSONDecodeError as exc:
            error = f"Output JSON invalid: {exc}"
            success = False

    event_count, mode = count_events(case["queries"])

    return {
        "name": case["name"],
        "success": success and json_ok,
        "duration": duration,
        "event_count": event_count,
        "input_mode": mode,
        "output": case["output"],
        "notes": case["notes"],
        "stderr": error,
    }


def main() -> None:
    summaries = []
    failures = []

    for case in SUITE:
        print(f"\n=== Running {case['name']} ===")
        summary = run_case(case)
        summaries.append(summary)
        if summary["success"]:
            print(
                f"PASS [{summary['name']}] :: {summary['event_count']} events ({summary['input_mode']}), "
                f"{summary['duration']:.2f}s"
            )
        else:
            print(f"FAIL [{summary['name']}] :: {summary['stderr']}")
            failures.append(summary)

    print("\n=== Complex Suite Summary ===")
    for summary in summaries:
        status = "PASS" if summary["success"] else "FAIL"
        print(
            f"{status:4} :: {summary['name']:<20} :: {summary['event_count']:>5} events :: "
            f"{summary['duration']:.2f}s :: {summary['notes']}"
        )

    if failures:
        print("\n❌ Some testcases failed. See details above.")
        sys.exit(1)

    print("\n✅ All complex suite testcases passed!")


if __name__ == "__main__":
    main()
