"""Download datasets from the data.gov.in API into the local store."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, store

API = "https://api.data.gov.in/resource/"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _page(rid, key, offset, limit):
    q = urllib.parse.urlencode({"api-key": key, "format": "json", "offset": offset, "limit": limit})
    req = urllib.request.Request(f"{API}{rid}?{q}", headers={
        "Accept": "application/json", "User-Agent": "Mozilla/5.0 (compatible; local-rag-app)"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError(f"data.gov.in refused the request (HTTP {e.code}). Check your API key.")
            err = f"HTTP {e.code}"
        except (OSError, ValueError) as e:
            err = str(e)
        time.sleep(2 ** attempt)
    raise RuntimeError(f"data.gov.in did not answer: {err}")


SITE = "https://www.data.gov.in/"
DROPPED = set("a an as at before but by for from is in into like of off on onto per since than the this that to up via with".split())


def page_url(title):
    """The dataset's page on data.gov.in. The API does not give it, so build it from the title and check it exists."""
    words = [w for w in re.sub(r"[^a-z0-9\s-]", "", title.lower()).replace("-", " ").split() if w not in DROPPED]
    slug = ""
    for w in words:
        if len(slug) + len(w) + 1 > 100:
            break
        slug += ("-" if slug else "") + w
    url = f"{SITE}resource/{slug}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; local-rag-app)"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.geturl() == url and title[:25].lower() in r.read(20000).decode("utf-8", "replace").lower():
                return url
    except (OSError, ValueError):
        pass
    return SITE


def fetch(text, key=None, max_rows=1000, log=lambda s: None):
    """Fetch one resource by UUID (or a string holding one). Returns (title, rows stored)."""
    m = UUID.search(text.lower())
    if not m:
        raise ValueError("That is not a data.gov.in resource ID. It looks like 9ef84268-d588-465a-a308-a864a43d0070.")
    rid, key = m.group(), key or config.api_key()
    if not key:
        raise RuntimeError("Add your free data.gov.in API key first.")
    records, first, total = [], None, 0
    while len(records) < max_rows:
        page = _page(rid, key, len(records), min(500, max_rows - len(records)))
        first = first or page
        got = page.get("records") or []
        total = int(page.get("total") or 0)
        records += got
        log(f"{len(records)}/{min(total, max_rows)} rows")
        if not got or len(records) >= total:
            break
        time.sleep(0.3)
    if not records:
        raise RuntimeError(f"data.gov.in returned no rows: {first.get('message') or first.get('status') or 'empty dataset'}")
    fields = [(f["id"], f.get("name") or f["id"]) for f in first.get("field") or []]
    fields = [f for f in fields if any(f[0] in r for r in records[:50])] or [(k, k) for k in records[0]]
    org = first.get("org") or []
    title = (first.get("title") or rid).strip()
    meta = {"id": rid, "title": title,
            "org": ", ".join(org) if isinstance(org, list) else str(org),
            "description": (first.get("desc") or "").strip()[:600],
            "url": page_url(title), "total": total, "updated": str(first.get("updated_date") or "")}
    store.add_dataset(meta, fields, records)
    return meta["title"], len(records)
