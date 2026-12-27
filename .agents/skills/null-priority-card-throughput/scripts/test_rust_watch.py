"""Synthetic workloads only. Never use these timings as campaign evidence."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from rust_watch import inspect_wave


def sample(path, after):
    return dict(path=path, cases=10, calls=200, samples=18, distinct_cards=3,
                receipt="fixture", trial=dict(candidate="a"*40, receipt="synthetic",
                warm_cases=9, cold_cases=1, builds=1,
                warm=[120, after], cold=[50, 60], build=[20, 30]))


class Inspection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)

        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "-c", "core.hooksPath=disabled", *args],
                cwd=cls.root, text=True).strip()

        git("init", "-q")
        git("commit", "--allow-empty", "-qm", "base")
        cls.base = git("rev-parse", "HEAD")
        for path in ["a file.py", "b.rs", "c.py"]:
            (cls.root / path).write_text("fixture")
        git("add", ".")
        git("commit", "-qm", "wave")
        cls.head = git("rev-parse", "HEAD")
        cls.tree = git("rev-parse", "HEAD^{tree}")

    def inspect(self, *rows):
        return inspect_wave(self.root, self.base, self.head,
                            dict(source=self.head, tree=self.tree, workload="example",
                                 rows=list(rows)))

    def test_order_and_cost(self):
        result = self.inspect(sample("a file.py", 50), sample("b.rs", 20), sample("c.py", 110))
        self.assertEqual([r["saved_ns"] for r in result["ranked"]], [80, 50])
        self.assertEqual(result["ranked"][0]["regressions"], ["cold", "build"])
        self.assertEqual(result["unranked"][0]["reason"], "skip-no-net-saving")
        self.assertEqual(result["next_last_inspected"], self.head)

    def test_missing_measurements(self):
        result = self.inspect(dict(sample("b.rs", 1), trial=None),
                              dict(sample("c.py", 3), calls=1, distinct_cards=1))
        self.assertEqual(result["decision"], "skip-rust")
        self.assertEqual({r["reason"] for r in result["unranked"]},
                         {"profile-only", "skip-single-use", "no-profile"})
        self.assertEqual(inspect_wave(self.root, self.head, self.head)["changed_paths"], [])

    def test_refuse(self):
        with self.assertRaises(ValueError):
            inspect_wave(self.root, self.base, self.base)
        with self.assertRaises(ValueError):
            inspect_wave(self.root, self.base, self.head, dict(source=self.base, tree=self.tree))
        with self.assertRaises(ValueError):
            self.inspect(dict(sample("b.rs", 0), samples=False))
        with self.assertRaises(ValueError):
            self.inspect(sample("c.py", 2), sample("c.py", 3))

    def test_dirty(self):
        dirty = self.root / "untracked"
        dirty.touch()
        self.addCleanup(dirty.unlink)
        with self.assertRaises(ValueError):
            self.inspect()


if __name__ == "__main__":
    unittest.main()
