import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from common import load_assets, make_session, keep_all
from quorune.errors import GameRuleError
from quorune.library_order_model import LibraryArrivalOrder
from quorune.rules.graveyard_arrival_order import GraveyardArrivalChoiceRequired
from quorune.semantic_runtime.action_permissions import (
    hold_library_tops, library_top_visibility, LibraryTopVisibility,
)
from quorune.zone_transitions import ZoneTransitionOwner
from native_database_fixture import native_database_teardown


class ZoneRepairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.left, cls.right = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def setUp(self):
        session = make_session(self.db, self.left, self.right, players=2, seed=274401)
        keep_all(session)
        self.engine = session.engine
        self.engine.permissions.invalidate_current()
        self.engine.state.pending_decision = None
        self.engine.state.priority_player = None
        self.owner = ZoneTransitionOwner(self.engine)
        self.state = self.engine.state
        self.zones = self.state.players["A"].zones
        self.cards = [next(c for c in self.state.cards.values()
                           if c.owner == "A" and c.printed_name == name)
                      for name in ("Sol Ring", "Sensei's Divining Top")]

    def test_command_status(self):
        card = self.state.cards[self.zones["command"][0]]
        stale = deepcopy(card)
        self.assertTrue(self.owner.turn_face_down(card))
        self.assertNotEqual(stale.logical_object_id, card.logical_object_id)
        self.assertEqual([], card.revealed_to)
        before = deepcopy(self.state.to_dict())
        self.assertFalse(self.owner.turn_face_down(card))
        with self.assertRaises(GameRuleError):
            self.owner.turn_face_down(stale)
        self.assertEqual(before, self.state.to_dict())

    def test_bound_cards(self):
        card = self.state.cards[self.zones["command"][0]]
        before = deepcopy(self.state.to_dict())
        for name in ("Conspiracy", "Phenomenon", "Plane", "Scheme", "Vanguard"):
            with patch.object(type(self.engine.card_db), "by_oracle_id",
                              return_value=SimpleNamespace(type_line=name)):
                self.owner.move_card(card.object_id, "graveyard")
                self.assertEqual([], self.owner.move_cards_simultaneously(
                    [(card.object_id, "graveyard")], reason="bound", log=True))
            self.assertEqual(before, self.state.to_dict())
        self.owner.move_card(card.object_id, "graveyard")
        self.assertEqual("graveyard", card.zone)

    def test_owner_order(self):
        for card in self.cards:
            self.engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        changes = [(c.object_id, "graveyard") for c in self.cards]
        with self.assertRaises(GraveyardArrivalChoiceRequired) as caught:
            self.owner.move_cards_simultaneously(changes, reason="order", require_graveyard_order=True)
        orders = caught.exception.orders
        refs = tuple(c.ref for c in reversed(self.cards))
        with self.assertRaises(ValueError):
            orders.submit("B", refs)
        self.owner.move_cards_simultaneously(changes, reason="order", graveyard_orders=orders.submit("A", refs))
        self.assertEqual([c.object_id for c in reversed(self.cards)], self.zones["graveyard"][-2:])

    def test_ordered_visibility(self):
        for card in self.cards:
            self.engine.move_card(card.object_id, "graveyard", log=False)
        previous = self.state.cards[self.zones["library"][-1]]
        old = previous.logical_object_id
        ids = tuple(c.object_id for c in self.cards)
        counters = [c.zone_change_counter for c in self.cards]
        with patch("quorune.semantic_runtime.action_permissions.library_top_visibility",
                   return_value=LibraryTopVisibility.PUBLIC):
            self.owner.move_cards_simultaneously(
                [(oid, "library") for oid in ids], reason="bottom",
                library_order=LibraryArrivalOrder("A", "bottom", ids[::-1]))
        self.assertEqual(old, previous.logical_object_id)
        self.assertEqual(list(ids[::-1]), self.zones["library"][:2])
        self.assertEqual([n + 1 for n in counters], [c.zone_change_counter for c in self.cards])
        self.assertTrue(all(c.known_to == ["A"] for c in self.cards))

    def test_announcement_hold(self):
        with hold_library_tops(self.state):
            self.owner.move_card(self.zones["library"][-1], "hand", log=False)
            with patch("quorune.semantic_runtime.action_permissions.controller_action_permissions") as query:
                for viewer in ("A", "B"):
                    self.assertIsNone(library_top_visibility(self.engine, "A", viewer))
                query.assert_not_called()
        with patch("quorune.semantic_runtime.action_permissions.controller_action_permissions") as query:
            library_top_visibility(self.engine, "A", "B")
            query.assert_called_once()

    def test_stale_prevention(self):
        card = self.cards[0]
        self.engine.move_card(card.object_id, "hand", log=False)
        from quorune.zone_transitions import PreparedZoneChange
        from unittest.mock import Mock
        plan = Mock(spec=PreparedZoneChange,
            object_id=card.object_id, logical_object_id="stale",
            origin="hand", requested_destination="battlefield",
            destination_controller="A", entry_face_id=card.oracle_id,
            state_revision=0, event_sequence=0, destination="battlefield",
            entry_prohibited=True)
        with self.assertRaises(GameRuleError):
            self.owner.move_cards_simultaneously(
                [(card.object_id, "battlefield")], reason="expired",
                prepared_replacements={card.object_id: plan})
        self.assertEqual("hand", card.zone)
