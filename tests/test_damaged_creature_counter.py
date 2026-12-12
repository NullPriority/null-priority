from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.damage_recipient_model import DAMAGE_PERMANENT_CAPABILITY, DAMAGE_PERMANENT_OBJECT
from scripts.build_test_database import build_fixture_database


class DamagedCreatureCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "damaged-creature-counter.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/damaged-creature-counter-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat damage counter", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_damage_source_combat_and_permanent_recipient_are_required(self):
        record = self.db.lookup("Obelisk Spider", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt")
        self.assertIn(DAMAGE_PERMANENT_CAPABILITY, node.capability_dependencies)
        self.assertIsNone(node.target_schema)
        self.assertEqual(DAMAGE_PERMANENT_OBJECT, node.effects[0]["card"])
        for before, after in (("combat damage", "damage"), ("a creature,", "a planeswalker,"),
                              ("a -1/-1 counter", "three -1/-1 counters")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_damage_recipient_identity_survives_source_death_but_not_recipient_departure(self):
        for index, mode in enumerate(("survive", "departed_source", "returned_recipient")):
            with self.subTest(mode=mode):
                game = self.session(180440 + index)
                source = self.add(game.engine, "Obelisk Spider")
                creature = "Rumbling Baloth" if mode == "departed_source" else "Grizzly Bears"
                blocker = self.add(game.engine, creature, seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                before = {seat: game.state.players[seat].life for seat in "ABCD"}
                self.attack(game, [(source, "B")])
                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "combat.blockers")
                result = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: source.ref}})
                self.assertTrue(result.ok, result.summary)
                self.until(game, lambda current: self.trigger_count(current, source) == 1)
                if mode == "returned_recipient":
                    self.cast_for(game, "B", bounce, [blocker.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[blocker.object_id]
                if mode == "departed_source":
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                    self.assertEqual(1, current.counters.get("-1/-1"))
                elif mode == "returned_recipient":
                    self.assertEqual("hand", current.zone)
                    self.assertFalse(current.counters)
                else:
                    self.assertEqual("graveyard", current.zone)
                    before = {seat: life + (1 if seat == "A" else -1) for seat, life in before.items()}
                self.assertEqual(before, {seat: game.state.players[seat].life for seat in "ABCD"})
                self.replay(game, load=True)
