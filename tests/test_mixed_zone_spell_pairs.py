"""CR 608.2b. Each mandatory role keeps its own zone and revalidation."""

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


class MixedZoneSpellPairTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "mixed.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/mixed-zone-spell-pair-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Mixed zones", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def reject(self, game, action, targets):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": action, "targets": targets, "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_independent_faces_preserve_spans_and_reject_linked_return(self):
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        for name in ("Aether Helix", "Bedeck // Bedazzle"):
            source = self.db.lookup(name)
            ir = compile_oracle_card(source, **kwargs)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            row = source.faces[-1]["oracle_text"] if source.faces else source.oracle_text
            first, second = ir.faces[-1].nodes
            self.assertEqual(row, first.text + " " + second.text)
            self.assertEqual(first.span.end + 1, second.span.start)
        card = self.db.lookup("Aether Helix")
        linked = replace(card, oracle_text=card.oracle_text.replace(". Return", ". If you do, return"))
        self.assertNotEqual("exact", compile_oracle_card(linked, **kwargs).status)

    def test_bounce_and_own_graveyard_return_survive_blink_independently(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(60824000 + blink)
                spell = self.add(game.engine, "Aether Helix", zone="hand")
                body = self.add(game.engine, "Phyrexian Walker", seat="B")
                own = self.add(game.engine, "Island", zone="graveyard")
                foreign = self.add(game.engine, "Forest", seat="D", zone="graveyard")
                response = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"G": 1, "U": 1, "C": 3})
                self.checkpoint(game)
                self.reject(game, "cast:" + spell.ref, [body.ref, foreign.ref])
                self.reject(game, "cast:" + spell.ref, [body.ref])
                self.cast(game, "A", spell, [body.ref, own.ref])
                if blink:
                    self.cast(game, "B", response, [body.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertIn(own.object_id, game.state.players["A"].zones["hand"])
                self.assertEqual("battlefield" if blink else "hand", game.state.cards[body.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)

    def test_split_back_face_needs_nonbasic_land_and_opponent_or_planeswalker(self):
        for bounce in (False, True):
            with self.subTest(bounce=bounce):
                game = self.session(60824010 + bounce)
                spell = self.add(game.engine, "Bedeck // Bedazzle", zone="hand")
                land = self.add(game.engine, "Command Tower", seat="D")
                basic = self.add(game.engine, "Island", seat="B", ref="first-island")
                self.add(game.engine, "Island", seat="B", ref="second-island")
                response = self.add(game.engine, "Boomerang", seat="B", zone="hand")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"B": 1, "R": 1, "C": 4})
                self.checkpoint(game)
                self.priority(game, "A")
                action = f"cast:{spell.ref}:face:Bedazzle"
                self.reject(game, action, [basic.ref, "C"])
                self.reject(game, action, [land.ref, "A"])
                result = game.act("pilot:A", {"action_id": action, "targets": [land.ref, "C"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                if bounce:
                    self.cast(game, "B", response, [land.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(38, game.state.players["C"].life)
                self.assertEqual("hand" if bounce else "graveyard", game.state.cards[land.object_id].zone)
                self.replay(game, load=True)
