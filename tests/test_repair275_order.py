import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.errors import StateInvariantError
from quorune.linked_card_type import ANNOTATION, bound_card_type
from quorune.phasing import PhaseTransition, PhasingRecord, _commit_phasing, _identity
from quorune.player_result_events import PlayerDepartureSnapshot, publish_player_elimination_events
from quorune.rules.resolved_land_name import DESIGNATION_FIELD, MECHANIC, land_name_designation_fact
from quorune.semantic_runtime.activation_restrictions import _restriction_name
from quorune.turn_priority_model import ELIMINATION_EVENT_VERSION_FIELD


class OrderTests(unittest.TestCase):
    def test_legacy_loss_snapshot(self):
        state = NS(players={"B": NS(in_game=False)})
        host = NS(state=state, active_seats=("A", "C"))
        saved = PlayerDepartureSnapshot(("B",), frozenset(host.active_seats), None, ())
        publish_player_elimination_events(host, ("B",), None, reason="loss")
        with self.assertRaises(StateInvariantError):
            publish_player_elimination_events(host, ("B",), saved, reason="loss")
        setattr(state, ELIMINATION_EVENT_VERSION_FIELD, True)
        with self.assertRaises(ValueError):
            publish_player_elimination_events(host, ("B",), saved, reason="loss")

    def test_repair275_order_OrderTests_direction(self):
        card = NS(object_id="c", logical_object_id="c1", zone="battlefield",
                  phased_out=False, phasing_record=None, controller="A")
        host = NS(state=NS(cards={"c": card}))
        self.assertEqual((), _commit_phasing(host, ()))
        with self.assertRaises(ValueError):
            _commit_phasing(host, (PhaseTransition(_identity(card), PhasingRecord("A"), 1),))
        self.assertFalse(card.phased_out)

    def test_land_reader(self):
        source = NS(logical_object_id="obj", annotations={"chosen_name": "Forest"})
        program = NS(coverage=(), oracle_id="id", provenance={"face_id": "front"})
        self.assertEqual("Forest", _restriction_name(source, program, "Forest"))
        source.annotations[DESIGNATION_FIELD] = land_name_designation_fact(source, program, "Forest")
        self.assertEqual("", _restriction_name(source, program, "Forest"))
        program.coverage = (MECHANIC,)
        self.assertEqual("Forest", _restriction_name(source, program, "Forest"))
        source.logical_object_id = "new"
        self.assertEqual("", _restriction_name(source, program, "Forest"))

    def test_unbound_consumer(self):
        fact = dict(choice=dict(card_type="artifact", component_id="a:0", origin_logical_id="prev"),
                    logical_object_id="obj", face="front", copy_form="copy", consumer="reader")
        source = NS(zone="battlefield", phased_out=False, logical_object_id="obj",
                    active_face="front", annotations={ANNOTATION: fact})
        with patch("quorune.linked_card_type.entry_opponent_copy_form", return_value="copy"):
            self.assertEqual("artifact", bound_card_type(source, "reader"))
            self.assertIsNone(bound_card_type(source, "sibling"))
            fact["consumer"] = None
            self.assertIsNone(bound_card_type(source, None))
