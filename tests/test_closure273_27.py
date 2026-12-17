from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from quorune.replacement import (
    MultiplyAmount, ReplaceableEvent, ReplacementClass, ReplacementEffect,
    ReplacementEffectError, apply_replacement, replacement_choice,
)
from tests import test_planar_roll as rolls


class Closure27(TestCase):
    def test_stale_selection(self):
        event = ReplaceableEvent("d", "damage", "A", {"amount": 2})
        effect = ReplacementEffect("double", "source", "damage", ReplacementClass.OTHER,
                                   operations=(MultiplyAmount("amount", 2),), optional=True)
        offer = replacement_choice(event, (effect,))
        result = apply_replacement(offer, (effect,), "double")
        self.assertEqual(result.payload["amount"], 4)
        self.assertEqual(apply_replacement(offer, (effect,), "decline:double").payload["amount"], 2)
        for choice, effects, selection in (
            (replace(offer, event=result), (effect,), "double"),
            (offer, (), "double"),
            (offer, (replace(effect, optional=False),), "decline:double"),
        ):
            with self.assertRaises(ReplacementEffectError):
                apply_replacement(choice, effects, selection)

    def test_walk_consumed_once(self):
        fixture = rolls.PlanarRollTests()
        fixture.setUp()
        for actor in (fixture.a, fixture.b):
            with patch(rolls.SAMPLE, return_value=2):
                pending, host = fixture.table.forced(fixture.host, actor)
            item, = host.state.stack
            key = item.stack_id
            result, resolved = pending.resolve_walk(host, key)
            self.assertEqual(result, pending.resolve_walk(host, key)[0])
            self.assertEqual(result.plan == pending.plan, actor != fixture.a)
            self.assertFalse(resolved.state.stack)
            with self.assertRaises(ValueError):
                result.resolve_walk(host, key)
            host.state.stack.append(item)
            with self.assertRaises(ValueError):
                pending.resolve_walk(host, key)
            self.assertEqual(len(host.state.stack), 2)
