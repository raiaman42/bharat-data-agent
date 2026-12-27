"""The public website: python -m app.public

Anyone may visit, so this is not the local server with a wider address. It has its own short list of routes and never
imports the agent, its tools or the model. Visitors can ask questions and read the datasets. Nothing here writes a
file, runs a command, or keeps a chat: each visitor's chats stay in their own browser. Questions the site could not
answer are recorded, without anything about who asked, so that they can be fixed.
"""
import base64
import functools
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import urllib.parse
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import analyse, config, plot, quick, store

try:  # both are optional here
    from . import about
except ImportError:
    about = None
try:
    from . import misses
except ImportError:
    misses = None

MAX_BODY = 120_000
MAX_QUESTION = 500
HISTORY = 6        # earlier messages the browser may send along, so that "plot this data" works
PER_MINUTE = 30    # questions from one address
ALL_PER_MINUTE = 600
WAIT = 15          # seconds a question may queue before the visitor is told the site is busy
MAX_CONNECTIONS = 200

SORRY = ("I can't answer that from the data here. This site reads its answers straight from its tables of Indian government "
         "data, so it needs a question that matches one of them. Open **Datasets** to see what there is, or try:\n\n")
NO_CAUSE = "\n\nThese figures show what happened. They do not say why."

PAGE = (config.ROOT / "app" / "static" / "index.html").read_text("utf-8").replace("<body>", '<body class="public">', 1).encode()
_script = re.findall(rb"<script>(.*?)</script>", PAGE, re.S)
CSP = ("default-src 'none'; connect-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'; script-src " + " ".join(
           f"'sha256-{base64.b64encode(hashlib.sha256(s).digest()).decode()}'" for s in _script))

_work = threading.Semaphore(2)
_connections = threading.BoundedSemaphore(MAX_CONNECTIONS)


class Limit:
    """At most n uses a minute for each key. Lives in memory only."""

    def __init__(self, n, keys=5000):
        self.n, self.keys, self.seen, self.lock = n, keys, OrderedDict(), threading.Lock()

    def ok(self, key):
        minute = int(time.time() // 60)
        with self.lock:
            then, used = self.seen.pop(key, (minute, 0))
            used = used + 1 if then == minute else 1
            self.seen[key] = (minute, used)
            while len(self.seen) > self.keys:
                self.seen.popitem(last=False)
            return used <= self.n


one, everyone = Limit(PER_MINUTE), Limit(ALL_PER_MINUTE)


class Refused(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def history(raw):
    """The browser's copy of the chat. It comes from outside, so keep only what the graphs need, in the right shape."""
    out = []
    for m in (raw if isinstance(raw, list) else [])[-HISTORY:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        srcs = [{"n": s["n"], "title": s["title"][:300]} for s in (m.get("sources") if isinstance(m.get("sources"), list) else [])[:5]
                if isinstance(s, dict) and isinstance(s.get("n"), int) and isinstance(s.get("title"), str)]
        out.append({"role": m["role"], "content": str(m.get("content") or "")[:20_000], "sources": srcs})
    return out


@functools.lru_cache(maxsize=500)
def standalone(text):
    """(markdown, datasets) for a question that needs no earlier message, or None. The data never changes while the site runs."""
    hit = quick.answer(text)
    hit = (hit[0], [hit[1]]) if hit else analyse.answer(text)
    if not hit:
        hit = analyse.brief(text)
        if hit:
            hit = ("**Closest figures in the data**\n\n" + hit[0] + NO_CAUSE, hit[1])
    return hit


def answer(text, earlier=()):
    """Returns (markdown, [sources], answered)."""
    messages = [*earlier, {"role": "user", "content": text}]
    hit = plot.answer(text, messages) or (about and about.answer(text, messages)) or standalone(text)
    if not hit:
        return SORRY + "\n".join(f"- {q}" for q in starters()), [], False
    body, ds = hit
    return body, [{"n": i, "title": d["title"], "url": d["url"], "snippet": f"Read directly from table {d['table_name']}"}
                  for i, d in enumerate(ds, 1)], True


@functools.lru_cache(maxsize=1)
def starters():
    return quick.examples()


def note_miss(*args, **kw):
    if misses:
        misses.record(*args, source="site", **kw)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "bharat-data-agent", ""
    timeout = 20  # drops clients that send their request very slowly

    def handle(self):
        if not _connections.acquire(blocking=False):
            return
        try:
            super().handle()
        finally:
            _connections.release()

    def log_message(self, *a):  # the request line and address of visitors are not logged
        pass

    def visitor(self):
        # Cloudflare, in front of Render, sets the first header itself; the last hop adds to the end of the second.
        return (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
                or self.client_address[0])

    def reply(self, body, code=200, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
                     ("Strict-Transport-Security", "max-age=31536000"), ("Content-Security-Policy", CSP)):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def run(self, routes):
        try:
            u = urllib.parse.urlsplit(self.path)
            fn = routes.get(u.path)
            body = self.body() if self.command == "POST" else dict(urllib.parse.parse_qsl(u.query))
            if not fn:
                raise Refused(404, "Not found")
            fn(self, body)
        except Refused as e:
            self.reply({"error": str(e)}, e.code)
        except OSError:  # the visitor went away
            self.close_connection = True
        except Exception as e:  # details go to the owner's log, not to the visitor
            print(f"Error in {self.command} {urllib.parse.urlsplit(self.path).path[:80]!r}: {e!r}", file=sys.stderr, flush=True)
            self.reply({"error": "Something went wrong with that question. Try wording it differently."}, 500)

    def body(self):
        size = self.headers.get("Content-Length") or ""
        if not size.isdecimal() or int(size) > MAX_BODY:
            self.close_connection = True
            # Closing with unread data can cut the connection before the visitor sees the reason, so read a little of it away.
            left = min(int(size), 10 * MAX_BODY) if size.isdecimal() else 0
            while left > 0 and (got := self.rfile.read(min(left, 65536))):
                left -= len(got)
            raise Refused(413, "That message is too large.")
        raw = self.rfile.read(int(size))
        if self.headers.get("X-App") != "1":  # other sites cannot send this header from a visitor's browser
            raise Refused(403, "Forbidden")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            raise Refused(400, "That request was not valid.")
        return body

    def limit(self):
        if not one.ok(self.visitor()):
            raise Refused(429, "That is a lot of questions in one minute. Please wait a little.")
        if not everyone.ok("all"):
            raise Refused(503, "The site is busy. Please try again in a minute.")

    def do_GET(self):
        self.run(GET)

    do_HEAD = do_GET

    def do_POST(self):
        self.run(POST)

    def page(self, q):
        self.reply(PAGE, kind="text/html")

    def health(self, q):
        self.reply({"ok": True, "datasets": len(store.datasets()), "version": os.environ.get("RENDER_GIT_COMMIT", "")[:7]})

    def status(self, q):
        keys = ("id", "title", "org", "rows", "total", "url", "fetched_at")
        self.reply({"ready": True, "public": True, "examples": starters(), "commands": [],
                    "datasets": [{k: d[k] for k in keys} for d in store.datasets()]})

    def chat(self, body):
        self.limit()
        text = body.get("message").strip() if isinstance(body.get("message"), str) else ""
        if not text:
            raise Refused(400, "The message is empty.")
        if len(text) > MAX_QUESTION:
            raise Refused(400, f"Please keep a question under {MAX_QUESTION} characters.")
        if not _work.acquire(timeout=WAIT):
            raise Refused(503, "The site is busy. Please try again in a minute.")
        try:
            md, sources, answered = answer(text, history(body.get("messages")))
        finally:
            _work.release()
        if not answered:
            note_miss(text, "no answer on the site")
        elif misses and misses.reasons_for(md):  # for example, the data has no figures by city
            note_miss(text, misses.reasons_for(md), answer=md)
        events = [{"type": "sources", "items": sources}] if sources else []
        events += [{"type": "token", "agent": "main", "text": md}, {"type": "done"}]
        self.reply("".join(f"data: {json.dumps(e)}\n\n" for e in events).encode(), kind="text/event-stream")

    def feedback(self, body):
        self.limit()
        q, a = body.get("question"), body.get("answer")
        if not isinstance(q, str) or not q.strip():
            raise Refused(400, "The question is missing.")
        note_miss(q.strip()[:MAX_QUESTION], "marked not helpful", answer=a[:4000] if isinstance(a, str) else "")
        self.reply({"ok": True})

    def read_misses(self, q):
        """For the owner only. Without a long BHARAT_OWNER_TOKEN the route does not exist."""
        want, got = os.environ.get("BHARAT_OWNER_TOKEN", ""), self.headers.get("Authorization", "")
        if not misses or len(want) < 24 or not hmac.compare_digest(got.encode(), f"Bearer {want}".encode()):
            raise Refused(404, "Not found")
        since = q.get("since", "0")
        self.reply(misses.export(since=float(since) if re.fullmatch(r"\d{1,12}(\.\d{1,6})?", since) else 0))


GET = {"/": Handler.page, "/healthz": Handler.health, "/api/status": Handler.status, "/api/misses": Handler.read_misses}
POST = {"/api/chat": Handler.chat, "/api/feedback": Handler.feedback}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def main():
    os.environ["BHARAT_PUBLIC"] = "1"
    port = int(os.environ.get("PORT", "8080"))
    fixed = store.datasets()  # nothing changes the data while the site runs
    store.datasets = lambda: fixed
    starters()  # reads every table once, before the first visitor
    if misses:
        kept = misses.keep_copies()
        print("Failed questions are copied to the private repository" if kept else "Failed questions stay on this server only", flush=True)
    print(f"Public site on port {port}, {len(fixed)} datasets", flush=True)
    Server(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
