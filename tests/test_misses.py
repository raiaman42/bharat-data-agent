"""The private list of questions the app failed on."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import agent, misses  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, BHARAT_PRIVATE=self.dir.name)
        self.env.start()
        os.environ.pop("BHARAT_RECORD", None)
        os.environ.pop("BHARAT_QUESTIONS_REPO", None)  # the site's build has the real ones
        os.environ.pop("BHARAT_QUESTIONS_TOKEN", None)

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_reasons(self):
        r = misses.reasons_for
        self.assertEqual(r("I cannot generate or plot graphs directly."), ["refused"])
        self.assertEqual(r("The dataset does not specify the cities."), ["refused"])
        self.assertEqual(r("The loaded data has no figures by village."), ["no data"])
        self.assertEqual(r("**Bihar** has the most [1].", 90), ["slow"])
        self.assertEqual(r("(failed: timed out)"), ["error"])
        self.assertEqual(r("x\n\n**Check these figures:** 512"), ["figures not in the data"])
        self.assertEqual(r("**Uttar Pradesh** has the most [1].", 0.2), [])
        self.assertEqual(r("The data cannot tell. It does not give reasons. *the model wrote only the explanation.*", 35), [])

    def test_repeats_are_counted_and_details_removed(self):
        misses.record("Is there data on rivers? mail a.b@example.com or +91 98765 43210", "refused", "no")
        misses.record("is there data on RIVERS, mail a.b@example.com or +91 98765 43210", ["slow"], "no")
        row, = misses.export()
        self.assertEqual((row["count"], row["reasons"]), (2, ["refused", "slow"]))
        self.assertIn("[email] or [number]", row["question"])
        misses.record("wage from 2014-15 to 2018-19", "slow")
        self.assertIn("wage from 2014-15 to 2018-19", [r["question"] for r in misses.export()])

    def test_never_raises_and_can_be_turned_off(self):
        with mock.patch.object(misses, "connect", side_effect=OSError("disk full")):
            self.assertFalse(misses.record("q", "refused"))
        with mock.patch.dict(os.environ, BHARAT_RECORD="0"):
            self.assertFalse(misses.record("q", "refused"))
        self.assertEqual(misses.export(), [])

    def test_merge_is_repeatable_and_a_failed_fix_reopens(self):
        rows = [{"question": "rivers?", "answer": "no", "reasons": ["refused"], "source": "site", "count": 3, "first": 1, "last": 2}]
        self.assertEqual((misses.merge(rows), misses.merge(rows)), (1, 0))
        row, = misses.export()
        self.assertEqual((row["count"], row["source"], row["status"]), (3, "site", "open"))
        misses.close(row["key"], "fixed", "batch 1")
        self.assertEqual(misses.export(status="open"), [])
        misses.merge([dict(rows[0], last=9e9)])
        self.assertIn("Failed again", misses.export(status="open")[0]["note"])

    def test_the_app_records_only_failures(self):
        run = mock.Mock(steps=[])
        run.stop.is_set.return_value = False
        agent.note_miss(run, "Which state?", "**Bihar** [1]", 0.1)
        agent.note_miss(run, "/compact", "I cannot do that", 0.1)
        agent.note_miss(run, "/model Which state?", "**Bihar** [1]", 300)
        self.assertEqual(misses.export(), [])
        agent.note_miss(run, "Which river is longest?", "The data does not include rivers.", 0.1)
        self.assertEqual(len(misses.export()), 1)
        run.steps = [{"type": "tool_call", "name": "bash"}]
        agent.note_miss(run, "Run my report", "Done", 300)
        self.assertEqual(len(misses.export()), 1)
        self.assertNotIn("steps", json.dumps(misses.export()))

    def test_the_owner_can_read_and_skip_in_the_browser(self):
        from app.server import Handler
        misses.record("Is there data on rivers?", "refused", "no")
        row, = Handler.get_misses(None, None, {}, {})
        self.assertEqual((row["question"], row["status"]), ("Is there data on rivers?", "open"))
        Handler.post_misses(None, row["key"], {}, {"status": "skipped"})
        self.assertEqual(Handler.get_misses(None, None, {}, {})[0]["status"], "skipped")
        with self.assertRaises(ValueError):
            Handler.post_misses(None, row["key"], {}, {"status": "fixed"})

    def test_copies_go_to_a_private_repository_only(self):
        import base64
        import time
        calls, private = [], True

        def call(store, path, body=None):
            calls.append((path, body))
            return {"content": {"sha": f"s{len(calls)}"}} if body else {"private": private}
        env = {"BHARAT_QUESTIONS_REPO": "me/questions", "BHARAT_QUESTIONS_TOKEN": "t"}
        self.assertFalse(misses.keep_copies())  # off unless both are set

        def ask(text, wanted):
            misses.record(text, "refused", source="site")
            end = time.time() + 5
            while len(calls) < wanted and time.time() < end:
                time.sleep(0.01)
            time.sleep(0.05)
        with mock.patch.dict(os.environ, env), mock.patch.object(misses.Store, "call", call), mock.patch.object(misses, "_waiting", misses.threading.Event()):
            self.assertTrue(misses.keep_copies(pause=0))
            ask("rivers?", 2)
            ask("lakes?", 3)
        self.assertEqual([p.split("/")[1] if p else "" for p, _ in calls], ["", "contents", "contents"])
        self.assertEqual((calls[1][1].get("sha"), calls[2][1]["sha"], calls[1][0]), (None, "s2", calls[2][0]))
        self.assertEqual({r["question"] for r in json.loads(base64.b64decode(calls[2][1]["content"]))}, {"rivers?", "lakes?"})
        calls.clear()
        private = False
        with mock.patch.dict(os.environ, env), mock.patch.object(misses.Store, "call", call), mock.patch.object(misses, "_waiting", misses.threading.Event()), \
                mock.patch("builtins.print") as said:
            misses.keep_copies(pause=0)
            ask("ponds?", 1)
        self.assertEqual(calls, [("", None)])
        self.assertIn("not private", said.call_args[0][0])

    def test_collecting_from_the_public_site(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        seen = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                rows = [{"question": "rivers?", "reasons": ["refused"], "first": 1, "last": 2, "source": "mac", "status": "fixed"}, "junk", {"question": 5}]
                self.send_response(302 if self.path.startswith("/moved") else 200)
                self.send_header("Location", "/stolen")
                self.end_headers()
                self.wfile.write(json.dumps(rows).encode())

            def log_message(self, *a):
                pass
        web = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{web.server_port}"
        with mock.patch.object(misses.config, "kept", return_value={}):
            self.assertEqual(misses.collect(), 0)
        with mock.patch.object(misses.config, "kept", return_value={"site": site, "site_token": "t" * 24}):
            self.assertEqual((misses.collect(), misses.collect()), (1, 0))
        row, = misses.export()
        self.assertEqual((row["source"], row["status"]), ("site", "open"))
        with mock.patch.object(misses.config, "kept", return_value={"site": site + "/moved", "site_token": "t" * 24}):
            with self.assertRaises(OSError):
                misses.collect()
        self.assertNotIn("/stolen", [p for p, _ in seen])
        web.shutdown()
        web.server_close()


if __name__ == "__main__":
    unittest.main()
