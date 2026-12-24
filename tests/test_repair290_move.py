import unittest

from inherited_composition_fixture import InheritedNativeFixture
import test_announced_permanent_reveal as reveal
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.graveyard_arrival_order import GraveyardArrivalChoiceRequired
from quorune.rules.name_stickers import PLACEMENTS, placements
from quorune.zone_transitions import ZoneTransitionOwner
from test_source_name_sticker import HOT_DOG_SLOT


class GraveyardClockTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(reveal.AnnouncedPermanentRevealTests.setUpClass.__func__)

    def test_independent_owner_choices(self):
        engine = self.session(290404).engine
        engine.state.entry_timestamp_version = 1
        a, b = [self.add(engine, "Grizzly Bears", seat="A", ref=ref) for ref in ("first", "second")]
        changes = [(card.object_id, "graveyard") for card in (a, b)]
        move = ZoneTransitionOwner(engine).move_cards_simultaneously
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GraveyardArrivalChoiceRequired) as caught:
            move(changes, reason="pair", timestamp_orders=())
        orders = caught.exception.orders.submit("A", (b.ref, a.ref))
        with self.assertRaises(GameRuleError):
            move(changes, reason="pair", graveyard_orders=orders, timestamp_orders=(("B", (a.ref, b.ref)),))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        move(changes, reason="pair", graveyard_orders=orders, timestamp_orders=(("A", (a.ref, b.ref)),))
        self.assertLess(a.zone_timestamp, b.zone_timestamp)
        grave = engine.state.players["A"].zones["graveyard"]
        self.assertLess(grave.index(b.object_id), grave.index(a.object_id))

    def test_sticker_precedes_next_owner(self):
        engine = self.session(290613).engine
        engine.state.entry_timestamp_version = 1
        first, second = engine.apnap_order()[:2]
        a = self.add(engine, "Grizzly Bears", seat=first, ref="earlier")
        b = self.add(engine, "Grizzly Bears", seat=second, ref="later")
        a.annotations[PLACEMENTS] = [
            {"sticker": HOT_DOG_SLOT, "position": 0, "timestamp": engine._next_zone_timestamp()},
        ]
        ZoneTransitionOwner(engine).move_cards_simultaneously(
            [(b.object_id, "graveyard"), (a.object_id, "graveyard")], reason="pair")
        sticker, = placements(a)
        self.assertEqual(a.zone_timestamp + 1, sticker.timestamp)
        self.assertEqual(sticker.timestamp + 1, b.zone_timestamp)
