"""Batch 6 Wave 2: The Flux, Spellbreaker Behemoth, Steel-Plume Marshal, and Shuri."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_resolution_mana import fixed_resolution_mana_effect_template
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.static_cast_rule_templates import static_cast_rule_handler
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.static_cast_rules import (
    STATIC_UNCOUNTERABLE_HANDLER_ID,
    StaticCastRuleHandler,
    StaticCastRuleKind,
    static_stack_item_uncounterable,
)
from quorune.semantic_runtime.context import SemanticNodeError
from scripts.build_test_database import build_fixture_database


class Batch6Wave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b6-w2.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b6-w2-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 6 Wave 2 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    @staticmethod
    def _pt(game, card):
        data = game.engine._effective_card_data(game.state.cards[card.object_id])
        return (int(data["power"]), int(data["toughness"]))

    def _assert_requires_status_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status, f"{record.name} should fail closed without {capability_id}")
        self.assertTrue(ir.material_residuals)

    def test_b6_w2_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("The Flux", 6, "mana.production.fixed_resolution"),
            ("Spellbreaker Behemoth", 2, "stack.counter.prohibition.fixed_query_static"),
            ("Steel-Plume Marshal", 2, "continuous.resolution.fixed_characteristics_until_end_of_turn"),
            ("Shuri, the Black Panther", 2, "resolution.effect_program.sequential_public_conditions"),
        )
        for name, program_count, required_cap in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual(program_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                self._assert_requires_status_capability(record, required_cap)

    def test_negative_template_and_descriptor_guards(self):
        # Word-number fixed mana bundle bounds.
        bundle = fixed_resolution_mana_effect_template("Add six {R}.")
        self.assertIsNotNone(bundle)
        self.assertEqual(
            ({"op": "mana", "player": "$controller", "color": "R", "amount": 6, "source": "$source"},),
            bundle[1],
        )
        self.assertIsNone(fixed_resolution_mana_effect_template("Add eleven {R}."))
        self.assertIsNone(fixed_resolution_mana_effect_template("Add zero {R}."))

        # Spellbreaker Behemoth descriptor rejects mutations fail-closed.
        handler = static_cast_rule_handler(
            "Creature spells you control with power 5 or greater can't be countered.",
            source_name="Spellbreaker Behemoth",
        )
        self.assertIsNotNone(handler)
        _template, descriptor, _cap = handler
        validator = StaticCastRuleHandler(
            STATIC_UNCOUNTERABLE_HANDLER_ID,
            StaticCastRuleKind.UNCOUNTERABLE,
            ("stack.counter.prohibition.fixed_query_static",),
        )
        validator.validate(descriptor)
        for mutation in (
            {**descriptor, "scope": "all_players"},
            {**descriptor, "affects_abilities": True},
            {**descriptor, "queries": [{"excluded_types": ["land"]}]},
            {**descriptor, "zones": ["graveyard"]},
            {**descriptor, "handler_id": STATIC_UNCOUNTERABLE_HANDLER_ID, "kind": "cast_prohibition"},
        ):
            with self.assertRaises(SemanticNodeError):
                validator.validate(mutation)
        # Other power thresholds stay uncompiled until generalized safely.
        self.assertIsNone(
            static_cast_rule_handler(
                "Creature spells you control with power 4 or greater can't be countered.",
                source_name="Spellbreaker Behemoth",
            )
        )

    def test_the_flux_chapter_6_adds_six_red_and_replays(self):
        game = self.session(76020101)
        game.state.config.semantic_policy = "trusted_only"
        flux = self.add(game.engine, "The Flux")
        self.assert_closed(game, flux)
        flux.counters["lore"] = 5
        self.prepare(game, actor="A", active="A", mana={})
        # Trigger chapter 6 via normal lore counter placement before checkpoint.
        from quorune.counter_placement import CounterPlacementRequest, place_counters
        place_counters(
            game.engine,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=flux.object_id,
                    counter_name="lore",
                    amount=1,
                    placing_player="A",
                    source_ref=flux.ref,
                    effect_generated=False,
                ),
            ),
            reason="test chapter 6",
        )
        game.engine._stabilize()
        self.assertEqual(1, self.trigger_count(game, flux))
        self.checkpoint(game)

        self.resolve(game)
        self.assertEqual(6, game.state.players["A"].mana_pool["R"])
        self.replay(game, load=True)

    def test_spellbreaker_behemoth_protects_power_5_creature_not_power_2_and_replays(self):
        game = self.session(76020102)
        game.state.config.semantic_policy = "trusted_only"
        behemoth = self.add(game.engine, "Spellbreaker Behemoth")
        self.assert_closed(game, behemoth)
        dreadmaw = self.add(game.engine, "Colossal Dreadmaw", zone="hand", ref="big-dino")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand", ref="small-bear")
        counter_big = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="cs-big")
        counter_small = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="cs-small")
        self.prepare(game, actor="A", active="A", mana={"G": 6, "C": 6})
        game.state.players["B"].mana_pool["U"] = 4
        self.checkpoint(game)

        # Power 6 creature spell is uncounterable.
        self.cast_for(game, "A", dreadmaw)
        big_item = game.state.stack[-1]
        self.assertTrue(static_stack_item_uncounterable(game.engine, big_item))
        # A passes priority to B; B casts Counterspell, which fails to counter Dreadmaw.
        self.assertTrue(game.act("pilot:A", {"action_id": "pass"}).ok)
        cast_cs_big = game.act("pilot:B", {"action_id": f"cast:{counter_big.ref}", "pay": "auto", "targets": [big_item.ref]})
        self.assertTrue(cast_cs_big.ok, cast_cs_big.summary)
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[dreadmaw.object_id].zone)

        # Power 2 creature spell is NOT protected and IS countered.
        self.cast_for(game, "A", bear)
        small_item = game.state.stack[-1]
        self.assertFalse(static_stack_item_uncounterable(game.engine, small_item))
        self.assertTrue(game.act("pilot:A", {"action_id": "pass"}).ok)
        cast_cs_small = game.act("pilot:B", {"action_id": f"cast:{counter_small.ref}", "pay": "auto", "targets": [small_item.ref]})
        self.assertTrue(cast_cs_small.ok, cast_cs_small.summary)
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_steel_plume_marshal_buffs_other_attacking_flyers_only_and_replays(self):
        game = self.session(76020103)
        game.state.config.semantic_policy = "trusted_only"
        marshal = self.add(game.engine, "Steel-Plume Marshal")
        self.assert_closed(game, marshal)
        atk_crow = self.add(game.engine, "Storm Crow", ref="atk-crow")
        idle_crow = self.add(game.engine, "Storm Crow", ref="idle-crow")
        atk_bear = self.add(game.engine, "Grizzly Bears", ref="atk-bear")
        for creature in (marshal, atk_crow, idle_crow, atk_bear):
            creature.entered_battlefield_turn_sequence = -1
            creature.acquired_control_turn_count = -1
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)

        self.attack(game, [(marshal, "B"), (atk_crow, "B"), (atk_bear, "B")])
        self.until(game, lambda g: self.trigger_count(g, marshal) == 1)
        self.resolve(game)
        game.engine._stabilize()
        self.assertEqual((3, 4), self._pt(game, atk_crow))
        self.assertEqual((3, 3), self._pt(game, marshal))
        self.assertEqual((1, 2), self._pt(game, idle_crow))
        self.assertEqual((2, 2), self._pt(game, atk_bear))
        self.replay(game, load=True)

    def test_shuri_dual_artifact_thresholds_and_replays(self):
        for artifact_count, expect_draw, expect_pump in ((2, 0, False), (3, 1, False), (6, 1, True)):
            with self.subTest(artifacts=artifact_count):
                game = self.session(76020110 + artifact_count)
                game.state.config.semantic_policy = "trusted_only"
                shuri = self.add(game.engine, "Shuri, the Black Panther")
                self.assert_closed(game, shuri)
                shuri.entered_battlefield_turn_sequence = -1
                shuri.acquired_control_turn_count = -1
                for idx in range(artifact_count):
                    self.add(game.engine, "Sol Ring", ref=f"ring-{idx}")
                self.prepare(game, actor="A", active="A", mana={})
                hand_before = len(game.state.players["A"].zones["hand"])
                base_pt = self._pt(game, shuri)
                self.checkpoint(game)

                self.attack(game, [(shuri, "B")])
                self.until(game, lambda g: self.trigger_count(g, shuri) == 1)
                self.resolve(game)
                game.engine._stabilize()
                self.assertEqual(hand_before + expect_draw, len(game.state.players["A"].zones["hand"]))
                expected_pt = (base_pt[0] + 2, base_pt[1] + 2) if expect_pump else base_pt
                self.assertEqual(expected_pt, self._pt(game, shuri))
                self.replay(game, load=True)
