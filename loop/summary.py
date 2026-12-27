#!/usr/bin/env python3
"""Write one summary of failed questions for each day into daily-summary/.

    python3 loop/summary.py --misses data/misses.db --about "2026-12-27=Places that the data does not cover."

The repository is public, so a summary holds counts, kinds of failure and what the questions were about in general words,
never a question. A day is a day in India, and a question counts once, on the day it first failed. Days that are not in the
given files keep the summary they have.
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "daily-summary"
INDIA = timezone(timedelta(hours=5, minutes=30))
KINDS = {"refused": "Refused", "no data": "The data is missing", "slow": "Slow", "error": "Error", "graph not understood": "Graph not understood",
         "figures not in the data": "Figures not in the data", "not helpful": "Marked not helpful", "marked not helpful": "Marked not helpful",
         "stopped after a long wait": "Stopped after a long wait", "no answer on the site": "No answer", "wrong answer": "Wrong answer"}
ABOUT = "**What they were about:** "


def load(paths):
    rows = {}
    for p in paths:
        with closing(sqlite3.connect(f"file:{Path(p).resolve()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            for r in db.execute("SELECT key, reasons, first, status, note, source FROM misses"):
                if r["note"] != "install test":
                    rows[r["key"]] = dict(r)
    return rows.values()


def page(day, rows, about=""):
    status = Counter(r["status"] for r in rows)
    site = sum(r["source"] == "site" for r in rows)
    # A reason comes from the app or the public site, so only known words may reach a public page.
    kinds = Counter(k for r in rows for k in {KINDS.get(x, "Other") for x in json.loads(r["reasons"])})
    out = [f"# Failed questions, {day.day} {day:%B %Y}", "",
           "| New | Fixed | Not fixed yet | Skipped |", "|---|---|---|---|",
           f"| {len(rows)} | {status['fixed']} | {status['open']} | {status['skipped']} |", ""]
    if about:
        out += [ABOUT + about, ""]
    out += ["| Kind of failure | Questions |", "|---|---|"]
    out += [f"| {k} | {n} |" for k, n in sorted(kinds.items(), key=lambda x: (-x[1], x[0]))]
    out += ["", f"From the public site: {site}. From the app on the owner's computer: {len(rows) - site}.", "",
            "One question can have several kinds of failure. The questions themselves are private."]
    return "\n".join(out) + "\n"


def write(rows, about=None, folder=FOLDER):
    """Returns the names of the files that changed."""
    days, changed = {}, []
    for r in rows:
        days.setdefault(datetime.fromtimestamp(r["first"], INDIA).date(), []).append(r)
    folder.mkdir(exist_ok=True)
    for day, rs in sorted(days.items()):
        p = folder / f"{day}.md"
        old = p.read_text("utf-8") if p.exists() else ""
        kept = re.search(rf"^{re.escape(ABOUT)}(.*)$", old, re.M)
        new = page(day, rs, (about or {}).get(day) or (kept[1] if kept else ""))
        if new != old:
            p.write_text(new, "utf-8")
            changed.append(p.name)
    return changed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--misses", nargs="+", required=True)
    ap.add_argument("--about", action="append", default=[], metavar="DAY=TEXT", help="what a day's questions were about, in general words")
    a = ap.parse_args()
    about = {date.fromisoformat(d): " ".join(t.split()) for d, _, t in (x.partition("=") for x in a.about)}
    print("Changed: " + (", ".join(write(load(a.misses), about)) or "nothing"))


if __name__ == "__main__":
    sys.exit(main())
