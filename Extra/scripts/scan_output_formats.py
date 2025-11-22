#!/usr/bin/env python3
"""Scan JSON files and report whether they follow the top-level `meta` + `results` output format.

Usage: python scripts/scan_output_formats.py
"""

from pathlib import Path
import json
import sys


def is_output_format(obj):
    return isinstance(obj, dict) and 'meta' in obj and 'results' in obj


def is_input_events_format(obj):
    return isinstance(obj, dict) and 'meta' in obj and 'events' in obj


def main():
    repo = Path('.').resolve()
    json_files = list(repo.rglob('*.json'))

    outputs_ok = []
    outputs_bad = []
    inputs_ok = []
    others = []
    parse_errors = []

    for p in sorted(json_files):
        # skip node_modules or hidden dirs if any
        if any(part.startswith('.') for part in p.parts):
            continue

        try:
            with p.open('r', encoding='utf-8') as fh:
                data = json.load(fh)
        except Exception as e:
            parse_errors.append((str(p), str(e)))
            continue

        if is_output_format(data):
            outputs_ok.append(str(p))
        elif is_input_events_format(data):
            inputs_ok.append(str(p))
        else:
            # Heuristic: if file name contains output or result, call it an expected output
            name = p.name.lower()
            if 'output' in name or 'results' in name or 'preproc_time' in name or name.startswith('output_'):
                outputs_bad.append(str(p))
            else:
                others.append(str(p))

    print('Scan summary:')
    print(f'  Total JSON files scanned: {len(json_files)}')
    print(f'  Files with top-level meta+results: {len(outputs_ok)}')
    print(f'  Files with top-level meta+events (inputs): {len(inputs_ok)}')
    print(f'  Files that look like outputs but DO NOT have meta+results: {len(outputs_bad)}')
    print(f'  Other JSON files (graphs, configs, etc.): {len(others)}')
    print(f'  Parse errors: {len(parse_errors)}')
    print()

    if outputs_bad:
        print('Files that look like outputs but are missing top-level meta+results:')
        for f in outputs_bad:
            print('  -', f)
        print()

    if outputs_ok:
        print('Sample of files with correct meta+results (up to 10):')
        for f in outputs_ok[:10]:
            print('  -', f)
        print()

    if inputs_ok:
        print('Sample of files with input meta+events (up to 10):')
        for f in inputs_ok[:10]:
            print('  -', f)
        print()

    if parse_errors:
        print('Files with parse errors:')
        for f, err in parse_errors:
            print('  -', f, '->', err)


if __name__ == '__main__':
    main()
