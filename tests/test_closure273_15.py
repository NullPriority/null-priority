from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune import permanent_transform as transform


class BatchValidation(TestCase):
    def test_late_invalid_prohibition_precedes_all_face_writes(self):
        host = SimpleNamespace(state=SimpleNamespace(),
                               semantics=SimpleNamespace(programs_for_event=lambda event: ()))
        cards = [SimpleNamespace(object_id=key, logical_object_id=key, zone="battlefield",
                                 phased_out=False, face_down=False, transform_count=0,
                                 permanent_composition=None, annotations={}, active_face="Front",
                                 ref=key, controller="A") for key in ("first", "last")]
        cards[1].annotations["transform_prohibitions_v1"] = {}
        with patch.object(transform, "defined_token_definition", return_value=None), patch(
            "quorune.day_night._bound_programs", return_value=()
        ), patch("quorune.day_night._bound_ability_presence", return_value=()), patch.object(
            transform, "_other_face", return_value=("Front", "Back")
        ):
            for conversion in (True, False):
                with self.assertRaisesRegex(transform.PermanentTransformError, "Malformed transform"):
                    transform.commit_transform_batch(
                        host, cards, reason="batch", day_night_instruction=False,
                        expected_transform_counts={"first": 0, "last": 0}, conversion=conversion,
                    )
                self.assertEqual(("Front", 0), (cards[0].active_face, cards[0].transform_count))
            cards[1].annotations.clear()
            self.assertIsNotNone(transform.transform_permanent(
                host, cards[0], expected_transform_count=0, day_night_instruction=False,
            ))
            self.assertEqual(("Back", 1), (cards[0].active_face, cards[0].transform_count))

    def test_flip_invalidates_characteristics_once(self):
        card = SimpleNamespace(object_id="o", ref="r", zone="battlefield", phased_out=False,
                               logical_object_id="i", permanent_composition=None, annotations={}, active_face=None)
        host = SimpleNamespace(state=SimpleNamespace(cards={"o": card}), card_record=lambda c: None,
                               _log=lambda *args, **kwargs: None)
        intent = SimpleNamespace(object_id="o", card_ref="r", incarnation="i", actor="A", reason="flip")
        with patch("quorune.characteristic_read_frames.invalidate_characteristic_reads") as clear, patch(
            "quorune.soulbond_state.reconcile_soulbond_pairs"
        ):
            self.assertEqual("r", transform.commit_source_flip(host, intent))
            self.assertIsNone(transform.commit_source_flip(host, intent))
            clear.assert_called_once_with(host)

    def test_explicit_false_precedes_legacy_printed_label(self):
        import test_activated_self_transform as fixtures
        from quorune.carddb_characteristics import base_card_characteristics

        fixture = fixtures.TriggeredTransformRuntimeTests()
        fixture.setUpClass()
        self.addCleanup(fixture.temporary.cleanup)
        self.addCleanup(fixture.db.close)
        game = fixture.session(71041001)
        card = fixture.add(game.engine, "Faithful Squire // Kaiso, Memory of Loyalty")
        record = fixture.db.by_oracle_id(card.oracle_id)
        card.active_face = record.faces[1]["name"]
        card.annotations.pop("flipped", None)
        self.assertEqual(card.active_face, base_card_characteristics(card, record)["name"])
        card.annotations["flipped"] = False
        self.assertEqual(record.faces[0]["name"], base_card_characteristics(card, record)["name"])
