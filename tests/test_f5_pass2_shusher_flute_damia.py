"""F5 Pass 2: Vexing Shusher, Disruptor Flute, and Damia, Sage of Stone.

Each card builds on its shared typed owner and remains cleanly fail-closed under
the default registry until the coordinator registers the three new capability IDs.
"""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.chosen_name_cast_costs import chosen_name_spell_cost_handler
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.controller_step_hand_refill import UPKEEP_HAND_REFILL
from quorune.rules.target_spell_counter_protection import (
    TARGET_SPELL_COUNTER_PROTECTION_CAPABILITY,
    TARGET_SPELL_COUNTER_PROTECTION_MECHANIC,
    target_spell_counter_protection_node_capabilities,
    target_spell_counter_protection_template,
)
from quorune.semantic_runtime.cast_costs import (
    active_fixed_spell_cost_reductions,
    default_cast_cost_component_registry,
)
from quorune.semantic_runtime.chosen_name_cast_costs import (
    CHOSEN_NAME_CAST_COST_CAPABILITY,
    ChosenNameSpellCostIncreaseHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.stack_counter import stack_item_can_be_countered
from scripts.build_test_database import build_fixture_database


def _build_extended_registry(base_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    sample = next(
        row for row in raw["capabilities"]
        if row["id"] == "trigger.condition.controller_end_step_hand_refill"
    )

    def make_cap(cid, rules, deps):
        row = copy.deepcopy(sample)
        row["id"] = cid
        row["official_rules"] = list(rules)
        row["dependencies"] = list(deps)
        return row

    raw["capabilities"] = [
        row for row in raw["capabilities"]
        if row["id"] not in {
            TARGET_SPELL_COUNTER_PROTECTION_CAPABILITY,
            CHOSEN_NAME_CAST_COST_CAPABILITY,
            UPKEEP_HAND_REFILL.capability,
        }
    ]
    raw["capabilities"].extend([
        make_cap(
            TARGET_SPELL_COUNTER_PROTECTION_CAPABILITY,
            ("101.2", "115.1b", "608.2b", "701.6a"),
            ("target.revalidate_resolution",),
        ),
        make_cap(
            CHOSEN_NAME_CAST_COST_CAPABILITY,
            ("109.5", "118.7a", "201.2", "601.2f", "614.12"),
            (),
        ),
        make_cap(
            UPKEEP_HAND_REFILL.capability,
            ("121.1", "503.1a", "603.4", "603.8"),
            (
                "trigger.condition.fixed_public_state",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
                "zone.draw.library_to_hand",
            ),
        ),
    ])
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base_registry.evidence_fingerprint)
    return extended


class F5Pass2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "f5-pass2.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/f5-pass2-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.base_registry = load_default_capability_registry()
        cls.registry = _build_extended_registry(cls.base_registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "F5 Pass 2 witness",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    def _activate_shusher(self, game, seat, shusher, target_ref):
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        match = next(row for row in actions if row["id"].startswith(f"activate:{shusher.ref}:"))
        result = game.act(
            f"pilot:{seat}",
            {
                "action_id": match["id"],
                "targets": [target_ref],
                "cost_option": "complex-1",
                "pay": "auto",
            },
        )
        self.assertTrue(result.ok, result.summary)
        return result

    def _register_extended(self, engine, card):
        programs = generated_programs(
            self.db,
            self.db.lookup(card.printed_name, fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        for program in programs:
            engine.semantics.put(program)
        return programs

    def test_fail_closed_under_default_registry_and_exact_when_registered(self):
        expected = (
            ("Vexing Shusher", TARGET_SPELL_COUNTER_PROTECTION_CAPABILITY, 2),
            ("Disruptor Flute", CHOSEN_NAME_CAST_COST_CAPABILITY, 4),
            ("Damia, Sage of Stone", UPKEEP_HAND_REFILL.capability, 3),
        )
        for name, capability, program_count in expected:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                stripped_raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                stripped_raw["capabilities"] = [row for row in stripped_raw["capabilities"] if row["id"] != capability]
                stripped_reg = CapabilityRegistry(stripped_raw)
                stripped_reg.mark_evidence_verified(self.base_registry.evidence_fingerprint)
                default_ir = compile_oracle_card(
                    record,
                    capability_registry=stripped_reg,
                    capability_profile="commander_review",
                ).to_dict()
                self.assertEqual("partial", default_ir["status"])
                self.assertEqual(1, default_ir["material_residual_count"])
                blockers = default_ir["faces"][0]["residuals"][0]["blockers"]
                self.assertIn(f"capability:missing:{capability}", blockers)

                ext_ir = compile_oracle_card(
                    record,
                    capability_registry=self.base_registry,
                    capability_profile="commander_review",
                ).to_dict()
                self.assertEqual("exact", ext_ir["status"])
                self.assertEqual(0, ext_ir["material_residual_count"])

                if name == "Disruptor Flute":
                    with (
                        patch("quorune.semantic_runtime.cast_costs.load_default_capability_registry", return_value=self.registry),
                        patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.registry),
                    ):
                        default_cast_cost_component_registry.cache_clear()
                        try:
                            programs = generated_programs(
                                self.db,
                                record,
                                capability_registry=self.registry,
                                capability_profile="commander_review",
                                trust_level="trusted",
                            )
                        finally:
                            default_cast_cost_component_registry.cache_clear()
                else:
                    programs = generated_programs(
                        self.db,
                        record,
                        capability_registry=self.registry,
                        capability_profile="commander_review",
                        trust_level="trusted",
                    )
                self.assertEqual(program_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))

    def test_negative_guards_for_all_three_owners(self):
        # Vexing Shusher guards
        self.assertIsNone(target_spell_counter_protection_template("Target creature can't be countered."))
        self.assertEqual(
            (),
            target_spell_counter_protection_node_capabilities(
                effects=({"op": "protect_stack_spell_from_counter", "schema_version": 1, "stack": "$target.0"},),
                target_schema={"zones": ["stack"], "categories": ["ability"], "source_exclusion": True, "count": 1},
                mechanic_ids=(TARGET_SPELL_COUNTER_PROTECTION_MECHANIC,),
            ),
        )
        # Disruptor Flute guards
        self.assertIsNone(chosen_name_spell_cost_handler("Spells with the chosen name cost {0} more to cast."))
        self.assertIsNone(chosen_name_spell_cost_handler("Spells with the chosen name cost {11} more to cast."))
        self.assertIsNone(chosen_name_spell_cost_handler("Spells with the chosen name cost {3} less to cast."))
        self.assertIsNotNone(chosen_name_spell_cost_handler("Spells with the chosen name cost {3} more to cast."))
        with self.assertRaises(SemanticNodeError):
            ChosenNameSpellCostIncreaseHandler().validate({
                "handler_id": "cost.spell.chosen-name-generic-increase.v1",
                "schema_version": 1,
                "event": "cast.cost.modify",
                "player_scope": "all_players",
                "amount": -2,
            })
        # Damia upkeep refill guards
        with self.assertRaises(ValueError):
            UPKEEP_HAND_REFILL.hand_condition(0)
        with self.assertRaises(ValueError):
            UPKEEP_HAND_REFILL.hand_condition(21)

    def test_vexing_shusher_protects_target_spell_from_counterspell_and_replays(self):
        with (
            patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.registry),
        ):
            game = self.session(75590201)
            shusher = self.add(game.engine, "Vexing Shusher")
            self._register_extended(game.engine, shusher)
            bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand")
            counterspell = self.add(game.engine, "Counterspell", seat="B", zone="hand")
            self.assert_closed(game, counterspell)
            self.prepare(game, actor="A", active="A", mana={"C": 1, "G": 2, "R": 2})
            game.state.players["B"].mana_pool.update({"U": 2})
            self.checkpoint(game)

            self.cast_for(game, "A", bears)
            bears_item = game.state.stack[-1]
            self.assertTrue(stack_item_can_be_countered(game.engine, bears_item))

            self.priority(game, "B")
            self.cast_for(game, "B", counterspell, [bears_item.ref])
            self.priority(game, "A")
            self._activate_shusher(game, "A", shusher, bears_item.ref)
            self.resolve_top(game)
            self.assertFalse(stack_item_can_be_countered(game.engine, bears_item))
            self.assertTrue(
                any(event.code == "stack.counter_protection.applied" for event in game.state.events)
            )
            game = self.replay(game, load=True)

            # Counterspell resolves and fails to counter Grizzly Bears.
            self.resolve_top(game)
            self.assertEqual("graveyard", game.state.cards[counterspell.object_id].zone)
            self.resolve_top(game)
            self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)

    def test_disruptor_flute_increases_chosen_name_cost_only_for_matching_spells(self):
        with (
            patch("quorune.semantic_runtime.cast_costs.load_default_capability_registry", return_value=self.registry),
            patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.registry),
        ):
            default_cast_cost_component_registry.cache_clear()
            try:
                game = self.session(75590202)
                flute = self.add(game.engine, "Disruptor Flute")
                self._register_extended(game.engine, flute)
                bears_a = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand")
                bears_b = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
                bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")

                # No chosen name yet: no cost increase.
                self.assertEqual(
                    (),
                    active_fixed_spell_cost_reductions(game.engine, "A", bears_a),
                )

                # Choose Grizzly Bears: +3 generic applies to BOTH A and B, not Lightning Bolt.
                game.state.cards[flute.object_id].annotations["chosen_name"] = "Grizzly Bears"
                for seat, card in (("A", bears_a), ("B", bears_b)):
                    mods = active_fixed_spell_cost_reductions(game.engine, seat, card)
                    self.assertEqual(1, len(mods))
                    self.assertEqual((("GENERIC", 3),), mods[0].mana_adjustment)
                self.assertEqual(
                    (),
                    active_fixed_spell_cost_reductions(game.engine, "B", bolt),
                )
            finally:
                default_cast_cost_component_registry.cache_clear()

    def test_damia_upkeep_hand_refill_intervening_if_and_draw_step_skip(self):
        with (
            patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.registry),
        ):
            game = self.session(75590203)
            damia = self.add(game.engine, "Damia, Sage of Stone")
            self._register_extended(game.engine, damia)
            # Trim A's hand to exactly 2 cards.
            while len(game.state.players["A"].zones["hand"]) > 2:
                game.engine.move_card(
                    game.state.players["A"].zones["hand"][-1],
                    "graveyard",
                    reason="test setup",
                )
            self.assertEqual(2, len(game.state.players["A"].zones["hand"]))
            for seat in "BCD":
                while len(game.state.players[seat].zones["hand"]) > 5:
                    game.engine.move_card(
                        game.state.players[seat].zones["hand"][-1],
                        "graveyard",
                        reason="test hand size",
                    )
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={})

            # Advance to A's next turn upkeep (D's turn -> A's turn)
            self.until(game, lambda g: g.state.active_player == "B" and g.state.phase == "precombat_main")
            self.until(game, lambda g: g.state.active_player == "C" and g.state.phase == "precombat_main")
            self.until(game, lambda g: g.state.active_player == "D" and g.state.phase == "precombat_main")
            self.until(
                game,
                lambda g: g.state.active_player == "A" and g.state.step == "upkeep" and self.trigger_count(g, damia) == 1,
            )
            game = self.replay(game, load=True)
            self.resolve(game)
            # Drew 7 - 2 = 5 cards.
            self.assertEqual(7, len(game.state.players["A"].zones["hand"]))
            # Draw step is skipped by Damia's static ability, so hand stays at 7 in main phase.
            self.until(game, lambda g: g.state.active_player == "A" and g.state.phase == "precombat_main")
            self.assertEqual(7, len(game.state.players["A"].zones["hand"]))

            # On A's following upkeep with 7 cards in hand, intervening-if prevents triggering.
            start = game.state.event_sequence
            self.until(game, lambda g: g.state.active_player == "B" and g.state.phase == "precombat_main")
            self.until(game, lambda g: g.state.active_player == "C" and g.state.phase == "precombat_main")
            self.until(game, lambda g: g.state.active_player == "D" and g.state.phase == "precombat_main")
            self.until(game, lambda g: g.state.active_player == "A" and g.state.phase == "precombat_main")
            self.assertEqual(7, len(game.state.players["A"].zones["hand"]))
            damia_triggers = [
                event for event in game.state.events
                if event.event_id > start and event.code == "stack.trigger" and event.details.get("source") == damia.ref
            ]
            self.assertEqual([], damia_triggers)
            self.replay(game, load=True)
