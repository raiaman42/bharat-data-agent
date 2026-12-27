"""Questions the app did not answer well, kept on this computer so they can be turned into fixes.

Only a question that failed is stored, with the start of its answer and the reason. Nothing is sent anywhere. The file is
data/misses.db, or the folder in BHARAT_PRIVATE. Set BHARAT_RECORD=0 to turn recording off.
"""
import base64
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

from . import config

SLOW = 20  # seconds
KEEP = 2000  # rows
CANNOT = re.compile(r"\b(I (cannot|can.?t|can not|am unable|am not able|do not have|don.?t have|could not|couldn.?t)|it is not possible|"
                    r"not possible to|(does|do) not (contain|include|provide|specify|cover|have|give)|(doesn.?t|don.?t) (contain|include|provide|"
                    r"specify|cover|have|give)|no (data|information|dataset|table) (on|about|for|is|was)|likely includes?|beyond my)\b", re.I)
PRIVATE = [(re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"), (re.compile(r"\+?\d[\d ()-]{8,}\d"), "[number]"),
           (re.compile(r"(?=\S*\d)[A-Za-z0-9_-]{24,}"), "[key]")]
EXPLAINED = "the model wrote only the explanation"
COLUMNS = ("key", "question", "answer", "reasons", "seconds", "source", "count", "first", "last", "status", "note", "closed")


def path():
    return Path(os.environ.get("BHARAT_PRIVATE") or config.DATA) / "misses.db"


def connect():
    path().parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path(), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE IF NOT EXISTS misses (key TEXT PRIMARY KEY, question TEXT, answer TEXT, reasons TEXT, seconds REAL, "
               "source TEXT, count INTEGER, first REAL, last REAL, status TEXT, note TEXT, closed REAL)")
    return db


def clean(text, limit):
    text = text[:limit * 4]
    for pattern, mark in PRIVATE:
        # "2014-15 to 2018-19" is a period, not a phone number.
        text = pattern.sub(lambda m: m[0] if re.fullmatch(r"(19|20)\d\d\D+((19|20)?\d\d)(\D+(19|20)?\d\d)*", m[0]) else mark, text)
    return text[:limit]


def key_of(question, source):
    plain = " ".join(re.findall(r"\w+", question.lower()))
    return hashlib.sha256(f"{source}|{plain}".encode()).hexdigest()[:24]


def reasons_for(answer, seconds=0):
    """Why this answer counts as failed. An empty list means that nothing looks wrong."""
    out = []
    if answer.startswith("(failed:"):
        out.append("error")
    if "I could not tell which figures to plot" in answer:
        out.append("graph not understood")
    elif "The loaded data has no" in answer:
        out.append("no data")
    elif CANNOT.search(answer) and EXPLAINED not in answer:  # a "why" question is meant to say what the data cannot tell
        out.append("refused")
    if "**Check these figures:**" in answer:
        out.append("figures not in the data")
    if seconds > SLOW and EXPLAINED not in answer:
        out.append("slow")
    return out


def record(question, reasons, answer="", seconds=0, source="mac"):
    """Store one failed question. Never raises: a full disk must not break an answer."""
    try:
        reasons = [reasons] if isinstance(reasons, str) else list(reasons)
        if not reasons or not any(c.isalnum() for c in question) or os.environ.get("BHARAT_RECORD") == "0":
            return False
        now = time.time()
        q = clean(question.strip(), 500)
        merge([{"key": key_of(q, source), "question": q, "answer": clean(answer, 600), "reasons": reasons, "seconds": round(seconds, 1),
                "source": source, "count": 1, "first": now, "last": now}], add=True)
        _waiting.set()
        return True
    except Exception as e:
        print(f"  Could not record the question: {e!r}")
        return False


def merge(rows, add=False):
    """Add rows, for example those collected from a public site. The same rows can be merged again without harm."""
    n = 0
    with closing(connect()) as db, db:
        for r in rows:
            q, source = clean(str(r["question"]), 500), str(r.get("source") or "")[:20]
            key, last = key_of(q, source), float(r["last"])  # the key is worked out here, so a row cannot replace another
            reasons = {str(x)[:40] for x in r["reasons"]}
            old = db.execute("SELECT * FROM misses WHERE key = ?", (key,)).fetchone()
            if old and not add and old["last"] >= last:
                continue
            n += 1
            count, first, status, note, closed = int(r.get("count") or 1), float(r["first"]), "open", "", None
            if old:
                count = old["count"] + 1 if add else max(old["count"], count)
                reasons |= set(json.loads(old["reasons"]))
                first, status, note, closed = min(old["first"], first), old["status"], old["note"], old["closed"]
                if status == "fixed" and last > closed:  # the fix did not hold
                    status, note, closed = "open", f"Failed again after: {note}", None
            db.execute(f"INSERT OR REPLACE INTO misses ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
                       (key, q, clean(str(r.get("answer") or ""), 600), json.dumps(sorted(reasons)), float(r.get("seconds") or 0), source,
                        count, first, last, status, note, closed))
        db.execute("DELETE FROM misses WHERE key NOT IN (SELECT key FROM misses ORDER BY last DESC LIMIT ?)", (KEEP,))
    return n


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # the owner's token must not follow a redirect to another site
        return None


def collect():
    """Fetch the questions recorded on the public site, whose free disk is wiped often. Returns how many were new."""
    s = config.kept()
    site, token = s.get("site"), s.get("site_token")
    if not site or not token:
        return 0
    req = urllib.request.Request(site + "/api/misses", headers={"Authorization": f"Bearer {token}", "User-Agent": "local-rag-app"})
    with urllib.request.build_opener(_Stay).open(req, timeout=90) as r:  # a sleeping free site takes about a minute to wake
        rows = json.loads(r.read(5_000_000))
    good = [dict(x, source="site") for x in rows[:KEEP] if isinstance(x, dict) and isinstance(x.get("question"), str)
            and isinstance(x.get("reasons"), list) and all(isinstance(x.get(k), (int, float)) for k in ("first", "last"))]
    return merge(good)


GITHUB = "https://api.github.com"
_waiting = threading.Event()


class Store:
    """Copies this server's failed questions to a private GitHub repository, because a free host wipes its disk.

    Each run of the server writes its own file, so two runs never overwrite each other. The token needs only
    "Contents: read and write" on that one repository."""

    def __init__(self, repo, token):
        self.url = f"{GITHUB}/repos/{repo}"
        self.head = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "bharat-data-agent"}
        self.file = time.strftime("site/%Y-%m-%d-%H%M%S-", time.gmtime()) + os.urandom(3).hex() + ".json"
        self.sha = None

    def call(self, path, body=None):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode() if body else None, self.head, method="PUT" if body else "GET")
        with urllib.request.build_opener(_Stay).open(req, timeout=30) as r:
            return json.loads(r.read())

    def private(self):
        return self.call("").get("private") is True

    def save(self):
        rows = sorted(export(), key=lambda r: -r["last"])[:500]
        if not rows:
            return False
        body = {"message": "Failed questions", "content": base64.b64encode(json.dumps(rows, ensure_ascii=False, indent=1).encode()).decode()}
        if self.sha:
            body["sha"] = self.sha
        self.sha = self.call(f"/contents/{self.file}", body)["content"]["sha"]
        return True


def keep_copies(pause=60):
    """Runs beside the public site. Does nothing unless the repository and its token are set."""
    repo, token = os.environ.get("BHARAT_QUESTIONS_REPO", ""), os.environ.get("BHARAT_QUESTIONS_TOKEN", "")
    if not token or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return False

    def work():
        store, checked = Store(repo, token), False
        while True:
            _waiting.wait()
            _waiting.clear()
            try:
                checked = checked or store.private()
                if not checked:
                    print("Failed questions are not copied: that repository is not private.", flush=True)
                    return
                store.save()
            except Exception as e:  # the next failed question tries again
                print(f"Could not copy the failed questions: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
            time.sleep(pause)
    threading.Thread(target=work, daemon=True).start()
    return True


def export(since=0, status=None):
    """Failed questions as plain dicts, those asked most often first."""
    if not path().exists():
        return []
    with closing(connect()) as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM misses WHERE last > ? ORDER BY count DESC, last DESC", (since,))]
    for r in rows:
        r["reasons"] = json.loads(r["reasons"])
    return [r for r in rows if status is None or r["status"] == status]


def close(key, status, note=""):
    """Mark a question as fixed, or as skipped when no fix is wanted."""
    if status not in ("fixed", "skipped", "open"):
        raise ValueError(status)
    with closing(connect()) as db, db:
        return db.execute("UPDATE misses SET status = ?, note = ?, closed = ? WHERE key = ?", (status, note, time.time(), key)).rowcount
