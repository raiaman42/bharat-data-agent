"""The public daily summaries hold no question."""
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import misses  # noqa: E402
from loop import summary  # noqa: E402


class T(unittest.TestCase):
    def test_one_file_a_day_in_india_without_any_question(self):
        late = datetime(2027, 1, 5, 20, 0, tzinfo=timezone.utc).timestamp()  # 1:30 the next day in India
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, BHARAT_PRIVATE=d):
            misses.merge([{"question": f"secret topic {i}", "reasons": r, "first": late, "last": late, "source": "site"}
                          for i, r in enumerate((["refused"], ["refused", "slow"], ["| <b>secret reason</b>"]))])
            misses.close(misses.key_of("secret topic 0", "site"), "fixed", "secret note")
            out = Path(d) / "out"
            out.mkdir()
            (out / "2027-01-05.md").write_text("an earlier day")
            rows = summary.load([Path(d) / "misses.db"])
            self.assertEqual(summary.write(rows, {date(2027, 1, 6): "Rivers."}, out), ["2027-01-06.md"])
            text = (out / "2027-01-06.md").read_text("utf-8")
            self.assertEqual(summary.write(rows, None, out), [])  # nothing new, and the description is kept
            self.assertEqual((out / "2027-01-05.md").read_text(), "an earlier day")
        for x in ("6 January 2027", "| 3 | 1 | 2 | 0 |", "| Refused | 2 |", "| Other | 1 |", "about:** Rivers.", "public site: 3."):
            self.assertIn(x, text)
        self.assertNotIn("secret", text)


if __name__ == "__main__":
    unittest.main()
