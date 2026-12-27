"""Questions about a whole table, and what the public site says when it has no figure."""
import os
import unittest
from pathlib import Path
from unittest import mock

from app import about, config, library, misses, public, quick, whole

REAL = Path(__file__).resolve().parent.parent / "data" / "rag.db"


class Whole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_db, config.DB = config.DB, REAL
        quick._cache.clear()
        public.standalone.cache_clear()

    @classmethod
    def tearDownClass(cls):
        config.DB = cls.old_db
        quick._cache.clear()
        public.standalone.cache_clear()

    def table(self, word):
        return next(t for t in quick.tables() if word in t.d["title"])

    def test_every_district_at_once(self):
        md, ds = whole.answer("Show me MSMEs by district")
        t = self.table("MSME")
        top = max((r for r in t.rows if r[4] is not None), key=lambda r: r[4])
        self.assertEqual(ds[0]["title"], t.d["title"])
        self.assertIn(f"| {top[0]} | {top[2]} | {top[4]:,} | {top[5]:,} |", md)
        self.assertIn("Total Service Unit", md)
        for q in ("Show me MSMEs by city", "Show me tailors by district", "MSMEs by district without Gujarat", "MSMEs by district in 2015", "Show me toilets by district"):
            self.assertIsNone(whole.answer(q), q)

    def test_registration_is_registered(self):
        self.assertIsNotNone(whole.answer("list the registrations of MSMEs per district"))

    def test_columns_of_one_kind_are_added_up(self):
        t = self.table("Heavy Metals")
        cols = [i for i, x in enumerate(t.labels) if "Non Complying" in x]
        best = max(t.rows, key=lambda r: sum(r[i] or 0 for i in cols))
        md, ds = whole.answer("Which state has the highest non-compliance for heavy metals?")
        self.assertIn(f"**{best[0]}**", md)
        self.assertIn(f"**{sum(best[i] or 0 for i in cols)}**", md)
        self.assertIn("more than one of them", md)
        self.assertNotIn("has nothing on", md)
        md = whole.answer("Which state has the most non-compliant heavy metals fishing?")[0]
        self.assertTrue(md.startswith('The data has nothing on "fishing"'), md[:80])
        for q in ("Which state has the lowest non-compliance for heavy metals?", "Which state has the most non-compliant heavy metals farms rivers?",
                  "Which district has the most non-compliance for heavy metals?", "Which state has the most heavy metals?"):
            self.assertIsNone(whole.answer(q), q)

    def test_one_metal_is_still_one_column(self):
        self.assertIn("Copper - Non Complying", public.answer("Which state has the most non-complying locations for copper?")[0])

    def test_what_is_there(self):
        for q in ("which datasets you have", "what kind of data do you have?", "What all data do you have"):
            self.assertIsNotNone(about.LISTING.match(q), q)
        for q in ("what data you have on murders in Bihar", "which data is best"):
            self.assertIsNone(about.LISTING.match(q), q)
        with mock.patch.dict(os.environ, {"BHARAT_PUBLIC": "1"}), mock.patch.object(library, "count", lambda: 5000):
            self.assertIn(f"{5000 + len(quick.tables()):,} datasets", about.answer("which datasets you have")[0])

    def test_why(self):
        with mock.patch.object(library, "find", lambda text, limit=8: ([], ["Rain by state"])):
            md, src, ok = public.answer("why is there little rain in my town")
        self.assertTrue(ok)
        self.assertIn("not reasons", md)
        self.assertIn("- Rain by state", md)

    def test_a_lone_symbol_is_not_a_question(self):
        with mock.patch.object(misses, "merge") as merge, mock.patch.dict(os.environ, {"BHARAT_RECORD": "1"}):
            self.assertFalse(misses.record("~ ?", "no answer"))
            merge.assert_not_called()


if __name__ == "__main__":
    unittest.main()
