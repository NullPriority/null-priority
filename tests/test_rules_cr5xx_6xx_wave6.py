from __future__ import annotations

"""Wave 6 self-contained behavioral witnesses for CR 500.5a, 506.8g, 606.4, and 606.6."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.continuous_effect_model import ContinuousEffectDuration
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry, TurnHistory
from quorune.rules.activation.cost_modifiers import LoyaltyQuote, loyalty_quote
from quorune.rules.activation.model import ActivationProposalError
from quorune.rules.activation.pricing import _ordinary_prices
from quorune.rules.combat_window import CombatPoint, CombatWindow, Direction, Scope
from quorune.turn_step_owner import TurnStepOwner


def _state(seats: tuple[str, ...] = ("A", "B")) -> GameState:
    players = {s: PlayerState(s, s) for s in seats}
    return GameState(
        "cr56w6",
        GameConfig(seed=50680),
        players,
        {},
        {s: s for s in seats},
        {s: [] for s in seats},
        list(seats),
        None,
        None,
        revision=1,
    )


class Wave6CR5xx6xxTests(unittest.TestCase):
    def test_cr56w6_500_5a_until_end_of_combat_expires_at_phase_end(self):
        state = _state()
        expired: list[ContinuousEffectDuration] = []
        cleared: list[bool] = []
        finished = [False]
        host = SimpleNamespace(
            state=state,
            _clear_mana=lambda **kw: cleared.append(bool(kw.get("ending_combat"))),
            _finish_combat_phase=lambda: finished.__setitem__(0, True),
        )
        owner = TurnStepOwner(host)
        owner._expire_boundary = lambda dur: expired.append(dur)
        state.phase, state.step = "combat", "combat_damage"
        owner._end_step(ending_combat=False)
        self.assertEqual([], expired)
        self.assertFalse(finished[0])
        state.phase, state.step = "combat", "end_combat"
        owner._end_step(ending_combat=True)
        self.assertEqual([ContinuousEffectDuration.UNTIL_END_OF_COMBAT], expired)
        self.assertTrue(finished[0])

    def test_cr56w6_506_8g_combat_window_matches_before_after_activation_boundaries(self):
        state = _state()
        state.active_player = "A"
        state.current_turn = TurnEntry(turn_id="t1", player="A")
        state.turn_sequence = 1
        state.turn_history = TurnHistory(
            turn_sequence=1,
            combat_phase_history_version=1,
            combat_phases_begun=0,
            first_combat_progress="pending",
        )
        before_atk = CombatWindow(CombatPoint.ATTACKERS, Direction.BEFORE, Scope.FIRST)
        after_blk = CombatWindow(CombatPoint.BLOCKERS, Direction.AFTER, Scope.CURRENT)
        own_atk = CombatWindow(CombatPoint.ATTACKERS, Direction.BEFORE, Scope.OWN)
        state.phase, state.step = "precombat_main", "main"
        self.assertTrue(before_atk.permits(state, "A"))
        self.assertFalse(own_atk.permits(state, "A"))
        state.phase, state.step = "combat", "beginning_combat"
        self.assertTrue(own_atk.permits(state, "A"))
        self.assertFalse(own_atk.permits(state, "B"))
        # Skipped combat phase blocks the first-combat window.
        state.turn_history.first_combat_progress = "skipped"
        self.assertFalse(before_atk.permits(state, "A"))
        # Current-combat after-blockers requires blockers_declared is True.
        state.phase, state.step = "combat", "declare_blockers"
        state.combat.blockers_declared = False
        self.assertFalse(after_blk.permits(state, "A"))
        state.combat.blockers_declared = True
        self.assertTrue(after_blk.permits(state, "A"))

    def test_cr56w6_606_4_loyalty_quote_folds_positive_and_tax_modifiers(self):
        state = _state()
        pw = CardInstance("pw1", "pw1", "o-pw", "Walker", "A", "A", "battlefield")
        host = SimpleNamespace(
            state=state,
            _loyalty_cost_modifier_present=lambda: True,
            _type_parts=lambda tl: (set(tl.lower().split()), set(), set()),
            _effective_card_data=lambda c: {"type_line": "Planeswalker"},
        )
        ability = SimpleNamespace(loyalty_delta=-3, loyalty_x=False)
        mods = [
            SimpleNamespace(amount=1, adjustment_kind="loyalty_increase", affected_controller="source_controller", source_controller="A"),
            SimpleNamespace(amount=2, adjustment_kind="generic_mana_increase", affected_controller="opponent", source_controller="B"),
        ]
        with patch("quorune.semantic_runtime.casting_activation_metadata.active_loyalty_cost_modifiers", return_value=mods):
            quote = loyalty_quote(host, "A", pw, ability)
        self.assertEqual(LoyaltyQuote(delta=-2, generic=2), quote)

    def test_cr56w6_606_6_negative_loyalty_cost_checks_available_counters(self):
        state = _state()
        pw = CardInstance("pw2", "pw2", "o-pw", "Walker", "A", "A", "battlefield", counters={"loyalty": 3})
        host = SimpleNamespace(
            state=state,
            _loyalty_cost_modifier_present=lambda: False,
            _type_parts=lambda tl: (set(tl.lower().split()), set(), set()),
            _effective_card_data=lambda c: {"type_line": "Planeswalker"},
        )
        ability = SimpleNamespace(
            loyalty_delta=0, loyalty_x=True, x_cost=True,
            announced_energy_reanimation=False, linked_exile_mana_value=False,
            mana_cost="",
        )
        with patch("quorune.rules.activation.pricing.chosen_activation_x", return_value=4), \
             patch("quorune.rules.activation_counter_cost.announced_named_counter_cost", return_value=None):
            with self.assertRaises(ActivationProposalError) as ctx:
                _ordinary_prices(host, "A", pw, ability, (), response={"x": 4})
        self.assertEqual("loyalty_cost_unpayable", ctx.exception.reason)

        # Exactly affordable X=3 succeeds past the loyalty check.
        with patch("quorune.rules.activation.pricing.chosen_activation_x", return_value=3), \
             patch("quorune.rules.activation_counter_cost.announced_named_counter_cost", return_value=None), \
             patch("quorune.rules.activation.pricing.base_activation_requirements", return_value={}), \
             patch("quorune.activation_mana_cost.legendary_activation_reduction", return_value=0), \
             patch("quorune.rules.activation.pricing.ability_local_mana_reductions", return_value=()), \
             patch("quorune.rules.activation.pricing.activation_cost_prices", return_value=({})), \
             patch("quorune.rules.chosen_color_draw_price.priced_in_chosen_color", return_value=({})):
            prices, value, _ = _ordinary_prices(host, "A", pw, ability, (), response={"x": 3})
        self.assertEqual(3, value)
        self.assertEqual({}, prices)


if __name__ == "__main__":
    unittest.main()
