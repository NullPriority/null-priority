import unittest
from unittest.mock import patch

import test_created_entry_aura_attachment as native
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.hand_library_redraw_model import HandLibraryArrivalOrder
from quorune.record import authoritative_state_hash
from quorune.rules.zone_exchange import ZoneExchangePlan


class ExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = native.CreatedEntryAuraAttachmentTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def test_external_identity(self):
        for whole in (False, True):
            game = self.runtime.session(289701 + whole)
            state = game.state
            hand = tuple(state.players["A"].zones["hand"])
            stranger = state.cards[state.players["B"].zones["hand"][0]]
            plan = (ZoneExchangePlan.whole_hand_and_library(state, "A") if whole
                    else ZoneExchangePlan.hand_and_exile(state, "A", hand, ()))
            order = HandLibraryArrivalOrder("A", "bottom", hand) if whole else None
            move = game.engine._move_cards_simultaneously

            def alias(*args, **kwargs):
                moved = move(*args, **kwargs)
                moved[0].object_id = stranger.object_id
                moved[0].zone_change_counter = stranger.zone_change_counter
                return moved

            before = authoritative_state_hash(state)
            with patch.object(game.engine, "_move_cards_simultaneously", side_effect=alias):
                self.assertFalse(plan.commit(game.engine, reason="alias", library_order=order))
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertTrue(plan.commit(game.engine, reason="retry", library_order=order))

    def test_multiple_restrictions(self):
        game, old, target = self.runtime.begin(289703)
        old, target = game.state.cards[old.object_id], game.state.cards[target.object_id]
        new = self.runtime.add(game.engine, "Pacifism", zone="hand", ref="second-pacifism")

        def identity(card):
            return ContinuousObjectIdentity(card.object_id, card.logical_object_id)

        plan = ZoneExchangePlan.aura_swap(game.state, "A", identity(old), identity(new))
        before = authoritative_state_hash(game.state)
        module = "quorune.effect_runtime.zones_and_attachments"
        with (patch(module + "._resolved_attachment_kinds", return_value=("aura", "fortification")),
            patch(module + "._attachment_target_is_legal",
                  side_effect=lambda *args, attachment_kind: attachment_kind == "aura") as legal
        ):
            self.assertFalse(plan.commit(game.engine, reason="mixed"))
            self.assertIn("fortification", [call.kwargs["attachment_kind"] for call in legal.call_args_list])
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(plan.commit(game.engine, reason="retry"))
        self.assertEqual(target.object_id, game.state.cards[new.object_id].attached_to)
