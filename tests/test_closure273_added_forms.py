import unittest
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from quorune.entry_results import plan_entry_face
from quorune.external_entry_state_model import PERMANENT_CARD_TYPES
from quorune.model import CardInstance
from quorune.state_based_execution import permanent_sba_snapshots
from quorune.target_forms import SharedPermanentTypeScope


class PermanentFormsTests(unittest.TestCase):
    def test_permanent_card_faces(self):
        scope = SharedPermanentTypeScope.PERMANENT
        self.assertIs(scope.types, PERMANENT_CARD_TYPES)
        self.assertEqual(scope.types, {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
        for line, expected in (("Land", "battlefield"), ("Kindred Artifact", "battlefield"),
                               ("Kindred Instant", None), ("Kindred", None)):
            with self.subTest(line=line):
                record = SimpleNamespace(layout="modal_dfc", faces=(
                    {"name": "Front", "type_line": line}, {"name": "Back", "type_line": "Creature"},
                ))
                self.assertEqual(plan_entry_face(record, origin="hand").destination, expected)

    def test_typeless_battlefield_snapshot(self):
        cards = {key: CardInstance(key, key, key, key, "A", "A", zone)
                 for key, zone in (("live", "battlefield"), ("hidden", "battlefield"), ("gone", "exile"))}
        cards["hidden"].phased_out = True
        player = SimpleNamespace(zones={"battlefield": [*cards, "live"]})
        host = SimpleNamespace(active_seats=["A"], state=SimpleNamespace(cards=cards, players={"A": player}),
                               _type_parts=lambda line: (set(), set(), set()))
        with patch("quorune.state_based_execution.read_characteristic_fields", return_value={"type_line": ""}) as read, \
             patch("quorune.sacrifice_prohibition_model.sacrifice_is_prohibited", return_value=True):
            snapshots = permanent_sba_snapshots(host)
        self.assertEqual([(s.object_id, s.phased_out) for s in snapshots], [("live", False), ("hidden", True)])
        self.assertFalse(snapshots[0].card_types)
        read.assert_called_once()
        self.assertIs(read.call_args.args[1], cards["live"])
