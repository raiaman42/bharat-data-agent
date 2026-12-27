"""The public website: what visitors can and cannot do. No model is needed."""
import json
import os
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config, public  # noqa: E402

REAL = ROOT / "data" / "rag.db"


class Public(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_db, config.DB = config.DB, REAL  # other tests point this at a small table
        public.quick._cache.clear()
        public.standalone.cache_clear()
        public.starters.cache_clear()
        cls.web = public.Server(("127.0.0.1", 0), public.Handler)
        cls.url = f"http://127.0.0.1:{cls.web.server_port}"
        threading.Thread(target=cls.web.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.web.shutdown()
        cls.web.server_close()
        config.DB = cls.old_db
        public.quick._cache.clear()

    def setUp(self):
        public.one, public.everyone = public.Limit(1000), public.Limit(5000)
        self.missed = []
        p = mock.patch.object(public, "note_miss", lambda *a, **k: self.missed.append((a, k)))
        p.start()
        self.addCleanup(p.stop)

    def call(self, path, body=None, method=None, **headers):
        head = {"X-App": "1", **{k.replace("_", "-"): v for k, v in headers.items()}}
        data = body if isinstance(body, bytes) else None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data, head, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode(), e.headers

    def ask(self, text, messages=(), **headers):
        code, raw, _ = self.call("/api/chat", {"message": text, "messages": list(messages)}, **headers)
        self.assertEqual(code, 200, raw)
        evs = [json.loads(x[6:]) for x in raw.strip().split("\n\n")]
        self.assertEqual(evs[-1]["type"], "done")
        return "".join(e.get("text", "") for e in evs), next((e["items"] for e in evs if e["type"] == "sources"), [])

    def test_answers_and_sources(self):
        text, src = self.ask("Which state had the most jail inmates in 2017?")
        self.assertIn("Uttar Pradesh", text)
        self.assertTrue(src[0]["url"].startswith("https://"))
        self.assertNotIn("/model", text)
        self.assertEqual(self.missed, [])

    def test_graph_follows_the_visitors_own_chat(self):
        q = "Which state had the most jail inmates in 2017?"
        text, src = self.ask(q)
        chat = [{"role": "user", "content": q}, {"role": "assistant", "content": text, "sources": src}]
        self.assertIn("```chart", self.ask("plot this data on graph", chat)[0])
        self.assertNotIn("```chart", self.ask("plot this data on graph")[0])  # another visitor has no such answer

    def test_unknown_question_is_noted(self):
        text, src = self.ask("who is the prime minister of india")
        self.assertIn("can't answer", text)
        self.assertEqual(src, [])
        self.assertEqual(self.missed[0][0][0], "who is the prime minister of india")

    def test_the_site_keeps_itself_awake_by_day(self):
        hour = lambda h, m=0: ((h - 5.5) * 60 + m) * 60 + 86400 * 20_000  # a time of day in India
        self.assertEqual([public.by_day(hour(h, m)) for h, m in ((5, 1), (12, 0), (24, 59), (25, 1), (4, 59))], [True, True, True, False, False])
        for day, called in ((True, True), (False, False)):
            seen = threading.Event()
            with mock.patch.object(public, "PING", 0.02), mock.patch.object(public, "by_day", lambda now, d=day: d), \
                    mock.patch.dict(public.GET, {"/healthz": lambda h, q: (seen.set(), h.reply({}))}):
                stop = public.stay_awake(self.url)
                self.assertEqual(seen.wait(2 if called else 0.3), called)
                stop.set()

    def test_local_routes_do_not_exist(self):
        for path in ("/api/sessions", "/api/files", "/api/file?path=../config/secrets.json", "/api/memory", "/api/misses",
                     "/data/rag.db", "/../config/settings.json", "/app/public.py"):
            self.assertEqual(self.call(path)[0], 404, path)
        for path in ("/api/approve", "/api/undo", "/api/settings", "/api/datasets", "/api/memory", "/api/stop"):
            self.assertEqual(self.call(path, {})[0], 404, path)
        self.assertEqual(self.call("/api/datasets/x", method="DELETE")[0], 501)

    def test_agent_and_tools_are_never_loaded(self):
        code = "import sys, app.public; print([m for m in ('agent', 'tools', 'mcp', 'server', 'ingest') if 'app.' + m in sys.modules])"
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), "[]")

    def test_bad_requests(self):
        self.assertEqual(self.call("/api/chat", {"message": "x"}, X_App="0")[0], 403)
        self.assertEqual(self.call("/api/chat", b"x" * (public.MAX_BODY + 1))[0], 413)
        self.assertEqual(self.call("/api/chat", b"[" * 100_000)[0], 400)
        self.assertEqual(self.call("/api/chat", {"message": "x" * 501})[0], 400)
        for body in ({}, {"message": None}, {"message": ["a"]}, {"message": " "}):
            self.assertEqual(self.call("/api/chat", body)[0], 400)
        for junk in ("x", [1, None, {"role": "system"}], [{"role": "assistant", "content": {"a": 1}, "sources": [{"n": "1"}, 5]}]):
            self.assertEqual(self.call("/api/chat", {"message": "plot this data", "messages": junk})[0], 200)

    def test_errors_do_not_leak(self):
        with mock.patch.object(public, "answer", side_effect=RuntimeError("secret path")), mock.patch("sys.stderr"):
            code, raw, _ = self.call("/api/chat", {"message": "x"})
        self.assertEqual(code, 500)
        self.assertNotIn("secret", raw)

    def test_rate_limit_is_per_visitor(self):
        public.one = public.Limit(3)
        codes = [self.call("/api/chat", {"message": "x"}, CF_Connecting_IP="1.1.1.1")[0] for _ in range(5)]
        self.assertEqual(codes, [200, 200, 200, 429, 429])
        self.assertEqual(self.call("/api/chat", {"message": "x"}, CF_Connecting_IP="2.2.2.2")[0], 200)

    def test_owner_route_needs_the_token(self):
        store = mock.Mock(export=lambda since: [{"question": "q", "since": since}])
        with mock.patch.object(public, "misses", store):
            for token in ("", "short"):
                with mock.patch.dict(os.environ, BHARAT_OWNER_TOKEN=token):
                    self.assertEqual(self.call("/api/misses", Authorization=f"Bearer {token}")[0], 404)
            with mock.patch.dict(os.environ, BHARAT_OWNER_TOKEN="t" * 32):
                self.assertEqual(self.call("/api/misses", Authorization="Bearer nope")[0], 404)
                self.assertEqual(self.call("/api/misses?since=5", Authorization="Bearer " + "t" * 32)[0], 200)

    def test_feedback(self):
        self.assertEqual(self.call("/api/feedback", {"question": "q", "answer": "a"})[0], 200)
        self.assertEqual(self.missed, [(("q", "marked not helpful"), {"answer": "a"})])

    def test_page_and_headers(self):
        code, html, head = self.call("/")
        self.assertEqual(code, 200)
        self.assertIn('<body class="public">', html)
        self.assertIn("frame-ancestors 'none'", head["Content-Security-Policy"])
        self.assertNotIn("Set-Cookie", head)
        self.assertEqual(self.call("/healthz")[0], 200)

    def test_many_visitors_get_their_own_answers(self):
        jobs = [("Which state had the most jail inmates in 2017?", "Uttar Pradesh"), ("Which was the hottest year in India?", "2010"),
                ("Compare toilets built in Bihar and Kerala", "Kerala")] * 20
        public.standalone.cache_clear()
        with ThreadPoolExecutor(30) as pool:
            for (q, want), (text, _) in zip(jobs, pool.map(lambda j: self.ask(j[0]), jobs)):
                self.assertIn(want, text)


if __name__ == "__main__":
    unittest.main()
