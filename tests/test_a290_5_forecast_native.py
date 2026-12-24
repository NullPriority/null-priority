"""Recovered regression cases from test_forecast_native."""
from tests.test_forecast_native import (
    FORECAST_REVEAL_FIELD,
    authoritative_state_hash,
    fixtures,
    unittest,
)


class ForecastNativeTests(fixtures.ForecastFixture, unittest.TestCase):
    def test_forecast_exhaustion_and_reveal_are_per_card_even_with_mana_for_another(self):
        s = self.session(702057110)
        first, second = [
            self.add(s.engine, "Skyscribing", zone="hand", ref=f"private-sky-{index}")
            for index in range(2)
        ]
        mana = [
            self.add(s.engine, name, ref=f"forecast-land-{index}")
            for index, name in enumerate(("Sol Ring", "Island", "Island", "Wastes", "Wastes"))
        ]
        for card in (first, second):
            self.assert_closed(s, card)
        self.prepare_forecast(s)
        for permanent in mana:
            self.tap_for_mana(s, permanent)
        for seat in "BCD":
            packet = str(s.packet("pilot:" + seat, full=True))
            self.assertNotIn(first.ref, packet)
            self.assertNotIn(second.ref, packet)
        command = self.activate_forecast(s, first, reserve={"C": 2, "U": 1})
        s = self.replay(s, load=True)
        self.settle(s)
        self.priority(s, "A")
        current = s.state.cards
        self.assertFalse(self.forecast_actions(s, current[first.object_id]))
        self.assertTrue(self.forecast_actions(s, current[second.object_id]))
        for seat in "BCD":
            packet = str(s.packet("pilot:" + seat, full=True))
            self.assertIn(first.ref, packet)
            self.assertNotIn(second.ref, packet)
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act("pilot:A", {"action_id": command, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        self.activate_forecast(s, s.state.cards[second.object_id])
        self.settle(s)
        for card in (first, second):
            revealed = s.state.cards[card.object_id]
            self.assertEqual(revealed.zone, "hand")
            self.assertEqual(set(revealed.revealed_to), set("ABCD"))
            self.assertIn(FORECAST_REVEAL_FIELD, revealed.annotations)
        self.until(s, lambda game: game.state.step == "draw")
        for card in (first, second):
            hidden = s.state.cards[card.object_id]
            self.assertNotIn(FORECAST_REVEAL_FIELD, hidden.annotations)
            self.assertFalse(set(hidden.revealed_to) & set("BCD"))
        self.replay(s, load=True)
