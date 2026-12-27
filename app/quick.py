"""Instant answers: common questions answered straight from the tables, without the model.

The rule that keeps this safe: every meaningful word of the question must be accounted for by one table (its title,
a column, a value or a year). If a word is left over, or two readings are equally good, there is no instant answer
and the model takes the question.
"""
import contextvars
import re
from collections import defaultdict

from . import store

STOP = set("""a an the of in on at to for by from with and or is was were are be been has had have did do does what which who
where whose how many much show me tell give list find get please number no nos count figure data value amount there this
that it its their during as about state ut wise each every all per name india indian i want know can you could would
according saw see seen dataset table overall across compare vs versus then so only ever recorded registered reported
india's s col rs sl sr id total""".split())
# These change what is being asked in ways this file does not handle.
REFUSE = set("""under not without except excluding exclude more less than over above below between increase increased decrease
decreased change changed growth grow grew difference percent percentage ratio why trend second third fourth fifth forecast
predict capita median correlation relation share proportion file save write report chart plot graph subagent agent agents
explain because reason cause summary summarise summarize brief both either nor if when until till before after since""".split())
HIGH = set("most highest top largest maximum max biggest greatest leading hottest warmest longest costliest".split())
LOW = set("least lowest fewest smallest minimum bottom coldest coolest shortest cheapest".split())
SUM = {"total", "sum", "altogether", "overall"}
MEAN = {"average", "mean", "avg"}
IMPLIED = {"hottest": "temperature", "warmest": "temperature", "coldest": "temperature", "coolest": "temperature",
           "longest": "length", "shortest": "length", "costliest": "price", "cheapest": "price"}
SAME = {"prisoner": "inmate", "prison": "jail", "toilet": "ihhl", "latrine": "ihhl", "built": "constructed", "build": "constructed",
        "construct": "constructed", "women": "female", "woman": "female", "men": "male", "man": "male", "avg": "average",
        "mean": "average", "min": "minimum", "max": "maximum", "cost": "price", "spending": "expenditure", "spent": "expenditure",
        "enterprise": "msme", "yearly": "annual", "pay": "wage", "salary": "wage", "theft": "theft", "nrega": "mgnrega"}
ALIAS = [(r"(?i)\b((jails?|prisons?) )?over-?crowd(ed|ing)( (of|in) (jails?|prisons?))?\b", "jail occupancy rate"), (r"\bUP\b", "Uttar Pradesh"), (r"\bMP\b", "Madhya Pradesh"), (r"\bTN\b", "Tamil Nadu"),
         (r"\bWB\b", "West Bengal"), (r"\bOrissa\b", "Odisha"), (r"(?i)\bhousehold (toilets?|latrines?)\b", "toilets"),
         (r"(?i)\bIHHLs?\b", "toilets"), (r"(?i)\bMahatma Gandhi National Rural Employment Guarantee Act\b", "MGNREGA")]
NOT_SUMMED = {"rate", "%", "price", "average", "minimum", "maximum", "temperature", "wage"}
NOT_AVERAGED = {"rate", "%"}
# Words that mean little alone: "population of Bihar" must not be answered with the jail population.
GENERIC = {"population", "rate", "capacity", "length", "account", "unit", "location", "balance", "available", "average",
           "minimum", "maximum", "female", "male", "rural", "urban", "crime", "public", "current", "today", "now", "latest"}
# "Murders in Bihar" is not "convicts in jail for murder in Bihar": the question must use the title's own word.
MUST = {"convict", "expenditure", "allocation"}
PLACES = {"state", "uts", "district", "city", "market", "station", "category"}
PLAIN = {"other", "others", "local", "faq"}  # values too vague to be what someone asked about
FREE = {"total", "annual"}  # these mark the headline column among similar ones
YEAR = re.compile(r"\b((?:19|20)\d\d)(?:\s*[-\u2013/]\s*((?:19|20)?\d\d)\b)?")
_cache = {}
scope = contextvars.ContextVar("tables", default=None)  # the public site narrows a question to a few tables


def years(text):
    return {a + ("-" + b[-2:] if b else "") for a, b in YEAR.findall(text)}


def stem(w):
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and re.search(r"(ch|sh|x|ss)es$", w):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us")):
        w = w[:-1]
    return SAME.get(w, w)


def words(text):
    text = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", str(text))  # TotalServiceUnit
    text = re.sub(r"\(Col[^)]*\)", " ", text)
    text = YEAR.sub(" ", text).replace("_", " ").lower()
    return [stem(w) for w in re.findall(r"[a-z]+\d*(?:\.\d+)?|\d+(?:\.\d+)?|%", text)]


class Table:
    def __init__(self, d):
        self.d, self.name = d, d["table_name"]
        if "data" in d:  # already in memory, not in the database
            self.rows, self.totals = d["data"]
        else:
            self.rows = store.query(f'SELECT * FROM "{self.name}"', 100_000)[1]
            self.totals = store.query(f'SELECT * FROM "{self.name}_totals"', 100)[1] if d["totals"] else []
        self.labels = [re.sub(r"\s*\(Col[^)]*\)", "", c["label"]) for c in d["columns"]]
        self.title, self.title_years = set(words(d["title"])), years(d["title"])
        if {"real", "time"} <= self.title or "current" in self.title:
            self.title |= {"current", "today", "now", "latest"}
        self.text, self.measures, self.year = [], [], None
        for i, label in enumerate(self.labels):
            vals = [r[i] for r in self.rows if r[i] is not None]
            w = words(label)
            if "year" in w and self.year is None and (not vals or sum(bool(years(str(v))) for v in vals) >= 0.5 * len(vals)):
                self.year = i
            elif re.search(r"\b(sl|s|sr)\b.*no\b|\bid$|_id$|latitude|longitude|date|update|^country$", label, re.I) \
                    and not re.search("pollutant_id", label):
                continue
            elif vals and sum(isinstance(v, (int, float)) for v in vals) >= 0.9 * len(vals):
                self.measures.append(i)
            elif vals:
                self.text.append(i)
        self.words = {i: set(words(self.labels[i])) for i in range(len(self.labels))}
        self.col_years = {i: years(self.labels[i]) for i in self.measures}
        self.values = {i: defaultdict(set) for i in self.text}  # normal form -> values
        for i in self.text:
            for v in {r[i] for r in self.rows if isinstance(r[i], str)}:
                self.values[i][" ".join(words(v))].add(v)
        self.subtotals = any(isinstance(r[i], str) and "total" in r[i].lower() for r in self.rows for i in self.text)

    def span(self):
        """The years the figures cover, so an old table is not read as today's position."""
        if self.year is not None:
            ys = {y for r in self.rows for y in years(str(r[self.year]))}
        else:
            ys = set().union(*self.col_years.values()) or self.title_years
        return " to ".join(dict.fromkeys((min(ys), max(ys)))) if ys else ""

    def nonsum(self, i, group):
        return bool((self.words[i] | (self.title & {"temperature", "wage", "price"})) & group)


def tables():
    if scope.get() is not None:
        return scope.get()
    ds = store.datasets()
    for d in ds:
        key = (d["id"], d["fetched_at"], d["rows"])
        if d["id"] not in _cache or _cache[d["id"]][0] != key:
            _cache[d["id"]] = (key, Table(d))
    return [_cache[d["id"]][1] for d in ds]


def fmt(v):
    if v is None:
        return "not reported"
    if isinstance(v, float):
        v = round(v, 2)
        v = int(v) if v.is_integer() else v
    return f"{v:,}" if isinstance(v, (int, float)) else str(v).replace("|", "/")


class Reading:
    """One table's understanding of the question. Raises LookupError when a word does not fit."""

    def __init__(self, t, q, loose=False):
        self.t, self.filters, self.dims, self.ignored = t, {}, [], []
        self.high, self.low, self.sum, self.mean = q["high"], q["low"], q["sum"], q["mean"]
        self.n = q["n"]
        text, left = " ".join(q["words"]), []
        # Values first, longest first: "Uttar Pradesh", "Public Sector Bank", "Onion".
        options = sorted(((n, i) for i in t.text for n in t.values[i] if n and n not in PLAIN
                          and not set(n.split()) <= STOP and (" " in n or n not in t.title)), key=lambda o: -len(o[0]))
        for n, i in options:
            if re.search(rf"(?<!\S){re.escape(n)}(?!\S)", text):
                self.filters.setdefault(i, set()).update(t.values[i][n])
                text = re.sub(rf"(?<!\S){re.escape(n)}(?!\S)", "|", text)
        labels = set().union(*(t.words[i] for i in t.measures)) if t.measures else set()
        asked = set()
        for w in text.replace("|", " ").split():
            if w in STOP:
                for i in t.text:
                    if w == "state" and w in t.words[i]:
                        self.dims.append(i)
                continue
            if t.year is not None and w == "year":
                self.dims.append(t.year)
                continue
            dim = [i for i in t.text if w in t.words[i]]
            if w in labels:
                asked.add(w)
            elif dim:
                self.dims += dim
            elif w in t.title:
                asked.add(w)
            else:
                left.append(w)
        for w in left:  # part of a value: "paddy" in "Paddy(Common)", "Delhi" in "NCT of Delhi"
            for i in t.text:
                hits = [v for n, vs in t.values[i].items() for v in vs if w in n.split()
                        and (len(n.split()) <= 2 or (len(n.split()) == 3 and n.split()[0] == w))]  # not one word of a long name
                if hits and i not in self.filters:
                    if len(hits) > 1 and t.words[i] & {"state", "uts", "district", "city", "scheme"}:
                        raise LookupError(f"{w} is ambiguous")
                    self.filters[i] = set(hits)
                    break
            else:
                if not loose:
                    raise LookupError(f"{w} is not in {t.name}")
                self.ignored.append(w)
        topic = any(not t.words[i] & PLACES for i in self.filters)  # onion, PM2.5, a scheme
        if not asked - GENERIC and not topic:
            raise LookupError("no subject")
        if t.title & MUST and not asked & MUST:
            raise LookupError("the table counts something else")
        self.by_label = len(asked & labels) + topic
        self.order = q["words"]
        self.topic = topic
        self.asked = asked
        self.pick_year(q["years"])
        self.pick_measures(asked & labels, loose)
        if any(w == "state" for w in q["words"]) and (self.high or self.low) and "state" not in str(self.filters).lower():
            for i in t.text:
                if t.words[i] == {"category"} and "state" in t.values[i] and i not in self.filters:
                    self.rows = [x for x in self.rows if x[i] in t.values[i]["state"]]
                    self.note = "Union territories are left out."
        self.national = q["national"]

    def pick_year(self, ys):
        t = self.t
        self.rows = [r for r in t.rows if all(r[i] in vs for i, vs in self.filters.items())]
        self.cols, self.note = list(t.measures), ""
        self.years = ys
        if not ys:
            return
        if t.year is not None:
            self.rows = [r for r in self.rows if years(str(r[t.year])) & ys]
            if len({y for r in self.rows for y in years(str(r[t.year]))} & ys) != len(ys):
                raise LookupError("year is not in the table")
        elif any(t.col_years.values()):
            self.cols = [i for i in self.cols if t.col_years[i] & ys]
            if {y for i in self.cols for y in t.col_years[i]} & ys != ys:
                raise LookupError("year is not in the table")
        elif ys != t.title_years:
            raise LookupError("year is not certain")

    def pick_measures(self, asked, loose=False):
        t = self.t
        if not self.cols:
            raise LookupError("no figures")
        score = {i: (len(asked & t.words[i]), -len(t.words[i] - asked - FREE - STOP)) for i in self.cols}
        best = max(score.values())
        self.cols = [i for i in self.cols if score[i] == best]
        if len(self.cols) > 1:
            head = [i for i in self.cols if t.words[i] & FREE]
            self.cols = head or self.cols
        got = set().union(*(t.words[i] for i in self.cols))
        for w in asked - got:  # "murder convicts" is one figure; "inmates and occupancy rate" is two
            near = {self.order[j + d] for j, x in enumerate(self.order) if x == w for d in (-1, 1)
                    if 0 <= j + d < len(self.order)}
            if w not in t.title or not near & asked & got:
                raise LookupError("asks for several different figures")
        if not loose and len(t.measures) > 1 and not asked and not self.topic and not any("annual" in t.words[i] for i in self.cols) \
                and any(t.words[i] - STOP for i in self.cols):
            raise LookupError("no column was named")

    def one_measure(self):
        """A ranking needs a single column. When only the year differs, take the latest and say so."""
        t = self.t
        if len(self.cols) > 1 and len(self.years) > 1:
            raise LookupError("asks about several years")
        if len(self.cols) > 1 and all(t.col_years[i] for i in self.cols) and \
                len({frozenset(t.words[i]) for i in self.cols}) == 1:
            self.cols = [max(self.cols, key=lambda i: max(t.col_years[i]))]
            self.note = (f"The question gave no year, so this uses the latest, {max(t.col_years[self.cols[0]])}. " + self.note).strip()
        if len(self.cols) > 1:
            modal = [i for i in self.cols if t.words[i] & {"modal", "average"}]
            if len(modal) != 1:
                raise LookupError("several columns fit")
            self.cols = modal
        return self.cols[0]


def table_md(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                     + ["| " + " | ".join(c if isinstance(c, str) else fmt(c) for c in r) + " |" for r in rows])


def ident_cols(r):
    """Columns that say which row it is, leaving out those the question already fixed to one value."""
    t = r.t
    cols = ([t.year] if t.year is not None else []) + [i for i in t.text if not t.words[i] == {"category"}]
    keep = [i for i in cols if len({x[i] for x in r.rows}) > 1 or i in r.filters]
    return keep or cols[:1]


def label_of(t, i):
    s = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", t.labels[i].replace("_", " "))
    s = re.sub(r"\s+", " ", s).strip()
    if i in t.measures and not t.words[i] - FREE - STOP:  # a bare "2017-18" or "ANNUAL" needs its subject
        s = f"{re.split(r' from | as on | [(]', t.d['title'])[0]}, {s}"
    return s


def name(v):
    """A value that names a row: a year is not a quantity, so no thousands comma."""
    return str(v) if isinstance(v, int) else fmt(v)


def rank(r, n):
    t, m = r.t, r.one_measure()
    lab = label_of(t, m)
    rows = [x for x in r.rows if isinstance(x[m], (int, float))]
    dims = list(dict.fromkeys(r.dims))
    if any(i in r.filters for i in dims):
        dims = [i for i in dims if i not in r.filters]
        if not dims:
            raise LookupError("asks about one item, not a ranking")
    names = [i for i in ident_cols(r) if i != t.year]
    if not dims and not r.topic and any(t.words[i] & PLACES - {"category"} for i in r.filters):
        raise LookupError("asks about one place, not a ranking")
    if t.nonsum(m, {"price"}) or "pollutant" in t.words[m]:  # one reading per row: name the place in full
        names = [i for i in t.text if t.words[i] & (PLACES | {"commodity"})]
        dims = names
    if not dims:
        dims = names if names else [t.year] if t.year is not None else []
        if len(dims) > 1 and not t.nonsum(m, NOT_SUMMED):
            raise LookupError("not clear what to rank")
    if not rows or not dims:
        raise LookupError("nothing to rank")
    if t.subtotals:
        raise LookupError("table has subtotals inside")
    if any(t.words[i] & {"district", "city", "market"} for i in dims):  # Aurangabad is in Bihar and in Maharashtra
        dims = [i for i in t.text if "state" in t.words[i] and i not in dims and i not in r.filters] + dims
    if any(all(x[i] is None for i in dims) for x in rows):
        raise LookupError("a row has no name")
    groups = defaultdict(list)
    for x in rows:
        groups[tuple(x[i] for i in dims)].append(x)
    if any(len(g) > 1 for g in groups.values()):
        if t.nonsum(m, NOT_SUMMED):  # prices and readings: rank the rows themselves
            dims = names
            data = [(*[x[i] for i in dims], x[m]) for x in rows]
        else:
            data = [(*k, sum(x[m] for x in g)) for k, g in groups.items()]
            lab += " (added up)"
    else:
        data = [(*k, g[0][m]) for k, g in groups.items()]
    data = list(dict.fromkeys(data))
    data.sort(key=lambda x: x[-1], reverse=r.high)
    top, word = data[0][-1], "highest" if r.high else "lowest"
    tied = [x for x in data if x[-1] == top]
    who = ", ".join(name(v) for v in tied[0][:-1])
    if len(tied) > 1:
        first = f"**{len(tied)} tie for the {word}** {lab}, at **{fmt(top)}** [1]."
    else:
        first = f"**{who}** has the {word} {lab}: **{fmt(top)}** [1]."
    shown = data[:max(n, 5)]
    head = [label_of(t, i) for i in dims] + [lab]
    more = f"\n\n{len(data) - len(shown)} more not shown." if len(data) > len(shown) else ""
    return first + "\n\n" + table_md(head, [[*map(name, x[:-1]), x[-1]] for x in shown]) + more


def national_row(t):
    for want in (r"total \(all[- ]india\)", r"all[- ]india", r"grand total", r"total", r"india"):
        for x in t.totals:
            if any(isinstance(v, str) and re.fullmatch(want, v.strip(), re.I) for v in x):
                return x
    return None


def aggregate(r):
    t = r.t
    pub = national_row(t) if not r.filters and not r.mean else None
    if pub and len(r.cols) <= 4:
        return "\n\n".join(f"{label_of(t, i)}, whole of India: **{fmt(pub[i])}** [1]." for i in r.cols) + \
            "\n\nThis is the total published with the data."
    if t.subtotals or len(r.cols) > 4:
        raise LookupError("cannot be added up")
    bad = NOT_AVERAGED if r.mean else NOT_SUMMED
    if any(t.nonsum(i, bad) for i in r.cols):
        raise LookupError("adding these up would be wrong")
    out = []
    for i in r.cols:
        vals = [x[i] for x in r.rows if isinstance(x[i], (int, float))]
        if not vals:
            raise LookupError("no figures")
        v = sum(vals) / len(vals) if r.mean else sum(vals)
        how = "simple average" if r.mean else "added up"
        out.append(f"{label_of(t, i)}{where(r)}: **{fmt(v)}** [1] ({how} over {len(vals)} rows).")
    return "\n\n".join(out)


def where(r):
    names = [", ".join(sorted(map(str, vs))) for vs in r.filters.values() if len(vs) <= 3]
    return ", " + ", ".join(names) if names else ""


def lookup(r):
    t = r.t
    if not r.rows or len(r.cols) > 4:
        raise LookupError("nothing found")
    limit = 15
    if not r.filters and not (r.years and t.year is not None) and len(r.rows) > limit:
        raise LookupError("too broad")
    if len(r.rows) == 1:
        x = r.rows[0]
        ids = [name(x[i]) for i in ident_cols(r)]
        return "\n\n".join(f"{', '.join(ids)}: {label_of(t, i)} was **{fmt(x[i])}** [1]." for i in r.cols)
    ids = ident_cols(r)
    key = r.cols[-1]
    rows = r.rows if t.year is not None else sorted(r.rows, key=lambda x: -(x[key] if isinstance(x[key], (int, float)) else -1e18))
    body = table_md([label_of(t, i) for i in ids + r.cols], [[name(x[i]) for i in ids] + [x[i] for i in r.cols] for x in rows[:limit]])
    more = f"\n\n{len(rows) - limit} more rows not shown." if len(rows) > limit else ""
    return f"{len(rows)} rows match{where(r)} [1]:\n\n{body}{more}"


def plain(question):
    for a, b in ALIAS:
        question = re.sub(a, b, question)
    return re.sub(r"(?i)\bunder (?=\D)", "in ", question)


def parse(question, refuse=REFUSE):
    if len(question) > 200 or question.lstrip().startswith("/"):
        return None
    question = plain(question)
    raw = re.findall(r"[a-z]+", question.lower())
    if set(raw) & refuse or question.count("?") > 1:
        return None
    n = re.search(r"\b(?:top|bottom|highest|lowest)\s+(\d{1,2})\b", question, re.I)
    if n:
        question = question[:n.start(1)] + question[n.end(1):]
    high, low = set(raw) & HIGH, set(raw) & LOW
    if high and low:
        return None
    ws = [IMPLIED[w] if w in IMPLIED else stem(w) for w in
          re.findall(r"[a-z]+\d*(?:\.\d+)?|\d+(?:\.\d+)?|%", YEAR.sub(" ", question).lower().replace("'s", ""))
          if w not in (HIGH | LOW) - set(IMPLIED)]
    return {"words": ws, "years": years(question), "high": bool(high), "low": bool(low),
            "sum": bool(set(raw) & SUM) or bool(re.search(r"\bhow (many|much)\b", question, re.I)),
            "mean": bool(set(raw) & MEAN), "national": "india" in raw, "n": int(n[1]) if n else 1}


def answer(question):
    """Returns (markdown, dataset) or None when the model should take the question."""
    q = parse(question)
    if not q or not q["words"]:
        return None
    found = []
    for t in tables():
        qt = dict(q, words=list(q["words"]))
        if qt["mean"] and not any("average" in t.words[i] for i in t.measures) and "temperature" not in t.title:
            qt["words"] = [w for w in qt["words"] if w != "average"]
        else:
            qt["mean"] = False
        try:
            r = Reading(t, qt)
            if r.high or r.low:
                body = rank(r, q["n"])
            elif r.mean or (r.sum and (not r.filters or len(r.rows) > 1) and t.year is None
                            and not (r.filters and all(len(v) > 0 for v in r.filters.values())
                                     and len(r.rows) == sum(len(v) for v in r.filters.values()) and len(r.rows) < 6)):
                body = aggregate(r)
            elif not r.filters and not (r.years and t.year is not None) and national_row(t) and not r.dims:
                body = aggregate(r)
            else:
                body = lookup(r)
        except LookupError:
            continue
        found.append((r.by_label, body, r))
    if not found:
        return None
    found.sort(key=lambda f: -f[0])
    if len(found) > 1 and found[0][0] == found[1][0]:
        return None  # two tables fit equally well
    _, body, r = found[0]
    return finish(body, r), r.t.d


def finish(body, r):
    """Add what the reader must know about the data, and the source."""
    d = r.t.d
    notes = [r.note] if r.note else []
    span = r.t.span()
    as_of = re.search(r"\b(?:as on|up ?to) (.{0,20}?\b(?:19|20)\d\d)\b", d["title"], re.I)
    if as_of and r.t.year is None and not any(r.t.col_years.values()):  # a position on one date, not a year's activity
        notes.append(f"These figures are as of {as_of[1]}.")
    elif span:
        notes.append(f"This data covers {span} only.")
    elif "current" not in r.t.title and d["updated"]:
        notes.append(f"The dataset gives no period. It was last updated on data.gov.in on {d['updated'][:10]}.")
    if d["rows"] < d["total"]:
        notes.append(f"Only {d['rows']:,} of this dataset's {d['total']:,} rows are loaded, so this may be incomplete.")
    if "current" in r.t.title:
        notes.append(f"The data was fetched on {d['fetched_at']}.")
    return body + ("\n\n" + " ".join(notes) if notes else "") + f"\n\nSource: {d['title']} [1]"


EXAMPLES = ["Which state had the most jail inmates in 2017?", "What was the average MGNREGA wage in each year?",
            "Compare toilets built in Bihar and Kerala", "Which was the hottest year in India?",
            "Which city has the highest PM2.5?", "Which state has the most service units?"]


def examples():
    """Starter questions that the loaded data can answer at once."""
    return [q for q in EXAMPLES if answer(q)][:4]
