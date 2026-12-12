from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_damage_source_model import EVENT_DAMAGE_SOURCE_CONTEXT
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_damage_sources import SELF_COMBAT_DAMAGE_CAPABILITY
from scripts.build_test_database import build_fixture_database


class SelfCombatDamageOtherOpponentsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "self-combat-damage.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/self-combat-damage-other-opponents-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Self combat damage to other opponents", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_grammar_and_exact_dealer_incarnation_are_required(self):
        game = self.session(35250010)
        source = self.add(game.engine, "Hydra Omnivore")
        record = self.db.lookup(source.printed_name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt")
        self.assertIn(SELF_COMBAT_DAMAGE_CAPABILITY, trigger.capability_dependencies)
        with patch.object(native, "DamageEventBindings", wraps=native.DamageEventBindings) as owner:
            owner.is_source_combat_damage_other_opponents_text.return_value = False
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == "damage.dealt")
        changed = {"all": [row for row in program.event_condition["all"]
                           if row["field"] != "source_logical_object_id"]}
        verdict = bind_semantic_program_runtime(replace(program, event_condition=changed),
                                               capability_registry=self.registry, profile="commander_review")
        self.assertFalse(verdict["strict"])
        for profile in ("traditional", "commander_duel"):
            gated = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
            self.assertNotEqual("exact", gated.status)

    def test_actual_prevented_combat_amount_reaches_only_other_opponents_after_dealer_leaves(self):
        game = self.session(35250011)
        dealer = self.add(game.engine, "Hydra Omnivore")
        healer = self.add(game.engine, "Samite Healer", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        dealer.acquired_control_turn_count = healer.acquired_control_turn_count = -1
        self.assert_closed(game, dealer)
        self.assert_closed(game, healer)
        self.prepare(game)
        self.checkpoint(game)
        initial = tuple(game.state.players[seat].life for seat in "ABCD")

        self.attack(game, [(dealer, "B")])
        self.priority(game, "B")
        ability, = game.engine._activated_abilities(game.state.cards[healer.object_id])
        result = game.act("pilot:B", {"action_id": f"activate:{healer.ref}:{ability.ability_id}",
                                      "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.until(game, lambda current: self.trigger_count(current, dealer) == 1)
        item, = game.state.stack
        receipt = item.context[EVENT_DAMAGE_SOURCE_CONTEXT]
        incarnation = receipt["source_snapshot"]["logical_object_id"]
        dealer_ref = receipt["source_snapshot"]["ref"]
        self.assertEqual(("B", 7), (receipt["damaged_player"], receipt["dealt_amount"]))
        self.assertEqual((8, 1, 7), tuple(item.context[key] for key in ("assigned_amount", "prevented_amount", "amount")))
        self.assertEqual(initial[1] - 7, game.state.players["B"].life)

        self.cast_for(game, "B", bounce, [dealer_ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[dealer.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((initial[0], *(life - 7 for life in initial[1:])),
                         tuple(game.state.players[seat].life for seat in "ABCD"))
        damage, = [event.details for event in game.state.events if event.code == "effect.damage"]
        self.assertEqual(["C", "D"], damage["opponents"])
        self.assertTrue(all(row["amount"] == 7 and row["source_logical_object_id"] == incarnation
                            and row["combat"] is False for row in damage["damage_events"]))
        self.assertEqual(0, self.trigger_count(game, dealer))
        self.replay(game, load=True)
