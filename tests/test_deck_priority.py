"""Queue privacy, revalidation and ranking stability."""
import json
from pathlib import Path
from contextlib import closing
import sqlite3
import tempfile
import unittest

from scripts.deck_priority import demand, merge_snapshot, ordered_candidates


def row(oid, rank, **fields):
    return dict(oracle_id=oid, name=oid, rank=rank, status="candidate", **fields)


class DeckPriorityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_checks_include_unsaved_decks_without_repeated_votes(self):
        from server.deck_readiness import queue_checked_cards
        path = self.root / "store.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.execute("create table decks(preflight_json,library_removed_at)")
        cards = [dict(oracle_id="gap", name="Missing", status="partial"),
                 dict(oracle_id="ready", status="fully_playable", trust_level="trusted",
                      card_program_strict_capability_ready=True, source_hash_match=True,
                      card_program_fingerprint="bound", card_program_trust_basis="capability_closed",
                      card_program_runtime_binding=dict(oracle_id="ready", compatible_ready=True,
                          trust_basis="capability_closed", card_program_fingerprint="bound"))]
        for _ in range(2):
            queue_checked_cards(path, {"cards": cards})
        self.assertEqual(demand(path), {"gap": 1})

    def test_private_demand(self):
        path = self.root / "store.sqlite"
        db = sqlite3.connect(path)
        db.execute("create table decks(preflight_json,library_removed_at)")
        ready = dict(oracle_id="ready", status="fully_playable", trust_level="trusted",
                     card_program_strict_capability_ready=True)
        gap = dict(ready, oracle_id="gap", unresolved=True)
        for cards, removed in [([ready, gap, gap], None), ([gap], None), ([gap], "removed")]:
            db.execute("insert into decks values (?, ?)", (json.dumps(dict(cards=cards)), removed))
        db.commit()
        db.close()
        self.assertEqual(demand(path), {"gap": 2})

    def test_checked_and_excluded_never_reappear(self):
        ranked = [row("ready", 1), row("claimed", 2), row("remaining", 3)]
        seen = []
        result = list(ordered_candidates({"ready": 3, "claimed": 4}, ranked, seen.append, ["claimed"]))
        self.assertEqual(seen, ["ready"])
        self.assertEqual(result, [ranked[2]])

    def test_new_and_existing(self):
        ranked = [row("other", 1), row("known", 2), row("changed", 3)]
        ranked[2]["status"] = "baseline_ready"
        snapshot = [row("new", -1, deck_priority=3, owner="secret"), row("changed", -2, deck_priority=1),
                    row("known", -3, deck_priority=1)]
        result = list(merge_snapshot(snapshot, ranked))
        self.assertEqual([r["rank"] for r in result], [-1, 2, 3, 1])
        self.assertTrue(all(r["status"] == "candidate" for r in result))
        self.assertNotIn("secret", json.dumps(result))
