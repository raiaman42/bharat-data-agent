"""The public day-wise summary holds counts only."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import misses  # noqa: E402
from loop import summary  # noqa: E402


class T(unittest.TestCase):
    def test_counts_by_day_in_india_without_any_question(self):
        late = datetime(2027, 1, 5, 20, 0, tzinfo=timezone.utc).timestamp()  # 1:30 the next day in India
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, BHARAT_PRIVATE=d):
            misses.merge([{"question": f"secret topic {i}", "reasons": r, "first": late, "last": late, "source": "site"}
                          for i, r in enumerate((["refused"], ["refused", "slow"], ["| <b>secret reason</b>"]))])
            misses.close(misses.key_of("secret topic 0", "site"), "fixed", "batch 9")
            rows = summary.load([Path(d) / "misses.db"])
        old = f"top\n{summary.START}\n| 5 Jan 2027 | 9 | 9 | 0 | 0 | slow 9 |\n| 6 Jan 2027 | 1 | 0 | 1 | 0 | slow 1 |\n{summary.END}\nend"
        new = summary.write(old, rows)
        self.assertIn("| 6 Jan 2027 | 3 | 1 | 2 | 0 | refused 2, other 1, slow 1 |\n| 5 Jan 2027 | 9 |", new)
        self.assertNotIn("secret", new)
        self.assertTrue(new.startswith("top\n") and new.endswith("\nend"))
        self.assertEqual(summary.write(new, rows), new)

    def test_readme_has_a_place_for_it(self):
        text = summary.README.read_text("utf-8")
        self.assertLess(text.index(summary.START), text.index(summary.END))
        self.assertEqual(json.dumps(text).count("failed questions: start"), 1)


if __name__ == "__main__":
    unittest.main()
