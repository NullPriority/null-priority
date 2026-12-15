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
from scripts.build_test_database import build_fixture_database


class BestowedCombatObserverTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "bestowed-combat-observer.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/bestowed-combat-observer-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Bestowed combat observer", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_self_or_attached_scope_requires_the_original_relation(self):
        for name in ("Thassa's Emissary", "Spiteful Returned"):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                observer, = (node for node in ir.faces[0].nodes if node.kind == "triggered_ability")
                self.assertIn("attachment.reference.current_or_lki", observer.capability_dependencies)
                changed = replace(record, oracle_text=record.oracle_text.replace("or enchanted creature", "or another creature"))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def scene(self, name, seed, bestowed):
        game = self.session(seed)
        source = self.add(game.engine, name, zone="hand" if bestowed else "battlefield")
        bearer = self.add(game.engine, "Grizzly Bears", ref="bearer")
        other = self.add(game.engine, "Grizzly Bears", ref="unrelated")
        for card in (source, bearer, other):
            card.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 1, "B": 1, "C": 6})
        self.checkpoint(game)
        if bestowed:
            action = self.action(game, "A", source)
            cast = game.act("pilot:A", {"action_id": action["id"], "cost_option": "bestow",
                                        "targets": [bearer.ref], "pay": "auto"})
            self.assertTrue(cast.ok, cast.summary)
            self.resolve_top(game)
            self.assertEqual(bearer.object_id, game.state.cards[source.object_id].attached_to)
        return game, source, bearer if bestowed else source, other

    def test_combat_hit_draws_for_the_aura_or_creature_controller_only_once(self):
        for bestowed in (False, True):
            with self.subTest(bestowed=bestowed):
                game, source, attacker, other = self.scene("Thassa's Emissary", 818415 + int(bestowed), bestowed)
                before = len(game.state.players["A"].draw_history)
                self.attack(game, [(attacker, "B"), (other, "C")])
                self.assertEqual(0, self.trigger_count(game, source))
                self.until(game, lambda current: self.trigger_count(current, source) > 0)
                trigger, = (item for item in game.state.stack if item.source_object_id == source.object_id)
                self.assertEqual(attacker.ref, trigger.context["source"])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(before + 1, len(game.state.players["A"].draw_history))
                self.replay(game, load=True)

    def test_attack_loss_precedes_combat_damage_and_uses_only_the_matching_defender(self):
        for bestowed in (False, True):
            with self.subTest(bestowed=bestowed):
                game, source, attacker, other = self.scene("Spiteful Returned", 818425 + int(bestowed), bestowed)
                before = {seat: game.state.players[seat].life for seat in "ABCD"}
                self.attack(game, [(attacker, "B"), (other, "C")])
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                before["B"] -= 2
                self.assertEqual(before, {seat: game.state.players[seat].life for seat in "ABCD"})
                self.replay(game, load=True)
