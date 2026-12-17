import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fate_sweep import effects, validate_pair
from scripts.build_test_database import build_fixture_database


class FateSweepTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "fate.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "precons-finish-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Sweep", [DeckEntry(commander, 1, "commander"),
                                            DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_order_and_withdrawal(self):
        with self.assertRaises(ValueError):
            validate_pair(effects()[::-1], None)
        rows = effects()
        rows[1]["counter"] = "charge"
        with self.assertRaises(ValueError):
            validate_pair(rows, None)
        self.assert_requires_capability("2fd61c9f-44d2-48d7-a271-8e4208407cca",
                                        "counter.removal.after_filtered_destruction")

    def test_mark(self):
        game = self.session(768846)
        source = self.add(game.engine, "Oblivion Stone", ref="marker", seat="A")
        target = self.add(game.engine, "Generic Bound Plains", ref="marked", seat="B")
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)
        cmd = {"action_id": "activate:" + source.ref + ":ab1", "pay": "auto", "targets": [target.ref]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", cmd).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:A", cmd).ok)
        self.settle(game)
        self.assertEqual(1, game.state.cards[target.object_id].counters["fate"])
        self.replay(game, load=True)

    def test_sweep(self):
        game = self.session(768845)
        source, saved, doomed = [self.add(game.engine, "Oblivion Stone", ref=ref, seat=seat)
                                 for ref, seat in (("payer", "A"), ("saved", "B"), ("doomed", "C"))]
        land = self.add(game.engine, "Generic Bound Plains", seat="B", ref="land")
        saved.counters.update({"fate": 2, "charge": 1})
        land.counters["fate"] = 1
        doomed.counters["charge"] = 1
        self.prepare(game, mana={"C": 5})
        self.checkpoint(game)
        cmd = {"action_id": "activate:" + source.ref + ":ab2", "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", dict(cmd, targets=[saved.ref])).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:A", cmd).ok)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        from unittest.mock import patch
        from quorune.counter_removal import CounterRemovalError
        for _ in range(3):
            self.assertTrue(game.act(game.pending_principals()[0], {"action_id": "pass"}).ok)
        before = authoritative_state_hash(game.state)
        def interrupt(host, **kwargs):
            self.assertEqual("graveyard", host.state.cards[doomed.object_id].zone)
            raise CounterRemovalError("interrupted cleanup")
        with patch("quorune.counter_removal.commit_all_permanent_counter_removals", interrupt):
            self.assertFalse(game.act(game.pending_principals()[0], {"action_id": "pass"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[doomed.object_id].zone)
        for card in (land, saved):
            live = game.state.cards[card.object_id]
            self.assertEqual("battlefield", live.zone)
            self.assertFalse(live.counters.get("fate"))
        self.assertEqual(1, game.state.cards[saved.object_id].counters["charge"])
        self.replay(game, load=True)
