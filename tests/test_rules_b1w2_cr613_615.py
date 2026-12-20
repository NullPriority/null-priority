from __future__ import annotations

import unittest

from quorune.counter_permission import (
    CounterPermissionSnapshot,
    CounterProhibitionRule,
    FixedCounterProhibitionSpec,
)
from quorune.counter_permission_events import (
    apply_counter_permissions,
    counter_event_is_prohibited,
)
from quorune.replacement.model import COUNTER_PLACEMENT_ROUNDED_TO_ZERO_FIELD
from quorune.replacement.operations import HalveCounterPlacementAmount
from quorune.replacement_effects import (
    AddAmount,
    AffectedObject,
    MultiplyAmount,
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEffectError,
    SetField,
    apply_replacement,
    replacement_choice,
    resolve_replacements,
)


def _counter_event(*, event_id: str = "b1w2-counter", amount: int = 2) -> ReplaceableEvent:
    return ReplaceableEvent(
        event_id=event_id,
        kind="counter.place",
        affected_player=None,
        affected_object=AffectedObject("target", "A", "A"),
        payload={
            "target_kind": "permanent",
            "target_zone": "battlefield",
            "target_controller": "A",
            "target_types": ["creature"],
            "counter_name": "+1/+1",
            "amount": amount,
            "requested_amount": amount,
            "placing_player": "B",
            "effect_generated": True,
        },
    )


def _prohibit_creatures() -> CounterPermissionSnapshot:
    return CounterPermissionSnapshot(
        (
            CounterProhibitionRule(
                FixedCounterProhibitionSpec("permanent", "any", None, ("creature",)),
                "prohibition-source",
                "D",
            ),
        )
    )


class Cr614ProhibitedSelfReplacementTests(unittest.TestCase):
    def test_b1w2_614_17c_prohibited_counter_allows_self_replacement_only(self) -> None:
        denied = apply_counter_permissions(_counter_event(), _prohibit_creatures())
        self.assertTrue(counter_event_is_prohibited(denied))
        self.assertEqual(0, denied.payload["amount"])

        other = ReplacementEffect(
            effect_id="other-double",
            source_id="doubler",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            operations=(MultiplyAmount("amount", 2),),
        )
        self_rep = ReplacementEffect(
            effect_id="self-add",
            source_id="self-source",
            event_kind="counter.place",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            operations=(AddAmount("amount", 1),),
        )

        # Only non-self replacements present -> nothing can be offered.
        self.assertIsNone(replacement_choice(denied, (other,)))

        # With both self-replacement and other -> only self-replacement is offered.
        choice = replacement_choice(denied, (other, self_rep))
        self.assertIsNotNone(choice)
        assert choice is not None
        self.assertEqual(ReplacementClass.SELF_REPLACEMENT, choice.replacement_class)
        self.assertEqual(("self-add",), choice.options)

        # Attempting to select the non-self replacement fails closed.
        with self.assertRaises(ReplacementEffectError):
            apply_replacement(choice, (other, self_rep), "other-double")

        # After applying the self-replacement, the event stays prohibited and
        # neither the self-replacement (CR 614.5) nor the other effect applies.
        after = apply_replacement(choice, (other, self_rep), "self-add")
        self.assertTrue(counter_event_is_prohibited(after))
        self.assertEqual(("self-add",), after.applied_effects)
        self.assertIsNone(replacement_choice(after, (other, self_rep)))

    def test_b1w2_614_17c_prohibited_counter_orders_multiple_self_replacements(self) -> None:
        denied = apply_counter_permissions(_counter_event(), _prohibit_creatures())
        self_a = ReplacementEffect(
            effect_id="self-a",
            source_id="source-a",
            event_kind="counter.place",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            operations=(AddAmount("amount", 1),),
        )
        self_b = ReplacementEffect(
            effect_id="self-b",
            source_id="source-b",
            event_kind="counter.place",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            operations=(SetField("amount", 0),),
        )
        other = ReplacementEffect(
            effect_id="other-double",
            source_id="doubler",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            operations=(MultiplyAmount("amount", 2),),
        )

        choice = replacement_choice(denied, (other, self_a, self_b))
        self.assertIsNotNone(choice)
        assert choice is not None
        self.assertEqual(("self-a", "self-b"), choice.options)

        resolved = resolve_replacements(
            denied,
            (other, self_a, self_b),
            selections=("self-b", "self-a"),
        )
        self.assertEqual(("self-b", "self-a"), resolved.applied_effects)
        self.assertTrue(counter_event_is_prohibited(resolved))

    def test_b1w2_614_17c_non_self_classes_are_all_blocked_on_prohibited_event(self) -> None:
        denied = apply_counter_permissions(_counter_event(), _prohibit_creatures())
        for replacement_class in (
            ReplacementClass.ENTERS_CONTROL,
            ReplacementClass.ENTERS_COPY,
            ReplacementClass.ENTERS_BACK_FACE,
            ReplacementClass.OTHER,
        ):
            with self.subTest(replacement_class=replacement_class.name):
                effect = ReplacementEffect(
                    effect_id=f"blocked-{replacement_class.name.lower()}",
                    source_id="non-self",
                    event_kind="counter.place",
                    replacement_class=replacement_class,
                    operations=(MultiplyAmount("amount", 2),),
                )
                self.assertIsNone(replacement_choice(denied, (effect,)))

    def test_b1w2_614_17c_rounded_to_zero_blocks_even_self_replacement(self) -> None:
        base_event = _counter_event(event_id="b1w2-rounded-zero", amount=1)
        halve = ReplacementEffect(
            effect_id="halve-to-zero",
            source_id="halve-source",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            operations=(HalveCounterPlacementAmount(),),
        )
        choice = replacement_choice(base_event, (halve,))
        self.assertIsNotNone(choice)
        assert choice is not None
        event = apply_replacement(choice, (halve,), "halve-to-zero")
        self.assertIs(event.payload[COUNTER_PLACEMENT_ROUNDED_TO_ZERO_FIELD], True)
        self.assertEqual(0, event.payload["amount"])
        self_rep = ReplacementEffect(
            effect_id="self-add",
            source_id="self-source",
            event_kind="counter.place",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            operations=(AddAmount("amount", 1),),
        )
        self.assertIsNone(replacement_choice(event, (self_rep,)))

    def test_b1w2_614_17c_clearing_prohibition_restores_other_replacement(self) -> None:
        denied = apply_counter_permissions(_counter_event(), _prohibit_creatures())
        other = ReplacementEffect(
            effect_id="other-double",
            source_id="doubler",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            operations=(MultiplyAmount("amount", 2),),
        )
        self.assertIsNone(replacement_choice(denied, (other,)))
        unresolved = resolve_replacements(denied, (other,), selections=())
        self.assertEqual((), unresolved.applied_effects)
        self.assertEqual(0, unresolved.payload["amount"])

        allowed = apply_counter_permissions(denied, CounterPermissionSnapshot())
        self.assertFalse(counter_event_is_prohibited(allowed))
        choice = replacement_choice(allowed, (other,))
        self.assertIsNotNone(choice)
        assert choice is not None
        self.assertEqual(("other-double",), choice.options)
        resolved = apply_replacement(choice, (other,), "other-double")
        self.assertEqual(4, resolved.payload["amount"])


if __name__ == "__main__":
    unittest.main()
