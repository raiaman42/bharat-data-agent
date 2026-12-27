"""Installing a version, refusing a bad one, and going back."""
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import update  # noqa: E402
from loop import check  # noqa: E402


def pack(files):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for name, text in files.items():
            m = tarfile.TarInfo("repo-main/" + name)
            m.size = len(text)
            t.addfile(m, io.BytesIO(text.encode()))
    return b.getvalue()


NEW = {"start.py": "new", "app/a.py": "new", "app/added.py": "x", "data/rag.db": "theirs", "config/settings.json": "theirs", "../evil.py": "x"}


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "app-folder"
        for name, text in {"start.py": "old", "app/a.py": "old", "app/gone.py": "old", "data/rag.db": "mine", "config/settings.json": "mine"}.items():
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        p = mock.patch.multiple(update, ROOT=self.root, STATE=self.root / "data/update.json", BACKUPS=self.root / "backups")
        p.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(p.stop)

    def read(self, name):
        p = self.root / name
        return p.read_text() if p.exists() else None

    def test_install_and_undo(self):
        update.install("b" * 40, pack(NEW), tests=lambda d: None)
        self.assertEqual([self.read(x) for x in ("start.py", "app/a.py", "app/added.py", "app/gone.py")], ["new", "new", "x", None])
        self.assertEqual([self.read(x) for x in ("data/rag.db", "config/settings.json")], ["mine", "mine"])
        self.assertFalse((self.root.parent / "evil.py").exists())
        update.undo()
        self.assertEqual([self.read(x) for x in ("start.py", "app/a.py", "app/added.py", "app/gone.py")], ["old", "old", None, "old"])
        with mock.patch.object(update, "newest", return_value="b" * 40):
            self.assertFalse(update.automatic())  # a version that was taken back stays away

    def test_failing_version_changes_nothing(self):
        with mock.patch.object(update, "newest", return_value="c" * 40), mock.patch.object(update, "get", return_value=pack(NEW)):
            with self.assertRaisesRegex(RuntimeError, "failed its tests"):  # its start.py is not even Python
                update.automatic()
            self.assertEqual(self.read("app/a.py"), "old")
            self.assertFalse(update.automatic())  # and it is not tried again every hour

    def test_own_changes_are_not_overwritten(self):
        update.install("b" * 40, pack(NEW), tests=lambda d: None)
        (self.root / "app/a.py").write_text("my change")
        with self.assertRaisesRegex(RuntimeError, "app/a.py"):
            update.install("d" * 40, pack(NEW), tests=lambda d: None)
        self.assertEqual(self.read("app/a.py"), "my change")

    def test_goes_back_when_a_version_does_not_start(self):
        with mock.patch.object(update, "newest", return_value="e" * 40), mock.patch.object(update, "get", return_value=pack(NEW)), \
                mock.patch.object(update, "run_tests"):
            real = update.install
            with mock.patch.object(update, "install", lambda sha: real(sha, tests=lambda d: None)):
                self.assertTrue(update.automatic())
        self.assertEqual([update.check_start(), update.check_start(), update.check_start()], [False, False, True])
        self.assertEqual(self.read("app/a.py"), "old")
        self.assertFalse(update.check_start())

    def test_a_new_summary_does_not_restart_the_app(self):
        real = update.install
        for sha, files, restart in (("1" * 40, NEW, True), ("2" * 40, {**NEW, "README.md": "summary"}, False)):
            with mock.patch.object(update, "newest", return_value=sha), \
                    mock.patch.object(update, "install", lambda s, f=files: real(s, pack(f), tests=lambda d: None)):
                self.assertEqual(update.automatic(), restart)
        self.assertEqual(self.read("README.md"), "summary")

    def test_a_version_that_starts_is_kept(self):
        update.save(trial=1)
        update.check_start()
        update.works()
        self.assertEqual(json.loads(self.read("data/update.json"))["trial"], 0)

    def test_recorded_questions_are_kept_out_of_the_repository(self):
        asked = ["Where can I park my red bicycle?", "wage growth"]
        self.assertEqual(check.leaked(asked, '("where can i park my red bicycle", 1)'), asked[:1])
        self.assertEqual(check.leaked(asked, "wage growth and parking a bicycle"), [])
        self.assertTrue(check.BLOCKED.search("data/misses.db") and check.BLOCKED.search("config/secrets.json"))
        self.assertFalse(check.BLOCKED.search("app/misses.py"))


if __name__ == "__main__":
    unittest.main()
