"""Native own-turn pricing by current battlefield creature power."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune import public_characteristic_aggregates as aggregate_runtime
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_characteristic_aggregate_model import (
    CONTROLLED_CREATURE_POWER_COUNT_CAPABILITY,
    PublicCharacteristicAggregateSpec,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class ControlledCreaturePowerCostTests(InheritedNativeFixture, unittest.TestCase):
    name = "Temur Battlecrier"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "controlled-creature-power-cost.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/controlled-creature-power-cost-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Controlled creature power costs", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.name, ref="actual-battlecrier")
        self.assert_closed(game, source)
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        return game, source

    def start(self, game, pools, *, active="A"):
        if game.state.current_turn is not None and game.state.current_turn.player != active:
            game.state.current_turn = replace(game.state.current_turn, player=active)
        for seat, mana in pools.items():
            game.state.players[seat].mana_pool.update(mana)
        self.prepare(game, actor=active, active=active)
        self.checkpoint(game)

    def offer(self, game, seat, card):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["action"] == "cast" and row["card"] == card.ref)
        return action

    def assert_price(self, action, expected, option="normal"):
        quoted, = (row for row in action["cost_options"] if row["id"] == option)
        actual = {key: value for key, value in quoted["requirements"].items() if value}
        self.assertEqual(expected, actual, "the issued price counts only qualifying power")

    def pay(self, game, seat, action, payment, *, targets=(), option="normal", accepted=True, **extras):
        command = {"action_id": action["id"], "cost_option": option, "targets": list(targets),
                   "pay": "manual", "payment": payment, **extras}
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def test_actual_price_requotes_current_counter_base_and_temporary_power(self):
        game, source = self.scene(60161001)
        giant = self.add(game.engine, "Hill Giant")
        bear = self.add(game.engine, "Grizzly Bears")
        wurm = self.add(game.engine, "Craw Wurm", ref="current-controlled-six")
        self.add(game.engine, "Craw Wurm", seat="B", ref="foreign-six")
        self.add(game.engine, "Craw Wurm", zone="graveyard", ref="outside-battlefield-six")
        self.add(game.engine, "Craw Wurm", ref="phased-out-six").phased_out = True
        tax = self.add(game.engine, "Thalia, Guardian of Thraben", seat="C")
        veil = self.add(game.engine, "Snakeskin Veil", zone="hand")
        diminish = self.add(game.engine, "Diminish", zone="hand")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        blast = self.add(game.engine, "Lightning Blast", zone="hand", ref="hidden-priced-blast")
        foreign_flash = self.add(game.engine, "Winged Coatl", seat="B", zone="hand")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="unrelated-private-d-bear")
        for card in (tax, veil, diminish, growth, blast, foreign_flash):
            self.assert_closed(game, card)
        self.start(game, {"A": {"C": 5, "G": 2, "R": 1, "U": 1}, "B": {"C": 1, "G": 1, "U": 1}})

        self.assert_price(self.offer(game, "A", blast), {"GENERIC": 2, "R": 1})
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            data = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(blast.ref, data)
            if principal != "pilot:D":
                self.assertNotIn(hidden.ref, data)

        self.pay(game, "A", self.offer(game, "A", veil), {"G": 1}, targets=[giant.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[giant.object_id].counters["+1/+1"])
        self.assertEqual(4, game.engine._numeric_stat(giant.object_id, "power"))
        self.assert_price(self.offer(game, "A", blast), {"GENERIC": 1, "R": 1})

        self.pay(game, "A", self.offer(game, "A", diminish), {"U": 1}, targets=[wurm.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.engine._numeric_stat(wurm.object_id, "power"))
        self.assert_price(self.offer(game, "A", blast), {"GENERIC": 2, "R": 1})

        self.pay(game, "A", self.offer(game, "A", growth), {"G": 1}, targets=[bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.engine._numeric_stat(bear.object_id, "power"))
        offer = self.offer(game, "B", foreign_flash)
        self.assert_price(offer, {"GENERIC": 1, "G": 1, "U": 1})
        self.pay(game, "B", offer, {"C": 1, "G": 1, "U": 1})
        self.assertIsNone(self.resolve(game))

        game = self.replay(game, load=True)
        offer = self.offer(game, "A", blast)
        self.assert_price(offer, {"GENERIC": 1, "R": 1})
        self.pay(game, "D", offer, {"C": 1, "R": 1}, targets=["C"], accepted=False)
        self.pay(game, "A", offer, {"C": 2}, targets=["C"], accepted=False)
        before = game.state.players["C"].life
        self.pay(game, "A", offer, {"C": 1, "R": 1}, targets=["C"])
        self.assertEqual((4, 0), tuple(game.state.players["A"].mana_pool.get(symbol, 0) for symbol in "CR"))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 4, game.state.players["C"].life)
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.replay(game)

    def test_actual_flash_off_turn_and_borrowed_provider_follow_active_controller(self):
        game, source = self.scene(60161003)
        self.add(game.engine, "Craw Wurm", seat="B", ref="new-controllers-creature")
        off_turn = self.add(game.engine, "Winged Coatl", zone="hand")
        theft = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        blast = self.add(game.engine, "Lightning Blast", seat="B", zone="hand")
        for card in (off_turn, theft, blast):
            self.assert_closed(game, card)
        self.start(game, {"A": {"C": 1, "G": 1, "U": 1}, "B": {"C": 5, "R": 2}}, active="B")
        self.assert_price(self.offer(game, "B", blast), {"GENERIC": 3, "R": 1})
        offer = self.offer(game, "A", off_turn)
        self.assert_price(offer, {"GENERIC": 1, "G": 1, "U": 1})
        self.pay(game, "A", offer, {"G": 1, "U": 1}, accepted=False)
        self.pay(game, "A", offer, {"C": 1, "G": 1, "U": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[off_turn.object_id].zone)
        self.pay(game, "B", self.offer(game, "B", theft), {"C": 2, "R": 1}, targets=[source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", "B"), (game.state.cards[source.object_id].owner, game.state.cards[source.object_id].controller))
        offer = self.offer(game, "B", blast)
        self.assert_price(offer, {"GENERIC": 1, "R": 1})
        self.pay(game, "B", offer, {"C": 1, "R": 1}, targets=["D"])
        self.assertEqual(2, game.state.players["B"].mana_pool.get("C", 0))
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_actual_flashback_reduces_the_alternative_mana_and_preserves_life_cost(self):
        game, _ = self.scene(60161005)
        spell = self.add(game.engine, "Deep Analysis", zone="graveyard")
        drawn = self.add(game.engine, "Plains", seat="C", zone="library", ref="private-c-flashback-draw")
        self.assert_closed(game, spell)
        self.start(game, {"A": {"U": 1, "C": 2}})
        offer = self.offer(game, "A", spell)
        self.assertEqual(["flashback"], [row["id"] for row in offer["cost_options"]])
        self.assert_price(offer, {"U": 1}, option="flashback")
        self.pay(game, "A", offer, {"C": 1}, targets=["C"], option="flashback", accepted=False)
        before_life = game.state.players["A"].life
        before_hand = len(game.state.players["C"].zones["hand"])
        self.pay(game, "A", offer, {"U": 1}, targets=["C"], option="flashback")
        self.assertEqual(before_life - 3, game.state.players["A"].life)
        self.assertEqual(2, game.state.players["A"].mana_pool.get("C", 0))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertEqual(before_hand + 2, len(game.state.players["C"].zones["hand"]))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertEqual(principal == "pilot:C", drawn.ref in json.dumps(game.packet(principal, full=True)))
        self.replay(game)

    def test_actual_total_cost_locks_before_the_qualifying_creature_is_paid(self):
        game, source = self.scene(60161007)
        spell = self.add(game.engine, "Diabolic Intent", zone="hand")
        self.assert_closed(game, spell)
        self.start(game, {"A": {"B": 1}})
        offer = self.offer(game, "A", spell)
        self.assert_price(offer, {"B": 1})
        self.pay(game, "A", offer, {"B": 1}, sacrifice_cards=[source.ref])
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("B", 0))
        self.replay(game)

    def test_inclusive_battlefield_power_threshold_mutation_is_killed(self):
        game, _ = self.scene(60161011)
        spell = self.add(game.engine, "Lightning Blast", zone="hand")
        self.start(game, {"A": {"C": 3, "R": 1}})
        reduce_values = aggregate_runtime.reduce_public_characteristic_values

        def skip_exactly_four(values, reduction, *, minimum_value=None):
            minimum = minimum_value + 1 if reduction == "count_at_least" else minimum_value
            return reduce_values(values, reduction, minimum_value=minimum)

        with patch.object(aggregate_runtime, "reduce_public_characteristic_values", side_effect=skip_exactly_four):
            # Reissue the ordinary action after the mutant, preserving the game state.
            self.prepare(game)
            with self.assertRaisesRegex(AssertionError, "counts only qualifying power"):
                self.assert_price(self.offer(game, "A", spell), {"GENERIC": 2, "R": 1})

    def test_typed_power_count_and_dependency_withdrawal_fail_closed(self):
        record = self.db.lookup(self.name, fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        descriptor, = node.handlers
        aggregate = descriptor["modifier"]["multiplier"]["aggregate"]
        self.assertEqual(4, PublicCharacteristicAggregateSpec.from_dict(aggregate).minimum_value)
        for mutated in ({**aggregate, "minimum_value": True}, {**aggregate, "minimum_value": None},
                        {**aggregate, "controller_relation": "source_opponents"}):
            with self.assertRaises(ValueError):
                PublicCharacteristicAggregateSpec.from_dict(mutated)
        for text in (record.oracle_text.replace("your turn", "each turn"),
                     record.oracle_text.replace("power 4", "toughness 4"),
                     record.oracle_text.replace("or greater", "or less")):
            changed = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                          capability_profile=profile)
            self.assertNotEqual("exact", changed.status)

        game, card = self.scene(60161013)
        program, = (entry for entry in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if CONTROLLED_CREATURE_POWER_COUNT_CAPABILITY in entry.capability_dependencies)
        reduced = tuple(capability for capability in program.capability_dependencies
                        if capability != CONTROLLED_CREATURE_POWER_COUNT_CAPABILITY)
        altered = replace(program, capability_dependencies=reduced,
                          capability_closure=self.registry.closure(reduced, profile=profile).to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=profile)
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CONTROLLED_CREATURE_POWER_COUNT_CAPABILITY,
                      binding["blockers"])

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row, = (entry for entry in raw["capabilities"] if entry["id"] == CONTROLLED_CREATURE_POWER_COUNT_CAPABILITY)
        row.update(status="blocked", blockers=["withdrawn controlled creature power count"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        changed = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
        self.assertNotEqual("exact", changed.status)
        self.assertTrue(changed.material_residuals)
