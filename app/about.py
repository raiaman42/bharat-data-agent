"""Questions about the app and its data: what is loaded, which places it covers, and what the app can do.

These used to go to the model, which took minutes and sometimes said the app could not do things that it can.
"""
import os
import re

from . import analyse, quick
from .quick import words

PLACES = {"city": "city", "cities": "city", "town": "city", "towns": "city", "district": "district", "districts": "district",
          "state": "state", "states": "state", "village": "village", "villages": "village", "ministry": "ministry",
          "ministries": "ministry", "market": "market", "markets": "market", "bank": "bank", "banks": "bank"}
P = "|".join(PLACES)
SKILL = re.compile(r"^(so |and |but |ok |please )*((can|could|will) you|are you able to|do you (know how to|have the ability to)|"
                   r"what (will|would|does) it take (for you )?to|is it possible (for you )?to|how (can|do) (you|i get you to))\s+(also |actually |even )?"
                   r"(run|execute|running|executing)( and (run|execute))?( (a|any|some|the|my|your|python|shell|bash))*\s+"
                   r"(scripts?|commands?|code|programs?)( (for|by) (me|you|us|yourself))?( (here|on (my|this|the) (computer|machine|mac|laptop|system)))?\W*$", re.I)
LISTING = re.compile(r"^(so |and |ok |please )*((what|which) (all )?(the )?(kinds? of |types? of )?(data|datasets?|tables?|information|topics?)( sets?)?( all)? (do you have|you have|you have got|have you|are (there|loaded|available|present)|is (there|loaded|available|present)|"
                     r"have you got|can you (use|access|answer from))|(what|which questions) can (i|we) ask( you)?|(list|show)( me)?( all)?( the| your)? (available |loaded )?(datasets|tables|data ?sets))"
                     r"( (here|in this app|about|from))?\W*$", re.I)
PRESENT = re.compile(r"\b(is|are|do|does|have|has|got|any|available|present|exists?|there|contain|include)\b", re.I)
BY_PLACE = re.compile(rf"\b({P})(?:[- ]?(?:wise|wide|level)|(?= (?:data|figures|details|information|breakdown|names)\b))|\b(?:by|per|each|every|for) ({P})\b", re.I)
WHICH = re.compile(rf"\b(?:which|what|name(?: the)?)(?: (?:indian|the))? ({P})\b|\b(?<=hottest |coldest |warmest |coolest )({P})\b", re.I)
FILLER = set("""is are do does have has got any available present exist exists there contain contains include includes the a an data figures
details information info breakdown level wise wide by per each every for in of on to you we i it this that also too and or can get see
dataset datasets table tables app here names name please or not present""".split())


def public():
    return os.environ.get("BHARAT_PUBLIC") == "1"


def answer(text, messages=()):
    """Returns (markdown, [datasets]) or None when the message is about something else."""
    if len(text) > 200 or text.lstrip().startswith("/") or text.count("?") > 1:
        return None
    if SKILL.match(text.strip()):
        return skill(), []
    if LISTING.match(text.strip()):
        return listing()
    return overview(text) or coverage(text, messages) or missing(text)


def skill():
    graphs = "For a graph you don't need a script: say *plot* and name the data, such as `plot the mean temperature of India by year`."
    if public():
        return "Not on this public site: here I answer from the datasets and draw graphs. " + graphs
    return ("Yes. I can write and run scripts and commands in the workspace folder on this computer. I show you each command first and run "
            "it only after you allow it. Tell me what it should do, for example `Write a Python script that prints the 5 largest files in "
            "the workspace, and run it`.\n\n" + graphs)


def has(t, place):
    """The text columns of this table that hold this kind of place."""
    want = {"state": {"state", "uts"}}.get(place, {place})
    return [i for i in t.text if t.words[i] & want]


def short(t):
    """The title without the ministry in brackets at its end."""
    return re.sub(r"\s*\(From ?:.*$", "", re.sub(r"\s+", " ", t.d["title"])).strip()


def listing():
    from . import library  # it reads this module too
    ts = quick.tables()
    if not ts:
        return "No datasets are loaded yet. Add one in the Datasets tab.", []
    lines = []
    for t in ts:
        d, span = t.d, t.span()
        rows = f"{d['rows']:,} rows" if d["rows"] >= d["total"] else f"{d['rows']:,} of {d['total']:,} rows"
        lines.append(f"- {short(t)} ({rows}" + (f", {span})" if span and not quick.years(short(t)) else ")"))
    if public() and library.count():
        return (f"This site has {len(ts) + library.count():,} datasets from data.gov.in. Search their titles in **Datasets**, or name your subject here. "
                "The main ones:\n\n" + "\n".join(lines) + "\n\nAsk for a ranking, a total, a comparison, a trend or a graph from any of them."), []
    return (f"{len(ts)} datasets from data.gov.in are loaded:\n\n" + "\n".join(lines) + "\n\nAsk for a ranking, a total, a comparison, a trend or a "
            "graph from any of them."), []


def by_place(place):
    return [t for t in quick.tables() if has(t, place)]


def places_line(ts, place):
    """Which datasets do have this kind of place. Returns (text, datasets), numbered from 1."""
    if not ts:
        return f"None of the loaded datasets has figures by {place}.", []
    lines = []
    for n, t in enumerate(ts, 1):
        part = f", {t.d['rows']:,} of {t.d['total']:,} rows loaded" if t.d["rows"] < t.d["total"] else ""
        lines.append(f"- {short(t)}{part} [{n}]")
    return "\n".join(lines), [t.d for t in ts]


def last_table(messages):
    for m in reversed(list(messages)):
        if m.get("role") == "assistant" and m.get("sources"):
            titles = {s.get("title") for s in m["sources"]}
            hits = [t for t in quick.tables() if t.d["title"] in titles]
            return hits[0] if len(hits) == 1 else None
    return None


def coverage(text, messages):
    """Is there data by city, district or state?"""
    hit = BY_PLACE.search(text)
    if not hit or not PRESENT.search(text):
        return None
    place = PLACES[(hit[1] or hit[2]).lower()]
    rest = [w for w in re.findall(r"[a-z]+", BY_PLACE.sub(" ", text).lower()) if w not in FILLER]
    have = by_place(place)
    if rest:  # "is there city-wise temperature data"
        t = subject(" ".join(rest))
        if not t:
            return None
        cols = has(t, place)
        if cols:
            return f"Yes. **{short(t)}** has figures by {place} [1].", [t.d]
        return no_place(t, place, have)
    if not have:
        return f"The loaded data has no figures by {place}.", []
    body, ds = places_line(have, place)
    before = last_table(messages)
    note = f"\n\nThe data behind the previous answer, {short(before)}, is not split by {place}." if before and not has(before, place) else ""
    return f"Yes, {'this dataset has' if len(have) == 1 else 'these datasets have'} figures by {place}:\n\n{body}{note}", ds


def subject(text):
    try:
        return analyse.reading(text, high=False, low=False, sum=False).t
    except LookupError:
        ws = set(words(text)) - quick.STOP
        fits = [t for t in quick.tables() if ws and ws <= t.title | set().union(*t.words.values())] if ws - quick.GENERIC else []
        return fits[0] if len(fits) == 1 else None


def no_place(t, place, have):
    """The figures exist, but not for this kind of place."""
    kinds = [quick.label_of(t, i) for i in t.text]
    split = f"It is split by {', '.join(kinds)}." if kinds else "It gives one figure for the whole country" + (" per year." if t.year is not None else ".")
    n = len(have)
    body = f"The loaded data has no such figures by {place}. The closest is **{short(t)}** [1]. {split}"
    span = t.span()
    if span and t.year is not None:
        body += f" It covers {span}."
    if n > 3:
        return body + f"\n\n{n} other datasets do have figures by {place}. To see them, ask `is there {place}-wise data`.", [t.d]
    if n:
        other = "\n".join(f"- {short(x)} [{i}]" for i, x in enumerate(have, 2))
        body += f"\n\nDatasets that do have figures by {place}:\n\n{other}"
    return body, [t.d] + [x.d for x in have]


def missing(text):
    """A question such as "which city is hottest" about a table that has no cities. Without this it could be answered with a year."""
    hit = WHICH.search(text)
    if not hit or re.search(r"\b(why|how|explain)\b", text, re.I) or analyse.AGENT.search(text):
        return None
    place = PLACES[(hit[1] or hit[2]).lower()]
    rest = re.sub(r"\b(is|are|was|were|has|have|had|the|a|an|across|ever|recorded|all|over|now|today|currently|right)\b", " ", WHICH.sub(" ", text), flags=re.I)
    try:
        t = analyse.reading(quick.plain(rest)).t
    except LookupError:
        return None
    return None if has(t, place) else no_place(t, place, by_place(place))


def overview(text):
    """What does <dataset> show? The question must name the dataset by most of its title."""
    ask = re.search(r"^\W*(what (does|do|is in|can)|tell me about|describe|summari[sz]e|explain|give (me )?an? (overview|summary) of|show me what)\b", text, re.I)
    if not ask:
        return None
    asked = set(words(text)) - quick.STOP
    fits = []
    for t in quick.tables():
        if t.year is not None:  # a time series is better described by its trend
            continue
        title = t.title - quick.STOP
        extra = asked - title - {"show", "doe", "tell", "mean", "average", "about", "describe", "explain", "summary", "summarise", "summarize", "overview", "contain",
                                 "say", "cover", "include", "data"}
        ys = quick.years(text)
        if len(title) >= 3 and not extra and len(asked & title) >= 0.75 * len(title) and ys <= quick.years(short(t)):
            fits.append(t)
    if len(fits) != 1:
        return None
    t = fits[0]
    kinds = [quick.label_of(t, i) for i in t.text]
    cols = [quick.label_of(t, i) for i in t.measures]
    out = [f"**{short(t)}** has {t.d['rows']:,} rows" + (f", listed by {', '.join(kinds)}" if kinds else "") + " [1]."]
    top = quick.national_row(t)
    if top and any(isinstance(top[i], (int, float)) for i in t.measures):
        shown = [i for i in t.measures if isinstance(top[i], (int, float))][:8]
        yearly = all(t.col_years[i] for i in shown)
        out.append("The totals published with it:\n\n" + quick.table_md(["Year" if yearly else "Figure", "Total"],
                   [[re.sub(r"_", " ", t.labels[i]) if yearly else quick.label_of(t, i), top[i]] for i in shown]))
    else:
        out.append("It gives: " + "; ".join(cols[:8]) + (f"; and {len(cols) - 8} more columns." if len(cols) > 8 else "."))
    unit = next((m[0] for m in [re.search(r"\((?:in )?(rs|₹|lakh|crore|km)[^)]*\)", short(t), re.I)] if m), "")
    if top and not unit and not any(re.search(r"\b(rs|lakh|lacs|crore|km|no|number)\b", x, re.I) for x in map(t.labels.__getitem__, t.measures)) and not re.search(r"\bnumber\b", short(t), re.I):
        out.append("The dataset does not state the unit of these figures.")
    if t.d["rows"] < t.d["total"]:
        out.append(f"Only {t.d['rows']:,} of its {t.d['total']:,} rows are loaded.")
    return "\n\n".join(out), [t.d]
