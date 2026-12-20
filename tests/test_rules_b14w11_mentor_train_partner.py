from __future__ import annotations

"""B14-w11 typed occurrence helper & listener tests for CR 702.134c, 702.149c, 702.124n."""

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
from quorune.carddb import CardRecord
from quorune.commander_pairing import (
    PAIRING_CAPABILITY_BY_KIND,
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
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


def _make_training_stack_item(
    *,
    transition_id: str = "tx-train-1",
    controller: str = "A",
    source_id: str = "obj-train-1",
    logical_id: str = "log-train-1",
    ref: str = "C1",
    stack_ref: str = "S1",
    stack_id: str = "stack-train-1",
    instance_index: int = 0,
) -> StackItem:
    source = AttackObjectIdentity(source_id, logical_id, ref)
    other = AttackObjectIdentity("obj-big", "log-big", "C2")
    qualification = TrainingQualification(
        source=source,
        attacker_powers=(
            AttackerPowerSnapshot(source, 2),
            AttackerPowerSnapshot(other, 4),
        ),
    )
    occurrence = AttackCounterTriggerOccurrence.create(
        transition_id=transition_id,
        kind=CombatKeywordTriggerKind.TRAINING,
        controller=controller,
        source=source,
        qualification=qualification,
        instance_index=instance_index,
    )
    return attack_counter_trigger_stack_item(
        occurrence,
        ref=stack_ref,
        stack_id=stack_id,
        visibility=["A", "B"],
    )


def _make_dethrone_stack_item() -> StackItem:
    source = AttackObjectIdentity("obj-dethrone", "log-dethrone", "C9")
    life = AttackPlayerLifeSnapshot(
        (PlayerLifeTotal("A", 20), PlayerLifeTotal("B", 20))
    )
    occurrence = AttackCounterTriggerOccurrence.create(
        transition_id="tx-dethrone-1",
        kind=CombatKeywordTriggerKind.DETHRONE,
        controller="A",
        source=source,
        qualification=DethroneQualification(attacked_player="B", player_life=life),
        instance_index=0,
    )
    return attack_counter_trigger_stack_item(
        occurrence,
        ref="S9",
        stack_id="stack-dethrone-1",
        visibility=["A", "B"],
    )


def _make_card_record(
    name: str,
    type_line: str,
    oracle_text: str,
    *,
    keywords: tuple[str, ...] = (),
    power: str = "2",
    toughness: str = "2",
) -> CardRecord:
    return CardRecord(
        oracle_id=f"b14w11-{name.lower().replace(' ', '-')}",
        name=name,
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class RulesB14w11MentorResolvedTests(unittest.TestCase):
    def test_b14w11_mentor_resolved_occurrence_roundtrip_and_dispatch(self):
        occurrence = MentorTriggerOccurrence.create(
            transition_id="tx-mentor-1",
            controller="A",
            source=AttackObjectIdentity("obj-m1", "log-m1", "C1"),
            source_power=4,
            instance_index=0,
        )
        item = mentor_trigger_stack_item(
            occurrence, ref="S10", stack_id="stack-m1", visibility=["A", "B"]
        )
        item.targets = ["C2"]

        host = Mock()
        host.semantics.programs_for_event.return_value = [object()]
        resolved = dispatch_resolved_mentor(host, item)
        self.assertIsInstance(resolved, MentorResolvedOccurrence)
        self.assertEqual(resolved, MentorResolvedOccurrence.from_dict(resolved.to_dict()))
        self.assertEqual(
            resolved.to_event_payload(),
            {
                "card": "C1",
                "card_object_identity": "log-m1",
                "target": "C2",
                "controller": "A",
                "resolved_ability": "S10",
            },
        )
        host._dispatch_semantic_event.assert_called_once_with(
            MENTOR_RESOLVED_EVENT,
            resolved.to_event_payload(),
            sources=host._semantic_event_sources.return_value,
        )

    def test_b14w11_mentor_resolved_ignores_non_mentor_and_no_subscribers(self):
        other = StackItem(
            stack_id="stack-other",
            ref="S11",
            kind="triggered_ability",
            controller="A",
            label="Other",
            source_object_id="obj-x",
            semantic_key="builtin:other",
            visibility=["A"],
        )
        host = Mock()
        self.assertIsNone(dispatch_resolved_mentor(host, other))
        host._dispatch_semantic_event.assert_not_called()

        occurrence = MentorTriggerOccurrence.create(
            transition_id="tx-mentor-2",
            controller="A",
            source=AttackObjectIdentity("obj-m2", "log-m2", "C1"),
            source_power=3,
            instance_index=0,
        )
        item = mentor_trigger_stack_item(
            occurrence, ref="S12", stack_id="stack-m2", visibility=["A", "B"]
        )
        item.targets = ["C2"]
        host.semantics.programs_for_event.return_value = []
        resolved = dispatch_resolved_mentor(host, item)
        self.assertIsInstance(resolved, MentorResolvedOccurrence)
        host._dispatch_semantic_event.assert_not_called()

    def test_b14w11_mentor_resolved_rejects_bad_identity_and_closed_fields(self):
        occurrence = MentorTriggerOccurrence.create(
            transition_id="tx-mentor-3",
            controller="A",
            source=AttackObjectIdentity("obj-m3", "log-m3", "C1"),
            source_power=3,
            instance_index=0,
        )
        item = mentor_trigger_stack_item(
            occurrence, ref="S13", stack_id="stack-m3", visibility=["A", "B"]
        )
        item.targets = ["C2", "C3"]
        with self.assertRaises(AttackTransitionError):
            MentorResolvedOccurrence.from_stack_item(item)

        item.targets = ["C2"]
        item.controller = "B"
        with self.assertRaises(AttackTransitionError):
            MentorResolvedOccurrence.from_stack_item(item)

        with self.assertRaises(AttackTransitionError):
            MentorResolvedOccurrence.from_dict({"extra": True})


class RulesB14w11TrainingResolvedTests(unittest.TestCase):
    def test_b14w11_training_resolved_occurrence_roundtrip_and_dispatch(self):
        item = _make_training_stack_item(instance_index=0)
        host = Mock()
        host.semantics.programs_for_event.return_value = [object()]
        resolved = dispatch_resolved_training(host, item)
        self.assertIsInstance(resolved, TrainingResolvedOccurrence)
        self.assertEqual(
            resolved, TrainingResolvedOccurrence.from_dict(resolved.to_dict())
        )
        self.assertTrue(resolved.occurrence_id.startswith("training-resolved:"))
        self.assertEqual(resolved.instance_index, 0)
        self.assertEqual(resolved.source.reference, "C1")
        self.assertEqual(resolved.source.logical_object_id, "log-train-1")
        host._dispatch_semantic_event.assert_called_once_with(
            TRAINING_RESOLVED_EVENT,
            resolved.to_event_payload(),
            sources=host._semantic_event_sources.return_value,
        )

    def test_b14w11_training_resolved_preserves_multiplicity_and_excludes_dethrone(self):
        first = TrainingResolvedOccurrence.from_stack_item(
            _make_training_stack_item(stack_ref="S1", stack_id="st-1", instance_index=0)
        )
        second = TrainingResolvedOccurrence.from_stack_item(
            _make_training_stack_item(stack_ref="S2", stack_id="st-2", instance_index=1)
        )
        self.assertNotEqual(first.occurrence_id, second.occurrence_id)
        self.assertEqual((first.instance_index, second.instance_index), (0, 1))

        dethrone_item = _make_dethrone_stack_item()
        host = Mock()
        host.semantics.programs_for_event.return_value = [object()]
        self.assertIsNone(dispatch_resolved_training(host, dethrone_item))
        host._dispatch_semantic_event.assert_not_called()

    def test_b14w11_training_resolved_skips_dispatch_without_subscribers(self):
        item = _make_training_stack_item()
        host = Mock()
        host.semantics.programs_for_event.return_value = []
        resolved = dispatch_resolved_training(host, item)
        self.assertIsInstance(resolved, TrainingResolvedOccurrence)
        host._dispatch_semantic_event.assert_not_called()

    def test_b14w11_training_resolved_rejects_mismatch_and_tamper(self):
        item = _make_training_stack_item()
        item.controller = "B"
        with self.assertRaises(AttackTransitionError):
            TrainingResolvedOccurrence.from_stack_item(item)

        valid = TrainingResolvedOccurrence.from_stack_item(_make_training_stack_item())
        tampered = valid.to_dict()
        tampered["instance_index"] = 5
        with self.assertRaises(AttackTransitionError):
            TrainingResolvedOccurrence.from_dict(tampered)

        with self.assertRaises(AttackTransitionError):
            TrainingResolvedOccurrence.from_dict({"schema_version": 1})


class RulesB14w11PartnerAndListenerAuditTests(unittest.TestCase):
    def test_b14w11_partner_with_name_matching_and_exclusions(self):
        k = CommanderPairingKind
        pw_decl = CommanderPairingDeclaration(
            k.PARTNER_WITH,
            PAIRING_CAPABILITY_BY_KIND[k.PARTNER_WITH],
            "prog:pw-1",
            "Pir, Imaginative Rascal",
        )
        bg_decl = CommanderPairingDeclaration(
            k.CHOOSE_A_BACKGROUND,
            PAIRING_CAPABILITY_BY_KIND[k.CHOOSE_A_BACKGROUND],
            "prog:bg-1",
        )
        dc_decl = CommanderPairingDeclaration(
            k.DOCTORS_COMPANION,
            PAIRING_CAPABILITY_BY_KIND[k.DOCTORS_COMPANION],
            "prog:dc-1",
        )
        self.assertTrue(
            partner_effect_matches(
                PartnerReference(k.PARTNER_WITH, "pir, imaginative rascal"), pw_decl
            )
        )
        self.assertFalse(
            partner_effect_matches(
                PartnerReference(k.PARTNER_WITH, "Toothy, Imaginary Friend"), pw_decl
            )
        )
        self.assertFalse(partner_effect_matches(PartnerReference(), bg_decl))
        self.assertFalse(partner_effect_matches(PartnerReference(), dc_decl))
        with self.assertRaises(ValueError):
            PartnerReference(k.PARTNER, "Some Name")

        # Duplicate program_key and non-tuple snapshots fail closed.
        dup_decl = CommanderPairingDeclaration(
            k.PARTNER_WITH,
            PAIRING_CAPABILITY_BY_KIND[k.PARTNER_WITH],
            "prog:pw-1",
            "Pir, Imaginative Rascal",
        )
        self.assertFalse(
            effective_partner_effect_matches(PartnerReference(), (pw_decl, dup_decl))
        )
        self.assertFalse(
            effective_partner_effect_matches(PartnerReference(), [pw_decl])  # type: ignore[arg-type]
        )

    def test_b14w11_training_listener_still_fails_closed_in_compiler(self):
        registry = load_default_capability_registry()
        trains = _make_card_record(
            "B14w11 Trains Watcher",
            "Creature \u2014 Human",
            "Training\nWhenever a creature trains, draw a card.",
            keywords=("Training",),
            power="1",
            toughness="1",
        )
        ir = compile_oracle_card(
            trains, capability_registry=registry, capability_profile="commander_review"
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)


if __name__ == "__main__":
    unittest.main()
