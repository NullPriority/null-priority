import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.composition_face_changes import current_face_up_subject
from quorune.defined_token_faces import CopiableTokenFace
from quorune.face_down_characteristics_model import reveal_face_down_results
from quorune.face_down_copy import current_face_down_copy_values
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.morph import MORPH_CAST_METHOD, MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
from quorune.rules.room_copy_values import room_copy_characteristics
from quorune.shared_type_doors import SHARED_TYPE_COPY_FIELD, SharedTypeDoors, DoorInstruction


class VisibilityTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("one", "R1", "secret", "Hidden Land", "B", "B", "battlefield",
                                 face_down=True, zone_timestamp=12)
        self.card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(MORPH_CAST_METHOD)
        self.state = SimpleNamespace(cards={"one": self.card}, face_down_characteristics_version=1,
                                     face_down_departure_reveal_version=1, game_over=False)
        self.host = SimpleNamespace(state=self.state, _log=Mock())

    def test_mask_and_departure(self):
        values = current_face_down_copy_values(self.host, self.card)
        self.assertEqual(("", "", "Creature", "2", "2", ""),
                         tuple(values[k] for k in ("name", "mana_cost", "type_line", "power",
                                                   "toughness", "oracle_text")))
        self.assertNotIn("Hidden Land", repr(values))
        self.card.annotations[MORPH_FACE_DOWN_ANNOTATION]["name"] = "Hidden Land"
        with self.assertRaises(GameRuleError):
            current_face_down_copy_values(self.host, self.card)
        with self.assertRaises(ValueError):
            reveal_face_down_results(self.host, departing=["B"])
        self.host._log.assert_not_called()

    def test_seat_scope(self):
        with self.assertRaises(ValueError):
            reveal_face_down_results(self.host, departing="AB")
        reveal_face_down_results(self.host, departing=["A"])
        self.host._log.assert_not_called()
        reveal_face_down_results(self.host, departing=["B"])
        self.assertEqual("Hidden Land", self.host._log.call_args.args[3]["card"])
        self.assertTrue(self.card.face_down)

    def test_disclosure_snapshot(self):
        before = current_face_up_subject(self.state, self.card)
        self.card.known_to.append("A")
        self.assertNotEqual(before, current_face_up_subject(self.state, self.card))

    def test_door_projection(self):
        names = ("Atrium", "Gallery")
        values = {SHARED_TYPE_COPY_FIELD: [
            CopiableTokenFace(name, dict(name=name, mana_cost="{U}", mana_value=1,
                type_line="Enchantment — Room", display_text=name + " text", colors=["U"],
                keywords=[], produced_mana=[], activated_abilities=[])).to_dict() for name in names]}
        card = SimpleNamespace(zone="exile", active_face=None)
        view = lambda: room_copy_characteristics(card, values)
        combined = view()
        self.assertEqual("Atrium // Gallery", combined["name"])
        combined[SHARED_TYPE_COPY_FIELD].clear()
        card.zone = "stack"
        with self.assertRaises(ValueError):
            view()
        for card.active_face in names:
            self.assertEqual(card.active_face, view()["name"])
        card.zone = "battlefield"
        doors = SharedTypeDoors(names, printed=False)
        card.shared_type_doors = doors.unlock("Gallery")
        self.assertEqual("Gallery text", view()["display_text"])
        with self.assertRaises(ValueError):
            card.shared_type_doors.unlock("Gallery")
        both = doors.apply(DoorInstruction.UNLOCK_ALL, None)
        self.assertEqual(both, card.shared_type_doors.unlock("Atrium"))
        card.shared_type_doors = both.lock("Gallery")
        self.assertEqual("Atrium text", view()["display_text"])
        with self.assertRaises(ValueError):
            card.shared_type_doors.lock("Gallery")

    def test_public_cast_order(self):
        import test_morph_rules as fixtures
        runtime = fixtures.FixedManaMorphRuntimeTests
        runtime.setUpClass()
        self.addCleanup(runtime.tearDownClass)
        case = runtime()
        session = case.session(7080601, players=4)
        card = case.add_card(session, name="Lumithread Field", ref="MORPH1")
        session.engine.state.players["B"].mana_pool.update({"W": 1, "C": 4})
        case.prepare_priority(session)
        response = session.act("pilot:B", {"action_id": "cast-morph:" + card.ref})
        self.assertTrue(response.ok, response.summary)
        for seat in ("A", "C", "D"):
            stack = session.packet("pilot:" + seat, full=True)["state"]["stack"]
            self.assertEqual(card.zone_timestamp, stack[0]["fd_cast_order"])
            self.assertNotIn(card.printed_name, repr(stack))
