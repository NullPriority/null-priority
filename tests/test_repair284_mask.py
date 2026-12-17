import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from tests import test_repair283_facets as prior
from quorune.errors import GameRuleError
from quorune.face_down_characteristics_model import reveal_face_down_results
from quorune.face_down_copy import (
    current_face_down_copy_values, revealed_face_down_characteristics, token_snapshot_identity,
)
from quorune.manifest import library_face_down_annotations, manifest_turn_up_spec


class Mask(unittest.TestCase):
    fixture = prior.Facets.fixture
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card
    staged = prior.Facets.staged

    def test_repair284_mask_Mask_history(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        engine.state.turn_sequence = max(1, engine.state.turn_sequence)
        engine._log("B", "combat.attack", "Attack", {"attackers": {card.ref: "D"}},
                    changed_objects=[card.object_id], changed_players=["B"])
        engine.state.turn_sequence += 1
        def packet():
            return json.dumps(session.packet("pilot:D", full=True))
        self.assertIn("fd_attacked_last_turn", packet())
        self.assertNotIn(card.printed_name, packet())
        card.entered_battlefield_turn_sequence = engine.state.turn_sequence
        self.assertNotIn("fd_attacked_last_turn", packet())

    def test_repair284_mask_Mask_masks(self):
        session, card = self.staged()
        engine = session.engine
        for cloak in (False, True):
            card.annotations = library_face_down_annotations(cloaked=cloak)
            values = current_face_down_copy_values(engine, card)
            self.assertEqual(["Ward {2}"] if cloak else [], values["keywords"])
            self.assertEqual(("custom-copy:face-down", ""), token_snapshot_identity(engine, card, values))
            with self.assertRaises(ValueError):
                token_snapshot_identity(engine, card, dict(values, name=False))

    def test_detached(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        engine.state.cards["wrong"] = engine.state.cards.pop(card.object_id)
        before = len(engine.state.events)
        with self.assertRaisesRegex(ValueError, "Detached"):
            reveal_face_down_results(engine, departing=(card.owner,))
        self.assertEqual(before, len(engine.state.events))

    def test_repair284_mask_Mask_faces(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        card.annotations = library_face_down_annotations(cloaked=False)
        for layout in ("transform", "modal_dfc"):
            record = SimpleNamespace(oracle_id=card.oracle_id, layout=layout,
                                     faces=({"name": "Front"}, {"name": "Front"}))
            with patch.object(type(engine.card_db), "by_oracle_id", return_value=record):
                self.assertIsNone(manifest_turn_up_spec(engine, "B", card))
                with self.assertRaises(GameRuleError):
                    revealed_face_down_characteristics(engine, card)
                self.assertEqual("", current_face_down_copy_values(engine, card)["name"])
