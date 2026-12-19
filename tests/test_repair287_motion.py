import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import test_object_identity as identity
from quorune import zone_trigger_processing as zone
from quorune.errors import StateInvariantError
from quorune.model import CardInstance
from quorune.zone_trigger_events import ZoneChangeOccurrence
from quorune.zone_transition_model import ZoneDepartureSnapshot


class Motion(unittest.TestCase):
    def test_token_batch(self):
        fixture = identity.ObjectIdentityAndTokenLifecycleTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        engine = fixture.make_engine(6028701)
        engine.create_token("A", name="Motion Saproling", characteristics={
            "type_line": "Token Creature - Saproling", "power": "1", "toughness": "1"})
        token = fixture.card(engine, "A", "Motion Saproling")
        engine.move_card(token.object_id, "graveyard", reason="first move", log=False)
        before = token.logical_object_id
        other = next(c for c in engine.state.cards.values()
                     if c.owner == "B" and c.zone == "hand" and not c.is_commander)
        moved = engine._move_cards_simultaneously(
            [(token.object_id, "exile"), (other.object_id, "exile")], reason="mixed")
        self.assertEqual([other.object_id], [c.object_id for c in moved])
        self.assertEqual("exile", other.zone)
        self.assertEqual([], engine._move_cards_simultaneously(
            [(token.object_id, "battlefield")], reason="no return"))
        self.assertEqual(("graveyard", before), (token.zone, token.logical_object_id))

    def test_repair287_motion_Motion_payment(self):
        card = CardInstance("c", "C1", "oracle", "Test", "A", "A", "battlefield")
        card.zone_change_counter = 1
        payment = dict(schema_version=1, count=2, instance_id="k", cost_fingerprint="a"*64)
        roster = SimpleNamespace(sources=(), source_zones={})
        departure = ZoneDepartureSnapshot("stack", "A", "c@0", {}, (), None, roster,
                                          cast_option="kicked", multikicker_paid=payment)
        move = ZoneChangeOccurrence("c", "C1", "A", "stack", "battlefield", "A", "A",
                                    "c@0", "c@1", 1, False, True, {}, {},
                                    cast_option="kicked", multikicker_paid=payment)
        host = SimpleNamespace(state=SimpleNamespace(cards={"c": card}))
        with patch.object(zone, "order_observing_trigger_sources", side_effect=StopIteration) as order:
            for altered in (replace(move, multikicker_paid=dict(payment, count=3)),
                            replace(move, multikicker_paid=None), replace(move, putting_player="B")):
                with self.assertRaises(StateInvariantError):
                    zone.dispatch_committed_batch_zone_events(host, [(card, departure)], [altered], trigger_batch=[])
            order.assert_not_called()
            with self.assertRaises(StopIteration):
                zone.dispatch_committed_batch_zone_events(host, [(card, departure)], [move], trigger_batch=[])
            order.assert_called_once()

    def test_private_partition_projection(self):
        from common import keep_all, load_assets, make_session
        from quorune.rules.library_partition import LibraryPartitionError
        from quorune.zone_transitions import ZoneTransitionOwner

        db, left, right = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, left, right, players=2, seed=6028702)
        keep_all(session)
        owner = ZoneTransitionOwner(session.engine)
        library = session.state.players["A"].zones["library"]
        top = tuple(reversed(library[-2:]))
        cards = [session.state.cards[key] for key in top]

        def visible(seat):
            return session.packet("pilot:" + seat, full=True)["state"]["players"]["A"].get("known_top", [])

        for chooser, observer, order in (("A", "B", top), ("A", "B", top[::-1]), ("B", "A", top)):
            with self.subTest(chooser=chooser, order=order):
                for card in cards:
                    card.known_to = ["A", "B"]
                self.assertGreaterEqual(len(visible(observer)), 2)
                before = list(library)
                with self.assertRaises(LibraryPartitionError):
                    owner.commit_library_partition("A", chooser=chooser, top_top_first=top,
                                                   bottom_bottom_first=top)
                self.assertEqual(before, library)
                self.assertGreaterEqual(len(visible(observer)), 2)
                owner.commit_library_partition("A", chooser=chooser, top_top_first=order,
                                               bottom_bottom_first=())
                self.assertEqual(order, tuple(reversed(library[-2:])))
                self.assertEqual([], visible(observer))
                self.assertGreaterEqual(len(visible(chooser)), 2)

        session.state.cards[library[-1]].revealed_to = ["B"]
        owner.commit_library_partition("A", chooser="A", top_top_first=top, bottom_bottom_first=())
        self.assertEqual(1, len(visible("B")))
