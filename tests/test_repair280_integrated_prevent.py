from dataclasses import replace
from types import SimpleNamespace
import unittest

from tests import test_influence_replacements as fixtures
from quorune.replacement.application import _apply_effect_operations
from quorune.replacement.damage_redirection import seal_damage_influence
from quorune.replacement.model import ReplacementClass, ReplacementEffect, ReplacementEffectError
from quorune.replacement.operations import PreventAmount, CreateNestedEvent
from quorune.rules.influence_snapshot import InfluenceSnapshot


class IntegratedInfluenceTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.InfluenceReplacementTests()
        self.state = SimpleNamespace(
            influence_snapshot=InfluenceSnapshot(self.fx.seats, (1,) * 4),
            damage_prevention_shields=(),
            cards={"id": SimpleNamespace(zone="battlefield", phased_out=False,
                                         ref="static", controller="A")},
        )

    def proposal(self, source="C", target="B"):
        batch = self.fx.batch(source, target)
        event, = batch.events
        payload = dict(event.payload)
        del payload["damage_influence_v1"]
        return batch, replace(event, payload=payload)

    def test_static_endpoints_and_missing_origin(self):
        for source, target, key, expected in (
            ("C", "B", "source_controller", 5), ("C", "B", "target", 0),
            ("B", "C", "source_controller", 0), ("B", "C", "target", 5),
            ("C", "B", "combat", 5), ("D", "B", "combat", 0),
        ):
            batch, event = self.proposal(source, target)
            batch = replace(batch, events=(seal_damage_influence(self.state, event),))
            effect = ReplacementEffect(
                "static-prevent", "static", "damage", ReplacementClass.OTHER,
                conditions={key: {"eq": event.payload[key]}}, operations=(PreventAmount(),),
            )
            result = self.fx.resolve(batch, effect)
            self.assertEqual(expected, result.events[0].payload["amount"])
            with self.assertRaises(ReplacementEffectError):
                self.fx.resolve(batch, replace(effect, source_id="unknown"))

    def test_nested_origin_and_forged_facts(self):
        batch, event = self.proposal()
        parent = seal_damage_influence(self.state, event)
        def apply(payload):
            op = CreateNestedEvent({"kind": "damage", "payload": payload})
            effect = ReplacementEffect("nested", "static", "damage", ReplacementClass.OTHER,
                                       operations=(op,))
            return _apply_effect_operations(parent, effect, (op,)).children[0]
        child = apply(event.to_dict()["payload"])
        result = self.fx.resolve(replace(batch, events=(child,)), self.fx.redirect("C"))
        self.assertEqual([2], [e.payload["amount"] for e in result.events])
        with self.assertRaises(ReplacementEffectError):
            apply(parent.to_dict()["payload"])

    def test_aftermath_uses_shield_controller(self):
        batch, event = self.proposal()
        shield = self.fx.shield()
        self.state.damage_prevention_shields = (shield,)
        event = replace(event, event_id=f"damage.prevention.aftermath:damage:{shield.effect_id}:0",
                        payload={**event.payload, "reason": "damage_prevention_aftermath"})
        sealed = seal_damage_influence(self.state, event)
        result = self.fx.resolve(replace(batch, events=(sealed,)), self.fx.redirect("C"))
        self.assertEqual([2], [e.payload["amount"] for e in result.events])
        with self.assertRaises(ReplacementEffectError):
            seal_damage_influence(self.state, replace(event, event_id="unknown:0"))
