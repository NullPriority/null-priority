import multiprocessing
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from journal import Journal, JournalError


def _race(root, barrier, lane):
    def reserve(state):
        state.setdefault("attempts", []).append(lane)
        if "request" in state:
            return False
        state["request"] = {"key": "same-scope", "lane": lane, "status": "spawn_requested"}
        return True

    barrier.wait(timeout=10)
    if Journal(root).update(reserve):
        raise SystemExit(10)


def _crash(root):
    def discard(state):
        state.clear()
        os._exit(23)

    Journal(root).update(discard)


class JournalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "private #1"

    def test_racing_admissions_and_crash_preserve_one_pending_writer(self):
        ctx = multiprocessing.get_context("spawn")
        barrier = ctx.Barrier(2)
        workers = [ctx.Process(target=_race, args=(self.root, barrier, lane)) for lane in "ab"]
        try:
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=15)
            self.assertCountEqual([w.exitcode for w in workers], [0, 10])
            winner = "a" if workers[0].exitcode == 10 else "b"
            pending = Journal(self.root).read()
            self.assertCountEqual(pending["attempts"], ["a", "b"])
            self.assertEqual(pending["request"]["lane"], winner)
            crash = ctx.Process(target=_crash, args=(self.root,))
            workers.append(crash)
            crash.start()
            crash.join(timeout=15)
            self.assertEqual(crash.exitcode, 23)
            restarted = Journal(self.root)
            self.assertEqual(restarted.read(), pending)
            self.assertEqual(restarted.update(lambda s: s["request"]["lane"]), winner)
        finally:
            for worker in workers:
                if worker.is_alive():
                    worker.kill()
                    worker.join()

    def test_invalid_or_failed_updates_roll_back_and_reads_are_isolated(self):
        journal = Journal(self.root)
        self.assertEqual(journal.read(), {})
        journal.update(lambda state: state.update(ids=["one"]))
        journal.read()["ids"].clear()

        def fail(state):
            state.clear()
            raise ValueError("rejected")

        with self.assertRaisesRegex(ValueError, "rejected"):
            journal.update(fail)
        for invalid in (float("inf"), {1: "lost key type"}, ("tuple",), object()):
            with self.assertRaises(JournalError):
                journal.update(lambda state: state.update(value=invalid))
        self.assertEqual(journal.read(), {"ids": ["one"]})

    def test_damaged_or_lost_state_never_becomes_an_empty_pool(self):
        journal = Journal(self.root)
        journal.update(lambda state: state.update(owner="busy"))
        with closing(sqlite3.connect(journal.path)) as db, db:
            db.execute("UPDATE factory_v1 SET payload='{}'")
        with self.assertRaises(JournalError):
            Journal(self.root).update(lambda state: self.fail("accepted a corrupted journal"))
        journal.path.unlink()
        with self.assertRaises(JournalError):
            Journal(self.root).read()
        self.assertFalse(journal.path.exists())
