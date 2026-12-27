#!/usr/bin/env python3
"""The gate a batch of fixes must pass before anyone is asked to approve it: python3 loop/check.py --misses /path/to/misses.db

1. No existing test was changed or removed: a batch may only add tests.
2. The new tests fail on the old code, so they really test the fix.
3. All tests pass on the new code.
4. No recorded question, data file or secret is in the batch, because the repository is public.
5. Every recorded question is asked before and after, so the answers can be read by a person.
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOCKED = re.compile(r"(^|/)(misses\.db|secrets\.json|sessions/|update\.json|\.env)|^(backups|workspace|models|runtime)/|\.(whl|gguf|zip|tgz)$")
ASK = """
import json, sys
sys.path.insert(0, ".")
from app import analyse, plot, quick
try:
    from app import about
except ImportError:
    about = None
out = []
for q in json.load(sys.stdin):
    m = [{"role": "user", "content": q}]
    try:
        a = plot.answer(q, m) or (about and about.answer(q, m)) or quick.answer(q) or analyse.answer(q)
        out.append(a[0] if a else None)
    except Exception as e:
        out.append(f"ERROR {e!r}")
print(json.dumps(out))
"""


def sh(*cmd, cwd=ROOT, **kw):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, **kw)


def git(*a):
    p = sh("git", *a)
    if p.returncode:
        sys.exit(p.stderr)
    return p.stdout


def tests(folder, **env):
    p = sh(sys.executable, "-m", "unittest", "discover", "tests", cwd=folder, env={**os.environ, **env})
    return p.returncode == 0, p.stderr[-3000:]


def words(text):
    return " ".join(re.findall(r"\w+", text.lower()))


def recorded(path):
    if not path:
        return []
    with sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True) as db:
        return [r[0] for r in db.execute("SELECT question FROM misses ORDER BY count DESC, last DESC")]


def leaked(questions, added):
    """Recorded questions of four or more words that appear word for word in the added lines."""
    text = f" {words(added)} "
    return [q for q in questions if len(words(q).split()) >= 4 and f" {words(q)} " in text]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--misses", help="the private list of failed questions")
    a = ap.parse_args()
    if git("status", "--porcelain").strip():
        sys.exit("Commit the batch first: the check compares commits.")
    base, bad = git("merge-base", a.base, "HEAD").strip(), []

    changed = [x.split("\t") for x in git("diff", "--numstat", "--no-renames", base, "HEAD").splitlines()]
    for added, removed, name in changed:
        if name.startswith("tests/") and removed not in ("0", "-"):
            bad.append(f"{name}: {removed} existing test lines were changed or removed")
        if BLOCKED.search(name) and added != "0":
            bad.append(f"{name}: this file must not be in the public repository")
    questions = recorded(a.misses)
    diff = "\n".join(x[1:] for x in git("diff", "--unified=0", base, "HEAD").splitlines() if x.startswith("+") and not x.startswith("+++"))
    for q in leaked(questions, diff + "\n" + git("log", "--format=%B", f"{base}..HEAD")):
        bad.append(f"a recorded question is in the batch word for word, so reword it: {q[:80]}")

    ok, out = tests(ROOT)
    if not ok:
        bad.append("tests fail:\n" + out)
    ok, out = tests(ROOT, BHARAT_PUBLIC="1", BHARAT_OWNER_TOKEN="x" * 32,
                    BHARAT_QUESTIONS_REPO="nobody/none", BHARAT_QUESTIONS_TOKEN="x")  # as in the public site's build
    if not ok:
        bad.append("tests fail with the public site's settings:\n" + out)
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp) / "old"
        git("worktree", "add", "--detach", str(old), base)
        try:
            asked = json.dumps(questions)
            before, after = (json.loads(sh(sys.executable, "-c", ASK, cwd=d, input=asked).stdout or "[]") for d in (old, ROOT))
            if any(n.startswith("tests/") for _, _, n in changed):
                shutil.copytree(ROOT / "tests", old / "tests", dirs_exist_ok=True)
                if tests(old)[0]:
                    bad.append("the new tests also pass on the old code, so they do not test the fix")
            else:
                bad.append("the batch has no new tests")
        finally:
            git("worktree", "remove", "--force", str(old))
    for q, x, y in zip(questions, before, after):
        same = " (no change)" if x == y else ""
        print(f"\n## {q}{same}\nbefore: {(x or 'sent to the model')[:300]}" + ("" if same else f"\nafter:  {(y or 'sent to the model')[:600]}"))
    print("\n" + ("FAILED\n- " + "\n- ".join(bad) if bad else f"PASSED: {len(changed)} files changed, {len(questions)} recorded questions asked"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
