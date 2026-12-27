#!/usr/bin/env python3
"""Fill data/library.db with the datasets on data.gov.in that cover the whole country.

    DATA_GOV_IN_API_KEY=... python3 scripts/build_library.py --work /tmp/library --minutes 300

It reads the catalogue, leaves out single states, districts and lists of names, keeps the newest of each series, and
downloads the rest, most useful first. It can be stopped and run again: what is already in --work is not fetched twice.
"""
import argparse
import collections
import gzip
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import library, store  # noqa: E402

CHOSEN = Path(__file__).with_name("library_datasets.json.gz")  # what pick() chose, because reading the catalogue takes long
HOST = "api.data.gov.in"
PAGE, ROWS = 400, 300  # a table with more rows is not a national summary
CATALOGUE = [{"filters[org]": "Rajya Sabha"}] + [{"filters[title]": w} for w in (
    "State", "India", "Production", "Price", "Rainfall", "Temperature", "Export", "Import", "Electricity", "Tourist", "Railway", "GDP", "Index", "Foodgrains")]
PLACES = re.compile(r"\b(andhra pradesh|arunachal|assam|bihar|chhattisgarh|goa|gujarat|haryana|himachal|jharkhand|karnataka|kerala|madhya pradesh|"
                    r"maharashtra|manipur|meghalaya|mizoram|nagaland|odisha|orissa|punjab|rajasthan|sikkim|tamil nadu|telangana|tripura|uttar pradesh|"
                    r"uttarakhand|west bengal|delhi|jammu|kashmir|ladakh|puducherry|lakshadweep|andaman|chandigarh|daman|mumbai|kolkata|chennai|bengaluru|"
                    r"hyderabad|north.?east|bundelkhand|vidarbha|marathwada)\b", re.I)
DROP = re.compile(r"statement showing|attendance|^list of|analysis of questions|recommendation|status of projects|\bblock\b|item-wise report|range-wise|village", re.I)
SPLIT = re.compile(r"^(the )?(state|year|all[- ]india|country|sector|crop|category|month|ministry|scheme|commodity|mineral|product|bank|age|fuel|source|zone|"
                   r"railway|airport|port|city|cities|gender)", re.I)
SUBJECT = re.compile(r"production|price|rainfall|temperature|gdp|export|import|consumption|index|rate", re.I)
USEFUL = re.compile(r"production|price|population|literacy|unemploy|poverty|domestic product|gdp|per capita|inflation|rainfall|temperature|air quality|pollut|crime|"
                    r"murder|accident|suicide|hospital|doctor|mortality|birth|death|vaccin|disease|cancer|malaria|dengue|school|teacher|dropout|enrol|college|"
                    r"student|farmer|crop|wheat|rice|milk|fish|fertili|irrigat|loan|bank|upi|tax|gst|income|export|import|coal|petrol|diesel|lpg|gas|electric|"
                    r"power|solar|wind|train|highway|road|vehicle|airport|passenger|tourist|water|toilet|hous|ration|pension|women|child|employ|job|wage|msme|"
                    r"startup|internet|mobile|telecom|forest|tiger|waste|police|court|passport|aadhaar|insurance|steel|cement|gold|textile|election|flood", re.I)
DULL = re.compile(r"fund|sanction|released|alloca|utili[sz]|expenditure|scheme|project|grant", re.I)
SAME = set("""state states ut uts wise year details detail number of the in on as and from to by for under with total a an at is are during country india
    last three four five date position both name status regarding provided per all""".split())


class Limited(Exception):
    """data.gov.in asked for a pause."""


problems, opened = collections.Counter(), collections.Counter()


local = threading.local()


def ask(address, wait):
    """(status, body) over a connection that stays open, so that thousands of requests don't need thousands of connections."""
    c = getattr(local, "link", None)
    if not c:
        proxy = urllib.parse.urlsplit(urllib.request.getproxies().get("https", ""))
        c = http.client.HTTPSConnection(proxy.hostname or HOST, proxy.port, timeout=wait)
        if proxy.hostname:
            c.set_tunnel(HOST)
    local.link = None  # kept only if this request goes well
    try:
        c.request("GET", address, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; bharat-data-agent)"})
        r = c.getresponse()
        body = r.read()
    except BaseException:
        c.close()
        raise
    if r.will_close:
        c.close()
        opened["closed by the server"] += 1
    else:
        local.link = c
    return r.status, body


def get(route, tries=5, wait=90, **q):
    address = f"/{route}?{urllib.parse.urlencode({'format': 'json', **q})}"
    for attempt in range(tries):
        try:
            status, body = ask(address, wait)
            if status in (401, 403):
                sys.exit(f"data.gov.in refused the key (HTTP {status}).")
            if status == 429:
                raise Limited
            if status == 200:
                return json.loads(body)
            problems[f"HTTP {status}"] += 1
        except (OSError, http.client.HTTPException, ValueError) as e:  # a timeout, a cut connection or broken JSON
            problems[type(e).__name__] += 1
        if attempt + 1 < tries:
            time.sleep(2 ** attempt)
    return {}


def catalogue(work):
    f = work / "catalogue.json"
    if f.exists():
        return json.loads(f.read_text("utf-8"))
    out = {}

    def page(job):
        q, offset = job
        j = get("lists", **q, **{"filters[active]": "1", "filters[source]": "data.gov.in", "sort[created]": "desc", "limit": PAGE, "offset": offset})
        for r in j.get("records") or []:
            out[r["index_name"]] = {"id": r["index_name"], "title": r["title"], "created": str(r.get("created") or ""),
                                    "field": [(x["id"], x.get("type")) for x in r.get("field") or []]}
    jobs = []
    for q in CATALOGUE:
        total = int(get("lists", **q, **{"filters[active]": "1", "filters[source]": "data.gov.in", "limit": 1}).get("total") or 0)
        jobs += [(q, o) for o in range(0, min(total, 40_000 if "filters[org]" in q else 21_000 if q["filters[title]"] in ("State", "India") else 3000), PAGE)]
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(page, jobs))
    f.write_text(json.dumps(list(out.values())), "utf-8")
    return list(out.values())


def series(title):
    """What a title is about, without its years, so that only the newest of a series is kept."""
    t = re.sub(r"\b(19|20)\d\d\b(\s*-\s*\d\d(\d\d)?)?|\b\d+(st|nd|rd|th)?\b|\b(january|february|march|april|may|june|july|august|september|october|november|december)\b|\([^)]*\)", " ", title.lower())
    return " ".join(sorted({re.sub(r"s$", "", w) for w in re.findall(r"[a-z]+", t)} - SAME))


def pick(records):
    best = {}
    for r in records:
        t = library.clean_title(r["title"])
        fields = [f for f in r["field"] if f[0] not in library.SKIP]
        figures = [f for f in fields if f[1] in ("double", "long", "integer", "float") and not re.search(r"^_*(s|sl|sr)_*(no)?_*$|^_*year", f[0], re.I)]
        if DROP.search(t) or PLACES.search(t) or not 20 <= len(t) <= 230 or not figures or not 2 <= len(fields) <= 30 or not (SPLIT.match(t) or SUBJECT.search(t)):
            continue
        k, ys = series(t), [int(y) for y in re.findall(r"\b((?:19|20)\d\d)\b", t)] or [0]
        rank = (max(ys), max(ys) - min(ys), r["created"])
        if len(k.split()) > 1 and (k not in best or rank > best[k][0]):
            best[k] = (rank, {"id": r["id"], "title": t})

    def order(r):
        year = max([int(y) for y in re.findall(r"\b((?:19|20)\d\d)\b", r["title"])] or [2010])
        return -(min(year, 2030) - 2000) - 8 * bool(USEFUL.search(r["title"])) + 5 * bool(DULL.search(r["title"])) + len(r["title"]) / 60
    return sorted((r for _, r in best.values()), key=order)


class Pace:
    """When requests may start. data.gov.in often accepts no connection for some minutes, at any pace, so a drop means
    a short rest before the next try and a slightly slower pace, and a run without one means a slightly faster pace."""
    REST, FASTEST, SLOWEST = 25, 1.0, 4.0

    def __init__(self, gap=2.0):
        self.gap, self.next, self.well, self.rests, self.lock = gap, 0.0, 0, 0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.time()
            start = self.next = max(now, self.next + self.gap)
        time.sleep(start - now)

    def good(self):
        with self.lock:
            self.well += 1
            if self.well % 60 == 0:
                self.gap = max(self.FASTEST, self.gap * 0.93)

    def dropped(self):
        with self.lock:
            if self.next < time.time() + self.REST / 2:  # requests that were under way together count as one drop
                self.gap, self.well, self.rests = min(self.SLOWEST, self.gap * 1.15), 0, self.rests + 1
                self.next = time.time() + self.REST


def download(chosen, work, key, minutes, workers):
    end, pace, lock, seen = time.time() + minutes * 60, Pace(), threading.Lock(), collections.Counter()

    def one(r):
        f = work / "raw" / (r["id"] + ".json")
        if f.exists():
            return
        rows, first, bad = [], None, 0
        while first is None or len(rows) < int(first.get("total") or 0):
            if pace.next > end:  # no request can start in time
                return
            pace.wait()
            try:
                j = get("resource/" + r["id"], 1, 30, **{"api-key": key, "limit": ROWS, "offset": len(rows)})
            except Limited:
                j = {}
            if "records" not in j:
                pace.dropped()
                bad += 1
                if bad == 60:  # half an hour or more without an answer
                    with lock:
                        seen["failed"] += 1
                    return
                continue
            pace.good()
            first = first or j
            rows += j["records"]
            if int(first.get("total") or 0) > ROWS or not j["records"]:
                break
        whole = rows and len(rows) == int(first["total"])
        f.write_text(json.dumps({"org": first.get("org"), "updated": first.get("updated_date"), "field": [(x["id"], x.get("name") or x["id"]) for x in first.get("field") or []],
                                 "records": rows} if whole else {}, ensure_ascii=False), "utf-8")
        with lock:
            seen["kept" if whole else "left out"] += 1
    (work / "raw").mkdir(parents=True, exist_ok=True)

    def report():
        while time.time() < end:
            time.sleep(60)
            print(f"{time.strftime('%H:%M')} {dict(seen)} {dict(problems)} {dict(opened)} gap {pace.gap:.1f} s, {pace.rests} rests", flush=True)
    threading.Thread(target=report, daemon=True).start()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, chosen))
    print(dict(seen), flush=True)


def tables(chosen, work, main):
    for r in chosen:
        f = work / "raw" / (r["id"] + ".json")
        d = json.loads(f.read_text("utf-8")) if f.exists() and r["id"] not in main else None
        if d:
            org = d["org"]
            try:
                yield library.make(r["id"], r["title"], ", ".join(org) if isinstance(org, list) else str(org or ""), d["field"], d["records"], len(d["records"]),
                                   str(d["updated"] or ""))
            except (ValueError, KeyError, TypeError) as e:
                print(f"  left out {r['id']}: {e}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--work", type=Path, required=True, help="folder that keeps what was downloaded")
    p.add_argument("--minutes", type=float, default=60, help="stop downloading after this long")
    p.add_argument("--workers", type=int, default=3, help="requests at the same time")
    p.add_argument("--most", type=int, default=20_000, help="at most this many datasets")
    p.add_argument("--refresh", action="store_true", help="read the catalogue again instead of using the stored choice")
    p.add_argument("--to", type=Path, default=library.path())
    a = p.parse_args()
    key = os.environ.get("DATA_GOV_IN_API_KEY", "").strip()
    if not key:
        sys.exit("Set DATA_GOV_IN_API_KEY to your data.gov.in key. On GitHub, add it as a repository secret with that name.")
    a.work.mkdir(parents=True, exist_ok=True)
    start = time.time()
    try:
        ok = "records" in get("resource/" + next(iter(store.datasets()))["id"], **{"api-key": key, "limit": 100})
    except Limited:
        ok = "limit reached"
    print(f"One request with the key: {ok}, {time.time() - start:.1f} seconds", flush=True)
    if a.refresh or not CHOSEN.exists():
        with gzip.GzipFile(CHOSEN, "wb", mtime=0) as f:
            f.write(json.dumps([[r["id"], r["title"]] for r in pick(catalogue(a.work))], ensure_ascii=False).encode())
    chosen = [{"id": i, "title": t} for i, t in json.loads(gzip.decompress(CHOSEN.read_bytes()))][:a.most]
    print(f"{len(chosen):,} datasets chosen", flush=True)
    download(chosen, a.work, key, a.minutes, a.workers)
    n = library.build(tables(chosen, a.work, {d["id"] for d in store.datasets()}), a.to)
    print(f"{n:,} datasets, {a.to.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
