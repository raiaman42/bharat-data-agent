"""Analytical answers scored against figures worked out here with separate SQL, plus questions they must refuse."""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# This file loads first, so it must keep the tests away from a running app and its files.
os.environ["BHARAT_WORKSPACE"] = tempfile.mkdtemp()
os.environ["BHARAT_PORT"] = "8790"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import agent, analyse, config, quick  # noqa: E402

DB = config.ROOT / "data" / "rag.db"
JAIL = "state_ut_wise_capacity_inmate_populatio"
CRIME = "state_ut_wise_convicts_confined_in_major"
WATER = "state_ut_wise_expenditure_made_on_water"
MSME = "district_wise_total_msme_registered_manu"
ROADS = "state_ut_wise_length_of_pmgsy_roads_by_t"
TOILET = "state_ut_wise_number_of_ihhls_constructe"
# (question, SQL giving one row, how each value must appear in the answer)
RIGHT = [
    ("How did the MGNREGA wage grow?", "SELECT 143.92, 179.12, 179.12-143.92, 100*(179.12/143.92-1)", ["{:.2f}", "{:.2f}", "+{:.1f}", "+{:.2f}%"]),
    ("How did murder convicts change in Bihar?", f"SELECT murder_2014, murder_2016, murder_2016-murder_2014 FROM {CRIME} WHERE state_ut='Bihar'", ["{:,}", "{:,}", "**+{:,}**"]),
    ("Which state saw the largest decline in rape convicts?", f"SELECT state_ut, rape_2016-rape_2014 FROM {CRIME} WHERE category='State' ORDER BY 2 LIMIT 1", ["**{}** had", "**{:,}**"]),
    ("Which state had the biggest increase in MGNREGA water expenditure?", f"SELECT state_ut, c_2019_20-c_2016_17 FROM {WATER} ORDER BY 2 DESC LIMIT 1", ["**{}** had", "**+{:,.2f}**"]),
    ("Which state had the biggest percentage growth in murder convicts?", f"SELECT state_ut, 100.0*murder_2016/murder_2014-100 FROM {CRIME} WHERE category='State' AND murder_2014>0 ORDER BY 2 DESC LIMIT 1", ["**{}** had", "+{:.0f}%"]),
    ("Which state had the smallest increase in murder convicts?", f"SELECT state_ut, murder_2016-murder_2014 FROM {CRIME} WHERE category='State' AND murder_2016>murder_2014 ORDER BY 2 LIMIT 1", ["**{}** had the smallest rise", "**+{:,}**"]),
    ("How many districts have more than 50000 service units?", f"SELECT count(*) FROM {MSME} WHERE totalserviceunit>50000", ["**{} of 709"]),
    ("What share of unsurfaced roads are in Bihar?", f"SELECT 100.0*max(CASE WHEN name_of_state_ut_col_2='Bihar' THEN unsurfaced_col_7 END)/sum(unsurfaced_col_7) FROM {ROADS}", ["**{:.1f}%**"]),
    ("Which states had more than 10000 jail inmates?", f"SELECT count(*) FROM {JAIL} WHERE inmate_population_total>10000", ["**{} of 36"]),
    ("How many states have jail occupancy rate over 100%?", f"SELECT count(*) FROM {JAIL} WHERE occupancy_rate_in_total>100", ["**{} of 36"]),
    ("States with less than 1 lakh toilets built", f"SELECT count(*) FROM {TOILET} WHERE no_of_ihhls_constructed<100000", ["**{} of 33"]),
    ("states with between 5000 and 10000 jail inmates", f"SELECT count(*) FROM {JAIL} WHERE inmate_population_total BETWEEN 5000 AND 10000", ["**{} of 36"]),
    ("states below average toilets built", f"SELECT count(*) FROM {TOILET} WHERE no_of_ihhls_constructed<(SELECT avg(no_of_ihhls_constructed) FROM {TOILET})", ["**{} of 33"]),
    ("Which states are above the average jail occupancy rate?", f"SELECT count(*), 115.1 FROM {JAIL} WHERE occupancy_rate_in_total>115.1", ["**{} of 36", "published all-India figure of {}"]),
    ("What is the second highest state for jail inmates?", f"SELECT state_ut, inmate_population_total FROM {JAIL} WHERE category='State' ORDER BY 2 DESC LIMIT 1 OFFSET 1", ["**{}** has", "**{:,}**"]),
    ("Which state has the third lowest jail occupancy rate?", f"SELECT state_ut, occupancy_rate_in_total FROM {JAIL} WHERE category='State' ORDER BY 2 LIMIT 1 OFFSET 2", ["**{}** has", "**{}**"]),
    ("Where does Kerala rank in jail inmates?", f"SELECT 1+count(*) FROM {JAIL} WHERE inmate_population_total>(SELECT inmate_population_total FROM {JAIL} WHERE state_ut='Kerala')", ["number **{} of 36**"]),
    ("What share of jail inmates are in Uttar Pradesh?", f"SELECT 100.0*max(inmate_population_total)/sum(inmate_population_total) FROM {JAIL}", ["**{:.1f}%**"]),
    ("What percentage of jail inmates are women?", f"SELECT 100.0*sum(inmate_population_female)/sum(inmate_population_total) FROM {JAIL}", ["**{:.1f}%**"]),
    ("Which state has the highest percentage of female jail inmates?", f"SELECT state_ut, 100.0*inmate_population_female/inmate_population_total FROM {JAIL} WHERE category='State' ORDER BY 2 DESC LIMIT 1", ["**{}** has", "**{:.1f}%**"]),
    ("How many more jail inmates does UP have than Bihar?", f"SELECT a.inmate_population_total-b.inmate_population_total FROM {JAIL} a, {JAIL} b WHERE a.state_ut='Uttar Pradesh' AND b.state_ut='Bihar'", ["higher by **{:,}**"]),
    ("Difference between Bihar and Kerala in toilets built", f"SELECT a.no_of_ihhls_constructed-b.no_of_ihhls_constructed FROM {TOILET} a, {TOILET} b WHERE a.state_ut='Bihar' AND b.state_ut='Kerala'", ["higher by **{:,}**"]),
    ("Which state had the most jail inmates in 2017 and what was the occupancy rate there?", f"SELECT state_ut, occupancy_rate_in_total FROM {JAIL} ORDER BY inmate_population_total DESC LIMIT 1", ["**{}** has", "was **{:.0f}**"]),
    ("Which state has the most jail inmates and which has the least?", f"SELECT state_ut FROM {JAIL} WHERE category='State' ORDER BY inmate_population_total LIMIT 1", ["**{}** has the lowest"]),
]
LEAVE = """How did the GDP grow?
How did jail inmates change?
Which states had more than 10000 schools?
What share of people in Bihar are in jail?
growth in population
relationship between literacy and jail inmates
How has the temperature changed in the last 10 years?
How did the MGNREGA wage grow from 2010 to 2015?
What will the MGNREGA wage increase to in 2030?
Which states did not have more than 10000 jail inmates?
Use two sub-agents to compare jail inmates and toilets in Bihar
Save the jail inmates trend to a file
second highest state
What share of roads in Bihar are unsurfaced?
What percentage of unsurfaced roads in Bihar?
Difference between Aurangabad and Pune in service units
hello""".splitlines()
NO_BRIEF = """Explain quantum physics
Why is the sky blue?
Explain the GDP of India
Why is jail occupancy high in London?
Why is it so high?
Explain that in simple words
write a script to explain jail inmates
hello""".splitlines()


class T(unittest.TestCase):
    def setUp(self):
        self.db, config.DB = config.DB, DB
        self.sql = sqlite3.connect(DB)

    def tearDown(self):
        self.sql.close()
        config.DB = self.db

    def test_right_answers(self):
        for q, sql, shown in RIGHT:
            with self.subTest(q):
                got = analyse.answer(q)
                self.assertIsNotNone(got)
                row = self.sql.execute(sql).fetchone()
                self.assertEqual(len(shown), len(row))
                for form, v in zip(shown, row):
                    self.assertIn(form.format(v), got[0])

    def test_two_years_are_not_read_as_one(self):
        self.assertIsNone(quick.answer("Which state had the most murder convicts in 2014 and which had the most in 2016?"))

    def test_wages_in_the_table(self):
        got = quick.answer("What was the average MGNREGA wage in each year?")[0]
        self.assertIn("143.92", got)
        self.assertIn("179.12", got)

    def test_long_series(self):
        rows = [r[0] for r in self.sql.execute('SELECT "ANNUAL" FROM annual_and_seasonal_mean_temperature_of ORDER BY "YEAR"')] \
            if self.sql.execute("SELECT 1 FROM sqlite_master WHERE name='annual_and_seasonal_mean_temperature_of'").fetchone() else None
        got = analyse.answer("What is the trend in India's mean temperature?")[0]
        self.assertNotIn("%", got)  # a percentage of a temperature means nothing
        if rows:
            self.assertIn(f"{sum(rows[:10]) / 10:.2f} and the last 10 averaged {sum(rows[-10:]) / 10:.2f}", got)

    def test_link_between_two_datasets(self):
        body, ds = analyse.answer("Is there a relationship between toilets built and jail inmates?")
        self.assertEqual(len(ds), 2)
        self.assertIn("not whether one causes the other", body)
        a = dict(self.sql.execute(f"SELECT state_ut, no_of_ihhls_constructed FROM {TOILET}"))
        b = dict(self.sql.execute(f"SELECT state_ut, inmate_population_total FROM {JAIL}"))
        both = sorted(set(a) & set(b))
        self.assertGreater(len(both), 28)
        ra, rb = ({k: i for i, k in enumerate(sorted(both, key=m.get))} for m in (a, b))
        n = len(both)
        rho = 1 - 6 * sum((ra[k] - rb[k]) ** 2 for k in both) / (n * (n * n - 1))
        self.assertAlmostEqual(rho, float(analyse.re.search(r"rank correlation \*\*(-?[\d.]+)", body)[1]), delta=0.03)

    def test_leaves_the_rest(self):
        for q in LEAVE:
            with self.subTest(q):
                self.assertIsNone(analyse.answer(q))

    def test_open_questions(self):
        for q in ("Why does UP have so many jail inmates?", "Explain jail overcrowding in India", "Which state performs best on toilets?"):
            with self.subTest(q):
                self.assertIsNone(quick.answer(q) or analyse.answer(q))
                self.assertIsNotNone(analyse.brief(q))
        self.assertIn("**Kerala**", analyse.brief("Why are jails in Kerala overcrowded?")[0])
        for q in NO_BRIEF:
            with self.subTest(q):
                self.assertIsNone(analyse.brief(q))

    def explain(self, reply):
        run = mock.Mock(sources=[])
        run.cite.return_value = 1
        with mock.patch.object(agent.llm, "chat", return_value={"content": reply}) as chat:
            out = agent.instant(run, "Why does UP have so many jail inmates?")
        self.assertEqual(chat.call_count, 1)
        self.assertLess(sum(len(m["content"]) for m in chat.call_args[0][0]), 1800)  # the model reads little, so it answers soon
        first = run.emit.call_args_list[0]
        self.assertIn("96,383", first.kwargs["text"])  # figures are on screen before the model starts
        return out

    def test_explanation_is_checked(self):
        self.assertNotIn("left out", self.explain("It has 96,383 inmates [1]. The data cannot tell why."))
        out = self.explain("It is first. It has 54,321 inmates [1].")
        self.assertIn("It is first.", out)
        self.assertIn("left out", out)
        self.assertNotIn("54,321", out)
        long = "This data cannot tell why; it only shows 96,383 inmates, exceeding capacity by {} inmates [1]."
        self.assertIn("37,983", self.explain(long.format("37,983")))  # 96,383 - 58,400, both shown
        out = self.explain(long.format("47,983"))
        self.assertIn("This data cannot tell why.", out)
        self.assertNotIn("47,983", out)
        self.assertIn("does not give reasons", self.explain("It has 54,321 inmates [1]."))
        self.assertTrue("It is first [1].\n" in self.explain("It is first [1]. The data cannot"))


if __name__ == "__main__":
    unittest.main()
