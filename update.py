#!/usr/bin/env python3
"""Install the newest approved version from GitHub, or go back to the one before.

    python3 update.py           test the newest version, then install it
    python3 update.py --check   only say whether there is a newer version
    python3 update.py --undo    put the previous version back

A version is installed only if its own tests pass on this computer. Your chats, datasets, settings and workspace are never
touched, and the replaced files are kept in backups/. With "auto_update": true in config/settings.json, the running app does
this by itself, and goes back by itself if the new version does not start.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = "raiaman42/bharat-data-agent"
STATE = ROOT / "data" / "update.json"
BACKUPS = ROOT / "backups"
# Everything else in the folder belongs to the user.
OURS = ("app", "tests", "loop", "docs", "start.py", "update.py", "README.md", "LICENSE", ".gitignore")


def state():
    try:
        return json.loads(STATE.read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def save(**kw):
    s = {**state(), **kw}
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1), "utf-8")
    tmp.replace(STATE)
    return s


def get(url, limit=200_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": "local-rag-app"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError("The download is larger than expected.")
    return data


def newest():
    sha = json.loads(get(f"https://api.github.com/repos/{REPO}/commits/main"))["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("GitHub sent an unexpected answer.")
    return sha


def files(root):
    out = {}
    for name in OURS:
        p = root / name
        for f in [p] if p.is_file() else sorted(p.rglob("*")) if p.is_dir() else []:
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc" and f.name != ".DS_Store":
                out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def unpack(data, dest):
    """Plain files only, and only inside dest."""
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t:
            parts = Path(m.name).parts[1:]  # the first folder is the repository's name
            if not m.isfile() or not parts or ".." in parts or Path(*parts).is_absolute():
                continue
            to = dest.joinpath(*parts)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(t.extractfile(m).read())


def run_tests(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BHARAT_")}
    for cmd in ([sys.executable, "-m", "unittest", "discover", "tests"], [sys.executable, "start.py", "--help"]):
        p = subprocess.run(cmd, cwd=folder, env=env, capture_output=True, text=True, timeout=1200)
        if p.returncode:
            raise RuntimeError("The new version was not installed, because it failed its tests on this computer:\n" + (p.stderr or p.stdout)[-1500:])


def copy(src, dest):
    for name in OURS:
        a, b = src / name, dest / name
        if a.is_dir():
            shutil.copytree(a, b, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"), dirs_exist_ok=True)
        elif a.is_file():
            b.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(a, b)


def swap(src):
    """Replace the app's files with those in src. Every file is written before any old one is removed."""
    before = files(ROOT)
    copy(src, ROOT)
    for f in before.keys() - files(src).keys():
        (ROOT / f).unlink(missing_ok=True)


def install(sha, data=None, tests=run_tests):
    if (ROOT / ".git").exists():
        raise RuntimeError("This folder is a git clone, so update it with: git pull")
    now, known = files(ROOT), state().get("files")
    changed = [f for f in known if now.get(f) != known[f]] if known else []
    if changed:
        raise RuntimeError("Not updated, because these files were changed on this computer: " + ", ".join(changed[:10]))
    data = data or get(f"https://codeload.github.com/{REPO}/tar.gz/{sha}")
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / "new"
        unpack(data, new)
        if not (new / "start.py").is_file() or not (new / "app").is_dir():
            raise RuntimeError("The download is not complete.")
        tests(new)
        want = files(new)
        backup = BACKUPS / time.strftime("%Y-%m-%d-%H%M%S")
        copy(ROOT, backup)
        try:
            swap(new)
        except BaseException:
            swap(backup)
            raise
    save(sha=sha, files=want, backup=backup.name, previous=state().get("sha"), installed=time.time())
    return backup


def undo():
    s = state()
    backup = BACKUPS / (s.get("backup") or "none")
    if not s.get("backup") or not (backup / "start.py").is_file():
        raise RuntimeError("There is no earlier version to go back to.")
    swap(backup)
    # The version that was taken back is not installed again by itself.
    save(sha=s.get("previous"), files=files(ROOT), backup=None, skip=s.get("sha"), trial=0)
    return s.get("sha")


def check_start():
    """Called at each start. A new version that twice did not get as far as ready is taken back. Returns True after going back."""
    s = state()
    if not s.get("trial"):
        return False
    if s["trial"] > 2:
        undo()
        print("  The new version did not start twice, so the previous one is back.")
        return True
    save(trial=s["trial"] + 1)
    return False


def works():
    if state().get("trial"):
        save(trial=0)


def automatic():
    """One round of the running app. Returns True when a new version is in place and the app should restart."""
    s, sha = state(), newest()
    if sha in (s.get("sha"), s.get("skip"), s.get("failed")):
        return False
    before = files(ROOT)
    try:
        install(sha)
    except RuntimeError as e:
        save(failed=sha, message=str(e))
        raise
    if not any(before.get(f) != h for f, h in state()["files"].items() if f.startswith("app/") or f in ("start.py", "update.py")):
        save(message="")
        return False  # only texts or tests changed, such as the daily summary, so nothing needs a restart
    save(trial=1, message="")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only say whether there is a newer version")
    ap.add_argument("--undo", action="store_true", help="put the previous version back")
    a = ap.parse_args()
    if a.undo:
        undo()
        return print("The previous version is back. Restart the app to use it.")
    sha = newest()
    if sha == state().get("sha"):
        return print(f"This is the newest version ({sha[:7]}).")
    if a.check:
        return print(f"Version {sha[:7]} is available. Install it with: python3 update.py")
    print(f"Testing version {sha[:7]}. This takes less than a minute.")
    backup = install(sha)
    print(f"Installed. Restart the app to use it. To go back: python3 update.py --undo (kept in {backup.relative_to(ROOT)})")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as e:
        sys.exit(str(e))
