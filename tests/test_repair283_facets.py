import json
import unittest
from unittest.mock import patch

from tests import test_repair279_face as previous
from quorune.errors import GameRuleError
from quorune.face_down_characteristics_model import reveal_face_down_results
from quorune.face_down_copy import current_face_down_copy_values, revealed_face_down_characteristics
from quorune.manifest import library_face_down_annotations, manifest_turn_up_spec
from quorune.rules.morph_actions import commit_turn_face_up


class Facets(unittest.TestCase):
    fixture = previous.Live.fixture
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card
    staged = previous.Live.staged

    def test_repair283_facets_Facets_stack(self):
        session, card = self.staged()
        engine = session.engine
        mask = current_face_down_copy_values(engine, card)
        self.assertEqual(("Creature", "", "2"), (mask["type_line"], mask["name"], mask["power"]))
        packet = json.dumps(session.packet("pilot:D", full=True))
        self.assertIn('"fd_cast_order": ' + str(card.zone_timestamp), packet)
        self.assertNotIn("spec_fingerprint", packet)
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(mask, current_face_down_copy_values(engine, card))
        self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:D", full=True)))
        card.annotations.update(library_face_down_annotations(cloaked=True))
        with self.assertRaises(GameRuleError):
            current_face_down_copy_values(engine, card)

    def test_repair283_facets_Facets_printed(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        for cloak in (False, True):
            card.annotations = library_face_down_annotations(cloaked=cloak)
            values = current_face_down_copy_values(engine, card)
            self.assertEqual(["Ward {2}"] if cloak else [], values["keywords"])
            self.assertEqual("Enchantment", revealed_face_down_characteristics(engine, card)["type_line"])
            self.assertTrue(card.face_down)
        card.annotations = library_face_down_annotations(cloaked=False)
        card.oracle_id = " "
        with patch.object(type(engine.card_db), "by_oracle_id") as lookup:
            self.assertIsNone(manifest_turn_up_spec(engine, "B", card))
            with self.assertRaises(GameRuleError):
                revealed_face_down_characteristics(engine, card)
            lookup.assert_not_called()

    def test_disclosure(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        before = len(engine.state.events)
        with self.assertRaises(ValueError):
            reveal_face_down_results(engine, departing=("B", "unknown"))
        engine.state.game_over = 1
        with self.assertRaises(ValueError):
            reveal_face_down_results(engine, departing=None)
        self.assertEqual(before, len(engine.state.events))
        engine.state.game_over = True
        reveal_face_down_results(engine, departing=None)
        self.assertEqual([card.printed_name], [e.details["card"] for e in engine.state.events[before:]
                                              if e.code == "card.reveal"])

    def test_repair283_facets_Facets_quote(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        engine.state.priority_player = "B"
        engine.state.players["B"].mana_pool.update(W=2, C=4)
        response = {"card": card.ref, "pay": "auto"}
        with patch.object(engine, "_pay_for_cost") as pay:
            for extra in ({"expiry_revision": -1}, {"proposal_fingerprint": None}):
                with self.assertRaisesRegex(GameRuleError, "stale"):
                    commit_turn_face_up(engine, seat="B", response={**response, **extra})
            pay.assert_not_called()
        self.assertTrue(card.face_down)
        commit_turn_face_up(engine, seat="B", response=response)
        self.assertFalse(card.face_down)
