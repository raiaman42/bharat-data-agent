"""The larger set of datasets, and the ones a visitor loads with their own key. All figures here are made up."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import build_library  # noqa: E402
from app import config, library, public, quick  # noqa: E402

STATES = ["Bihar", "Goa", "Kerala", "Punjab"]


def made(n, title, label, start=10, names=STATES, key="State", **more):
    rid = f"{n:08d}-0000-4000-8000-000000000000"
    fields = [["document_id", "document_id"], ["k", key], ["v", label]]
    rows = [{"document_id": i, "k": s, "v": start + 5 * i} for i, s in enumerate(names)]
    return library.make(rid, title, "Rajya Sabha", fields, rows, more.get("total", len(rows)), fetched="2026-01-01 00:00 UTC")


SETS = [made(1, "State-wise Production of Honey during 2023-24 (in reply to Unstarred Question on 5 May, 2024)", "Honey Production (Tonnes)"),
        made(2, "State-wise Number of Burglaries of Women registered during 2022", "Burglaries of Women"),
        made(3, "Year-wise Production of Lac from 2020-21 to 2022-23", "Lac Production (Tonnes)", names=["2020-21", "2021-22", "2022-23"], key="Year"),
        made(4, "State-wise Number of Lighthouses as on 31.03.2024", "Lighthouses", total=90)]
SETS += [library.make("00000005-0000-4000-8000-000000000000", "State-wise Details of Kite Licences during the year 2023", "Rajya Sabha",
                      [["s", "State"], ["a", "Permits Awarded during the Year"], ["b", "Licences Cancelled after Appeal during the Year"]],
                      [{"s": s, "a": 7 + i, "b": i} for i, s in enumerate(STATES)], 4, fetched="2026-01-01 00:00 UTC")]


class Library(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        file = Path(cls.dir.name) / "library.db"
        library.build(SETS, file)
        cls.path = mock.patch.object(library, "path", lambda: file)
        cls.path.start()
        cls.old_db, config.DB = config.DB, ROOT / "data" / "rag.db"
        for f in (library.count, library.table, public.standalone, public.closest, public.starters):
            f.cache_clear()
        quick._cache.clear()
        cls.web = public.Server(("127.0.0.1", 0), public.Handler)
        cls.url = f"http://127.0.0.1:{cls.web.server_port}"
        threading.Thread(target=cls.web.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.web.shutdown()
        cls.web.server_close()
        cls.path.stop()
        config.DB = cls.old_db
        for f in (library.count, library.table, public.standalone, public.closest, public.starters):
            f.cache_clear()
        quick._cache.clear()
        cls.dir.cleanup()

    def setUp(self):
        public.one, public.everyone, public.uploads = public.Limit(1000), public.Limit(5000), public.Limit(1000)
        public.own = library.Own()
        p = mock.patch.object(public, "note_miss", lambda *a, **k: None)
        p.start()
        self.addCleanup(p.stop)

    def post(self, path, body):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode(), {"X-App": "1"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def test_titles_are_cleaned(self):
        self.assertEqual(SETS[0]["title"], "State-wise Production of Honey during 2023-24")
        self.assertEqual(library.clean_title("Toilets (Rural) (From: Ministry of X (Y))"), "Toilets (Rural)")

    def test_answers_from_the_library(self):
        md, src, ok = public.answer("Which state has the highest honey production?")
        self.assertTrue(ok)
        self.assertIn("**Punjab**", md)
        self.assertIn("**25**", md)
        self.assertEqual(src[0]["title"], SETS[0]["title"])
        self.assertIn("**15**", public.answer("honey production in Goa")[0])
        self.assertIn("```chart", public.answer("plot lac production by year")[0])
        self.assertIn("Only 4 of this dataset's 90 rows", public.answer("Which state has the most lighthouses?")[0])

    def test_a_narrower_column_is_not_the_answer(self):
        md, src, ok = public.answer("kite licences in Goa")
        self.assertFalse(ok)
        self.assertIn("can't answer that exactly", md)
        for row in ("| Permits Awarded during the Year | 8 |", "| Licences Cancelled after Appeal during the Year | 1 |"):
            self.assertIn(row, md)
        self.assertEqual([x["title"] for x in src], [SETS[4]["title"]])
        self.assertNotIn("| Permits", public.answer("ratio of kite licences in Goa")[0])

    def test_the_download_slows_down_when_connections_drop(self):
        p = build_library.Pace(gap=2.0)
        p.dropped()
        p.dropped()  # the same drop, seen by a second request
        self.assertEqual((round(p.gap, 2), p.rests), (2.3, 1))
        for _ in range(60):
            p.good()
        self.assertLess(p.gap, 2.3)

    def test_no_table_for_who(self):
        self.assertEqual(public.answer("who has the kite licences in Goa")[1:], ([], False))

    def test_sums_are_not_states(self):
        rid = "00000009-0000-4000-8000-000000000000"
        rows = [{"s": s, "v": v} for s, v in (("Bihar", 4), ("Goa", 5), ("Total State(s)", 9), ("Puducherry", 1), ("Total UT(s)", 1), ("India", 10))]
        d = library.make(rid, "State-wise Number of Kites", "", [["s", "State/UT"], ["v", "Kites"]], rows, 6)
        self.assertEqual([r[0] for r in d["data"][0]], ["Bihar", "Goa", "Puducherry"])
        self.assertEqual((d["rows"], d["totals"]), (6, 3))
        self.assertEqual(library.again(json.loads(json.dumps(d)))["totals"], 3)
        d = library.make(rid, "Country-wise Number of Kites", "", [["s", "Nation"], ["v", "Kites"]], [{"s": "India", "v": 1}, {"s": "Nepal", "v": 2}], 2)
        self.assertEqual(len(d["data"][0]), 2)

    def test_a_close_title_says_what_it_adds(self):
        with mock.patch.object(library, "unasked", lambda name, ws: {"honey"}):
            self.assertIn("title also says: honey", public.answer("Which state has the highest honey production?")[0])

    def test_a_row_without_a_name_is_never_the_highest(self):
        rid = "00000010-0000-4000-8000-000000000000"
        rows = [{"s": s, "v": v} for s, v in (("Bihar", 4), ("Goa", 5), (None, 9))]
        d = library.make(rid, "State-wise Number of Kites", "", [["s", "State/UT"], ["v", "Kites"]], rows, 3)
        self.assertEqual(([r[0] for r in d["data"][0]], d["totals"]), (["Bihar", "Goa"], 1))
        d = library.make(rid, "State-wise Number of Kites", "", [["s", "State/UT"], ["v", "Kites"]], [*rows, {"s": None, "v": 3}], 4)
        self.assertIsNone(library.exact("Which state has the most kites?", [{"role": "user", "content": ""}], [quick.Table(d)]))

    def test_a_short_list_of_states_is_said(self):
        self.assertIn("lists only 4 states", public.answer("Which state has the highest honey production?")[0])
        self.assertNotIn("lists only", public.answer("honey production in Goa")[0])

    def test_a_year_column_holds_years(self):
        t = quick.Table(SETS[4])
        self.assertEqual((t.year, len(t.measures)), (None, 2))

    def test_one_group_never_stands_for_everyone(self):
        md, src, ok = public.answer("How many burglaries in Goa?")
        self.assertEqual((ok, src), (False, []))
        self.assertIn(SETS[1]["title"], md)
        self.assertTrue(public.answer("How many burglaries of women in Goa?")[2])

    def test_a_place_the_table_lacks(self):
        self.assertFalse(public.answer("Which state has the highest lac production?")[2])

    def test_main_tables_still_come_first(self):
        for q in public.starters():
            md, src, ok = public.answer(q)
            self.assertTrue(ok)
            self.assertNotIn(src[0]["title"], {d["title"] for d in SETS})
        self.assertIn("**Uttar Pradesh**", public.answer("Which state had the most jail inmates in 2017?")[0])

    def test_plot_this_after_a_library_answer(self):
        q = "Which state has the highest honey production?"
        md, src, _ = public.answer(q)
        said = public.history([{"role": "user", "content": q}, {"role": "assistant", "content": md, "sources": src}])
        md, src, _ = public.answer("plot this data", said)
        self.assertIn("```chart", md)
        self.assertEqual(src[0]["title"], SETS[0]["title"])

    def test_show_and_search(self):
        md, src, ok = public.answer("Show the data: " + SETS[2]["title"])
        self.assertTrue(ok)
        self.assertIn("| 2021-22 | 15 |", md)
        self.assertEqual(library.search("honey"), [SETS[0]["title"]])
        self.assertEqual(library.search("zzz"), [])
        with urllib.request.urlopen(self.url + "/api/library?q=lac%20production") as r:
            self.assertEqual(json.load(r)["titles"][0], SETS[2]["title"])

    def test_own_dataset(self):
        a, b, rid = "a" * 32, "b" * 32, "12345678-1234-4234-8234-123456789abc"
        send = {"me": a, "id": rid, "title": "State-wise Number of Zebras", "org": "X", "total": 3, "fields": [["s", "State"], ["n", "Zebras"]],
                "records": [{"s": "Goa", "n": 4}, {"s": "Bihar", "n": "7"}, {"s": "Kerala", "n": None}]}
        self.assertEqual(self.post("/api/own", send)[0], 200)
        ask = {"message": "How many zebras in Bihar?"}
        self.assertIn("**7**", self.post("/api/chat", {**ask, "me": a, "own": [rid]})[1])
        self.assertNotIn("**7**", self.post("/api/chat", ask)[1])
        code, raw = self.post("/api/chat", {**ask, "me": b, "own": [rid]})  # another visitor does not get it
        self.assertEqual((code, json.loads(raw)["reload"]), (409, [rid]))
        for bad in ({"me": "x"}, {"id": "../x"}, {"title": ""}, {"fields": [["a"]]}, {"records": [1]}, {"records": []}, {"total": "3"}, {"fields": None}):
            self.assertEqual(self.post("/api/own", {**send, **bad})[0], 400, bad)
        self.assertEqual(self.post("/api/chat", {**ask, "own": [rid]})[0], 400)
        self.assertEqual(self.post("/api/chat", {**ask, "me": a, "own": "x"})[0], 200)

    def test_own_datasets_make_room(self):
        o = library.Own(space=100, each=2)
        for i, d in enumerate(SETS[:3]):
            o.add("a", d, 30)
        ids = [d["id"] for d in SETS]
        self.assertEqual(o.get("a", ids[:3])[1], [ids[0]])
        o.add("b", SETS[3], 60)
        self.assertEqual(len(o.sets), 2)

    def test_the_key_goes_only_to_data_gov_in(self):
        page = public.PAGE.decode()
        self.assertIn("connect-src 'self' https://api.data.gov.in;", public.CSP)
        self.assertEqual(page.count("https://api.data.gov.in;"), 1)
        self.assertEqual(page.count('mine.key()'), 3)
        self.assertNotIn("https://api.data.gov.in;", (ROOT / "app/static/index.html").read_text("utf-8"))

    def test_choosing_datasets(self):
        f = [["document_id", "double"], ["state", "keyword"], ["n", "double"]]
        r = [{"id": str(i), "title": t, "created": "1", "field": f} for i, t in enumerate((
            "State-wise Production of Honey during 2021-22", "State-wise Production of Honey during 2023-24", "Year-wise Production of Honey in Kerala from 2020 to 2024",
            "Item-wise report for Pune", "Statement showing analysis of Questions asked", "State-wise Names of Sanctioned Schemes"))]
        r[5]["field"] = f[:2]
        self.assertEqual([x["id"] for x in build_library.pick(r)], ["1"])

    def test_a_site_without_a_library(self):
        with mock.patch.object(library, "path", lambda: Path(self.dir.name) / "none.db"):
            library.count.cache_clear()
            try:
                self.assertEqual((library.count(), library.find("honey"), library.search("honey")), (0, ([], []), []))
                self.assertFalse(public.answer("honey production in Goa")[2])
            finally:
                library.count.cache_clear()


if __name__ == "__main__":
    unittest.main()
