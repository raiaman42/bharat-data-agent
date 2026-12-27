"""SQLite store: dataset tables for SQL, plus a hybrid (vector + keyword) index."""
import array
import json
import re
import sqlite3
import threading
import time
from operator import mul

from . import config, llm

_write = threading.Lock()
_cache = {"stamp": None, "rows": []}

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets(
  id TEXT PRIMARY KEY, title TEXT, org TEXT, description TEXT, url TEXT, table_name TEXT,
  columns TEXT, rows INTEGER, total INTEGER, updated TEXT, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, dataset TEXT, text TEXT, vec BLOB);
CREATE INDEX IF NOT EXISTS chunks_dataset ON chunks(dataset);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, content='chunks', content_rowid='id');
"""


def connect():
    db = sqlite3.connect(config.DB, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def init():
    db = connect()
    db.executescript(SCHEMA)
    db.close()


def ident(name, used=()):
    s = re.sub(r"\W+", "_", re.sub(r"_x([0-9a-fA-F]{4})_", " ", str(name)).lower(), flags=re.A).strip("_")[:60] or "col"
    if s[0].isdigit():
        s = "c_" + s
    base, n = s, 2
    while s in used:
        s, n = f"{base}_{n}", n + 1
    return s


# "Total", "Total (States)", "All India": rows that would win every ranking and double every sum.
SUMMARY = re.compile(r"((grand|sub)[ -]?)?totals?( ?\(.*\))?|(total )?all[ -]?india( total)?", re.I)


def split_totals(rows):
    total = [r for r in rows if any(isinstance(v, str) and SUMMARY.fullmatch(v.strip()) for v in r[:4])]
    return ([r for r in rows if r not in total], total) if len(total) < len(rows) else (rows, [])


def fill(db, table, cols, rows):
    main, totals = split_totals(rows)
    for name, part in ((table, main), (table + "_totals", totals)):
        if part:
            db.execute(f'CREATE TABLE "{name}" ({", ".join(chr(34) + c["name"] + chr(34) for c in cols)})')
            db.executemany(f'INSERT INTO "{name}" VALUES ({",".join("?" * len(cols))})', part)


def number(v):
    """Numbers become numbers so SQL can add and sort them; NA markers become NULL."""
    if v is None or isinstance(v, (int, float)):
        return v
    s = str(v).strip()
    if s.upper() in ("", "NA", "N/A", "N.A.", "-", "--", "NULL", "NR", "..."):
        return None
    if re.fullmatch(r"-?(0|[1-9][\d,]*)(\.\d+)?|-?\.\d+", s):
        f = float(s.replace(",", ""))
        return int(f) if f.is_integer() and "." not in s else f
    return s


def shape(fields, records):
    """(columns, rows) with clean column names and real numbers. fields: [(source id, label)]."""
    cols, used = [], set()
    for fid, label in fields:
        c = ident(label, used)
        used.add(c)
        cols.append({"key": fid, "name": c, "label": re.sub(r"_x[0-9a-fA-F]{4}_", " ", str(label))})
    return cols, [[number(r.get(c["key"])) for c in cols] for r in records]


def add_dataset(meta, fields, records):
    """Replace a dataset and its index in one transaction."""
    cols, rows = shape(fields, records)
    title = meta["title"]
    chunks = [f"Dataset: {title}. Published by {meta['org']}. {meta['description']} "
              f"Columns: {', '.join(c['label'] for c in cols)}."]
    for r in rows:
        body = "; ".join(f"{c['label']}: {v}" for c, v in zip(cols, r) if v is not None)
        chunks.append(f"{title} | {body}"[:1500])
    vecs = llm.embed(chunks)
    with _write:
        db = connect()
        try:
            with db:
                old = db.execute("SELECT table_name FROM datasets WHERE id=?", (meta["id"],)).fetchone()
                _drop(db, meta["id"])
                taken = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
                table = old[0] if old else ident(title[:40], taken)
                fill(db, table, cols, rows)
                for text, v in zip(chunks, vecs):
                    cur = db.execute("INSERT INTO chunks(dataset,text,vec) VALUES(?,?,?)",
                                     (meta["id"], text, array.array("f", v).tobytes()))
                    db.execute("INSERT INTO chunks_fts(rowid,text) VALUES(?,?)", (cur.lastrowid, text))
                db.execute("INSERT INTO datasets VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                    meta["id"], title, meta["org"], meta["description"], meta["url"], table,
                    json.dumps(cols), len(rows), meta["total"], meta["updated"],
                    time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())))
        finally:
            db.close()
    return table


def _drop(db, did):
    row = db.execute("SELECT table_name FROM datasets WHERE id=?", (did,)).fetchone()
    for c in db.execute("SELECT id,text FROM chunks WHERE dataset=?", (did,)).fetchall():
        db.execute("INSERT INTO chunks_fts(chunks_fts,rowid,text) VALUES('delete',?,?)", (c[0], c[1]))
    db.execute("DELETE FROM chunks WHERE dataset=?", (did,))
    if row:
        db.execute(f'DROP TABLE IF EXISTS "{row[0]}"')
        db.execute(f'DROP TABLE IF EXISTS "{row[0]}_totals"')
    db.execute("DELETE FROM datasets WHERE id=?", (did,))


def remove_dataset(did):
    with _write:
        db = connect()
        with db:
            _drop(db, did)
        db.close()


def datasets():
    db = connect()
    out = [dict(r) for r in db.execute("SELECT * FROM datasets ORDER BY title")]
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
    for d in out:
        t = d["table_name"] + "_totals"
        d["totals"] = db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] if t in tables else 0
    db.close()
    for d in out:
        d["columns"] = json.loads(d["columns"])
    return out


def _vectors(db):
    stamp = db.execute("SELECT count(*), max(id) FROM chunks").fetchone()
    stamp = (stamp[0], stamp[1])
    if _cache["stamp"] != stamp:
        rows = [(r[0], r[1], array.array("f", r[2])) for r in db.execute("SELECT id,dataset,vec FROM chunks")]
        _cache.update(stamp=stamp, rows=rows)
    return _cache["rows"]


def search(query, k=8, dataset=None):
    """Reciprocal rank fusion of cosine similarity and BM25."""
    db = connect()
    try:
        q = llm.embed([query])[0]
        scored = sorted(((sum(map(mul, q, v)), cid) for cid, ds, v in _vectors(db)
                         if not dataset or ds == dataset), reverse=True)[:40]
        rank = {}
        for i, (_, cid) in enumerate(scored):
            rank[cid] = rank.get(cid, 0) + 1 / (60 + i)
        words = re.findall(r"\w+", query)
        if words:
            match = " OR ".join(f'"{w}"' for w in words)
            sql = ("SELECT c.id FROM chunks_fts f JOIN chunks c ON c.id=f.rowid WHERE chunks_fts MATCH ?"
                   + (" AND c.dataset=?" if dataset else "") + " ORDER BY bm25(chunks_fts) LIMIT 40")
            args = (match, dataset) if dataset else (match,)
            for i, r in enumerate(db.execute(sql, args)):
                rank[r[0]] = rank.get(r[0], 0) + 1 / (60 + i)
        out = []
        for cid in sorted(rank, key=rank.get, reverse=True)[:k]:
            r = db.execute("SELECT c.text, d.id, d.title, d.url, d.table_name FROM chunks c "
                           "JOIN datasets d ON d.id=c.dataset WHERE c.id=?", (cid,)).fetchone()
            if r:
                out.append(dict(r))
        return out
    finally:
        db.close()


_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
            getattr(sqlite3, "SQLITE_RECURSIVE", 33)}


def query(sql, limit=50):
    """Read-only SQL. The authorizer refuses everything except SELECT, so ATTACH cannot reach other files."""
    db = sqlite3.connect(f"{config.DB.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        db.set_authorizer(lambda op, *a: sqlite3.SQLITE_OK if op in _ALLOWED else sqlite3.SQLITE_DENY)
        end = time.time() + 10
        db.set_progress_handler(lambda: time.time() > end, 10000)
        cur = db.execute(sql)
        rows = cur.fetchmany(limit + 1)
        return [c[0] for c in cur.description or []], rows[:limit], len(rows) > limit
    finally:
        db.close()
