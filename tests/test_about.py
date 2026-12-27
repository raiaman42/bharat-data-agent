"""Questions about the app and what its data covers. They once went to the model, or were answered with the wrong thing."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("BHARAT_WORKSPACE", tempfile.mkdtemp())
os.environ.setdefault("BHARAT_PORT", "8790")
os.environ.setdefault("BHARAT_RECORD", "0")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import about, agent, analyse, config, quick  # noqa: E402

DB = config.ROOT / "data" / "rag.db"
RIGHT = [
    ("Which town is the warmest?", ["no such figures by city", "one figure for the whole country per year", "1901 to 2012", "Air Quality"]),
    ("What is the coldest district in India?", ["no such figures by district", "Mean Temperature"]),
    ("Which state is the hottest?", ["no such figures by state", "9 other datasets"]),  # was answered with a year
    ("Which state has the highest MGNREGA wage?", ["no such figures by state", "wages"]),
    ("Which district has the most jail inmates?", ["no such figures by district", "Category, State/UT"]),
    ("Do you have any city level data?", ["Yes, this dataset has", "Air Quality", "300 of 3,892 rows"]),
    ("Is there district-wise data on toilets?", ["no such figures by district", "IHHLs"]),
    ("Do you have state level jail data?", ["Yes.", "Occupancy Rate of Jails"]),
    ("Is there village level data?", ["no figures by village"]),
    ("Which datasets are available?", ["13 datasets", "Occupancy Rate of Jails"]),
    ("Can you execute python scripts for me?", ["Yes. I can write and run scripts", "only after you allow it", "say *plot*"]),
    ("What would it take to run commands on my computer?", ["Yes. I can write and run scripts"]),
    ("Tell me about the allocations for the welfare of children", ["144 rows", "80,439.58", "85,712.56", "does not state the unit"]),
]
LEAVE = """Can you run report.py
Can you run the tests in the workspace and fix what fails?
Which city has the highest PM2.5?
Which market has the highest onion price?
Which state had the most jail inmates in 2017?
Which was the hottest year in India?
Why does UP have so many jail inmates?
Do you have population data?
Tell me about Bihar
Explain the temperature trend
hello""".splitlines()


class T(unittest.TestCase):
    def setUp(self):
        self.db, config.DB = config.DB, DB
        local = mock.patch.dict("os.environ", BHARAT_PUBLIC="")  # the public site's build runs these tests with it on
        local.start()
        self.addCleanup(local.stop)

    def tearDown(self):
        config.DB = self.db

    def test_right_answers(self):
        for q, wanted in RIGHT:
            with self.subTest(q):
                got = about.answer(q)
                self.assertIsNotNone(got)
                for w in wanted:
                    self.assertIn(w, got[0])

    def test_leaves_the_rest(self):
        for q in LEAVE:
            with self.subTest(q):
                self.assertIsNone(about.answer(q))

    def test_does_not_take_questions_others_answer(self):
        from tests import test_analyse, test_quick
        for q in [x[0] for x in test_quick.RIGHT + test_analyse.RIGHT] + quick.EXAMPLES:
            with self.subTest(q):
                self.assertIsNone(about.answer(q))

    def test_previous_answer_is_considered(self):
        before = [{"role": "assistant", "content": "x [1]", "sources": [{"n": 1, "title": "Annual And Seasonal Mean Temperature Of India"}]}]
        self.assertIn("previous answer, Annual And Seasonal Mean Temperature Of India, is not split by city",
                      about.answer("is city data available", before)[0])

    def test_public_site_does_not_offer_commands(self):
        with mock.patch.dict("os.environ", BHARAT_PUBLIC="1"):
            self.assertIn("Not on this public site", about.answer("Can you run scripts?")[0])

    def test_a_wrong_claim_about_commands_is_checked(self):
        for x in ("I cannot execute scripts here.", "I am unable to run commands.", "I can't directly plot graphs."):
            self.assertTrue(agent.CLAIMS_NOT.search(x), x)
        self.assertFalse(agent.CLAIMS_NOT.search("I cannot find that figure in the data."))


if __name__ == "__main__":
    unittest.main()
