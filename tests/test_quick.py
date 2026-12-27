"""Instant answers scored against figures taken from the tables, plus questions they must leave to the model."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, quick  # noqa: E402

DB = config.ROOT / "data" / "rag.db"
RIGHT = [
    ("Which state had the most jail inmates in 2017?", ["**Uttar Pradesh**", "**96,383**", "as of 31st December, 2017."]),
    ("Which union territory has the most jail inmates?", ["**Delhi**", "**15,161**"]),
    ("Which state had the lowest jail occupancy rate?", ["**Nagaland**", "**28.9**", "Union territories are left out"]),
    ("top 5 states by jail occupancy rate", ["**Uttar Pradesh**", "**165**"]),
    ("How many female inmates in Maharashtra?", ["**1,481**"]),
    ("How many women prisoners were there in 2017?", ["**18,873**"]),
    ("Which state built the most household toilets (IHHLs)?", ["**Uttar Pradesh**", "**19,168,197**"]),
    ("How many toilets were built in India?", ["**96,848,153**"]),
    ("Compare toilets built in Bihar and Kerala", ["11,199,505", "226,604"]),
    ("What was the average MGNREGA wage in each year?", ["covers 2014-15 to 2018-19 only", "143.92", "154.08", "161.65", "169.44", "179.12"]),
    ("What was the average MGNREGA wage in 2016-17?", ["**161.65**"]),
    ("Which state had the most rape convicts?", ["**Uttar Pradesh**", "**1,952**", "uses the latest, 2016"]),
    ("Which district in Bihar has the most manufacturing units?", ["**PATNA**", "**23,233**"]),
    ("Which district has the most service units?", ["**MAHARASHTRA, PUNE**", "**181,860**"]),
    ("Which state has the most service units?", ["**MAHARASHTRA**", "**1,362,132**", "added up", "last updated on data.gov.in on 2022-04-01"]),
    ("What was the mean temperature of India in 2005?", ["**24.58**"]),
    ("Which was the hottest year in India?", ["**1995**", "**25.29**", "covers 1901 to 2012 only"]),
    ("Which state spent the most on water works under MGNREGA?", ["**Tamil Nadu**", "**284,033.18**"]),
    ("MGNREGA water expenditure in Rajasthan in 2018-19", ["**205,798.49**"]),
    ("Which state has the longest PMGSY roads?", ["**Madhya Pradesh**", "**80,337**"]),
    ("unsurfaced roads in Bihar", ["**11,676**"]),
    ("How many zero balance accounts in public sector banks?", ["**48,592,852**", "as of 24-Feb-2016."]),
    ("Which state has the most locations monitored for heavy metals?", ["**Gujarat**", "**82**"]),
    ("Which city has the highest PM2.5?", ["Jawaharlal Nehru Stadium", "**370**", "Only 300 of"]),
    ("onion price", ["8 rows match", "fetched on"]),
]
LEAVE = """Which state had the most jail inmates in 2017 and what was the occupancy rate there?
How many jail inmates were there in 2015?
MGNREGA wage in 2016
What is the population of Bihar?
How many jails are in Bihar?
How many murders in Bihar in 2016?
Is Bihar the highest in jail inmates?
Which country has the most inmates?
Which states had more than 10000 inmates?
What is the second highest state for inmates?
How did the wage grow?
Why does UP have so many inmates?
Tell me about Bihar
GDP of India
What is the literacy rate in Bihar?
What was the rate in Bihar?
temperature in Delhi in 2005
temperature in 2050
jail inmates in Pradesh
average occupancy rate of jails
toilets built in Bihar in 2019
Budget allocation for child welfare in 2021-22
states without jail inmates
Save the jail inmates by state to a file
Use two sub-agents to find jail inmates
hello""".splitlines()


class T(unittest.TestCase):
    def setUp(self):
        self.db, config.DB = config.DB, DB

    def tearDown(self):
        config.DB = self.db

    def test_right_answers(self):
        for q, wanted in RIGHT:
            with self.subTest(q):
                got = quick.answer(q)
                self.assertIsNotNone(got)
                for w in wanted:
                    self.assertIn(w, got[0])

    def test_districts_with_the_same_name_stay_apart(self):
        got = quick.answer("top 99 districts by service units")[0]
        self.assertIn("| MAHARASHTRA | AURANGABAD |", got)
        self.assertNotIn("| AURANGABAD | ", got.replace("| MAHARASHTRA | AURANGABAD |", "").replace("| BIHAR | AURANGABAD |", ""))

    def test_examples_are_instant(self):
        self.assertEqual(len(quick.examples()), 4)

    def test_leaves_the_rest_to_the_model(self):
        for q in LEAVE:
            with self.subTest(q):
                self.assertIsNone(quick.answer(q))


if __name__ == "__main__":
    unittest.main()
