"""Graphs drawn straight from the tables, without the model.

A graph is a ```chart block holding JSON, which the page draws. "Plot this data" uses the previous question or answer.
"""
import json
import re

from . import analyse, quick
from .quick import NOT_SUMMED, label_of, name

PLOT = re.compile(r"\b(plot(ted|ting)?|graph(s|ically|ed)?|charts?|visuali[sz]\w*|diagram|histogram|infographic|draw)\b", re.I)
KIND = re.compile(r"\b(bar|column|line|pie|donut|area|scatter)s?\b(?= ?(plot|graph|chart|diagram)?)", re.I)
# Work for the model, not for a graph.
OTHER = re.compile(r"\b(sub-?\s?agents?|agents?|files?|save|write|script|code|csv|excel|python|matplotlib|command|how (do|to|can)|why|explain|don.?t|do not|what (is|are) an?|html|png)\b|https?:", re.I)
# What is left of "please plot this data on a graph for me" is nothing, so it means the previous answer.
FILLER = re.compile(r"\b(can|could|would|will|you|please|pls|now|ok(ay)?|and|then|also|just|i|want|need|to|see|show|make|create|give|generate|"
                    r"display|get|put|do|me|us|for|a|an|the|this|that|these|those|it|its|them|same|above|previous|last|answer|result|results|data|"
                    r"dataset|table|figures?|numbers?|values?|info|information|on|in|as|of|with|using|by|into|from|instead|again|resolve|"
                    r"simple|nice|proper|type|format|form|view|image|picture|visual|run|write|scr?ip?t|execute)\b", re.I)
PERIOD = re.compile(r"\b(since|after|from|until|till|between|to|only|onwards?|period|years?)\b", re.I)
BARS, POINTS, LINES = 15, 400, 4


def subject(text):
    """The question without the words about drawing."""
    return re.sub(r"\s+", " ", KIND.sub(" ", PLOT.sub(" ", text))).strip(" ?.!,:;")


def is_followup(text):
    left = PERIOD.sub(" ", FILLER.sub(" ", quick.YEAR.sub(" ", subject(text))))
    return not re.search(r"\w", left)


def answer(text, messages):
    """Returns (markdown, [datasets]) or None when the message does not ask for a graph.

    messages is the whole chat, ending with this message."""
    if len(text) > 240 or text.lstrip().startswith("/") or not PLOT.search(text):
        return None
    follow = is_followup(text)
    if OTHER.search(text) and not (follow and re.search(r"\b(run|draw)\b", text, re.I) and not re.search(r"\bfile", text, re.I)):
        return None
    kind = KIND.search(text)
    kind, ys = kind[1].lower() if kind else "", sorted(quick.years(text))
    got = from_chat(messages[:-1], kind, ys) if follow else from_question(subject(text), kind, ys)
    return got or (sorry(), [])


def from_chat(messages, kind, ys):
    """Draw the data behind the latest answer that used any. Answers without data, such as a refusal, are passed over."""
    for i in range(len(messages) - 1, 0, -1):
        last, q = messages[i], messages[i - 1]["content"]
        if last["role"] != "assistant" or messages[i - 1]["role"] != "user":
            continue
        q = subject(re.sub(r"^\s*/model\b", "", q))
        used = [s for s in last.get("sources") or [] if f"[{s.get('n')}]" in last["content"]] or last.get("sources") or []
        tables = [t for s in used for t in quick.tables() if t.d["title"] == s.get("title")]
        asked = sorted(quick.years(q))
        span = ys or (asked if len(asked) > 1 or re.search(r"\b(since|from)\b", q) else [])
        got = None
        for t in tables if q and not is_followup("plot " + q) else []:
            got = got or from_question(q, kind, span, t)
        got = got or (None if ys else from_answer(last, kind))  # that table cannot be cut to the years asked for
        for t in tables if "```chart" not in last["content"] else []:
            got = got or from_table(t, kind, ys)
        if got:
            body, ds = got
            line = f'Drawn from the data behind "{q[:80]}".' if q else ""
            if len({t.name for t in tables}) > 1:
                line += " That answer used two datasets, and the graph shows only one of them."
            return body.replace("\n```", f"\n```\n\n{line}", 1), ds
    return None


def sorry():
    tips = "\n".join(f"- {x}" for x in ("plot the mean temperature of India by year", "plot MGNREGA wage by year",
                                        "bar chart of jail inmates by state", "plot murder convicts in Bihar and Kerala"))
    return ("I can draw graphs, but I could not tell which figures to plot. Name the data in your message, for example:\n\n" + tips)


def from_question(question, kind, ys, table=None):
    q = quick.plain(question)
    q = quick.YEAR.sub(" ", q)
    # A graph shows the plain figures, so say when the question asked for something worked out from them.
    lost = []
    if analyse.SHARE.search(q):
        lost.append("This shows the figures themselves, not shares.")
    if analyse.AVERAGE.search(q) or analyse.BETWEEN.search(q) or analyse.THRESHOLD.search(q):
        lost.append("It is not limited to the range in the question.")
    changed = bool(analyse.CHANGE.search(q))
    for r in (analyse.CHANGE, analyse.SUMMARY, analyse.GAP, analyse.POSITION, analyse.SHARE, analyse.NTH):
        q = r.sub(" ", q)
    q = re.sub(r"\b(since|after|until|till|between|during|over|from|all|each|every|different|across|various|wise|data|level|does|do|did|has|have|had|is|are|was|were)\b", " ", q, flags=re.I)
    q = re.sub(r"[-/](wise)\b|\bvs\b", " and ", q, flags=re.I)
    for loose in (False, True):
        try:
            r = analyse.reading(q, table=table, loose=loose, years=set(), sum=False)
            if loose and (len(r.ignored) > 3 or {quick.stem(w.lower()) for w in re.findall(r"(?<=\s)[A-Z]\w+", q)} & set(r.ignored)):
                continue
            r.missed = [] if table else [{"ihhl": "toilets"}.get(w, w) for w in r.ignored]
            c = build(r, kind, ys)
            if changed and c["xname"] != "Year":
                lost.append("This shows the figures themselves, not the change over time.")
            c["note"] = " ".join([c.get("note", ""), *lost]).strip()
            return finish(r, c, kind)
        except LookupError:
            continue
    return None


def build(r, kind="", ys=()):
    """The series to draw: years across for a time series, else one bar for each item."""
    t = r.t
    yearly = [i for i in r.cols if t.col_years[i]]
    if t.year is not None:
        cols = r.cols if 1 < len(r.cols) <= LINES and r.by_label else [r.one_measure()]
        rows = sorted((x for x in r.rows if x[t.year] is not None), key=lambda x: str(x[t.year]))
        rows = analyse.pick_period(rows, ys, lambda x: name(x[t.year]))
        x = [name(w[t.year]) for w in rows]
        if len(set(x)) != len(x):
            raise LookupError("several rows per year")
        series = [{"name": label_of(t, c), "y": [number(w[c]) for w in rows]} for c in cols]
        return check({"kind": "line", "x": x, "series": series, "y": series[0]["name"] if len(series) == 1 else "", "xname": "Year"})
    try:
        cols = analyse.pick_period(analyse.year_columns(r), ys, lambda i: max(t.col_years[i])) if len(yearly) > 1 else []
    except LookupError:
        cols = []
    place, wanted = analyse.one_place(r)
    if cols and (r.filters or not r.dims) and not (r.high or r.low):
        lab = re.sub(r"[,\s-]*(19|20)\d\d(-\d+)?\s*$", "", label_of(t, cols[-1]))
        if r.filters:
            key = place if place is not None else next(iter(r.filters))
            rows = {}
            for x in r.rows:
                rows.setdefault(name(x[key]), []).append(x)
            if any(len(v) > 1 for v in rows.values()):
                raise LookupError("several rows per item")
            rows = {k: v[0] for k, v in rows.items()}
        else:
            top = quick.national_row(t)
            if not top:
                raise LookupError("no overall figure")
            rows = {"All India": top}
        if len(rows) > LINES:
            raise LookupError("too many lines")
        return check({"kind": "line", "x": [max(t.col_years[i]) for i in cols], "y": lab, "xname": "Year",
                      "series": [{"name": k, "y": [number(x[i]) for i in cols]} for k, x in rows.items()]})
    note = ""
    if ys and len(yearly) > 1:
        r.cols = [i for i in yearly if set(ys) & quick.years(max(t.col_years[i]))] or r.cols
    if len(r.cols) > 1 and all(t.col_years[i] for i in r.cols) and len({frozenset(t.words[i]) for i in r.cols}) == 1:
        r.cols = [max(r.cols, key=lambda i: max(t.col_years[i]))]
        note = f"This graph shows {max(t.col_years[r.cols[0]])} only."
    col = r.one_measure()
    if place is not None and len(wanted) == 1 and not r.dims:  # one bar says little: show the place among the others
        analyse.without_place(r)
        mark = {name(v) for v in wanted}
    else:
        mark = set()
    dim, vals = analyse.by_item(r, col)
    # Aurangabad is listed as "Aurangabad (Bihar)" and "Aurangabad (Maharashtra)".
    mark = {name(k) for k in vals if any(name(k) == m or name(k).startswith(m + " (") for m in mark)}
    if place is not None and len(wanted) == 1 and not r.dims[:1] == [dim]:
        raise LookupError("not the place asked for")
    order = sorted(vals.items(), key=lambda v: v[1], reverse=not r.low)
    size = min(r.n if r.n > 1 else BARS, 40)
    shown = order[:size]
    if len(order) > size:
        note += f" Showing the {'lowest' if r.low else 'highest'} {size} of {len(order)}."
        extra = [o for o in order[size:] if name(o[0]) in mark]
        shown += extra
        note = note[:-1] + "".join(f", plus {name(k)}" for k, _ in extra) + "."
    return check({"kind": "bar", "x": [name(k) for k, _ in shown], "y": label_of(t, col), "xname": label_of(t, dim),
                  "series": [{"name": label_of(t, col), "y": [number(v) for _, v in shown]}], "mark": sorted(mark), "note": note})


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def check(c):
    if len(c["x"]) > POINTS or sum(v is not None for v in c["series"][0]["y"]) < 2:
        raise LookupError("not enough to draw")
    return c


def finish(r, c, kind):
    t, notes = r.t, [c.pop("note", "")]
    ys = [v for v in c["series"][0]["y"] if v is not None]
    if kind in ("bar", "column") and c["kind"] == "line" and len(c["x"]) <= 25 and len(c["series"]) == 1 and min(ys) < 0.7 * max(ys):
        c["kind"] = "bar"
    elif kind in ("bar", "column") and c["kind"] == "line":
        notes.append("I drew this as a line, because bars would hide the small differences between years." if len(c["series"]) == 1 and
                     min(ys) >= 0.7 * max(ys) else "I drew this as a line, which fits this many points better than bars.")
    elif kind in ("pie", "donut", "scatter", "area") or (kind == "line" and c["kind"] == "bar"):
        notes.append(f"I drew this as {'bars' if c['kind'] == 'bar' else 'a line'}, which fits this data better than a {kind} chart.")
    if not {"district", "city", "market"} & set(quick.words(c["xname"])) and not t.nonsum(r.cols[0], NOT_SUMMED) and c["kind"] == "bar" and c["xname"] != "Year" and len(r.rows) > len(set(x[r.dims[0]] for x in r.rows) if r.dims else r.rows):
        notes.append("Rows with the same name were added up.")
    what = c["y"] or t.d["title"]
    who = quick.where(r)[2:] if c["kind"] == "line" and len(c["series"]) == 1 else ""
    span = f", {c['x'][0]} to {c['x'][-1]}" if c["xname"] == "Year" else f" by {c['xname']}"
    c["title"] = f"{what}{': ' + who if who else ''}{span}"
    if getattr(r, "missed", None):
        notes.append(f"I could not match this in the data, so the graph leaves it out: {', '.join(r.missed)}.")
    r.note = "Union territories are left out." if "Union territories" in r.note else ""
    c["title"] = c["title"].replace(", ANNUAL", " (annual)")
    c["y"] = c["y"].replace(", ANNUAL", " (annual)")
    return quick.finish(block(c) + ("\n\n" + " ".join(n for n in notes if n) if any(notes) else ""), r), [t.d]


def block(c):
    return "```chart\n" + json.dumps(c, ensure_ascii=False) + "\n```"


def without_data(text):
    """The model only needs to know that a graph was shown, not its hundreds of points."""
    return re.sub(r"```chart\n(.*?)\n```", lambda m: f"(The app showed a graph here: {json.loads(m[1])['title']})", text, flags=re.S)


def from_answer(last, kind):
    """Draw the table in the previous answer when the question itself does not fit one of ours."""
    m = re.search(r"(?m)^\|.*\|\n\|[-| :]+\|\n((?:\|.*\|\n?)+)", last["content"])
    if not m:
        return None
    rows = [[c.strip(" *") for c in line.strip().strip("|").split("|")] for line in m[0].strip().splitlines()]
    head, rows = rows[0], rows[2:]
    x, cols = [r[0] for r in rows], []
    for i in range(1, len(head)):
        try:
            cols.append((i, [float(re.sub(r"[,₹\s]|\[\d+\]|%$", "", r[i])) for r in rows]))
        except (ValueError, IndexError):
            continue
    if not cols or len(rows) < 2 or len(set(x)) != len(x):
        return None
    i, y = cols[0]
    time = all(quick.years(v) for v in x)
    c = {"kind": "line" if time and kind != "bar" else "bar", "x": x[:POINTS if time else 40], "y": head[i], "xname": head[0] or "Item",
         "series": [{"name": head[i], "y": y[:POINTS if time else 40]}], "title": f"{head[i]} by {head[0] or 'item'}"}
    ds = [d for s in last.get("sources") or [] for d in [t.d for t in quick.tables()] if d["title"] == s.get("title")][:1]
    tail = f"\n\nDrawn from the table in the previous answer.{' Source: ' + ds[0]['title'] + ' [1]' if ds else ''}"
    return block(c) + tail, ds


def from_table(t, kind, ys):
    """Draw the main figures of a table."""
    q = {"words": quick.words(t.d["title"]), "years": set(), "high": False, "low": False, "sum": False, "mean": False, "national": False, "n": 1}
    try:
        r = quick.Reading(t, q, True)
        return finish(r, build(r, kind, ys), kind)
    except LookupError:
        return None
