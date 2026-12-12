"""Finality makes an untargeted choice before modifying every creature."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OptionalCounterThenStatsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "optional.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/optional-counters-then-stats.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Optional counters", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_no_announced_target_and_no_foreign_selector(self):
        source = self.db.lookup("Find // Finality")
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(source, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[1].nodes
        self.assertIsNone(node.target_schema)
        self.assertEqual((0, 1), (node.effects[0]["minimum"], node.effects[0]["maximum"]))
        changed = tuple({**face, "oracle_text": face["oracle_text"].replace("you control", "an opponent controls")}
                        for face in source.faces)
        self.assertNotEqual("exact", compile_oracle_card(replace(source, faces=changed), **opts).status)

    def test_choose_decline_and_no_eligible_recipient_all_apply_the_penalty(self):
        for mode in ("choose", "decline", "empty"):
            with self.subTest(mode=mode):
                game = self.session(60845000 + len(mode))
                spell = self.add(game.engine, "Find // Finality", zone="hand")
                foreign = self.add(game.engine, "Hill Giant", seat="B")
                if mode != "empty":
                    own = self.add(game.engine, "Trained Armodon")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"B": 1, "G": 1, "C": 4})
                self.checkpoint(game)
                self.priority(game, "A")
                result = game.act("pilot:A", {"action_id": f"cast:{spell.ref}:face:Finality", "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                pending = self.resolve(game)
                if mode != "empty":
                    self.assertEqual("semantic.choice", pending.kind)
                    self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
                    game = self.replay(game, load=True)
                    before = authoritative_state_hash(game.state)
                    for actor, card in (("B", own), ("A", foreign)):
                        self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", "objects": [card.ref]}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    refs = [own.ref] if mode == "choose" else []
                    result = game.act("pilot:A", {"action_id": "choose", "objects": refs})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                    if mode == "choose":
                        current = game.state.cards[own.object_id]
                        self.assertEqual(("battlefield", 2), (current.zone, current.counters["+1/+1"]))
                        self.assertEqual(1, game.engine._numeric_stat(current.object_id, "toughness"))
                    else:
                        self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
                else:
                    self.assertIsNone(pending)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)
