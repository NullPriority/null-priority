"""Synthetic journal-state witnesses for checkpoint ownership."""
from copy import deepcopy
import json
import unittest

from leases import LeaseBook, LeaseConflict

BASE, FIRST, LAST, REPAIR = (letter * 40 for letter in "abcd")


def portfolio(name, *writes):
    return dict(id=name, owner=name, source=BASE, checkpoints=[
        dict(ids=[name + str(i)], writes=list(files)) for i, files in enumerate(writes)])


def seal(index=0, *unresolved):
    return dict(key="k", index=index, source=(BASE, FIRST)[index], commit=(FIRST, LAST)[index],
                handoff=f"h{index}", ack=f"a{index}", unresolved=list(unresolved))


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.state = {"inherited": {"ids": ["held"], "writes": ["private/file.py"]}}
        self.book = LeaseBook(self.state)
        self.work = portfolio("a", ["src/main.py", "dirty"], ["next"])
        self.work["checkpoints"][0]["reads"] = ["shared"]
        self.book.reserve(self.work, "lane", "k")

    def test_all_ids_but_only_active_files_and_no_reads(self):
        self.book.reserve(portfolio("b", ["shared", "next"]), "two", "other")
        self.assertFalse(self.book.conflicts(portfolio("intent", [])))
        for file in ("SRC/Main.py", "src", "src/main.py/nested", "PRIVATE/File.py"):
            self.assertTrue(self.book.conflicts(portfolio("c", [file])))
        for oid in ("a0", "A1", "held"):
            candidate = portfolio("c", ["unrelated"], [])
            candidate["checkpoints"][1]["ids"] = [oid]
            self.assertTrue(self.book.conflicts(candidate))
        self.assertFalse(self.book.conflicts(portfolio("c", ["src/main.py2"])))

    def test_atomic_reservation_and_replay(self):
        before = deepcopy(self.state)
        self.book.reserve(self.work, "lane", "k")
        other = portfolio("b", ["another"])
        for work, lane, key in [(other, "lane", "b"), (dict(other, owner="a"), "two", "b"),
                                (other, "two", "k"), (portfolio("b", ["another", "dirty"]), "two", "b")]:
            with self.assertRaises(ValueError):
                self.book.reserve(work, lane, key)
        self.work["checkpoints"].clear()
        self.assertEqual(before, self.state)
        self.book.reserve(other, "two", "b")

    def test_bad_paths_and_duplicate_ids_rejected_before_reservation(self):
        for bad in ("", ".", "/root", "C:/x", "x:stream", "../x", "a//b", "src/./x",
                    "src\\x", "q/*", "a./x", "a /x", "x/Con.txt", "LPT1/a", ".Git/x",
                    "ab|cd", "a\nb", "a?"):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                self.book.reserve(portfolio("b", [], [bad]), "two", "b")
        bad = portfolio("b", [], [])
        bad["checkpoints"][1]["ids"] = ["B0"]
        with self.assertRaises(ValueError):
            self.book.reserve(bad, "two", "b")
        incomplete = dict(portfolio("b", ["ok"]), oracle_ids=["b0", "held"])
        with self.assertRaises(ValueError):
            self.book.reserve(incomplete, "two", "b")
        self.assertEqual(list(self.book.claims), ["k"])

    def test_exact_seal_before_advance_and_no_rewriting_history(self):
        with self.assertRaises(ValueError):
            self.book.advance("k", 1, FIRST)
        for field, value in (("index", False), ("key", "stale"), ("ack", ""), ("handoff", None),
                             ("commit", "abc"), ("source", LAST), ("unresolved", ["next"])):
            with self.assertRaises(ValueError):
                self.book.acknowledge("k", {**seal(), field: value})
        self.assertTrue(self.book.conflicts(portfolio("b", ["dirty"])))
        self.book.acknowledge("k", seal())
        self.book.acknowledge("k", seal())
        with self.assertRaises(ValueError):
            self.book.acknowledge("k", dict(seal(), commit=LAST))
        with self.assertRaises(ValueError):
            self.book.release("k", seal())
        with self.assertRaises(ValueError):
            self.book.advance("k", 1, BASE)
        self.assertEqual(self.book.claims["k"]["seals"], [seal()])

    def test_descendant_integration_source_requires_verified_worker_commit(self):
        self.book.acknowledge("k", seal(0, "dirty"))
        before = deepcopy(self.state)
        for source, proof in ((LAST, None), (LAST, BASE), ("invalid", FIRST)):
            with self.assertRaises(ValueError):
                self.book.advance("k", 1, source, proof)
            self.assertEqual(before, self.state)
        self.book.advance("k", 1, LAST, FIRST)
        claim = self.book.claims["k"]
        self.assertEqual((BASE, LAST), (claim["portfolio"]["source"], claim["source"]))
        self.assertEqual([seal(0, "dirty")], claim["seals"])
        self.assertTrue(self.book.conflicts(portfolio("b", ["dirty"])))
        with self.assertRaises(ValueError):
            self.book.acknowledge("k", seal(1))
        self.book.acknowledge("k", dict(seal(1), source=LAST, commit=REPAIR))

    def test_wait_for_next_path_while_preserving_unresolved_and_old_seals(self):
        self.book.reserve(portfolio("b", ["next"]), "two", "other")
        first = seal(0, "dirty")
        self.book.acknowledge("k", first)
        first["unresolved"].clear()
        state = json.loads(json.dumps(self.state))
        book = LeaseBook(state)
        with self.assertRaises(LeaseConflict):
            book.advance("k", 1, FIRST)
        self.assertEqual(state, self.state)
        self.assertFalse(book.conflicts(portfolio("c", ["src/main.py"])))
        book.release("other", dict(key="other", rejected="native-rejection"))
        book.advance("k", 1, FIRST)
        for path in ("next", "DIRTY"):
            self.assertTrue(book.conflicts(portfolio("c", [path])))
        book.acknowledge("k", seal(1, "dirty"))
        for receipt in (seal(1, "dirty"), seal(1), dict(key="k", rejected="late")):
            with self.assertRaises(ValueError):
                book.release("k", receipt)
        book.release("k", dict(seal(1), source=LAST, commit=REPAIR, handoff="repair", ack="done"))
        self.assertFalse(book.conflicts(portfolio("c", ["dirty"])))
        self.assertTrue(book.conflicts(self.work))
        self.assertEqual(state["closed"]["k"]["claim"]["seals"], [seal(0, "dirty"), seal(1, "dirty")])

    def test_verified_rejection_retires_key_and_only_final_ack_releases(self):
        for rejected in ("", None, True):
            with self.assertRaises(ValueError):
                self.book.release("k", dict(key="k", rejected=rejected))
        self.book.release("k", dict(key="k", rejected="verified"))
        with self.assertRaises(ValueError):
            self.book.reserve(self.work, "lane", "k")
        self.book.reserve(portfolio("fresh", ["dirty"]), "lane", "fresh")
        final = dict(seal(), key="fresh")
        self.book.acknowledge("fresh", final)
        with self.assertRaises(ValueError):
            self.book.release("fresh", dict(final, ack="another"))
        self.book.release("fresh", final)
        self.assertFalse(self.book.claims)
        self.assertEqual(self.state["closed"]["fresh"]["release"], final)


if __name__ == "__main__":
    unittest.main()
