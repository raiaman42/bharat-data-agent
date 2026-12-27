"""Questions about a whole table, where no single figure or column is the answer: "district-wise MSMEs", or "the most
non-complying state" when the table has one such column for each metal. For the public site, where no model can help.
"""
import re
import types

from . import about, quick

SMALL = {quick.stem(w) for w in quick.STOP | quick.HIGH | quick.LOW | quick.FREE | set("on give show list tell get display please most least wise".split())}

SAME = [(r"(?i)\bnon-?compl(?=iant|iance|ying)", "non compl"), (r"(?i)\bcompli(ant|ance)\b", "complying"), (r"(?i)\bregistrations?\b", "registered")]
DATES = {"date", "last", "till", "upto", "latest"}


def content(text):
    q = quick.parse(text, refuse=set())
    return [w for w in dict.fromkeys(q["words"]) if w not in SMALL and w not in about.PLACES and not w.isdigit()] if q else []


def answer(text):
    """(markdown, [dataset]) or None."""
    if len(text) > 200 or set(re.findall(r"[a-z]+", text.lower())) & {"not", "without", "except", "why", "compare", "ratio", "percent", "percentage"}:
        return None
    for a, b in SAME:
        text = re.sub(a, b, text)
    return group(text) or by_place(text)


def done(body, t):
    return quick.finish(body, types.SimpleNamespace(t=t, note="")), [t.d]


def narrower(t, ws):
    """Title words that nobody asked for and that the columns shown don't explain either."""
    return t.title - set(ws) - SMALL - DATES - set(about.PLACES) - set().union(*(t.words[i] for i in t.measures))


def by_place(text):
    """"District-wise X": the places with the largest figures, all columns side by side."""
    place = about.BY_PLACE.search(text)
    ws = content(text)
    if not place or not ws or quick.years(text) or set(re.findall(r"[a-z]+", text.lower())) & (quick.HIGH | quick.LOW | quick.MEAN):
        return None
    kind = about.PLACES[(place[1] or place[2]).lower()]
    fits = [t for t in quick.tables() if set(ws) <= t.title and len(narrower(t, ws)) <= 1 and about.has(t, kind)
            and 0 < len(t.measures) <= 4 and t.year is None and len(about.has(t, kind)) == 1]
    if len(fits) != 1:
        return None
    t = fits[0]
    names = [i for i in t.text if t.words[i] & quick.PLACES]
    if len({tuple(r[i] for i in names) for r in t.rows}) != len(t.rows):  # several rows for one place
        return None
    first = t.measures[0]
    rows = sorted(t.rows, key=lambda r: -r[first] if isinstance(r[first], (int, float)) else float("inf"))[:15]
    cols = names + t.measures
    more = f"\n\n{len(t.rows) - len(rows):,} more rows not shown." if len(t.rows) > len(rows) else ""
    return done(f"{len(t.rows):,} rows, largest {quick.label_of(t, first)} first [1]:\n\n" +
            quick.table_md([quick.label_of(t, i) for i in cols], [[r[i] if i in t.measures else quick.name(r[i]) for i in cols] for r in rows]) + more, t)


def group(text):
    """A ranking over several columns of the same kind, added up, and said so."""
    said = set(re.findall(r"[a-z]+", text.lower()))
    if not said & {"most", "highest", "maximum", "worst"} or said & quick.LOW or quick.years(text):
        return None
    ws = content(text)
    kinds = {about.PLACES[w] for w in said & set(about.PLACES)}
    found = []
    for t in quick.tables():
        known = [w for w in ws if w in t.title]
        odd = [w for w in ws if w not in t.title]
        if len(kinds) != 1 or len(known) < 3 or len(odd) > 1 or t.year is not None or not about.has(t, *kinds):
            continue
        shared = [i for i in t.measures if len(t.words[i] & set(known)) >= 2]
        same = set.intersection(*(t.words[i] for i in shared)) if len(shared) > 2 else set()
        if len(same & set(known)) >= 2 and not any(t.col_years[i] or t.nonsum(i, quick.NOT_SUMMED) for i in shared):
            found.append((t, shared, same, odd))
    if len(found) != 1:
        return None
    t, cols, same, odd = found[0]
    where = about.has(t, *kinds)[0]
    if len({r[where] for r in t.rows}) != len(t.rows):
        return None
    lab = " ".join(w for w in re.findall(r"[A-Za-z]+", quick.label_of(t, cols[0])) if quick.stem(w.lower()) in same)
    data = sorted(((r[where], sum(r[i] for i in cols if isinstance(r[i], (int, float)))) for r in t.rows), key=lambda x: -x[1])
    best = [x for x in data if x[1] == data[0][1]]
    lead = f"The data has nothing on \"{odd[0]}\". The closest it has:\n\n" if odd else ""
    who = " and ".join(quick.name(x[0]) for x in best[:4])
    return done(f"{lead}**{who}** {'has' if len(best) == 1 else 'have'} the highest total of the *{lab}* columns: **{quick.fmt(best[0][1])}** [1].\n\n" +
            quick.table_md([quick.label_of(t, where), f"{lab} (added up)"], [[quick.name(a), b] for a, b in data[:5]]) +
            f"\n\nThis adds up {len(cols)} columns: {', '.join(quick.label_of(t, i) for i in cols)}. The same case can count in more than one of them. "
            "Blank cells are counted as 0.", t)
