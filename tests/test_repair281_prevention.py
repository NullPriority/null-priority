import unittest
from dataclasses import replace
from types import SimpleNamespace

from tests import test_repair280_integrated_prevent as fixtures
from quorune.damage_source import DamageSourceSnapshot
from quorune.damage_values import DamageProposal, DamageRecipientSnapshot
from quorune.replacement.applicability import DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD
from quorune.replacement.damage_redirection import seal_damage_influence
from quorune.replacement.model import ReplacementClass, ReplacementEffect, ReplacementEffectError
from quorune.replacement.operations import PreventAmount


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.base = fixtures.IntegratedInfluenceTests()
        self.base.setUp()

    def test_characteristic_source_only(self):
        effect = ReplacementEffect(
            "red", "static", "damage", ReplacementClass.OTHER,
            conditions={DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD: {"eq": True}},
            operations=(PreventAmount(),),
        )
        for zone, kind in (("battlefield", "creature"), ("stack", "instant"),
                           ("graveyard", "enchantment")):
            for color, actor, expected in (("R", "B", 0), ("U", "B", 5), ("R", "C", 5)):
                source = DamageSourceSnapshot("spell", "s", "s@1", actor, actor,
                                              zone=zone, types=(kind,), colors=(color,))
                hit = DamageProposal("hit", source, DamageRecipientSnapshot("C", "player", "C"),
                                     5, False, "test")
                event = seal_damage_influence(self.base.state, hit.event())
                batch = replace(self.base.fx.batch(actor, "C"), events=(event,))
                result = self.base.fx.resolve(batch, effect)
                self.assertEqual(expected, result.events[0].payload["amount"])

    def test_protection_binding(self):
        effect = ReplacementEffect(
            "prevention.protection:B:spell", "rules:protection:B", "damage", ReplacementClass.OTHER,
            conditions={"source": {"eq": "spell"}, "target": {"eq": "B"}},
            operations=(PreventAmount(),),
        )
        for actor, expected in (("A", 0), ("D", 5)):
            batch = self.base.fx.batch(actor)
            result = self.base.fx.resolve(batch, effect)
            self.assertEqual(expected, result.events[0].payload["amount"])
            with self.assertRaises(ReplacementEffectError):
                self.base.fx.resolve(batch, replace(effect, source_id="rules:protection:A"))

    def test_off_stack_shield_origin(self):
        batch, event = self.base.proposal()
        shield = self.base.fx.shield()
        self.base.state.damage_prevention_shields = (shield,)
        event = replace(event, event_id=f"damage.prevention.aftermath:damage:{shield.effect_id}:1",
                        payload={**event.payload, "reason": "damage_prevention_aftermath"})
        for stack in ((), (SimpleNamespace(controller="C", context={"currently_resolving": True}),)):
            self.base.state.stack = stack
            sealed = seal_damage_influence(self.base.state, event)
            for destination, expected in (("C", 2), ("D", 5)):
                result = self.base.fx.resolve(replace(batch, events=(sealed,)),
                                              self.base.fx.redirect(destination))
                self.assertEqual(expected, sum(row.payload["amount"] for row in result.events))
