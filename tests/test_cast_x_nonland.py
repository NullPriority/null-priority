import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CastXNonlandTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.temporary = tmp
        db = Path(tmp.name) / "cards.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "precons-wave3-cards.json")], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Reveal", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_closed_clause(self):
        self.assert_shared_capability_required("4345c359-b9d6-43c8-997f-e00746e6e318", "library.shuffle.fixed_controller")
        record = self.db.lookup("Genesis Hydra", fuzzy=False)
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", compile_oracle_card(record, **opts).status)
        with patch("quorune.compiler.cast_x_reveal_creatures.native_cast_x_nonland_clause", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **opts).status)

    def test_cast_and_reject(self):
        game = self.session(4345359)
        source = self.add(game.engine, "Genesis Hydra", zone="hand")
        land = self.add(game.engine, "Generic Bound Plains", zone="library", ref="hydra-land")
        first = self.add(game.engine, "Generic Bound Body", zone="library", ref="hydra-first")
        other = self.add(game.engine, "Generic Bound Body", zone="library", ref="hydra-other")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "G": 2})
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": "cast:" + source.ref, "x": 3, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "semantic.choice")
        game = self.replay(game, load=True)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        for actor, cards in (("B", [first.ref]), ("A", [first.ref, other.ref]), ("A", [land.ref])):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", "cards": cards}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "cards": [first.ref]}).ok)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.assertEqual("library", game.state.cards[other.object_id].zone)
        self.assertEqual("library", game.state.cards[land.object_id].zone)
        self.assertEqual(3, game.state.cards[source.object_id].counters["+1/+1"])
        self.replay(game, load=True)
