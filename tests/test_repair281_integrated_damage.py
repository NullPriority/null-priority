import unittest
from types import SimpleNamespace as Row
from unittest.mock import patch

from quorune import damage_prevention_creation as creation
from quorune.damage_source import DamageSourceSnapshot
from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin


class ReferencedTests(unittest.TestCase):
    def test_public_reference_and_revalidation(self):
        seats = ("A", "B", "C")
        for zone in ("hand", "library"):
            card = Row(object_id="c", logical_object_id="c@1", ref="r", zone=zone,
                       phased_out=False, face_down=False, known_to=seats, revealed_to=seats,
                       printed_name="Mountain", known_to_actor=True)
            frame = Row(card_object_id=None, source_object_id=None,
                        referred_object_ids=["c"], targets=[])
            state = Row(players=dict.fromkeys(seats), cards={"c": card}, stack=[frame],
                        delayed_triggers=[], damage_prevention_shields=[], damage_redirections=[])
            host = Row(state=state, _effective_card_data=lambda _: {},
                       _type_parts=lambda _: (("land",), (), ()))
            snapshot = DamageSourceSnapshot("r", "c", "c@1", "B", "B", zone, "mountain")
            row = Row(types=("land",), subtypes=(), supertypes=(), colors=(), keywords=())

            def choices():
                return SemanticChoiceCoordinationMixin._semantic_choice_damage_source_candidates(
                    host, "A", (card,))

            def pin():
                return creation.pin_chosen_damage_source(host, source_ref="r", controller="A")

            with (patch.object(creation, "source_snapshot", return_value=snapshot),
                  patch.object(creation, "object_query_result", return_value=row),
                  patch.object(creation, "object_matches_query", return_value=True)):
                self.assertEqual(("r",), choices())
                self.assertEqual(("c@1|" + zone,), pin().identity_keys)
                card.revealed_to = seats[:2]
                self.assertEqual((), choices())
                self.assertRaises(creation.DamagePreventionCreationError, pin)
                card.revealed_to = seats
                card.logical_object_id = "c@2"
                self.assertRaises(creation.DamagePreventionCreationError, pin)
                card.logical_object_id = "c@1"
                frame.referred_object_ids.clear()
                self.assertEqual((), choices())
                self.assertRaises(creation.DamagePreventionCreationError, pin)
