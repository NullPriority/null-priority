"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 2."""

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
from quorune.compiler.damage_templates import fixed_damage_effect_template
from quorune.compiler.fixed_public_action_event_bindings import _public_attack_spec
from quorune.compiler.fixed_public_event_trigger_bindings import _damage_subject_condition
from quorune.compiler.trigger_result_templates import bound_trigger_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_damage_set import snapshot_fixed_damage_set
from quorune.fixed_damage_set_model import (
    FixedDamageSetError,
    FixedDamageSetSpec,
    PermanentControllerRelation,
    PermanentDamageGroup,
    TargetPlayerDamageGroup,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import _effect_template as effect_template, compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_capability_shapes import fixed_damage_node_capabilities
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError
from quorune.semantic_runtime.fixed_damage_set_handlers import FixedDamageSetHandler as DealFixedDamageSetHandler
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
WAVE2_CARDS = (
    "Chandra, Bold Pyromancer",
    "Chainflail Centipede",
    "Cabal Slaver",
)


class Batch10Wave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w2.sqlite3"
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
        return ir, program

    def test_wave2_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE2_CARDS:
            with self.subTest(card=name):
                self._assert_exact_closed_bound(name)

    def test_target_player_damage_group_guards_fail_closed(self):
        group = TargetPlayerDamageGroup(target="$target.0")
        self.assertEqual(group, FixedDamageSetSpec.from_dict({"groups": [group.to_dict()]}).groups[0])
        opp_group = TargetPlayerDamageGroup(target="$target.0", allow_controller=False)
        self.assertEqual(opp_group, FixedDamageSetSpec.from_dict({"groups": [opp_group.to_dict()]}).groups[0])

        for bad in (
            {"kind": "target_player", "schema_version": 2, "target": "$target.0"},
            {"kind": "target_player", "schema_version": 1, "target": ""},
            {"kind": "target_player", "schema_version": 1, "target": "$target.0", "allow_controller": "yes"},
            {"kind": "target_player", "schema_version": 1, "target": "$target.0", "extra": 1},
        ):
            with self.subTest(bad=bad), self.assertRaises(FixedDamageSetError):
                FixedDamageSetSpec.from_dict({"groups": [bad]})

        # Compiler rejects opponent self-targeting and admits player self-targeting
        tpl = fixed_damage_effect_template(
            "Chandra deals 10 damage to target player and each creature and planeswalker they control.",
            card_name="Chandra, Bold Pyromancer",
        )
        self.assertIsNotNone(tpl)
        caps = fixed_damage_node_capabilities(
            effects=tpl.compiled()[1],
            target_schema=tpl.compiled()[2],
            mechanic_ids=tpl.compiled()[3],
        )
        self.assertIn("damage.result.player_life", caps)
        self.assertIn("damage.result.multitype_permanent", caps)
        self.assertIn("target.revalidate_resolution", caps)

    def test_target_player_damage_group_simultaneous_snapshot_and_opponent_guard(self):
        game = self.session(20261011)
        engine = game.engine
        b_creature = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="B_CR")
        a_creature = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="A_CR")

        spec = FixedDamageSetSpec((
            TargetPlayerDamageGroup(target="B", allow_controller=True),
            PermanentDamageGroup(
                query=ObjectQuerySpec(zones=("battlefield",), types_any=("creature", "planeswalker")),
                controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                target_controller="B",
            ),
        ))
        snap = snapshot_fixed_damage_set(engine, actor="A", spec=spec)
        identities = {recipient.identity for recipient in snap.recipients}
        self.assertIn("player:B", identities)
        self.assertIn(f"permanent:{b_creature.logical_object_id}", identities)
        self.assertNotIn("player:A", identities)
        self.assertNotIn(f"permanent:{a_creature.logical_object_id}", identities)

        # allow_controller=False must fail closed when targeting actor A
        handler = DealFixedDamageSetHandler()
        ctx = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="test-damage",
            seats=("A", "B"),
            active_seats=("A", "B"),
            apnap_order=("A", "B"),
        )
        opp_effect = {
            "op": "damage_fixed_set",
            "source": "SRC",
            "amount": 3,
            "groups": [
                TargetPlayerDamageGroup(target="A", allow_controller=False).to_dict(),
                PermanentDamageGroup(
                    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                    controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                    target_controller="A",
                ).to_dict(),
            ],
        }
        with self.assertRaises(SemanticNodeError):
            handler.lower(opp_effect, ctx)

        # allow_controller=True must succeed when targeting actor A
        player_effect = {
            **opp_effect,
            "groups": [
                TargetPlayerDamageGroup(target="A", allow_controller=True).to_dict(),
                opp_effect["groups"][1],
            ],
        }
        plan = handler.lower(player_effect, ctx)
        self.assertEqual(1, len(plan.intents))
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))

    def test_chainflail_centipede_attack_pump_binding_and_guards(self):
        spec = _public_attack_spec(
            "Whenever this creature or equipped creature attacks, it gets +2/+0 until end of turn."
        )
        self.assertIsNotNone(spec)
        self.assertEqual("source_or_equipped_attack_power", spec.variant)
        binding = SimpleNamespace(
            event=SimpleNamespace(value=spec.event),
            variant=spec.variant,
            active_zone=spec.active_zone,
            body=spec.body,
        )
        compiled, optional = bound_trigger_effect_template(
            binding, spec.body,
            card_name="Chainflail Centipede",
            effect_template=effect_template,
            source_counter_variants=frozenset(),
        )
        self.assertFalse(optional)
        self.assertEqual("source-or-equipped-attack-stats-v1", compiled[0])
        eff = compiled[1][0]
        self.assertEqual("apply_source_characteristics_until_end_of_turn", eff["op"])
        self.assertEqual("$event.permanent_object", eff["card"])
        self.assertEqual(2, eff["power"])
        self.assertEqual(0, eff["toughness"])

        from dataclasses import replace

        zero_record = replace(
            self.pinned_db.lookup("Chainflail Centipede", fuzzy=False),
            oracle_text="Whenever this creature or equipped creature attacks, it gets +0/+0 until end of turn.",
        )
        zero_ir = compile_oracle_card(
            zero_record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertNotEqual("exact", zero_ir.status)

    def test_cabal_slaver_any_player_subtype_combat_damage_guards(self):
        goblin_cond = _damage_subject_condition("a goblin", card_name="Cabal Slaver")
        self.assertEqual(
            {"all": [
                {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                {"field": "source_subtypes", "op": "contains_any", "value": ["goblin"]},
            ]},
            goblin_cond,
        )
        self.assertIsNone(_damage_subject_condition("a notacreaturesubtype", card_name="Cabal Slaver"))


if __name__ == "__main__":
    unittest.main()
