from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune import zone_trigger_processing as processing
from quorune.rules.influence import influence_at_turn_start


class DepartureRangeTests(TestCase):
    def setUp(self):
        self.host = NS(
            state=NS(cards={}, influence_snapshot=influence_at_turn_start(tuple("abcde"), 1)),
            active_seats=tuple("abcd"), _dispatch_semantic_event=Mock(),
        )
        self.roster = processing.DepartureTriggerSnapshot(
            sources=tuple(NS(controller=s, object_id=s) for s in "edcba"),
        )
        self.move = NS(origin="battlefield", destination="battlefield", object_id="entered", previous_characteristics={}, current_characteristics={}, previous_controller="b", current_controller="d",
                       owner="d", token=False, card_object=True)

    def test_departure_order_and_replay(self):
        pending = []
        facts = {"x": {"power": 3}}
        for _ in range(2):
            processing._dispatch_before_move(
                self.host, self.roster, "creature.dies",
                {"previous_controller": "b", "owner": "d"}, pending,
                occurrence=self.move, characteristics=facts,
            )
            args = self.host._dispatch_semantic_event.call_args.kwargs
            self.assertEqual(tuple(s.controller for s in args["sources"]), tuple("cba"))
            self.assertIs(args["trigger_batch"], pending)
            self.assertIs(args["source_characteristics"], facts)
        self.assertEqual(len(self.roster.sources), 5)

    def test_private_lookback(self):
        self.move.previous_controller = "d"
        with patch.object(processing, "_has_graveyard_departure_lookback", return_value=True):
            processing._dispatch_graveyard_departure_lookback(
                self.host, self.move, {"owner": "d"}, self.roster, [],
            )
        call = self.host._dispatch_semantic_event.call_args
        self.assertEqual(call.args[1], {"owner": "d"})
        self.assertEqual(tuple(s.controller for s in call.kwargs["sources"]), ("d", "c"))

    def test_unlimited_shared_roster(self):
        self.host.state.influence_snapshot = None
        processing._dispatch_before_move(
            self.host, self.roster, "permanent.leave", {}, [], occurrence=self.move,
        )
        self.assertIs(self.host._dispatch_semantic_event.call_args.kwargs["sources"],
                      self.roster.sources)
