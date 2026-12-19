import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from tests import test_repair278_terminal as terminal
from tests import test_repair278_face as face
from quorune.composition_face_changes import commit_face_up_status
from quorune.errors import GameRuleError
from quorune.face_down_characteristics_model import reveal_face_down_results
from quorune.face_down_copy import current_face_down_copy_values, revealed_face_down_characteristics
from quorune.manifest import manifest_turn_up_spec, _printed_creature_price
from quorune.rules.morph_actions import build_turn_face_up_offers, commit_turn_face_up


class Physical(unittest.TestCase):
    setUp = face.FaceTests.setUp

    def test_repair279_face_Physical_price(self):
        def quote(cost):
            return _printed_creature_price("Creature", cost,
                type_parts=lambda _: ({"creature"}, set()), method="manifest")
        self.assertEqual(2, len(quote("{W/U}").mana_cost_options))
        self.assertIsNone(quote(""))
        self.assertIsNone(manifest_turn_up_spec(self.host, "B", deepcopy(self.card)))

    def test_status(self):
        snapshot = current_face_down_copy_values(self.host, self.card)
        self.assertEqual(("Creature", "2", "2", ""),
                         tuple(snapshot[k] for k in ("type_line", "power", "toughness", "name")))
        self.card.face_down = 0
        with self.assertRaises(GameRuleError):
            current_face_down_copy_values(self.host, self.card)
        self.card.annotations = None
        self.assertEqual((), build_turn_face_up_offers(self.host, "B", self.card))

    def test_repair279_face_Physical_preview(self):
        def swap(host, card, **kwargs):
            card.oracle_id = "changed"
        with patch("quorune.semantic_runtime.entry_copy.resolve_face_up_copy", swap):
            with self.assertRaisesRegex(GameRuleError, "subject changed"):
                commit_face_up_status(self.owner, self.card, viewers=("A", "B"))
        self.assertTrue(self.card.face_down)
        self.assertFalse(self.card.revealed_to)

    def test_results(self):
        state = self.host.state
        state.face_down_departure_reveal_version = 1
        state.cards["duplicate"] = deepcopy(self.card)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            reveal_face_down_results(self.host, departing=("A",))
        state.cards.pop("duplicate")
        events = []
        self.host._log = lambda *args, **kwargs: events.append(args[3])
        reveal_face_down_results(self.host, departing=("B",))
        self.assertFalse(events)
        reveal_face_down_results(self.host, departing=("A",))
        self.assertEqual(["Hidden"], [item["card"] for item in events])


class Live(unittest.TestCase):
    fixture = terminal.TerminalTests.fixture
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card
    staged = terminal.TerminalTests.staged

    def test_repair279_face_Live_projection(self):
        session, card = self.staged(resolve=True)
        packet = json.dumps(session.packet("pilot:D", full=True))
        self.assertIn('"fd_method": "morph"', packet)
        self.assertIn('"fd_entry_order": ' + str(card.zone_timestamp), packet)
        self.assertNotIn("spec_fingerprint", packet)
        self.assertEqual("Creature", current_face_down_copy_values(session.engine, card)["type_line"])
        self.assertEqual("Enchantment", revealed_face_down_characteristics(session.engine, card)["type_line"])
        self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:D", full=True)))

    def test_repair279_face_Live_payment(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        engine.state.priority_player = "B"
        engine.state.players["B"].mana_pool.update(W=2, C=4)

        def stale(*args, **kwargs):
            card.zone_timestamp += 1

        with patch.object(engine, "_pay_for_cost", stale):
            with self.assertRaisesRegex(GameRuleError, "changed during mana payment"):
                commit_turn_face_up(engine, seat="B", response={"card": card.ref, "pay": "auto"})
        self.assertTrue(card.face_down)
        self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:D", full=True)))
