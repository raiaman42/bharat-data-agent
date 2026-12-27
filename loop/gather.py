#!/usr/bin/env python3
"""Add the public site's failed questions to a private list: python3 loop/gather.py --from <clone of the private repository> --to <folder>

The folder's misses.db also remembers which questions are fixed or skipped. Running this again changes nothing.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def read(folder):
    """Rows from every file. The text comes from strangers, so a damaged file or row is left out, not trusted."""
    for p in sorted(Path(folder).glob("site/*.json")):
        try:
            rows = json.loads(p.read_text("utf-8"))
        except ValueError:
            print(f"Skipped {p.name}: it is not valid JSON")
            continue
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and isinstance(r.get("question"), str) and isinstance(r.get("reasons"), list) \
                    and all(isinstance(r.get(k), (int, float)) for k in ("first", "last")):
                yield dict(r, source="site")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", required=True)
    ap.add_argument("--to", required=True)
    a = ap.parse_args()
    os.environ["BHARAT_PRIVATE"] = str(Path(a.to).resolve())
    from app import misses
    print(f"New or asked again: {misses.merge(read(a.source))}. Open: {len(misses.export(status='open'))}")


if __name__ == "__main__":
    main()
