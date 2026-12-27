"""Analysis worked out straight from the tables: trends, shares, gaps, thresholds, positions and links.

Like quick.py, it answers only when every word fits. brief() is looser: it finds the closest figures for a "why" or
"explain" question, so the model has only a few lines to read and a few to write.
"""
import re
from collections import defaultdict

from . import quick
from .quick import FREE, NOT_AVERAGED, NOT_SUMMED, PLACES, STOP, Reading, fmt, label_of, name, table_md

UNITS = {"thousand": 1e3, "lakh": 1e5, "lakhs": 1e5, "million": 1e6, "crore": 1e7, "crores": 1e7}
MORE = r"(?:more|greater|higher|over|above|exceeding|at least|beyond)"
LESS = r"(?:less|fewer|lower|below|under|at most)"
NUM = r"(?:rs\.?\s*|₹\s*)?(\d[\d,]*(?:\.\d+)?)\s*(thousand|lakhs?|million|crores?)?\s*(?:%|per ?cent)?"
AVERAGE = re.compile(rf"\b({MORE}|{LESS})(?: than)? (?:the )?(?:national |all[- ]india |overall |state )?(?:average|mean)\b", re.I)
THRESHOLD = re.compile(rf"\b({MORE}|{LESS})(?: than)? {NUM}(?!\S*\w)", re.I)
BETWEEN = re.compile(rf"\bbetween {NUM} and {NUM}(?!\S*\w)", re.I)
NTH = re.compile(r"\b(second|2nd|third|3rd|fourth|4th|fifth|5th)[- ](highest|most|largest|biggest|lowest|least|fewest|smallest|hottest|coldest)\b", re.I)
POSITION = re.compile(r"\b(where does|ranks?|ranked|ranking|position)\b", re.I)
SHARE = re.compile(r"\b(what |the )?(share|percentage|percent|per cent|proportion|fraction)\b( of)?", re.I)
GAP = re.compile(r"\b(difference|gap)\b( between| in)?|\bhow (many|much) more\b|\bcompar(e|ed|ing|ison)\b( (to|with|of|between))?|\bthan\b|\b(the )?ratio( of| between)?\b", re.I)
CHANGE = re.compile(r"\b(growth|grown?|grew|growing|increas\w+|increase|decreas\w+|decrease|declin\w+|chang\w+|rise|rose|risen|rising|"
                    r"fall|fell|fallen|falling|drop\w*|reduc\w+|trends?|over (?:time|the years)|year[- ]on[- ]year|evolved?|improv\w+)\b", re.I)
DOWN = re.compile(r"\b(decreas\w+|declin\w+|fall|fell|fallen|falling|drop\w*|reduc\w+)\b", re.I)
SUMMARY = re.compile(r"\b(analy[sz]e|analysis( of)?|summari[sz]e|summary( of)?|overview( of)?|insights?( (on|into|about|from))?|statistics|stats|"
                     r"distribution( of)?|patterns?|describe|key (facts|findings)|variation|vary|varies|spread)\b", re.I)
LINK = re.compile(r"\b(correlat\w+|relation(ship)?s?|related|link(ed)?|connection|associat\w+|depends?)\b( between| to| with| on)?|"
                  r"\b(do|does) (states|places) (with|having) (more|higher|most|high)\b", re.I)
OPEN = re.compile(r"\b(why|how come|reasons?|causes?|explain\w*|interpret|what (does|do|can)(?= .*\b(show|mean|tell)\b)|(show|mean|tell)s?( us| me)?(?= ?\??$)|what can|conclu\w+|implications?|"
                  r"compare\w*|comparison|insights?|analy\w+|assess\w*|evaluate|significant|notable|interesting|problem|concern\w*|"
                  r"better|worse|best|worst|perform\w*)\b", re.I)
# Work for the agent, not for an explanation.
AGENT = re.compile(r"\b(sub-?\s?agents?|agents?|files?|save|write|report|folder|run|command|code|script|csv|excel|chart|plot|graph|fetch|"
                   r"website|url|remember|edit|create|python|download|sql|skill)\b|https?:", re.I)
KEEP = {"in", "of"}


def reading(text, table=None, loose=False, **flags):
    """The one table that fits these words best."""
    q = quick.parse(text, refuse=set())
    if not q or not q["words"]:
        raise LookupError("nothing to look for")
    q.update(flags)
    found = []
    for t in quick.tables():
        if table is not None and t is not table:
            continue
        qt = dict(q, words=list(q["words"]))
        if "average" in qt["words"] and not any("average" in t.words[i] for i in t.measures) and "temperature" not in t.title:
            qt["words"] = [w for w in qt["words"] if w != "average"]
        try:
            r = Reading(t, qt, loose)
        except LookupError:
            continue
        found.append((-len(r.ignored), r.by_label, len(r.asked), r))
    if not found:
        raise LookupError("no table fits")
    found.sort(key=lambda f: f[:3], reverse=True)
    if len(found) > 1 and found[0][:2] == found[1][:2] and (not loose or found[0][:3] == found[1][:3]):
        raise LookupError("two tables fit")
    return found[0][3]


def places(r):
    return [i for i in r.t.text if r.t.words[i] & PLACES - {"category"}]


def dimension(r):
    """The column that names what is compared: the one asked for, else the only name column."""
    t = r.t
    dims = [i for i in dict.fromkeys(r.dims) if i not in r.filters]
    if not dims:
        dims = [i for i in t.text if t.words[i] != {"category"} and len({x[i] for x in r.rows}) > 1]
    if not dims and t.year is not None:
        dims = [t.year]
    if len(dims) != 1:
        raise LookupError("not clear what to compare")
    return dims[0]


def shared_names(r, dim):
    """Names that belong to more than one state, such as Aurangabad, and the column that tells them apart."""
    t = r.t
    state = [i for i in t.text if "state" in t.words[i] and i != dim]
    if not state or not t.words[dim] & {"district", "city", "market"}:
        return set(), None
    seen = defaultdict(set)
    for x in r.rows:
        seen[x[dim]].add(x[state[0]])
    return {k for k, v in seen.items() if len(v) > 1}, state[0]


def by_item(r, m):
    """{item: value} for one measure, adding rows up only where that is meaningful."""
    t, dim, out = r.t, dimension(r), defaultdict(list)
    if t.subtotals:
        raise LookupError("table has subtotals inside")
    shared, state = shared_names(r, dim)
    for x in r.rows:
        if isinstance(x[m], (int, float)):
            out[f"{x[dim]} ({x[state]})" if x[dim] in shared else x[dim]].append(x[m])
    if any(len(v) > 1 for v in out.values()) and t.nonsum(m, NOT_SUMMED):
        raise LookupError("several readings per item")
    if len(out) < 2:
        raise LookupError("nothing to compare")
    return dim, {k: sum(v) for k, v in out.items()}


def one_place(r):
    """(index, {values}) of the place filter, when the question names places."""
    hit = [(i, vs) for i, vs in r.filters.items() if i in places(r)]
    return hit[0] if len(hit) == 1 else (None, set())


def without_place(r):
    i, vs = one_place(r)
    r.rows = [x for x in r.t.rows if all(x[j] in v for j, v in r.filters.items() if j != i)
              and (not r.years or r.t.year is None or quick.years(str(x[r.t.year])) & r.years)]
    del r.filters[i]
    r.dims = [i]
    return vs


def pct(a, b):
    return f"{100 * a / b:,.1f}%" if b else "n/a"


def signed(v):
    return ("+" if v > 0 else "") + fmt(round(v, 2) if isinstance(v, float) else v)


# ---- the analyses. Each takes the question and returns (markdown, Reading) or raises LookupError.

def among(r, dim, n):
    """'36 states and UTs' reads better than '36'."""
    w = r.t.words[dim]
    return f"{n} states and UTs" if w & {"state", "uts"} else f"{n} rows" if dim == r.t.year else f"{n} ({label_of(r.t, dim)})"


def threshold(q):
    avg, rng, lim = AVERAGE.search(q), BETWEEN.search(q), THRESHOLD.search(q)
    m = avg or rng or lim
    r = reading(q[:m.start()] + " " + q[m.end():], sum=False, high=False, low=False)
    col = r.one_measure()
    dim, vals = by_item(r, col)
    lab, t = label_of(r.t, col), r.t
    if avg:
        up = bool(re.fullmatch(MORE, avg[1], re.I))
        pub = quick.national_row(t)
        if t.nonsum(col, NOT_AVERAGED):
            if not pub or not isinstance(pub[col], (int, float)) or r.filters:
                raise LookupError("no fair average")
            lo, what = pub[col], f"the published all-India figure of {fmt(pub[col])}"
        else:
            lo = sum(vals.values()) / len(vals)
            what = f"the simple average of {fmt(lo)}"
        test = (lambda v: v > lo) if up else (lambda v: v < lo)
        words = f"{'above' if up else 'below'} {what}"
    elif rng:
        a, b = (float(rng[i].replace(",", "")) * UNITS.get((rng[i + 1] or "").lower(), 1) for i in (1, 3))
        test, words, up = (lambda v: a <= v <= b), f"between {fmt(a)} and {fmt(b)}", True
    else:
        lo = float(lim[2].replace(",", "")) * UNITS.get((lim[3] or "").lower(), 1)
        lo, word = int(lo) if lo.is_integer() else lo, lim[1].lower()
        up = bool(re.fullmatch(MORE, word))
        test = {"at least": lambda v: v >= lo, "at most": lambda v: v <= lo}.get(word, (lambda v: v > lo) if up else (lambda v: v < lo))
        words = f"{word}{'' if word.startswith('at') or word in ('over', 'above', 'below', 'under', 'exceeding', 'beyond') else ' than'} {fmt(lo)}"
    hit = sorted(((k, v) for k, v in vals.items() if test(v)), key=lambda x: x[1], reverse=up)
    if not hit:
        return f"**None** of the {among(r, dim, len(vals))} has {lab} {words} [1].", r
    body = f"**{len(hit)} of {among(r, dim, len(vals))}** have {lab} {words} [1].\n\n" + table_md([label_of(t, dim), lab], [[name(k), v] for k, v in hit[:15]])
    return body + (f"\n\n{len(hit) - 15} more not shown." if len(hit) > 15 else ""), r


def nth(q):
    m = NTH.search(q)
    n = {"s": 2, "2": 2, "t": 3, "3": 3, "4": 4, "5": 5}.get(m[1][0].lower()) or (4 if m[1].lower() == "fourth" else 5)
    r = reading(q[:m.start()] + m[2] + q[m.end():], sum=False)
    if one_place(r)[0] is not None and not r.dims:
        raise LookupError("asks about one place")
    col = r.one_measure()
    dim, vals = by_item(r, col)
    order = sorted(vals.items(), key=lambda x: x[1], reverse=r.high)
    if len(order) < n:
        raise LookupError("too few rows")
    k, v = order[n - 1]
    lab = label_of(r.t, col)
    return (f"**{name(k)}** has the {m[1].lower()} {'highest' if r.high else 'lowest'} {lab}: **{fmt(v)}** [1].\n\n"
            + table_md(["Position", label_of(r.t, dim), lab], [[str(i), name(a), b] for i, (a, b) in enumerate(order[:max(5, n)], 1)])), r


def position(q):
    r = reading(POSITION.sub(" ", q), high=False, low=False, sum=False)
    if one_place(r)[0] is None:
        raise LookupError("no place named")
    who = without_place(r)
    col = r.one_measure()
    dim, vals = by_item(r, col)
    order = sorted(vals.items(), key=lambda x: -x[1])
    lab, out = label_of(r.t, col), []
    for w in sorted(who):
        if w not in vals:
            raise LookupError("no figure for this place")
        place = 1 + sum(v > vals[w] for v in vals.values())
        out.append(f"**{name(w)}** is number **{place} of {len(vals)}** for {lab}, with **{fmt(vals[w])}** (1 is the highest) [1].")
    return "\n\n".join(out) + "\n\nHighest: " + "; ".join(f"{name(k)} {fmt(v)}" for k, v in order[:3]) + ".", r


def share(q):
    m = SHARE.search(q)
    r = reading(q[:m.start()] + " " + q[m.end():], sum=False)
    t, col = r.t, r.one_measure()
    lab = label_of(t, col)
    sex = t.words[col] & {"female", "male"}
    if sex:  # women among inmates: compare with the matching total column
        rest = [i for i in t.measures if t.words[i] - FREE == t.words[col] - FREE - sex and t.col_years[i] == t.col_years[col]]
        if len(rest) != 1 or t.nonsum(col, NOT_SUMMED):
            raise LookupError("no matching total")
        whole = rest[0]
        if r.high or r.low:
            dim = dimension(r)
            data = sorted(((x[dim], 100 * x[col] / x[whole], x[col], x[whole]) for x in r.rows
                           if isinstance(x[col], (int, float)) and x[whole]), key=lambda x: x[1], reverse=r.high)
            k, v, a, b = data[0]
            return (f"**{name(k)}** has the {'highest' if r.high else 'lowest'} {'/'.join(sex)} share: **{v:.1f}%** ({fmt(a)} of {fmt(b)}) [1].\n\n"
                    + table_md([label_of(t, dim), "Share", lab, label_of(t, whole)], [[name(a), f"{b:.1f}%", c, d] for a, b, c, d in data[:5]])), r
        rows = r.rows if r.filters else [quick.national_row(t)]
        if len(rows) != 1 or not rows[0] or not rows[0][whole]:
            raise LookupError("not one row")
        who = quick.where(r)[2:] or "All India"
        return f"{who}: **{pct(rows[0][col], rows[0][whole])}** ({fmt(rows[0][col])} of {fmt(rows[0][whole])}) for {lab} [1].", r
    if one_place(r)[0] is None or r.high or r.low or t.nonsum(col, NOT_SUMMED):
        raise LookupError("not a share")
    who = without_place(r)
    # "Share of roads in Bihar that are unsurfaced" is about Bihar's roads; "share of toilets built in Bihar" is about India's.
    left, verb, right = re.match(r"(?is)(.*?)(?:\b(are|is|was|were|went|goes?|comes?)\b(.*))?$", q[m.end():]).groups()
    named = {w for v in who for w in re.findall(r"[a-z]{3,}", str(v).lower())}
    first = bool(named & set(re.findall(r"[a-z]+", left.lower())))
    part = "total" not in t.words[col] and any("total" in t.words[i] and t.col_years[i] == t.col_years[col] for i in t.measures)
    if (first and (verb or part)) or (part and not verb):
        raise LookupError("a share within one place")
    _, vals = by_item(r, col)
    pub = quick.national_row(t)
    total = pub[col] if pub and isinstance(pub[col], (int, float)) and not r.filters else sum(vals.values())
    if not who <= set(vals) or not total:
        raise LookupError("no figure for this place")
    out = [f"**{name(w)}** accounts for **{pct(vals[w], total)}** of {lab}: {fmt(vals[w])} of {fmt(total)} [1]." for w in sorted(who)]
    if len(who) > 1:
        both = sum(vals[w] for w in who)
        out.append(f"Together: **{pct(both, total)}** ({fmt(both)}).")
    return "\n\n".join(out), r


def gap(q):
    r = reading(re.sub(r"\b(does|do|did|have|has|had)\b", " ", GAP.sub(" ", q), flags=re.I), high=False, low=False, sum=False)
    t, col = r.t, r.one_measure()
    lab = label_of(t, col)
    sets = [(i, vs) for i, vs in r.filters.items() if len(vs) == 2]
    if len(sets) == 1:
        i = sets[0][0]
        if shared_names(r, i)[0]:
            raise LookupError("a name shared by two states")
        got = defaultdict(list)
        for x in r.rows:
            if isinstance(x[col], (int, float)):
                got[x[i]].append(x[col])
        if len(got) != 2 or (t.nonsum(col, NOT_SUMMED) and any(len(v) > 1 for v in got.values())):
            raise LookupError("not two figures")
        (a, x), (b, y) = sorted(((k, sum(v)) for k, v in got.items()), key=lambda p: -p[1])
    elif t.year is not None and len(r.years) == 2 and len(r.rows) == 2:
        (a, x), (b, y) = sorted(((w[t.year], w[col]) for w in r.rows), key=lambda p: -p[1])
    else:
        raise LookupError("not two things")
    times = f", or {x / y:,.1f} times as much" if y > 0 and x / y >= 1.05 and "temperature" not in t.title and not t.nonsum(col, NOT_SUMMED) else ""
    return (f"**{name(a)}** is higher by **{fmt(x - y)}**{times} [1].\n\n"
            + table_md(["", lab], [[name(a), x], [name(b), y]])), r


def series(r):
    """[(year label, value)] in time order for one item, or for the whole table."""
    t = r.t
    if t.year is not None:
        col = r.one_measure()
        got = [(name(x[t.year]), x[col]) for x in r.rows if isinstance(x[col], (int, float))]
        if len({y for y, _ in got}) != len(got):
            raise LookupError("several rows per year")
        return label_of(t, col), sorted(got), t.nonsum(col, NOT_SUMMED)
    cols = year_columns(r)
    if r.filters:
        rows = r.rows
        if len(rows) != 1:
            raise LookupError("not one row")
        row = rows[0]
    else:
        row = quick.national_row(t)
        if not row:
            raise LookupError("no overall figure")
    got = [(max(t.col_years[i]), row[i]) for i in cols if isinstance(row[i], (int, float))]
    return re.sub(r"[,\s-]*(19|20)\d\d(-\d+)?\s*$", "", label_of(t, cols[-1])), got, t.nonsum(cols[0], NOT_SUMMED)


def year_columns(r):
    t = r.t
    cols = [i for i in r.cols if t.col_years[i]]
    if len(cols) < 2 or len({frozenset(t.words[i]) for i in cols}) != 1:
        raise LookupError("no years to compare")
    return sorted(cols, key=lambda i: max(t.col_years[i]))


def change(q):
    ys = sorted(quick.years(q))
    if re.search(r"\b(last|past|recent|next|future|expected|will)\b", q, re.I):
        raise LookupError("open-ended period")
    percent = bool(re.search(r"%|\bper ?cent|percentage|\brate of\b", q, re.I))
    text = re.sub(r"\b(since|after|until|till|between|during|percentage|per ?cent|percent)\b|%", " ", CHANGE.sub(" ", quick.YEAR.sub(" ", q)), flags=re.I)
    text = re.sub(r"\b(fast(est)?|quick\w*|rate of|by how much|how much|how)\b", " ", text, flags=re.I)
    r = reading(text, years=set(), sum=False)
    r.note, t = "", r.t
    fast = re.search(r"\bfastest\b", q, re.I)
    if r.high or r.low or fast:  # which state grew most
        cols = pick_period(year_columns(r), ys, lambda i: max(t.col_years[i]))
        a, b, dim = cols[0], cols[-1], dimension(r)
        if r.t.subtotals:
            raise LookupError("subtotals inside")
        data = [(x[dim], x[b] - x[a], x[a], x[b]) for x in r.rows if all(isinstance(x[i], (int, float)) for i in (a, b))]
        percent = percent or bool(fast)
        if percent:
            data = [d for d in data if d[2] > 0]
        down = bool(DOWN.search(q))
        if r.low and re.search(r"\b(grow\w*|grew|chang\w+|trends?)\b", q, re.I):
            raise LookupError("the lowest growth may be a fall")
        data = [d for d in data if (d[1] < 0 if down else d[1] > 0)]
        data.sort(key=lambda d: abs(d[1] / d[2] if percent and d[2] else d[1]), reverse=not r.low)
        if not data:
            return f"None {'fell' if down else 'rose'} over this period [1].", r
        k, d, x, y = data[0]
        ya, yb = max(t.col_years[a]), max(t.col_years[b])
        how = "percentage " if percent else ""
        lab = re.sub(r"[,\s-]*(19|20)\d\d(-\d+)?\s*$", "", label_of(t, b))
        small = "\n\nA small starting figure can make a percentage look large." if percent else ""
        return (f"**{name(k)}** had the {'smallest' if r.low else 'biggest'} {how}{'fall' if down else 'rise'} in {lab}, {ya} to {yb}: **{signed(d)}** ({signed(100 * d / x) + '%' if x else 'from zero'}) [1].\n\n"
                + table_md([label_of(t, dim), ya, yb, "Change", "Change %"],
                           [[name(k), x, y, signed(d), signed(100 * d / x) + "%" if x else "n/a"] for k, d, x, y in data[:5]]) + small), r
    lab, pts, _ = series(r)
    pts = pick_period(pts, ys, lambda p: p[0])
    return trend_text(r, lab, pts), r


def pick_period(items, ys, key):
    """Everything from the first to the last year asked for."""
    if not ys:
        return items
    keys = [key(i) for i in items]
    norm = [next(iter(quick.years(k)), k) for k in keys]
    if any(y not in norm for y in ys):
        raise LookupError("year is not in the table")
    a, b = norm.index(ys[0]), norm.index(ys[-1]) if len(ys) > 1 else len(items) - 1
    if b - a < 1:
        raise LookupError("one year only")
    return items[a:b + 1]


def trend_text(r, lab, pts):
    if len(pts) < 2:
        raise LookupError("too few years")
    (y0, a), (y1, b) = pts[0], pts[-1]
    who = quick.where(r)[2:]
    warm = "temperature" in r.t.title
    d = b - a
    word = "rose" if d > 0 else "fell" if d < 0 else "did not change"
    rel = "" if warm or not a else f" ({signed(100 * d / a)}%)"
    first = f"{who + ': ' if who else ''}{lab} **{word}** from {fmt(a)} in {y0} to {fmt(b)} in {y1}: **{signed(d)}**{rel} [1]."
    hi, lo = max(pts, key=lambda p: p[1]), min(pts, key=lambda p: p[1])
    ups = sum(q[1] > p[1] for p, q in zip(pts, pts[1:]))
    steps = "It rose every year." if ups == len(pts) - 1 else f"It rose in {ups} of {len(pts) - 1} yearly steps."
    out = [first, f"{steps} Highest: {fmt(hi[1])} in {hi[0]}. Lowest: {fmt(lo[1])} in {lo[0]}."]
    if len(pts) >= 20:  # single years are noisy, so compare averages and fit a line
        n, xs, vs = len(pts), range(len(pts)), [p[1] for p in pts]
        mx, mv = sum(xs) / n, sum(vs) / n
        slope = sum((x - mx) * (v - mv) for x, v in zip(xs, vs)) / sum((x - mx) ** 2 for x in xs)
        f, l = sum(vs[:10]) / 10, sum(vs[-10:]) / 10
        out.append(f"Single years jump around, so averages are fairer: the first 10 years averaged {fmt(f)} and the last 10 averaged "
                   f"{fmt(l)}, a change of **{signed(l - f)}**. A straight line through all years gives {signed(slope * 10)} every 10 years.")
        dec = defaultdict(list)
        for y, v in pts:
            dec[y[:3] + "0s"].append(v)
        short = {k: f"{k} ({len(v)} years)" for k, v in dec.items() if len(v) < 9}
        out.append(table_md(["Decade", "Average " + lab.split(", ")[-1].lower()], [[short.get(k, k), sum(v) / len(v)] for k, v in dec.items()]))
    else:
        out.append(table_md(["Year", lab, "Change"], [[p[0], p[1], signed(p[1] - o[1]) if o else ""] for o, p in zip([None] + pts, pts)]))
    return "\n\n".join(out)


def summary(q, loose=False):
    r = reading(SUMMARY.sub(" ", q), loose=loose, high=False, low=False, sum=False)
    return describe(r), r


def describe(r):
    t = r.t
    if (t.year is not None or len([i for i in r.cols if t.col_years[i]]) > 1) and (r.filters or t.year is not None):
        lab, pts, _ = series(r)
        return trend_text(r, lab, pts)
    if one_place(r)[0] is not None and len(r.rows) < 6:
        try:
            return position_of(r)
        except LookupError:
            return quick.lookup(r)
    col = r.one_measure()
    dim, vals = by_item(r, col)
    order, lab, pub = sorted(vals.items(), key=lambda x: -x[1]), label_of(t, col), quick.national_row(t)
    v = sorted(vals.values())
    n = len(v)
    med = (v[n // 2] + v[(n - 1) // 2]) / 2
    out = [f"{lab}: **{name(order[0][0])}** is highest at **{fmt(order[0][1])}** and **{name(order[-1][0])}** lowest at **{fmt(order[-1][1])}**, across {n} [1]."]
    line = f"Middle value (median): {fmt(med)}."
    if pub and isinstance(pub[col], (int, float)) and not r.filters:
        line += f" Whole of India: {fmt(pub[col])}."
    if not t.nonsum(col, NOT_SUMMED) and n > 5 and v[0] >= 0 and sum(v):
        line += f" The top 5 hold {pct(sum(x for _, x in order[:5]), sum(v))} of the total."
    out.append(line + over(t, r.rows, [col]))
    out.append(table_md(["Highest", lab, "Lowest", lab], [[name(a), x, name(b), y] for (a, x), (b, y) in zip(order[:5], order[::-1][:5])]))
    return "\n\n".join(out)


def over(t, rows, cols):
    """Say what an occupancy rate means, so that nobody has to work it out."""
    for k in cols:
        if "occupancy" in t.words[k]:
            n = sum(isinstance(x[k], (int, float)) and x[k] > 100 for x in rows)
            if len(rows) == 1:
                return " More inmates than places." if n else " Not over capacity."
            return f" {n} of {len(rows)} are over 100%, which means more inmates than places; the rest are not over capacity."
    return ""


def position_of(r):
    t, col = r.t, r.one_measure()
    who = without_place(r)
    _, vals = by_item(r, col)
    pub, out = quick.national_row(t), []
    v = sorted(vals.values())
    med = (v[len(v) // 2] + v[(len(v) - 1) // 2]) / 2
    for w in sorted(who):
        if w not in vals:
            raise LookupError("no figure")
        out.append(f"**{name(w)}**: {label_of(t, col)} is **{fmt(vals[w])}**, number {1 + sum(x > vals[w] for x in v)} of {len(v)} from the highest [1].")
    line = f"Middle value (median) across all: {fmt(med)}."
    if pub and isinstance(pub[col], (int, float)) and not r.filters:
        line += f" Whole of India: {fmt(pub[col])}."
    top = max(vals, key=vals.get)
    more = [k for k in t.measures if k != col and "total" in t.words[k] and t.col_years[k] == t.col_years[col]][:3]
    rows = [x for x in r.rows if x[r.dims[0]] in who]
    if more and len(who) == len(rows) == 1:
        out.append("In the same table: " + "; ".join(f"{label_of(t, k)} {fmt(rows[0][k])}" for k in more) + f" [1].{over(t, [rows[0]], more)}")
    return "\n\n".join(out + [line + f" Highest: {name(top)}, {fmt(vals[top])}."])


SPELL = {"a n islands": "andaman nicobar", "andaman nicobar islands": "andaman nicobar", "chattisgarh": "chhattisgarh", "orissa": "odisha",
         "keralam": "kerala", "pondicherry": "puducherry", "uttaranchal": "uttarakhand", "nct delhi": "delhi", "delhi ut": "delhi"}


def state_key(v):
    k = " ".join(w for w in re.findall(r"[a-z]+", str(v).lower()) if w not in ("and", "of", "the"))
    return SPELL.get(k, k)


def ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    out, i = [0.0] * len(v), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


def pearson(a, b):
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    sa, sb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    if not sa or not sb:
        raise LookupError("no variation")
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb) ** 0.5


def link(q):
    text = re.sub(r"\b(also|have|more|higher|is|there|a|any|states?|with)\b", " ", LINK.sub(" | ", q), flags=re.I)
    if re.search(r"\b(?:do|does) (?:states|places) (?:with|having)\b", q, re.I):
        text = re.sub(r"\b(also|more|higher|states?|a|any|most|high)\b", " ", re.sub(r"(?i).*?\b(?:with|having)\b", " ", q, count=1), flags=re.I)
        text = re.sub(r"\bha(ve|s)\b", "|", text, flags=re.I)
    halves = [h for h in re.split(r"\band\b|\bto\b|\bvs\b|\||,", text) if re.search(r"[a-z]{3}", h, re.I)]
    if len(halves) != 2:
        raise LookupError("needs two figures")
    rs = [reading(h, high=False, low=False, sum=False) for h in halves]
    maps = []
    for r in rs:
        state = [i for i in r.t.text if r.t.words[i] & {"state", "uts"} and r.t.words[i] != {"category"}]
        if len(state) != 1 or r.filters:
            raise LookupError("not by state")
        r.dims, col = state, r.one_measure()
        r.col = col
        maps.append({state_key(k): v for k, v in by_item(r, col)[1].items()})
    both = sorted(set(maps[0]) & set(maps[1]))
    if len(both) < 10 or (rs[0].t is rs[1].t and rs[0].col == rs[1].col):
        raise LookupError("too few states in common")
    a, b = [maps[0][k] for k in both], [maps[1][k] for k in both]
    rho = pearson(ranks(a), ranks(b))
    size = "strong" if abs(rho) >= 0.7 else "moderate" if abs(rho) >= 0.4 else "weak" if abs(rho) >= 0.2 else "almost no"
    la, lb = label_of(rs[0].t, rs[0].col), label_of(rs[1].t, rs[1].col)
    src = "[1]" if rs[0].t is rs[1].t else "[1] [2]"
    way = "" if size == "almost no" else ", in the same direction" if rho > 0 else ", in opposite directions"
    counts = " Both are totals, so states with more people tend to be high on both." if not any(r.t.nonsum(r.col, NOT_SUMMED) for r in rs) else ""
    top = sorted(both, key=lambda k: -maps[0][k])[:5]
    return (f"There is **{'' if size == 'almost no' else 'a '}{size} link** between {la} and {lb} across {len(both)} states and UTs (rank correlation **{rho:.2f}**{way}) {src}.\n\n"
            f"This shows whether the two go together, not whether one causes the other.{counts}\n\n"
            + table_md(["State/UT", la, lb], [[k.title(), maps[0][k], maps[1][k]] for k in top])), rs


def split(q):
    """'Which state has the most inmates and what is its occupancy rate?' as two linked questions."""
    parts = re.split(r"\?\s+(?=\w)|,? and (?=(?:what|which|how|who|where|its|their|the (?:lowest|highest|least|most))\b)", q.strip(), maxsplit=1, flags=re.I)
    if len(parts) != 2:
        raise LookupError("one question")
    first = parts[0].strip()
    ra = reading(first)
    if ra.high or ra.low:
        col = ra.one_measure()
        dim, vals = by_item(ra, col)
        best = (max if ra.high else min)(vals.values())
        top = [k for k, v in vals.items() if v == best]
        one = quick.rank(ra, 1).split("\n\n")[0]
        rest = re.sub(r"\b(its|their|there|that|this|state|it|also|same|year)\b", " ", parts[1], flags=re.I)
        if len(top) == 1 and not set(re.findall(r"[a-z]+", rest.lower())) & (quick.HIGH | quick.LOW):
            rb = reading(rest, table=ra.t, years=ra.years, high=False, low=False, sum=False)
            rows = [x for x in rb.rows if x[dim] == top[0]]
            if len(rows) != 1 or rb.filters or len(rb.cols) > 3:
                raise LookupError("not one row")
            two = " ".join(f"Its {label_of(rb.t, i)} was **{fmt(rows[0][i])}** [1]." for i in rb.cols)
            return one + "\n\n" + two, ra
    if quick.parse(parts[1]) is None:
        raise LookupError("second part is not simple")
    subject = " ".join(w for w in ra.order if w in ra.asked)
    if re.search(r"\bstates?\b", first, re.I) and not re.search(r"\bstates?\b", parts[1], re.I):
        subject += " state"
    one = quick.answer(first)
    two = quick.answer(parts[1].rstrip("? ") + " " + subject) or quick.answer(parts[1])
    if not one or not two:
        raise LookupError("one part does not fit")
    cut = [re.split(r"\n\nSource: ", x[0])[0] for x in (one, two)]
    if one[1]["id"] != two[1]["id"]:
        return cut[0] + "\n\n" + cut[1].replace("[1]", "[2]") + f"\n\nSources: {one[1]['title']} [1]; {two[1]['title']} [2]", [one[1], two[1]]
    return cut[0] + "\n\n" + two[0], [one[1]]


def pair(q):
    """'Compare jail inmates and toilets in Bihar': one place, two figures, often from two tables."""
    text = re.sub(r"(?i)\b(compare|comparison( of| between)?)\b", " ", q)
    halves = re.split(r"\band\b|\bwith\b|\bvs\b", text)
    if len(halves) != 2:
        raise LookupError("not a pair")
    a, b = (reading(h, high=False, low=False, sum=False) for h in halves)
    (i, vs), (j, ws) = one_place(a), one_place(b)
    who = {state_key(v) for v in vs | ws}
    if len(who) != 1 or (a.t is b.t and set(a.cols) == set(b.cols)):
        raise LookupError("not one place")
    out = []
    for n, r in enumerate((a, b), 1):
        if one_place(r)[0] is None:
            dim = [k for k in places(r) if r.t.words[k] & {"state", "uts"}]
            if len(dim) != 1:
                raise LookupError("not by state")
            r.filters[dim[0]] = {x[dim[0]] for x in r.t.rows if state_key(x[dim[0]]) in who}
            r.rows = [x for x in r.rows if x[dim[0]] in r.filters[dim[0]]]
        out.append(position_of(r).replace("[1]", f"[{n if a.t is not b.t else 1}]"))
    return "\n\n".join(out), [a, b]


def answer(question):
    """Returns (markdown, [datasets]) or None. Citations are numbered in the order of the datasets."""
    if len(question) > 240 or question.lstrip().startswith("/") or AGENT.search(question) or re.search(r"\b(why|not|without|except|if)\b", question, re.I):
        return None
    q = quick.plain(question)
    tries = [split] if re.search(r" and |\? ", q) else []
    if LINK.search(q):
        tries = [link]
    elif AVERAGE.search(q) or BETWEEN.search(q) or THRESHOLD.search(q):
        tries = [threshold]
    elif NTH.search(q):
        tries.append(nth)
    elif CHANGE.search(q):
        tries.append(change)
    elif SHARE.search(q):
        tries.append(share)
    elif GAP.search(q):
        tries = [gap, pair] if re.search(r"\bcompar", q, re.I) else tries + [gap]
    elif POSITION.search(q):
        tries.append(position)
    elif SUMMARY.search(q):
        tries.append(summary)
    for f in tries:
        try:
            body, r = f(q)
        except LookupError:
            continue
        if isinstance(r, list) and isinstance(r[0], dict):
            return body, r
        if isinstance(r, list):  # two tables: give each its own date note and number
            if r[0].t is not r[1].t:
                tail = [quick.finish("", x).strip().replace("[1]", f"[{n}]") for n, x in enumerate(r, 1)]
                return body + "\n\n" + "\n\n".join(tail), [x.t.d for x in r]
            r = r[0]
        return quick.finish(body, r), [r.t.d]
    return None


def brief(question):
    """The closest figures for an open question, for the model to explain. Returns (markdown, [datasets]) or None."""
    if len(question) > 300 or question.lstrip().startswith("/") or AGENT.search(question):
        return None
    if not (OPEN.search(question) or CHANGE.search(question) or SUMMARY.search(question)):
        return None
    if re.search(r"\b(that|this|it|its|these|those|them|they|above|previous|earlier)\b", question, re.I):
        return None  # points back at the conversation, which only the model has read
    q = quick.plain(question)
    direct = answer(re.sub(r"\b(why|how come|explain|reasons? (for|why))\b", " ", q, flags=re.I))
    if direct:
        return direct
    text = re.sub(r"\b(so|does|did|do|have|has|many|much|high|low|higher|lower|more|less|than|not|or|other|others|states|better|worse)\b", " ",
                  OPEN.sub(" ", SUMMARY.sub(" ", CHANGE.sub(" ", q))), flags=re.I)
    try:
        r = reading(text, loose=True, high=False, low=False, sum=False)
        names = {quick.stem(w.lower()) for w in re.findall(r"(?<=\s)[A-Z]\w+", q)}
        if len(r.ignored) > 3 or names & set(r.ignored):  # a name the table doesn't have, such as London
            return None
        return quick.finish(describe(r), r), [r.t.d]
    except LookupError:
        return None
