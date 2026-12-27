"""Graphs checked against the tables, including "plot this data" after another answer."""
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("BHARAT_WORKSPACE", tempfile.mkdtemp())
os.environ.setdefault("BHARAT_PORT", "8790")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import agent, config, plot  # noqa: E402

DB = config.ROOT / "data" / "rag.db"
TEMP = "Annual And Seasonal Mean Temperature Of India"


def said(question, answer="It is 1 [1].", title=None):
    return [{"role": "user", "content": question},
            {"role": "assistant", "content": answer, "sources": [{"n": 1, "title": title}] if title else []}]


def draw(text, before=()):
    got = plot.answer(text, [*before, {"role": "user", "content": text}])
    m = got and re.search(r"```chart\n(.*?)\n```", got[0], re.S)
    return json.loads(m[1]) if m else got and got[0]


class T(unittest.TestCase):
    def setUp(self):
        self.db, config.DB = config.DB, DB
        self.sql = sqlite3.connect(DB)

    def tearDown(self):
        self.sql.close()
        config.DB = self.db

    def temperature(self, since=0):
        return [r[0] for r in self.sql.execute('SELECT "ANNUAL" FROM annual_and_seasonal_mean_temperature_of WHERE CAST("YEAR" AS INT)>=? ORDER BY "YEAR"', (since,))]

    def test_direct_requests(self):
        c = draw("plot the temperature by year")
        self.assertEqual((c["kind"], c["series"][0]["y"], c["x"][0], c["x"][-1]), ("line", self.temperature(), "1901", "2012"))
        self.assertEqual(draw("plot temperature since 1950")["series"][0]["y"], self.temperature(1950))
        c = draw("bar chart of toilets built by state")
        rows = self.sql.execute("SELECT state_ut, no_of_ihhls_constructed FROM state_ut_wise_number_of_ihhls_constructe ORDER BY 2 DESC LIMIT 15").fetchall()
        self.assertEqual((c["kind"], list(zip(c["x"], c["series"][0]["y"]))), ("bar", rows))
        c = draw("plot murder convicts in Bihar and Kerala")
        for s in c["series"]:
            row = self.sql.execute("SELECT murder_2014, murder_2015, murder_2016 FROM state_ut_wise_convicts_confined_in_major WHERE state_ut=?", (s["name"],)).fetchone()
            self.assertEqual(s["y"], list(row))
        self.assertEqual(len(draw("graph of top 5 states by jail occupancy rate")["x"]), 5)

    def test_plot_this_data(self):
        """The chat Aman reported: the graph request came after an answer about the temperature table."""
        chat = said("which city is hottest across India", "The table has no cities [1].", TEMP)
        self.assertEqual(draw("plot this data on graph", chat)["series"][0]["y"], self.temperature())
        self.assertEqual(draw("write the scipt run it and draw", chat)["series"][0]["y"], self.temperature())
        chat += said("plot this data on graph", "I cannot plot graphs.") + said("what will it take to execute scripts for you", "Nothing.")
        self.assertEqual(draw("plot this data on graph", chat)["series"][0]["y"], self.temperature())
        self.assertEqual(draw("now plot it since 1990", chat)["series"][0]["y"], self.temperature(1990))

    def test_plots_a_table_in_the_answer(self):
        c = draw("plot this", said("steel by plant", "| Plant | Steel (t) |\n|---|---|\n| A | 1,200 |\n| B | **900** |\n"))
        self.assertEqual((c["x"], c["series"][0]["y"]), (["A", "B"], [1200, 900]))

    def test_says_what_the_graph_leaves_out(self):
        def text(q, before=()):
            return plot.answer(q, [*before, {"role": "user", "content": q}])[0]
        self.assertIn("not the change over time", text("plot the growth in murder convicts by state"))
        self.assertIn("not shares", text("plot share of toilets by state"))
        self.assertIn("shows 2016 only", text("plot murder convicts by state in 2014 and 2016"))
        self.assertIn("not limited to the range", text("plot this", said("Which states had more than 10000 jail inmates?", title="State/UT-wise Capacity, Inmate Population and Occupancy Rate of Jails as on 31st December, 2017")))
        self.assertNotIn("added up", text("plot service units by district"))
        self.assertEqual(draw("plot service units in Aurangabad")["mark"], ["AURANGABAD (BIHAR)", "AURANGABAD (MAHARASHTRA)"])

    def test_years_the_data_does_not_have(self):
        wage = "Average Mahatma Gandhi National Rural Employment Guarantee Act (MGNREGA) wages from 2014-15 to 2018-19 (From : Ministry of Rural Development)"
        table = "| Year | Wage |\n|---|---|\n| 2014-15 | 143.92 |\n| 2015-16 | 154.08 |\n"
        self.assertIn("could not tell which figures", draw("plot it for 2012", said("How did the MGNREGA wage grow?", table + "[1]", wage)))

    def test_does_not_guess(self):
        for q in ("plot GDP of India", "plot jail inmates in London", "plot this data on graph"):
            with self.subTest(q):
                self.assertIn("could not tell which figures", draw(q))
        for q in ("hello", "Which state has the most jail inmates?", "write a python script to plot temperature", "/model plot temperature", "what is a bar chart?", "don't plot temperature"):
            with self.subTest(q):
                self.assertIsNone(draw(q))

    def test_history_leaves_out_the_points(self):
        run = mock.Mock(sources=[])
        run.session.messages = [{"role": "user", "content": "plot the temperature by year"}]
        run.cite.return_value = 1
        out = agent.instant(run, "plot the temperature by year")
        self.assertIn("```chart", out)
        self.assertLess(len(plot.without_data(out)), 600)


if __name__ == "__main__":
    unittest.main()
