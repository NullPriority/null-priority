from __future__ import annotations

"""Focused verification for rw-702-rest (CR 702.37a, 702.62a, 702.124n, 702.134c, 702.149c, 702.196a/b)."""

import unittest
from unittest.mock import Mock

from quorune.ability_fragments import CombatKeywordTriggerKind
from quorune.attack_counter_triggers import (
    TRAINING_RESOLVED_EVENT,
    AttackCounterTriggerOccurrence,
    AttackPlayerLifeSnapshot,
    AttackerPowerSnapshot,
    DethroneQualification,
    PlayerLifeTotal,
    TrainingQualification,
    TrainingResolvedOccurrence,
    attack_counter_trigger_stack_item,
    dispatch_resolved_training,
)
from quorune.attack_transition_model import AttackObjectIdentity, AttackTransitionError
from quorune.commander_pairing import (
    PAIRING_CAPABILITY_BY_KIND,
    TAGGED_PARTNER_KINDS,
    CommanderPairingDeclaration,
    CommanderPairingKind,
    PartnerReference,
    effective_partner_effect_matches,
    partner_effect_matches,
)
from quorune.mentor import (
    MENTOR_RESOLVED_EVENT,
    MentorResolvedOccurrence,
    MentorTriggerOccurrence,
    dispatch_resolved_mentor,
    mentor_trigger_stack_item,
)
from quorune.model import StackItem
from quorune.rules.casting.additional_tap_costs import reject_unbound_cast_declarations


def _make_training_stack_item(*, instance_index: int = 0) -> StackItem:
    source = AttackObjectIdentity("obj-train-1", "log-train-1", "C1")
    other = AttackObjectIdentity("obj-big", "log-big", "C2")
    occurrence = AttackCounterTriggerOccurrence.create(
        transition_id="tx-rw702-train-1",
        kind=CombatKeywordTriggerKind.TRAINING,
        controller="A",
        source=source,
        qualification=TrainingQualification(
            source=source,
            attacker_powers=(
                AttackerPowerSnapshot(source, 2),
                AttackerPowerSnapshot(other, 4),
            ),
        ),
        instance_index=instance_index,
    )
    return attack_counter_trigger_stack_item(
        occurrence,
        ref="S1",
        stack_id="stack-rw702-train-1",
        visibility=["A", "B"],
    )


def _make_dethrone_stack_item() -> StackItem:
    source = AttackObjectIdentity("obj-dethrone-1", "log-dethrone-1", "C9")
    occurrence = AttackCounterTriggerOccurrence.create(
        transition_id="tx-rw702-dethrone-1",
        kind=CombatKeywordTriggerKind.DETHRONE,
        controller="A",
        source=source,
        qualification=DethroneQualification(
            attacked_player="B",
            player_life=AttackPlayerLifeSnapshot(
                (PlayerLifeTotal("A", 20), PlayerLifeTotal("B", 20))
            ),
        ),
        instance_index=0,
    )
    return attack_counter_trigger_stack_item(
        occurrence,
        ref="S9",
        stack_id="stack-rw702-dethrone-1",
        visibility=["A", "B"],
    )


def _make_mentor_stack_item(*, targets: list[str] | None = None) -> StackItem:
    occurrence = MentorTriggerOccurrence.create(
        transition_id="tx-rw702-mentor-1",
        controller="A",
        source=AttackObjectIdentity("obj-mentor-1", "log-mentor-1", "C1"),
        source_power=4,
        instance_index=0,
    )
    item = mentor_trigger_stack_item(
        occurrence,
        ref="S1",
        stack_id="stack-rw702-mentor-1",
        visibility=["A", "B"],
    )
    if targets is not None:
        item.targets = targets
    return item


class Rw702RestTests(unittest.TestCase):
    def test_rw702_rest_training_requires_placed_plus_one_counters(self) -> None:
        """CR 702.149c: training triggers only when +1/+1 counters are actually put."""
        item = _make_training_stack_item()
        host = Mock()
        host.semantics.programs_for_event.return_value = [object()]

        self.assertIsNone(
            dispatch_resolved_training(host, item, placed_plus_one_counters=0)
        )
        host._dispatch_semantic_event.assert_not_called()

        for invalid in (-1, True, False, "1"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(AttackTransitionError):
                    dispatch_resolved_training(
                        host, item, placed_plus_one_counters=invalid  # type: ignore[arg-type]
                    )
        host._dispatch_semantic_event.assert_not_called()

        for count in (1, 2):
            host.reset_mock()
            host.semantics.programs_for_event.return_value = [object()]
            resolved = dispatch_resolved_training(
                host, item, placed_plus_one_counters=count
            )
            self.assertIsInstance(resolved, TrainingResolvedOccurrence)
            host._dispatch_semantic_event.assert_called_once_with(
                TRAINING_RESOLVED_EVENT,
                resolved.to_event_payload(),
                sources=host._semantic_event_sources.return_value,
            )

        host.reset_mock()
        host.semantics.programs_for_event.return_value = [object()]
        self.assertIsNone(
            dispatch_resolved_training(
                host, _make_dethrone_stack_item(), placed_plus_one_counters=1
            )
        )
        host._dispatch_semantic_event.assert_not_called()

    def test_rw702_rest_mentor_resolution_emits_source_and_target_pair(self) -> None:
        """CR 702.134c: successful mentor resolution emits exact source/target event."""
        item = _make_mentor_stack_item(targets=["C2"])
        host = Mock()
        host.semantics.programs_for_event.return_value = [object()]

        resolved = dispatch_resolved_mentor(host, item)
        self.assertIsInstance(resolved, MentorResolvedOccurrence)
        self.assertEqual(resolved, MentorResolvedOccurrence.from_dict(resolved.to_dict()))
        host._dispatch_semantic_event.assert_called_once_with(
            MENTOR_RESOLVED_EVENT,
            {
                "card": "C1",
                "card_object_identity": "log-mentor-1",
                "target": "C2",
                "controller": "A",
                "resolved_ability": "S1",
            },
            sources=host._semantic_event_sources.return_value,
        )

        # Without subscribers, still validates and returns occurrence without dispatching.
        host.reset_mock()
        host.semantics.programs_for_event.return_value = []
        self.assertIsInstance(dispatch_resolved_mentor(host, item), MentorResolvedOccurrence)
        host._dispatch_semantic_event.assert_not_called()

        # Missing target fails closed without dispatching.
        host.reset_mock()
        host.semantics.programs_for_event.return_value = [object()]
        with self.assertRaises(AttackTransitionError):
            dispatch_resolved_mentor(host, _make_mentor_stack_item(targets=[]))
        host._dispatch_semantic_event.assert_not_called()

        # Non-mentor stack items are ignored.
        self.assertIsNone(dispatch_resolved_mentor(host, _make_training_stack_item()))
        host._dispatch_semantic_event.assert_not_called()

    def test_rw702_rest_partner_effect_matching_semantics(self) -> None:
        """CR 702.124n: named vs unqualified partner ability references."""
        k = CommanderPairingKind
        generic_kinds = {k.PARTNER, k.PARTNER_WITH, *TAGGED_PARTNER_KINDS}
        for idx, kind in enumerate(k):
            name = "Pir, Imaginative Rascal" if kind is k.PARTNER_WITH else None
            decl = CommanderPairingDeclaration(
                kind, PAIRING_CAPABILITY_BY_KIND[kind], f"prog:rw702-{idx}", name
            )
            self.assertEqual(
                kind in generic_kinds,
                partner_effect_matches(PartnerReference(), decl),
            )
            self.assertTrue(partner_effect_matches(PartnerReference(kind), decl))
            for other in k:
                if other is not kind:
                    self.assertFalse(
                        partner_effect_matches(PartnerReference(other), decl)
                    )

        pw = CommanderPairingDeclaration(
            k.PARTNER_WITH,
            PAIRING_CAPABILITY_BY_KIND[k.PARTNER_WITH],
            "prog:rw702-pw",
            "Pir, Imaginative Rascal",
        )
        self.assertTrue(
            partner_effect_matches(
                PartnerReference(k.PARTNER_WITH, "pir, imaginative rascal"), pw
            )
        )
        self.assertFalse(
            partner_effect_matches(
                PartnerReference(k.PARTNER_WITH, "Toothy, Imaginary Friend"), pw
            )
        )
        self.assertFalse(effective_partner_effect_matches(PartnerReference(), ()))
        self.assertFalse(effective_partner_effect_matches(PartnerReference(), None))

    def test_rw702_rest_beam_me_up_remains_fail_closed(self) -> None:
        """CR 702.196a/b: unimplemented Beam me up declarations fail closed."""
        for payload in (
            {"id": "cast+beam_me_up"},
            {"payment": "beam_me_up_return"},
        ):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, "Beam me up"):
                    reject_unbound_cast_declarations(payload)


if __name__ == "__main__":
    unittest.main()
