"""CR 614 damage events and unsupported compound replacement wording."""

from dataclasses import replace
import unittest

import damage_replacement_support as damage
from quorune.compiler.scheduled_turn_skip_templates import scheduled_turn_skip_effect_template
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement import RedirectDamage, resolve_replacements
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime import (
    DamageQuantityReplacementV2Handler,
    DamageReplacementSourceContext,
    FixedDamagePreventionHandler,
    StaticDamageRedirectionHandler,
)
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
from test_granted_skulk import record


class DamageBoundaryTests(unittest.TestCase):
    def test_increase_and_redirect_need_damage_both_initially_and_after_prevention(self):
        context = DamageReplacementSourceContext(source_ref="add", source_controller="A")
        add = DamageQuantityReplacementV2Handler().replacement_effect(
            damage.additive_quantity_descriptor(additional=2), context,
        )
        prevent = FixedDamagePreventionHandler().replacement_effect(
            damage.prevention_descriptor(amount=1), context,
        )
        handler = StaticDamageRedirectionHandler()
        redirect = handler.replacement_effect(
            {
                "handler_id": handler.handler_id, "schema_version": 1, "event": "damage",
                "condition": damage.damage_condition(
                    target_controller_relation="source_controller", target_kinds=["player"],
                ),
                "modification": {"destination": "source"},
            },
            DamageReplacementSourceContext(
                source_ref="B1", source_controller="B",
                source_destination=RedirectDamage(
                    target="B1", target_kind="permanent", target_controller="B",
                    target_object_id="object:B1", target_logical_object_id="object:B1@1",
                    target_owner="B", target_types=("creature",),
                ),
            ),
        )
        base = damage.DamageReplacementPipelineBase._property_event(1, 614701)
        positive = replace(base, payload={**base.payload, "target": "B"})
        zero = replace(positive, payload={**positive.payload, "amount": 0})
        for effect, amount, target in ((add, 3, "B"), (redirect, 1, "B1")):
            with self.subTest(effect=effect.effect_id):
                absent = resolve_replacements(zero, (effect,), selections=())
                self.assertEqual((), absent.applied_effects)
                self.assertEqual((0, "B"), (absent.payload["amount"], absent.payload["target"]))
                live = resolve_replacements(positive, (effect,), selections=(effect.effect_id,))
                self.assertEqual((effect.effect_id,), live.applied_effects)
                self.assertEqual((amount, target), (live.payload["amount"], live.payload["target"]))
                for order in ((effect, prevent), (prevent, effect)):
                    prevented = resolve_replacements(positive, order, selections=(prevent.effect_id,))
                    self.assertEqual((prevent.effect_id,), prevented.applied_effects)
                    self.assertEqual((0, "B"), (prevented.payload["amount"], prevented.payload["target"]))
                    self.assertEqual(1, prevented.payload["prevented"])
        self.assertEqual((1, "B"), (positive.payload["amount"], positive.payload["target"]))


class UnsupportedBoundaryTests(unittest.TestCase):
    def test_skip_then_act_cannot_be_truncated_to_a_bare_skip(self):
        bare = "You skip your next turn."
        template = scheduled_turn_skip_effect_template(bare)
        effect, = template[1]
        self.assertEqual(TurnSkipSpec(TurnBoundary.TURN), TurnSkipSpec.from_dict(effect["spec"]))
        compound = "You skip your next turn, then draw a card."
        self.assertIsNone(scheduled_turn_skip_effect_template(compound))
        with self.assertRaises(ValueError):
            TurnSkipSpec.from_dict({**effect["spec"], "then": {"op": "draw", "count": 1}})

    def test_anchor_choice_cannot_grant_both_branches_as_static_abilities(self):
        registry = load_default_capability_registry()
        simple = compile_oracle_card(record("Devour 1", "Creature"), capability_registry=registry)
        self.assertEqual("exact", simple.status, simple.material_residuals)
        for first, second in (("Flying", "Vigilance"), ("Vigilance", "Flying")):
            text = (
                "As this creature enters, choose one —\n"
                f"• Air — {first}\n"
                f"• Ground — {second}"
            )
            with self.subTest(first=first):
                ir = compile_oracle_card(record(text, "Creature"), capability_registry=registry)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
