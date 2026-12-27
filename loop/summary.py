#!/usr/bin/env python3
"""Write the day-wise summary of failed questions into README.md: python3 loop/summary.py --misses data/misses.db

The README is public, so the table holds only counts and kinds of failure, never a question. A day is a day in India, and a
question counts once, on the day it first failed. Days that are not in the given files keep the row they have.
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"
START, END = "<!-- failed questions: start -->", "<!-- failed questions: end -->"
INDIA = timezone(timedelta(hours=5, minutes=30))
HEAD = "| Day | New failed questions | Fixed | Not fixed yet | Skipped | Kinds of failure |\n|---|---|---|---|---|---|"
KINDS = {"refused": "refused", "no data": "no data", "slow": "slow", "error": "error", "graph not understood": "graph not understood",
         "figures not in the data": "figures not in the data", "not helpful": "marked not helpful", "marked not helpful": "marked not helpful",
         "stopped after a long wait": "stopped after a long wait", "no answer on the site": "no answer", "wrong answer": "wrong answer"}


def load(paths):
    rows = {}
    for p in paths:
        with closing(sqlite3.connect(f"file:{Path(p).resolve()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            for r in db.execute("SELECT key, reasons, first, status, note FROM misses"):
                if r["note"] != "install test":
                    rows[r["key"]] = dict(r)
    return rows.values()


def day_rows(rows):
    """{date: table row}"""
    days = {}
    for r in rows:
        days.setdefault(datetime.fromtimestamp(r["first"], INDIA).date(), []).append(r)
    out = {}
    for day, rs in days.items():
        status = Counter(r["status"] for r in rs)
        # A reason comes from the app or the public site, so only known words may reach the README.
        kinds = Counter(k for r in rs for k in {KINDS.get(x, "other") for x in json.loads(r["reasons"])})
        text = ", ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda x: (-x[1], x[0])))
        out[day] = f"| {day.day} {day:%b %Y} | {len(rs)} | {status['fixed']} | {status['open']} | {status['skipped']} | {text} |"
    return out


def write(readme, rows):
    """The README with its table brought up to date, newest day first."""
    a, b = readme.index(START) + len(START), readme.index(END)
    kept = {}
    for line in readme[a:b].splitlines():
        m = re.match(r"\| (\d{1,2} \w{3} \d{4}) \|", line)
        if m:
            kept[datetime.strptime(m[1], "%d %b %Y").date()] = line
    kept.update(day_rows(rows))
    table = "\n".join([HEAD] + [kept[d] for d in sorted(kept, reverse=True)])
    return f"{readme[:a]}\n{table}\n{readme[b:]}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--misses", nargs="+", required=True)
    a = ap.parse_args()
    old = README.read_text("utf-8")
    new = write(old, load(a.misses))
    README.write_text(new, "utf-8")
    print(new[new.index(START):new.index(END)] if new != old else "No change")


if __name__ == "__main__":
    sys.exit(main())
