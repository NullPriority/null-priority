import unittest
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune import zone_trigger_processing as zone
from quorune.errors import StateInvariantError
from quorune.model import CardInstance
from quorune.semantics import SemanticProgram
from quorune.trigger_processing import capture_prior_observers
from quorune.zone_trigger_events import ZoneChangeOccurrence, ZoneTransitionKind


class Departure(unittest.TestCase):
    def test_repair285_depart_Departure_prior(self):
        source = CardInstance("c", "C1", "oracle", "Test", "A", "B", "battlefield")
        candidate = deepcopy(source)
        host = NS(state=NS(cards={"c": source}),
                  semantics=NS(programs_for_event=lambda event: (event,)),
                  _semantic_event_sources=lambda **kw: (candidate,))
        for event in ("permanent.phases_out", "permanent.control_lost"):
            with patch.object(zone, "_damage_source_characteristics", return_value={}) as read:
                self.assertEqual("B", capture_prior_observers(host, event).sources[0].controller)
                for field, value in (("controller", "A"), ("phased_out", True),
                                     ("zone_change_counter", 2), ("zone", "hand")):
                    candidate = deepcopy(source)
                    setattr(candidate, field, value)
                    with self.assertRaises(StateInvariantError):
                        capture_prior_observers(host, event)
                read.assert_called_once()
                candidate = deepcopy(source)

    def test_repair285_depart_Departure_detached(self):
        card = CardInstance("c", "C1", "oracle", "Test", "A", "A", "hand")
        card.zone_change_counter = 1
        move = ZoneChangeOccurrence("c", "C1", "A", "graveyard", "hand", "B", "A",
                                    "c@0", "c@1", 1, False, True, {}, {})
        host = NS(state=NS(cards={"c": card}))
        zone._validate_arrival(card, move, host=host)
        stale = deepcopy(card)
        card.zone_change_counter += 2
        with patch.object(zone, "record_zone_change_history") as record:
            with self.assertRaises(StateInvariantError):
                zone.dispatch_zone_change_occurrence(
                    host, move, stale, departure_sources=(), departure_source_zones={},
                    departure_source_characteristics={}, trigger_batch=[])
            with self.assertRaises(StateInvariantError):
                zone.dispatch_committed_batch_zone_events(host, [(stale, None)], [move], trigger_batch=[])
            record.assert_not_called()

    def test_sacrifice(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, first, second, players=2, seed=6036001)
        keep_all(session)
        engine = session.engine
        pair = [c for c in engine.state.cards.values() if c.owner == "A" and not c.is_commander
                and "creature" in engine._type_parts(str(engine._effective_card_data(c).get("type_line") or ""))[0]][:2]
        for card in pair:
            engine.move_card(card.object_id, "battlefield", controller="A")
        source, other = pair
        for event in ("permanent.sacrificed", "creature.dies"):
            engine.semantics.put(SemanticProgram(
                key=f"{source.oracle_id}:test:{event}", label="Witness " + event,
                oracle_id=source.oracle_id, ability_id="test:" + event,
                active_zone="battlefield", event=event, effects=[]))
        engine._move_cards_simultaneously(
            ((source.object_id, "graveyard"), (other.object_id, "exile")),
            transition_kinds={c.object_id: ZoneTransitionKind.SACRIFICE for c in pair},
            reason="simultaneous sacrifices")
        self.assertCountEqual(
            [(item.label, item["context"]["card"]) for batch in engine.state.pending_trigger_batches
             for item in batch.items if item.label.startswith("Witness ")],
            [("Witness permanent.sacrificed", source.ref), ("Witness permanent.sacrificed", other.ref),
             ("Witness creature.dies", source.ref)])
