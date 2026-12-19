import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.library_order_model import LibraryArrivalOrder
from quorune.semantic_runtime.action_permissions import LibraryTopVisibility
from quorune.zone_transitions import ZoneTransitionOwner


class ZoneIntervals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.left, cls.right = load_assets()
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        session = make_session(self.db, self.left, self.right, players=2, seed=274401)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = engine.state.priority_player = None
        self.owner = ZoneTransitionOwner(engine)
        self.cards = [next(c for c in engine.state.cards.values()
                           if c.owner == "A" and c.printed_name == name)
                      for name in ("Sol Ring", "Sensei's Divining Top")]
        for card in self.cards:
            engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        self.library = engine.state.players["A"].zones["library"]
        self.top = engine.state.cards[self.library[-1]]
        self.counter = self.top.zone_change_counter

    def visibility(self, host, seat, viewer):
        if seat == "A" and any(c.zone == "battlefield" for c in self.cards):
            return LibraryTopVisibility.PUBLIC
        return None

    def test_last_source(self):
        with patch("quorune.semantic_runtime.action_permissions.library_top_visibility", self.visibility):
            for index, card in enumerate(self.cards):
                self.owner.move_card(card.object_id, "graveyard", log=False)
                self.assertEqual(self.counter + index, self.top.zone_change_counter)
                self.assertEqual(self.top.object_id, self.library[-1])

    def test_displaced_top(self):
        with patch("quorune.semantic_runtime.action_permissions.library_top_visibility", self.visibility):
            self.owner.commit_library_partition("A", top_top_first=(), bottom_bottom_first=(self.library[-2],))
            self.assertEqual(self.counter, self.top.zone_change_counter)
            self.owner.commit_library_partition("A", top_top_first=(self.library[-2],), bottom_bottom_first=())
            self.assertEqual(self.counter + 1, self.top.zone_change_counter)

    def test_bottom_group(self):
        ids = tuple(c.object_id for c in self.cards)
        for card in self.cards:
            self.owner.move_card(card.object_id, "graveyard", log=False)
        self.owner.move_cards_simultaneously(
            [(oid, "library") for oid in ids], reason="bottom", log=True,
            library_order=LibraryArrivalOrder("A", "bottom", ids[::-1]))
        self.assertEqual(list(ids[::-1]), self.library[:2])
        self.assertTrue(all(c.known_to == ["A"] for c in self.cards))
        self.assertEqual(self.counter, self.top.zone_change_counter)

    def test_stack_reset(self):
        card = self.cards[0]
        self.owner.move_card(card.object_id, "hand", log=False)
        self.owner.remove_from_zone(card)
        self.owner.reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = "B"
        card.temporary_keywords.append("flying")
        self.owner.reset_zone_change(card, "battlefield")
        self.assertEqual("B", card.controller)
        self.assertFalse(card.temporary_keywords)
        self.owner.reset_zone_change(card, "hand")
        self.assertEqual("A", card.controller)
