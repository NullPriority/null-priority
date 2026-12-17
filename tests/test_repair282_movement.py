import unittest
from copy import deepcopy

from common import keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.airbend import AirbendBatch, current_airbend_cast_permission
from quorune.semantic_runtime.zone_replacements import capture_zone_change_replacement_snapshot
from quorune.zone_object_state import face_down_exile_viewers
from quorune.zone_transitions import ZoneTransitionOwner


class Movement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        session = make_session(self.db, self.first, self.second, players=2, seed=282400)
        keep_all(session)
        self.engine = session.engine
        self.engine.permissions.invalidate_current()
        self.engine.state.pending_decision = None
        self.engine.state.priority_player = None
        self.card = next(c for c in self.engine.state.cards.values()
                         if c.owner == "A" and c.printed_name == "Sol Ring")
        self.owner = ZoneTransitionOwner(self.engine)

    def test_repair282_movement_Movement_snapshot(self):
        oid = self.card.object_id
        changes = [(oid, "battlefield")]
        before = authoritative_state_hash(self.engine.state)
        for colors in ([], {oid: [""]}, {oid: ["WU"]}, {oid: ["W", "W"]}):
            with self.subTest(colors=colors), self.assertRaisesRegex(GameRuleError, "mappings|WUBRG"):
                capture_zone_change_replacement_snapshot(
                    self.engine, changes, mana_colors_spent=colors, error_type=GameRuleError)
        capture_zone_change_replacement_snapshot(self.engine, changes, destination_controllers={oid: "A"})
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_repair282_movement_Movement_exile(self):
        card = self.card
        self.owner.move_card(card.object_id, "battlefield", controller="B", reason="entry")
        batch = AirbendBatch.select(self.engine.state, actor="B", permanents=(card,))
        self.assertEqual((card.ref,), batch.apply(self.engine, reason="airbend"))
        self.assertIsNone(current_airbend_cast_permission(card, "B"))
        self.assertIsNotNone(current_airbend_cast_permission(card, "A"))
        move = self.owner.move_exiled_cards_to_library_bottom_random
        args = dict(owner="A", randomization_key="group", reason="return")
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaisesRegex(GameRuleError, "sequence"):
            move(card.object_id, **args)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        move([card.object_id], **args)
        self.assertEqual(card.object_id, self.engine.state.players["A"].zones["library"][0])
        self.assertIsNone(current_airbend_cast_permission(card, "A"))

    def test_detached_view(self):
        card = self.card
        self.owner.move_card(card.object_id, "exile", reason="exile")
        card.face_down = True
        card.known_to = ["A"]
        card.revealed_to = []
        self.assertEqual({"A"}, face_down_exile_viewers(self.engine.state, card))
        self.assertFalse(face_down_exile_viewers(self.engine.state, deepcopy(card)))
