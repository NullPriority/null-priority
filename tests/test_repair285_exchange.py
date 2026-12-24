import unittest
from unittest.mock import patch

import test_created_entry_aura_attachment as native
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.hand_library_redraw_model import HandLibraryArrivalOrder
from quorune.record import authoritative_state_hash
from quorune.rules.zone_exchange import ZoneExchangePlan


class ExchangeIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = native.CreatedEntryAuraAttachmentTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def test_repair285_exchange_ExchangeIntegrity_collision(self):
        for whole in (False, True):
            game = self.runtime.session(285701 + whole)
            hand = tuple(game.state.players["A"].zones["hand"])
            order = None
            if whole:
                plan = ZoneExchangePlan.whole_hand_and_library(game.state, "A")
                order = HandLibraryArrivalOrder("A", "bottom", hand)
            else:
                plan = ZoneExchangePlan.hand_and_exile(game.state, "A", hand, ())
            move = game.engine._move_cards_simultaneously

            def corrupt(*args, **kwargs):
                moved = move(*args, **kwargs)
                moved[0].object_id = moved[1].object_id
                moved[0].zone_change_counter = moved[1].zone_change_counter
                return moved

            before = authoritative_state_hash(game.state)
            with patch.object(game.engine, "_move_cards_simultaneously", side_effect=corrupt):
                self.assertFalse(plan.commit(game.engine, reason="collision", library_order=order))
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertTrue(plan.commit(game.engine, reason="retry", library_order=order))

    def test_host_replaced(self):
        game, old, target = self.runtime.begin(285703)
        old, target = game.state.cards[old.object_id], game.state.cards[target.object_id]
        new = self.runtime.add(game.engine, "Pacifism", zone="hand", ref="second-pacifism")

        def identity(card):
            return ContinuousObjectIdentity(card.object_id, card.logical_object_id)

        plan = ZoneExchangePlan.aura_swap(game.state, "A", identity(old), identity(new))
        move = ZoneExchangePlan._move

        def corrupt(*args):
            moved = move(*args)
            game.state.cards[target.object_id].zone_change_counter += 1
            return moved

        before = authoritative_state_hash(game.state)
        with patch.object(ZoneExchangePlan, "_move", corrupt):
            self.assertFalse(plan.commit(game.engine, reason="stale host"))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(plan.commit(game.engine, reason="retry"))
