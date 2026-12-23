"""Focused compiler, guard, behavioral, and replay tests for Batch 3 Wave 5."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.activated_costs import parse_compiled_activated_abilities
from quorune.compiler.bound_effect_programs import _target_controller_fixed_result_program
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.continuous_conditions import FixedPublicStateConditionKind
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import _effect_template as effect_template, compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.exile_unless_subtype_life import (
    CREATURE_TARGET,
    DEPENDENCIES as EXILE_LIFE_DEPS,
    ExileUnlessSubtypeLifeIntent,
    commit_exile_unless_subtype_life,
    exile_unless_subtype_life_effect,
    exile_unless_subtype_life_node_capabilities,
    validate_exile_unless_subtype_life,
)
from quorune.rules.target_set_result_sequences import target_set_result_sequence_capabilities
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


class Batch3Wave5Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w5.sqlite3"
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

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def _assert_exact_closed_bound(self, name: str):
        record = self.pinned_db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, (name, ir.material_residuals))
        self.assertEqual((), ir.material_residuals, name)
        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
        self.assertEqual([], program.trust_closure.get("blockers"), name)
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"), name)
        return record, ir, program

    def test_all_four_wave5_cards_compile_exact_and_bind_strictly(self):
        # 1. Dalek Drone
        _, dalek_ir, _ = self._assert_exact_closed_bound("Dalek Drone")
        enter_node = dalek_ir.faces[0].nodes[1]
        self.assertEqual("permanent.enter.self", enter_node.event)
        self.assertEqual("bound-effect-program-v1", enter_node.template_id)
        self.assertEqual("destroy", enter_node.effects[0]["op"])
        self.assertEqual("lose_life", enter_node.effects[1]["op"])
        self.assertEqual(3, enter_node.effects[1]["amount"])
        self.assertEqual("opponent", enter_node.target_schema["controller_relation"])

        # 2. Bretagard Stronghold (and preserve Activate only as a sorcery!)
        bret_rec, bret_ir, _ = self._assert_exact_closed_bound("Bretagard Stronghold")
        act_node = bret_ir.faces[0].nodes[2]
        self.assertEqual("shared-target-set-result-sequence-v1", act_node.template_id)
        self.assertEqual(2, act_node.target_schema["up_to"])
        self.assertEqual("you", act_node.target_schema["controller_relation"])
        self.assertEqual(["Vigilance", "Lifelink"], list(act_node.effects[1]["keywords"]))
        abilities = parse_compiled_activated_abilities(
            card_name=bret_rec.name, oracle_text=bret_rec.oracle_text, keywords=bret_rec.keywords,
        )
        sorcery_abilities = [ab for ab in abilities if ab.sorcery_speed]
        self.assertEqual(1, len(sorcery_abilities))
        self.assertTrue(sorcery_abilities[0].tap_source)
        self.assertTrue(sorcery_abilities[0].sacrifice_source)

        # 3. Butterbur, Bree Innkeeper
        _, butterbur_ir, _ = self._assert_exact_closed_bound("Butterbur, Bree Innkeeper")
        step_node = butterbur_ir.faces[0].nodes[0]
        self.assertEqual("step.begin", step_node.event)
        self.assertEqual("create_token", step_node.effects[0]["op"])
        self.assertEqual("Food Token", step_node.effects[0]["name"])
        cond = step_node.event_condition["all"][1]["condition"]
        self.assertEqual("query_count_at_most", cond["kind"])
        self.assertEqual(0, cond["amount"])
        self.assertEqual(["food"], list(cond["quantity"]["query"]["subtypes_all"]))

        # 4. Dire Tactics
        _, dire_ir, _ = self._assert_exact_closed_bound("Dire Tactics")
        dire_node = dire_ir.faces[0].nodes[0]
        self.assertEqual("resolve", dire_node.event)
        self.assertEqual((exile_unless_subtype_life_effect("human"),), dire_node.effects)
        self.assertEqual(CREATURE_TARGET, dire_node.target_schema)
        for cap in EXILE_LIFE_DEPS:
            self.assertIn(cap, dire_node.capability_dependencies)

    def test_wave5_guards_fail_closed(self):
        # Dalek Drone guard: "That player" must reject non-opponent target schemas.
        rejected = _target_controller_fixed_result_program(
            ("Destroy target creature.", "That player loses 3 life."),
            lambda text: effect_template(text, card_name="Dalek Drone"),
        )
        self.assertIsNone(rejected)

        # Butterbur guard: Food singular artifact subtype compiles; unlisted/invalid nouns fail closed.
        elf = fixed_public_state_condition("you don't control an Elf", source_name="Test")
        self.assertIsNotNone(elf)
        self.assertEqual(("elf",), elf.quantity.query.subtypes_all)
        wolf = fixed_public_state_condition("you don't control a Wolf", source_name="Test")
        self.assertIsNotNone(wolf)
        self.assertEqual(("wolf",), wolf.quantity.query.subtypes_all)
        self.assertIsNone(fixed_public_state_condition("you don't control a Foobar", source_name="Test"))
        self.assertIsNone(fixed_public_state_condition("you don't control a creature with flying", source_name="Test"))
        food = fixed_public_state_condition("you don't control a Food", source_name="Test")
        self.assertIsNotNone(food)
        self.assertEqual(FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST, food.kind)
        self.assertEqual(("food",), food.quantity.query.subtypes_all)

        # Bretagard Stronghold guard: mismatched keyword/amount/target count returns empty caps.
        _, bret_ir, _ = self._assert_exact_closed_bound("Bretagard Stronghold")
        node = bret_ir.faces[0].nodes[2]
        self.assertEqual((), target_set_result_sequence_capabilities(
            effects=({"op": "place_counters_on_targets", "schema_version": 2, "cards": "$targets",
                       "maximum_targets": 2, "source": "$source", "counter": "+1/+1", "amount": 2},
                      node.effects[1]),
            target_schema=node.target_schema,
            mechanic_ids=node.mechanics,
        ))

        # Dire Tactics guard: malformed marker / non-canonical subtype / unmaterialized ref.
        valid = exile_unless_subtype_life_effect("human")
        self.assertEqual("human", validate_exile_unless_subtype_life(valid))
        with self.assertRaises(ValueError):
            validate_exile_unless_subtype_life({**valid, "extra": 1})
        with self.assertRaises(ValueError):
            validate_exile_unless_subtype_life(valid, materialized=True)
        with self.assertRaises(ValueError):
            exile_unless_subtype_life_effect("not_a_subtype")
        self.assertEqual((), exile_unless_subtype_life_node_capabilities(
            (valid,), {**CREATURE_TARGET, "controller_relation": "opponent"}, ("exile", "cr-115-targets", "cr-119-life"),
        ))

    def test_dire_tactics_runtime_subtype_control_and_self_exile_cr608_2h(self):
        # Case 1: Controller has NO Human -> loses life equal to target's toughness (2).
        game = self.session(7409921)
        engine = game.engine
        bear = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="BF-BEAR1")
        before_life = engine.state.players["A"].life
        commit_exile_unless_subtype_life(
            engine,
            ExileUnlessSubtypeLifeIntent(
                actor="A", object_ref=bear.ref, reason="Dire Tactics", subtype="human",
            ),
        )
        self.assertEqual("exile", bear.zone)
        self.assertEqual(before_life - 2, engine.state.players["A"].life)

        # Case 2: Controller controls a Human -> loses 0 life.
        game2 = self.session(7409922)
        engine2 = game2.engine
        self.add(engine2, "Generic Bound Body", seat="A", zone="battlefield", ref="BF-HUM2")  # Creature — Human
        opp_bear = self.add(engine2, "Grizzly Bears", seat="B", zone="battlefield", ref="BF-BEAR2")
        before_life2 = engine2.state.players["A"].life
        commit_exile_unless_subtype_life(
            engine2,
            ExileUnlessSubtypeLifeIntent(
                actor="A", object_ref=opp_bear.ref, reason="Dire Tactics", subtype="human",
            ),
        )
        self.assertEqual("exile", opp_bear.zone)
        self.assertEqual(before_life2, engine2.state.players["A"].life)

        # Case 3 (CR 608.2h): Exiling your OWN sole Human checks control AFTER exile -> loses its toughness!
        game3 = self.session(7409923)
        engine3 = game3.engine
        own_human = self.add(engine3, "Generic Bound Body", seat="A", zone="battlefield", ref="BF-HUM3")
        expected_loss = int(engine3._effective_card_data(own_human)["toughness"])
        before_life3 = engine3.state.players["A"].life
        commit_exile_unless_subtype_life(
            engine3,
            ExileUnlessSubtypeLifeIntent(
                actor="A", object_ref=own_human.ref, reason="Dire Tactics", subtype="human",
            ),
        )
        self.assertEqual("exile", own_human.zone)
        self.assertEqual(before_life3 - expected_loss, engine3.state.players["A"].life)

        # Replay determinism on a clean session record.
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
