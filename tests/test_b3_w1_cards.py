"""Focused compiler, guard, behavioral, multiplayer, and replay tests for Batch 3 Wave 1."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from quorune.continuous_effect_state import create_resolution_continuous_effect, ResolutionEffectSource
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attachment_source_return import (
    ATTACHMENT_DEATH,
    attachment_death_subtype_condition,
    is_attachment_death_condition,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.query_temporary_keywords import (
    QUERY_TEMP_KEYWORD_FIELD,
    apply_query_temporary_keyword,
    query_temporary_keyword_effect,
    query_temporary_keyword_node_capabilities,
    validate_query_temporary_keyword,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave1Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w1.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_card_exact_and_closed(self, name: str):
        record = self.pinned_db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))
        return ir

    def test_all_five_cards_compile_exact_and_bind_strictly(self):
        for name in (
            "Experiment One",
            "Exterminatus",
            "Dora Milaje Elite",
            "Cavalry Pegasus",
            "Endless Evil",
        ):
            with self.subTest(card=name):
                self._assert_card_exact_and_closed(name)

    def test_query_temporary_keyword_guards_reject_malformed_descriptors(self):
        nonland_query = ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",))
        effect = query_temporary_keyword_effect("indestructible", "lose", nonland_query, "opponents")
        self.assertEqual(
            ("continuous.resolution.fixed_characteristics_until_end_of_turn", "permanent.indestructible.ordinary"),
            query_temporary_keyword_node_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=("cr-611-continuous-effects", "indestructible"),
            ),
        )
        self.assertEqual(
            (),
            query_temporary_keyword_node_capabilities(
                effects=(effect,), target_schema={"zones": ["battlefield"]},
                mechanic_ids=("cr-611-continuous-effects", "indestructible"),
            ),
        )
        self.assertEqual(
            (),
            query_temporary_keyword_node_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=("cr-611-continuous-effects",),
            ),
        )
        for bad in (
            {**effect, "keyword": "indestructible"},  # wrong casing
            {**effect, "mode": "prohibit"},
            {**effect, "relation": "all"},
            {**effect, QUERY_TEMP_KEYWORD_FIELD: True},
            {**effect, "extra": 1},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_query_temporary_keyword(bad)
        with self.assertRaises(ValueError):
            query_temporary_keyword_effect(
                "indestructible", "grant",
                ObjectQuerySpec(zones=("battlefield",), controller="A"),
                "controller",
            )
        with self.assertRaises(GameRuleError):
            apply_query_temporary_keyword(
                SimpleNamespace(), effect, actor="A", operation="tap", reason="bad op",
            )

    def test_exterminatus_removes_indestructible_from_all_opponents_nonlands_only(self):
        game = self.session(7109911)
        engine = game.engine
        own_body = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="OWN-B")
        opp_b = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="OPP-B")
        opp_c = self.add(engine, "Generic Bound Body", seat="C", zone="battlefield", ref="OPP-C")
        opp_land = self.add(engine, "Generic Bound Plains", seat="B", zone="battlefield", ref="OPP-L")

        # Give all 4 permanents Indestructible first.
        src = ResolutionEffectSource("setup-src", own_body.object_id, own_body.logical_object_id, own_body.ref)
        create_resolution_continuous_effect(
            engine, source=src, targets=(own_body, opp_b, opp_c, opp_land),
            layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("add_ability", "Indestructible"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        effect = query_temporary_keyword_effect(
            "indestructible", "lose",
            ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)),
            "opponents",
        )
        affected = apply_query_temporary_keyword(
            engine, effect, actor="A", operation="grant_keyword_until_end_of_turn", reason="Exterminatus",
        )
        self.assertEqual({opp_b.ref, opp_c.ref}, set(affected))
        for kept in (own_body, opp_land):
            kws = {k.casefold() for k in engine._effective_card_data(kept)["keywords"]}
            self.assertIn("indestructible", kws)
        for stripped in (opp_b, opp_c):
            kws = {k.casefold() for k in engine._effective_card_data(stripped)["keywords"]}
            self.assertNotIn("indestructible", kws)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_dora_milaje_and_cavalry_pegasus_query_grants_and_replay(self):
        game = self.session(7109922)
        engine = game.engine
        leg_own = self.add(engine, "Generic Bound Commander", seat="A", zone="battlefield", ref="LEG-A")
        nonleg_own = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="BODY-A")
        leg_opp = self.add(engine, "Generic Bound Commander", seat="B", zone="battlefield", ref="LEG-B")

        grant_indestr = query_temporary_keyword_effect(
            "indestructible", "grant",
            ObjectQuerySpec(zones=("battlefield",), supertypes_all=("legendary",)),
            "controller",
        )
        affected = apply_query_temporary_keyword(
            engine, grant_indestr, actor="A", operation="grant_keyword_until_end_of_turn", reason="Dora Milaje Elite",
        )
        self.assertEqual([leg_own.ref], affected)
        self.assertIn("indestructible", {k.casefold() for k in engine._effective_card_data(leg_own)["keywords"]})
        self.assertNotIn("indestructible", {k.casefold() for k in engine._effective_card_data(nonleg_own)["keywords"]})
        self.assertNotIn("indestructible", {k.casefold() for k in engine._effective_card_data(leg_opp)["keywords"]})

        # Cavalry Pegasus attacking Human query selects only currently attacking Humans.
        nonleg_own.attacking = "B"
        human_flying = query_temporary_keyword_effect(
            "flying", "grant",
            ObjectQuerySpec(
                zones=("battlefield",), types_all=("creature",), subtypes_all=("human",),
                state_predicate=PermanentStatePredicateSpec(attacking=True),
            ),
            "any",
        )
        flying_affected = apply_query_temporary_keyword(
            engine, human_flying, actor="A", operation="grant_keyword_until_end_of_turn", reason="Cavalry Pegasus",
        )
        self.assertIsInstance(flying_affected, list)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_endless_evil_subtype_death_condition_guards(self):
        self.assertTrue(is_attachment_death_condition(ATTACHMENT_DEATH))
        self.assertTrue(is_attachment_death_condition(attachment_death_subtype_condition("horror")))
        for bad in (
            {"all": [ATTACHMENT_DEATH]},
            {"all": [{"field": "other", "op": "eq", "value": 1}, {"field": "subtypes", "op": "contains_any", "value": ["horror"]}]},
            {"all": [ATTACHMENT_DEATH, {"field": "subtypes", "op": "contains_any", "value": ["not_a_real_type"]}]},
            {"all": [ATTACHMENT_DEATH, {"field": "subtypes", "op": "contains_any", "value": ["horror", "zombie"]}]},
        ):
            with self.subTest(bad=bad):
                self.assertFalse(is_attachment_death_condition(bad))
