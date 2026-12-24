import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from quorune import zone_trigger_processing as zone
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import StateInvariantError
from quorune.model import CardInstance
from quorune.ravenous_model import EntryXInformation
from quorune.source_entry_cast_information import EntryCastInformation
from quorune.zone_transition_model import ZoneDepartureSnapshot
from quorune.zone_trigger_events import ZoneChangeOccurrence


class DepartureTests(unittest.TestCase):
    def test_receipts_before_first_observer(self):
        card = CardInstance("c", "C1", "oracle", "Test", "A", "B", "battlefield")
        card.zone_change_counter = 1
        departure = ZoneDepartureSnapshot("stack", "B", "c@0", {}, (), None,
                                          SimpleNamespace(sources=(), source_zones={}), putting_player="A")
        move = ZoneChangeOccurrence("c", "C1", "A", "stack", "battlefield", "B", "B",
                                    "c@0", "c@1", 1, False, True, {}, {}, putting_player="A")
        host = SimpleNamespace(state=SimpleNamespace(cards={"c": card}),
                               semantics=SimpleNamespace(programs_for_event=lambda event: ()))
        extra = EntryCastInformation(ContinuousObjectIdentity("c", "c@1"), None).to_dict()
        x = EntryXInformation("c", "c@1", 5).to_dict()
        with patch.object(zone, "order_observing_trigger_sources", side_effect=StopIteration) as order:
            for altered in (replace(move, source_entry_cast_information=extra),
                            replace(move, source_entry_x_information=x),
                            replace(move, putting_player="B")):
                with self.assertRaises(StateInvariantError):
                    zone.dispatch_committed_batch_zone_events(host, [(card, departure)], [altered], trigger_batch=[])
            order.assert_not_called()
            with self.assertRaises(StopIteration):
                zone.dispatch_committed_batch_zone_events(host, [(card, departure)], [move], trigger_batch=[])
            order.assert_called_once()
