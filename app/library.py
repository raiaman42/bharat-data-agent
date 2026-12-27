"""The public site's larger set of datasets, and the ones a visitor loads with their own key.

data/library.db holds one compressed row per dataset, and a word index, so thousands fit on a small server: only the few
tables whose words match a question are unpacked. Datasets a visitor loads stay in memory, for that visitor only.
"""
import functools
import json
import re
import sqlite3
import threading
import time
import urllib.parse
import zlib
from array import array
from collections import OrderedDict, defaultdict
from contextlib import closing

from . import about, analyse, config, plot, quick, store

SCHEMA = """
CREATE TABLE IF NOT EXISTS sets(n INTEGER PRIMARY KEY, id TEXT UNIQUE, title TEXT, org TEXT, rows INTEGER, year INTEGER, body BLOB);
CREATE TABLE IF NOT EXISTS words(word TEXT PRIMARY KEY, titles BLOB, anywhere BLOB) WITHOUT ROWID;
"""
SKIP = {"document_id", "resource_uuid"}  # added by data.gov.in to every row
MAX_ROWS, MAX_COLS, MAX_TEXT = 1000, 60, 300
SHOW = re.compile(r"^\s*show the data:\s*(.+?)\s*$", re.I | re.S)
# Words that say what to do with the figures, so no table has to contain them.
ASKING = quick.STOP | quick.HIGH | quick.LOW | quick.SUM | quick.MEAN | (quick.REFUSE - {"capita", "file"}) | set(
    """increase decrease rise rose risen fall fell fallen decline declined grown growing trends analysis analyse analyze rank ranks ranked
    position between bar line pie draw visualise visualize time over latest make give good bad better worse best worst""".split())

# Words in a title that do not narrow down what the figures are about.
NEUTRAL = {quick.stem(w) for w in quick.STOP | quick.FREE | quick.SUM | set("""case detail year month date financial status statement level basis till upto
    during country various different major selected position reported registered recorded per end wise category type name annual yearly monthly
    recognised recognized functional operational operationalized raw volume generation generated statistics info overall reply census wrt
    released latest provisional estimate estimated actual series based all india national government central new old lakh crore million thousand
    tonne unit rs inr usd percentage number quantity value level period respect along including regarding according""".split())}
# A figure about one group must never stand in for everyone: "murders" is not "murders of women".
GROUPS = {quick.stem(w) for w in """women woman girl girls female male men boys boy child children infant juvenile juveniles senior elderly minority minorities muslim
    sc st scs sts obc caste castes tribe tribes tribal scheduled disabled disability disabilities pwd farmer farmers student students foreign foreigner
    foreigners transgender police custody prisoner prisoners railway railways bpl urban rural slum slums unregistered private public""".split()}

HARM = {quick.stem(w) for w in "death deaths died killed injured attack attacks accident accidents".split()}  # "tigers" is not "deaths by tiger attack"


def path():
    return config.DATA / "library.db"


def clean_title(t):
    """Without "(in reply to Unstarred Question on ...)" and "(From: Ministry of ...)" at its end."""
    return re.sub(r"\s*\((?:in repl(?:y|ied)|from ?:|in response)[^()]*(?:\([^()]*\)[^()]*)*\)?", "", re.sub(r"\s+", " ", t), flags=re.I).strip(" .")


def make(rid, title, org, fields, records, total, updated="", fetched=""):
    """A dataset held in memory, in the shape that quick.Table reads."""
    fields = [(str(i), str(name)[:MAX_TEXT]) for i, name in fields if i not in SKIP][:MAX_COLS]
    cols, rows = store.shape(fields, records[:MAX_ROWS])
    keep = [i for i in range(len(cols)) if any(r[i] is not None for r in rows)]
    cols, rows = [cols[i] for i in keep], [[r[i] for i in keep] for r in rows]
    if not cols or not rows:
        raise ValueError("That dataset has no rows.")
    main, totals = split(cols, rows)
    title = clean_title(title)
    return {"id": rid, "title": title, "org": org, "url": page(title), "table_name": store.ident(title[:40]), "columns": cols, "rows": len(rows),
            "total": max(total, len(rows)), "totals": len(totals), "updated": updated, "fetched_at": fetched or time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
            "data": (main, totals)}


# In a column of states these are sums over other rows. Elsewhere "India" can be one country among others.
SUMS = re.compile(r"(sub|grand|group)?[ -]*(total|sum)\b.*|.*\btotal|(all|pan)?[ -]*india\W*\d?(\W*total)?|(all|total) (states?|uts?)\b.*", re.I)


def split(cols, rows):
    """(rows, sums over them)"""
    main, totals = store.split_totals(rows)
    where = [i for i, c in enumerate(cols) if set(quick.words(c["label"])) & {"state", "uts"}]
    more = [r for r in main if any(isinstance(r[i], str) and SUMS.fullmatch(r[i].strip()) for i in where)]
    nameless = [r for r in main if where and all(r[i] is None for i in where)]
    if len(nameless) == 1 and nameless[0] not in more:  # one row without a name is the sum; many are merged cells
        more += nameless
    return ([r for r in main if r not in more], totals + more) if len(more) < len(main) else (main, totals)


def again(d):
    """A stored dataset with its sums split off by today's rules."""
    main, totals = (tuple(map(tuple, x)) for x in d["data"])
    main, more = split(d["columns"], list(main))
    return {**d, "rows": len(main) + len(totals) + len(more), "totals": len(totals) + len(more), "data": (main, [*totals, *more])}


def page(title):
    """data.gov.in's own search for the title, because the API does not give a dataset's address."""
    return "https://www.data.gov.in/search?" + urllib.parse.urlencode({"title": title[:150]})


# ---- building ----

def words_of(d):
    """(words of the title, all words that a question may use)"""
    t = quick.Table(d)
    everything = set(t.title).union(*t.words.values(), *(n.split() for i in t.text for n in t.values[i]))
    return {w for w in t.title if len(w) < 40}, {w for w in everything if len(w) < 40}


def build(sets, to):
    """Write a library from make() results. The file is replaced only when it is complete."""
    part = to.with_suffix(".part")
    part.unlink(missing_ok=True)
    titles, anywhere = defaultdict(lambda: array("H")), defaultdict(lambda: array("H"))
    with closing(sqlite3.connect(part)) as db:
        db.executescript(SCHEMA)
        n = 0
        for d in sets:
            n += 1
            if n > 65_000:
                break
            t, every = words_of(d)
            for w in t:
                titles[w].append(n)
            for w in every:
                anywhere[w].append(n)
            ys = [int(y) for y in re.findall(r"\b((?:19|20)\d\d)\b", d["title"])]
            body = zlib.compress(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode(), 9)
            db.execute("INSERT INTO sets VALUES(?,?,?,?,?,?,?)", (n, d["id"], d["title"], d["org"], d["rows"], max(ys or [0]), body))
        db.executemany("INSERT INTO words VALUES(?,?,?)", ((w, titles[w].tobytes() if w in titles else b"", a.tobytes()) for w, a in sorted(anywhere.items())))
        db.commit()
        db.execute("VACUUM")
    part.replace(to)
    return n


# ---- reading ----

def _db():
    return sqlite3.connect(f"{path().as_uri()}?mode=ro", uri=True, timeout=10)


@functools.lru_cache(maxsize=1)
def count():
    if not path().exists():
        return 0
    with closing(_db()) as db:
        return db.execute("SELECT count(*) FROM sets").fetchone()[0]


@functools.lru_cache(maxsize=60)
def table(n):
    with closing(_db()) as db:
        d = json.loads(zlib.decompress(db.execute("SELECT body FROM sets WHERE n=?", (n,)).fetchone()[0]))
    return quick.Table(d)


def by_title(title):
    if not count():
        return None
    with closing(_db()) as db:
        r = db.execute("SELECT n FROM sets WHERE title=? ORDER BY year DESC LIMIT 1", (title,)).fetchone()
    return table(r[0]) if r else None


def asked(text):
    """The words of a question that some table has to contain."""
    q = quick.parse(plot.subject(text) if plot.PLOT.search(text) else text, refuse=set())
    if not q:
        return [], set()
    skip = ASKING | {quick.stem(w) for w in ASKING}
    return [w for w in dict.fromkeys(q["words"]) if w not in skip and w != "%" and not w.replace(".", "").isdigit()], {int(y[:4]) for y in q["years"]}


def find(text, limit=8):
    """(tables that contain every word, titles that come close), best first."""
    return candidates(text, limit)[:2]


def candidates(text, limit=8):
    """find(), and the tables that contain every word but may have a narrower title."""
    ws, ys = asked(text)
    if not ws or not count():
        return [], [], []
    title, anywhere = defaultdict(float), defaultdict(int)
    with closing(_db()) as db:
        for w in ws:
            r = db.execute("SELECT titles, anywhere FROM words WHERE word=?", (w,)).fetchone()
            if not r:
                continue
            for n in array("H", r[1]):
                anywhere[n] += 1
            hits = array("H", r[0])
            for n in hits:
                title[n] += 0.1 if w in quick.GENERIC else 1 / (1 + len(hits) / 200)
        # Every word, and at least one of them in the title: "Bihar" alone does not say what is asked.
        full = [n for n in title if anywhere[n] == len(ws)]
        near = [n for n in title if anywhere[n] >= max(1, 0.6 * len(ws)) and title[n] > 0.1]
        info = {}
        pool = sorted(set(full) | set(near), key=lambda n: (-anywhere[n], -title[n]))[:400]
        for i in range(0, len(pool), 200):
            part = pool[i:i + 200]
            info.update({r[0]: r[1:] for r in db.execute(f"SELECT n, title, year FROM sets WHERE n IN ({','.join('?' * len(part))})", part)})

    def order(n):
        name, year = info[n]
        years = quick.years(name)
        covered = not ys or any(int(y[:4]) <= max(ys) for y in years) and year >= max(ys) - 1
        old = 0 if ys else max(0, time.gmtime().tm_year - year) / 4 if year else 3  # a newer table is worth an extra word in its title
        return -anywhere[n], not covered, len(unasked(name, ws)) + old, -year

    def fits(n):
        extra = unasked(info[n][0], ws)
        return not extra & (GROUPS | HARM) and len(extra) <= max(1, len(set(quick.words(info[n][0])) & set(ws)))
    full = sorted((n for n in full if n in info), key=order)
    return [n for n in full if fits(n)][:limit], [info[n][0] for n in sorted(info, key=order)][:5], \
        [n for n in full if not unasked(info[n][0], ws) & GROUPS][:limit]


def unasked(name, ws):
    """The words of a title that narrow it down in a way the question did not ask for."""
    return {w for w in quick.words(name) if not re.fullmatch(r"[\d.]+", w)} - set(ws) - NEUTRAL


def exact(text, messages, tables):
    """An answer from these tables alone, or None."""
    token = quick.scope.set(tables)
    try:
        if plot.PLOT.search(text) and not plot.is_followup(text):
            hit = plot.answer(text, messages)
            return hit if hit and hit[1] else None
        hit = quick.answer(text)
        return (hit[0], [hit[1]]) if hit else analyse.answer(text)
    finally:
        quick.scope.reset(token)


FEW = 25


def states(t):
    """How many states and union territories a table lists."""
    return max((len({r[i] for r in t.rows if r[i]}) for i in about.has(t, "state")), default=0)


def strays(t, body, ws):
    """Whether an answer used a column about something narrower than the question: "Sentence Commuted to Life Imprisonment"
    is not the number of death sentences."""
    outside = set(quick.words(re.sub(r"\([^)]*\)", " ", t.d["title"])))  # "One Stop Centre (OSC)": the short form is no other subject
    for i in t.measures:
        own = {w for w in t.words[i] - quick.FREE - quick.STOP - NEUTRAL if w.isalpha()}
        if quick.label_of(t, i) in body and own and not own & set(ws) and own & (outside & unasked(t.d["title"], ws)):
            return True  # "schools" is not the number of teachers in them
    if len(t.measures) < 2:
        return False
    known = set(ws) | t.title | quick.FREE | quick.STOP | NEUTRAL
    return any(len({w for w in t.words[i] - known if w.isalpha()}) > 1 for i in t.measures if quick.label_of(t, i) in body)


def answer(text, messages=()):
    """(markdown, [datasets]) from the best of the library's tables that fits, or None. Each table is tried by itself."""
    full = find(text)[0]
    ws, _ = asked(text)
    kinds = {about.PLACES[w] for w in re.findall(r"[a-z]+", text.lower()) if w in about.PLACES}
    full = [n for n in full if all(about.has(table(n), k) for k in kinds)]
    ranked = "state" in kinds and set(re.findall(r"[a-z]+", text.lower())) & (quick.HIGH | quick.LOW)
    if ranked:  # a table of a few states can't say much about the highest of all
        full.sort(key=lambda n: states(table(n)) < FEW)
    for i, n in enumerate(full):
        hit = exact(text, list(messages) or [{"role": "user", "content": text}], [table(n)])
        if hit and not strays(table(n), hit[0], ws):
            others = [table(m).d["title"] for m in full[i + 1:i + 4]]
            more = "\n\nOther datasets on this subject:\n\n" + "\n".join(f"- {t}" for t in others) if others else ""
            title = hit[1][0]["title"]
            extra = [w for w in dict.fromkeys(re.findall(r"[a-z]+", re.sub(r"\([^)]*\)", " ", title).lower()))
                     if quick.stem(w) in unasked(title, ws) and len(w) > 2]
            lead = f"No dataset matches exactly. The closest dataset is **{title}**. Check that it fits, because its title also says: {', '.join(extra)}.\n\n" if extra else ""
            some = states(table(n)) if ranked else FEW
            few = f"\n\nThis dataset lists only {some} states and union territories." if some < FEW else ""
            return lead + hit[0] + few + more, hit[1]
    return None


def part(text, limit=15, width=7):
    """What the closest table holds on a question that it can't answer exactly: the rows of the place or item asked about,
    or else its first rows. (markdown, [dataset]) or None."""
    ws, _ = asked(text)
    kinds = {about.PLACES[w] for w in re.findall(r"[a-z]+", text.lower()) if w in about.PLACES}
    # A count is no answer to "what rate", and a table is none to "who is".
    if re.search(r"(?i)\b(ratio|rate|percent|percentage|share|per capita)\b|%|^\W*(who|why|when|where)\b", text):
        return None
    for n in candidates(text)[2]:
        t = table(n)
        if not t.measures or not all(about.has(t, k) for k in kinds) or unasked(t.d["title"], ws) & HARM:
            continue
        named = {i: {v for key, vs in t.values[i].items() if key and set(key.split()) <= set(ws) for v in vs} for i in t.text}
        named = {i: vs for i, vs in named.items() if vs}
        rows = [r for r in t.rows if all(r[i] in vs for i, vs in named.items())]
        inside = set(ws) - set(quick.words(t.d["title"]))
        if not rows or inside and not named:  # a word that only a column or a cell explains
            continue
        lead = f"I can't answer that exactly. The closest dataset is **{t.d['title']}** [1]."
        if named and len(rows) == 1:
            whose = ", ".join(quick.name(rows[0][i]) for i in t.text)
            cells = [[quick.label_of(t, i), rows[0][i]] for i in t.measures[:limit]]
            left = len(t.measures) - len(cells)
            return f"{lead} Its figures for {whose}:\n\n{quick.table_md(['Figure', whose], cells)}" + (f"\n\n{left} more columns not shown." if left else ""), [t.d]
        cols = ([t.year] if t.year is not None else []) + t.text + t.measures
        if not named and len(t.measures) == 1 and t.year is None:
            rows = sorted(rows, key=lambda r: -r[t.measures[0]] if isinstance(r[t.measures[0]], (int, float)) else float("inf"))
        body = quick.table_md([quick.label_of(t, i) for i in cols[:width]],
                              [[r[i] if i in t.measures else quick.name(r[i]) for i in cols[:width]] for r in rows[:limit]])
        left = [f"{len(rows) - limit} more rows"] if len(rows) > limit else []
        left += [f"{len(cols) - width} more columns"] if len(cols) > width else []
        what = "The rows that fit your question" if named else "It starts like this"
        return f"{lead} {what}:\n\n{body}" + (f"\n\nNot shown: {' and '.join(left)}." if left else ""), [t.d]
    return None


def show(t, limit=15, width=7):
    """The start of a table, for "show the data: <title>"."""
    d = t.d
    cols = ([t.year] if t.year is not None else []) + t.text + t.measures
    rows = t.rows[:limit]
    body = quick.table_md([quick.label_of(t, i) for i in cols[:width]], [[quick.name(r[i]) if i not in t.measures else r[i] for i in cols[:width]] for r in rows])
    left = [f"{len(t.rows) - len(rows)} more rows"] if len(t.rows) > len(rows) else []
    left += [f"{len(cols) - width} more columns: " + ", ".join(quick.label_of(t, i) for i in cols[width:width + 8])] if len(cols) > width else []
    note = f"\n\nNot shown: {'; '.join(left)}." if left else ""
    if d["rows"] < d["total"]:
        note += f" Only {d['rows']:,} of this dataset's {d['total']:,} rows are loaded."
    return f"**{d['title']}** [1]\n\n{body}{note}\n\nAsk for a ranking, a total, a comparison, a trend or a graph, using the column names above.", [d]


def search(text, limit=30):
    """Titles in the library for the Datasets tab."""
    ws = [w for w in quick.words(text) if w not in quick.STOP][:12]
    if not count():
        return []
    with closing(_db()) as db:
        if not ws:
            return [r[0] for r in db.execute("SELECT title FROM sets ORDER BY n LIMIT ?", (limit,))]
        got = defaultdict(int)
        for w in ws:
            r = db.execute("SELECT titles FROM words WHERE word=?", (w,)).fetchone()
            for n in array("H", r[0]) if r else ():
                got[n] += 1
        best = sorted(got, key=lambda n: (-got[n], n))[:limit]
        names = dict(db.execute(f"SELECT n, title FROM sets WHERE n IN ({','.join('?' * len(best))})", best))
    return [names[n] for n in best]


# ---- a visitor's own datasets ----

class Own:
    """Kept in memory, for the browser that sent them, until the space is needed or the server restarts."""

    def __init__(self, space=40_000_000, each=6):
        self.space, self.each, self.sets, self.lock = space, each, OrderedDict(), threading.Lock()

    def add(self, who, d, size):
        t = quick.Table(d)
        with self.lock:
            self.sets.pop((who, d["id"]), None)
            self.sets[who, d["id"]] = (t, size)
            mine = [k for k in self.sets if k[0] == who]
            for k in mine[:-self.each]:
                del self.sets[k]
            while sum(s for _, s in self.sets.values()) > self.space:
                self.sets.popitem(last=False)

    def get(self, who, ids):
        """(tables, ids that are no longer here)"""
        with self.lock:
            have = {}
            for i in ids:
                if (who, i) in self.sets:
                    self.sets.move_to_end((who, i))
                    have[i] = self.sets[who, i][0]
        return list(have.values()), [i for i in ids if i not in have]
