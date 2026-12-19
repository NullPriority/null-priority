from __future__ import annotations

import unittest

from quorune.ability_fragments import GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec
from quorune.characteristic_evaluation import rewrite_gained_ability_fragments
from quorune.entry_counter_model import EntryCounterError, IntrinsicEntryCounter, intrinsic_entry_counters
from quorune.model import CardInstance
from quorune.rules.source_references import (
    SourceReferenceError,
    bind_granted_ability_source_reference,
    substitute_gained_ability_self_name,
)


def _dummy_card(*, object_id: str, printed_name: str, annotations: dict | None = None) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=f"oracle-{object_id}",
        printed_name=printed_name,
        owner="A",
        controller="A",
        zone="battlefield",
        zone_timestamp=1,
        annotations=dict(annotations or {}),
    )


class RulesRww550xTests(unittest.TestCase):
    def test_rww5_201_5a_granted_source_reference_identity_copy_and_public_zone_rebind(self) -> None:
        ref = bind_granted_ability_source_reference(
            granting_source_object_id="gutter-1",
            printed_name="Gutter Grime",
            granted_to_object_id="ooze-1",
        )
        # Positive: matches bound physical object only.
        self.assertTrue(ref.matches_object("gutter-1", printed_name="Gutter Grime"))
        # Negative: does not match a same-name impostor.
        self.assertFalse(ref.matches_object("gutter-2", printed_name="Gutter Grime"))

        # Interaction: copying the granted ability preserves the granting source binding.
        copied = ref.copy_to_new_object("ooze-copy-1")
        self.assertEqual(copied.granting_source_object_id, "gutter-1")
        self.assertEqual(copied.current_object_id, "gutter-1")
        self.assertEqual(copied.granted_to_object_id, "ooze-copy-1")
        self.assertTrue(copied.matches_object("gutter-1"))
        self.assertFalse(copied.matches_object("gutter-2"))

        # Public zone move NOT caused by the granted ability does not rebind.
        unchanged = ref.rebind_after_public_zone_move(
            "gutter-exile",
            to_zone="exile",
            moved_by_granted_ability=False,
        )
        self.assertEqual(unchanged.current_object_id, "gutter-1")

        # Public zone move caused by the granted ability rebinds to the new zone object.
        rebound = ref.rebind_after_public_zone_move(
            "gutter-exile",
            to_zone="exile",
            moved_by_granted_ability=True,
        )
        self.assertEqual(rebound.current_object_id, "gutter-exile")
        self.assertFalse(rebound.matches_object("gutter-1"))
        self.assertTrue(rebound.matches_object("gutter-exile"))

        # Negative: hidden/non-public zone rebinding fails closed.
        with self.assertRaises(SourceReferenceError):
            ref.rebind_after_public_zone_move(
                "gutter-hand",
                to_zone="hand",
                moved_by_granted_ability=True,
            )

    def test_rww5_201_5b_gained_ability_self_name_substitution_and_201_5a_exclusion(self) -> None:
        # Positive: full and shortened self-name references rewrite to the recipient's name.
        self.assertEqual(
            substitute_gained_ability_self_name(
                "{B}{B}: Regenerate Skithiryx.",
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Quicksilver Elemental",
            ),
            "{B}{B}: Regenerate Quicksilver Elemental.",
        )
        self.assertEqual(
            substitute_gained_ability_self_name(
                "Whenever The Ever-Changing 'Dane enters, copy a creature.",
                original_name="The Ever-Changing 'Dane",
                recipient_name="Runeclaw Bear",
            ),
            "Whenever Runeclaw Bear enters, copy a creature.",
        )

        # Negative: literal `named <name>` predicate stays untouched.
        self.assertEqual(
            substitute_gained_ability_self_name(
                "Destroy target creature named Skithiryx, the Blight Dragon.",
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Quicksilver Elemental",
            ),
            "Destroy target creature named Skithiryx, the Blight Dragon.",
        )

        # Negative: same recipient name leaves text untouched.
        text = "{B}{B}: Regenerate Skithiryx."
        self.assertEqual(
            substitute_gained_ability_self_name(
                text,
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Skithiryx, the Blight Dragon",
            ),
            text,
        )

        # Interaction: rewrite_gained_ability_fragments rewrites 201.5b abilities
        # while preserving CR 201.5a foreign-grantor bound references.
        gained_activated = GrantedActivatedAbilitySpec(
            ability_id="ab-regen",
            semantic_key="sem-regen",
            cost_text="{B}{B}",
            effect_text="Regenerate Skithiryx.",
        )
        foreign_triggered = GrantedTriggeredAbilitySpec(
            ability_id="ab-gutter",
            semantic_key="sem-gutter",
            event="dies",
            label="Gutter Grime counters matter",
        )
        card = _dummy_card(
            object_id="qe-1",
            printed_name="Quicksilver Elemental",
            annotations={
                "granted_ability_original_names": {
                    "ab-regen": "Skithiryx, the Blight Dragon",
                    "ab-gutter": "Gutter Grime",
                },
                "granted_source_references": {
                    "ab-gutter": {
                        "granting_source_object_id": "gutter-1",
                        "printed_name": "Gutter Grime",
                        "current_object_id": "gutter-1",
                    }
                },
            },
        )
        rewritten = rewrite_gained_ability_fragments(card, (gained_activated, foreign_triggered))
        self.assertEqual(rewritten[0].effect_text, "Regenerate Quicksilver Elemental.")
        self.assertEqual(rewritten[1].label, "Gutter Grime counters matter")

    def test_rww5_210_1_battle_printed_defense_entry_and_fail_closed(self) -> None:
        # Positive: Battle enters with printed defense counters.
        self.assertEqual(
            intrinsic_entry_counters({"defense": 5}, card_types=("Battle",)),
            (IntrinsicEntryCounter("defense", 5, "battle", "310.4b"),),
        )
        # Positive: Numeric string representation (e.g. Scryfall JSON) is accepted.
        self.assertEqual(
            intrinsic_entry_counters({"defense": "5"}, card_types=("Battle",)),
            (IntrinsicEntryCounter("defense", 5, "battle", "310.4b"),),
        )
        # Positive: Zero is a valid nonnegative printed defense value.
        self.assertEqual(
            intrinsic_entry_counters({"defense": 0}, card_types=("Battle",)),
            (IntrinsicEntryCounter("defense", 0, "battle", "310.4b"),),
        )
        # Negative: Non-battle ignores defense field.
        self.assertEqual(
            intrinsic_entry_counters({"defense": 5}, card_types=("Creature",)),
            (),
        )
        # Negative: Missing, malformed, boolean, non-numeric, or negative printed defense fails closed.
        for bad_chars in ({}, {"defense": None}, {"defense": -1}, {"defense": "-1"}, {"defense": True}, {"defense": "*"}, {"defense": "five"}):
            with self.subTest(characteristics=bad_chars):
                with self.assertRaises(EntryCounterError):
                    intrinsic_entry_counters(bad_chars, card_types=("Battle",))


if __name__ == "__main__":
    unittest.main()
