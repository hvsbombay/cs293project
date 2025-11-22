#!/usr/bin/env python3
"""Normalize a set of JSON files to top-level `meta` + `results` format.

Backs up each original file to `<file>.bak` before overwriting.

Usage:
  python scripts/normalize_outputs.py <file1.json> <file2.json> ...

If no files are provided, exits with usage message.
"""

from pathlib import Path
import json
import sys


def is_output_format(obj):
    return isinstance(obj, dict) and 'meta' in obj and 'results' in obj


def normalize(data, id_hint):
    # If already correct, return as-is
    if is_output_format(data):
        return data

    # Wrap primitives or objects into results array
    if isinstance(data, list):
        results = data
    else:
        results = [data]

    return {'meta': {'id': id_hint}, 'results': results}


def main():
    args = sys.argv[1:]
    if not args:
        print('Usage: python scripts/normalize_outputs.py <file1.json> <file2.json> ...')
        sys.exit(2)

    for p in args:
        path = Path(p)
        if not path.exists():
            print(f'SKIP (missing): {path}')
            continue

        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except Exception as e:
            print(f'ERROR parsing {path}: {e}')
            continue

        if is_output_format(data):
            print(f'OK (already): {path}')
            continue

        normalized = normalize(data, path.stem)

        # Backup original
        bak = path.with_suffix(path.suffix + '.bak')
        if not bak.exists():
            path.rename(bak)
            print(f'Backed up {path} -> {bak}')
        else:
            # If backup already exists, still overwrite original
            print(f'Backup already exists: {bak}; overwriting original from backup')
            path.unlink()

        # Write normalized to original path
        path.write_text(json.dumps(normalized, indent=2), encoding='utf-8')
        print(f'Normalized: {path}')


if __name__ == '__main__':
    main()
