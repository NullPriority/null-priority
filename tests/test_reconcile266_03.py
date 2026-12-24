import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_combat_phase_rules as combat
from quorune import tap_state
from quorune.abilities import ActivatedAbility
from quorune.record import authoritative_state_hash
from quorune.rules.activation.commit import _commit_symbol_costs


class SymbolPaymentTests(unittest.TestCase):
    make_session = combat.CombatPhaseRuleTests.make_session

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = combat.load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_replacement_pays_without_transition_or_bypassing_prohibition(self):
        engine = self.make_session(26603, players=4).engine
        card = combat.CombatPhaseRuleTests.token(engine, "A", "Delayed", haste=True)
        card.tapped = True
        card.counters["stun"] = 2
        ability = ActivatedAbility(
            ability_id="symbol", line_index=0, oracle_line="{Q}: Draw a card.",
            cost_text="{Q}", effect_text="Draw a card.", zones=("battlefield",),
            mana={}, untap_source=True,
        )

        def pay():
            _commit_symbol_costs(engine, SimpleNamespace(seat="A"), card, ability)

        before = authoritative_state_hash(engine.state)
        with patch("quorune.rules.untap_permissions.untap_is_permitted", return_value=False):
            self.assertEqual(("unavailable", "untap_cost_prohibited"),
                             engine._ability_availability("A", card, ability))
            with self.assertRaises(tap_state.TapStateError):
                pay()
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with patch.object(tap_state, "record_source_transition",
                          wraps=tap_state.record_source_transition) as transition, patch.object(
                tap_state, "dispatch_tap_state_occurrence",
                wraps=tap_state.dispatch_tap_state_occurrence) as occurrence:
            for remaining, tapped in ((1, True), (0, True), (0, False)):
                start = len(engine.state.events)
                pay()
                self.assertEqual((remaining, tapped), (card.counters.get("stun", 0), card.tapped))
                replacements = [event for event in engine.state.events[start:]
                                if event.code == "permanent.untap.replaced"]
                self.assertEqual(int(tapped), len(replacements))
                self.assertEqual(int(not tapped), transition.call_count)
                self.assertEqual(int(not tapped), occurrence.call_count)
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(tap_state.TapStateError):
                pay()
            self.assertEqual(before, authoritative_state_hash(engine.state))
