import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError
from quorune.conditional_exile_return import retain_or_return_conditional_exile
from quorune.linked_exile_return_model import CONDITIONAL_EXILE_CAST_VERSION
from quorune.zone_transition_model import _validate_outside_entry
from quorune.zone_transitions import ZoneTransitionOwner


class ZoneRepair(unittest.TestCase):
    def setUp(self):
        self.source = NS(zone="battlefield", object_id="s", logical_object_id="s1", annotations={})
        self.card = NS(zone="exile", owner="A", object_id="o", logical_object_id="o1",
                       ref="r", annotations={}, face_down=False, is_token=False,
                       is_card_object=True, is_spell_copy=False)
        self.host = NS(state=NS(cards={"s": self.source, "o": self.card}),
                       active_seats=("A",), _require_seat=Mock())
        self.owner = ZoneTransitionOwner(self.host)

    def retain(self, key):
        return retain_or_return_conditional_exile(
            self.host, NS(ref="stack", controller="A"), key,
            [dict(object_id="o", logical_object_id=self.card.logical_object_id, ref="r")],
            dict(_runtime_source=dict(object_id="s", logical_object_id="s1"),
                 spec=dict(schema_version=CONDITIONAL_EXILE_CAST_VERSION)))

    def test_return_group(self):
        self.assertEqual(self.retain("first"), [])
        self.assertIn("conditional_exile_cast", self.card.annotations)
        self.card.annotations.clear()
        with self.assertRaises(GameRuleError):
            self.retain("second")
        self.assertEqual(self.card.annotations, {})
        self.card.logical_object_id = "o2"
        self.assertEqual(self.retain("second"), [])
        self.assertEqual(len(self.source.annotations["conditional_exile_bindings"]), 2)

    def test_public_cleanup(self):
        move = self.owner.move_exiled_cards_to_library_bottom_random
        args = dict(owner="A", randomization_key="key", reason="cleanup")
        self.assertEqual(move([], **args), ())
        self.card.face_down = True
        with patch.object(ZoneTransitionOwner, "_shuffle_private_pile") as shuffle:
            with self.assertRaises(GameRuleError):
                move(["o"], **args)
            shuffle.assert_not_called()

    def test_repair279_zone_ZoneRepair_outside(self):
        self.card.zone = "outside"
        self.card.oracle_id = "oid"
        self.host.card_db = Mock()
        with patch("quorune.rules.activated_companion_action.paid_companion_entry", return_value=True), patch(
                "quorune.zone_object_state.outside_entry_allowed", side_effect=[False, True]):
            with self.assertRaises(GameRuleError):
                _validate_outside_entry(self.host, self.card, "hand")
            _validate_outside_entry(self.host, self.card, "hand")

    def test_extra_preparation(self):
        with self.assertRaisesRegex(GameRuleError, "complete simultaneous batch"):
            self.owner._validate_prepared_batch([], {})
            self.owner._validate_prepared_batch([], {"o": object()})
