from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

import test_last_noted_activation_mana as notes
from tests import test_repair282_payment as replica
from quorune.abilities import ActivatedAbility
from quorune.chosen_color_mana_runtime import capture_chosen_color_mana_source, chosen_color_mana_modes
from quorune.errors import GameRuleError
from quorune.mana_payment_continuations import reconcile_mana_offer
from quorune.replacement.immutable import thaw_value
from quorune.rules.noted_mana import NOTED_MANA_ANNOTATION, current_noted_mana_type
from quorune.semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID


class Payments(unittest.TestCase):
    def test_payer_departure(self):
        saved = dict(priority_seat="A", priority_action="activate", replacement_resume_kind="priority_action_cost")
        state = NS(pending_decision=NS(kind="replacement.order", actors=["B"], continuation=saved),
                   eliminated_players=["B"])
        host = NS(state=state, permissions=Mock())
        self.assertFalse(reconcile_mana_offer(host))
        state.eliminated_players.append("A")
        state.pending_decision.kind = "semantic.choice"
        self.assertFalse(reconcile_mana_offer(host))
        host.permissions.invalidate_current.assert_not_called()
        state.pending_decision.kind = "replacement.order"
        self.assertTrue(reconcile_mana_offer(host))
        host.permissions.invalidate_current.assert_called_once_with()

    def test_repair287_pay_Payments_link(self):
        fixture = type("Notes", (notes.LastNotedActivationManaTests,), {})
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        f = fixture()
        game, card, *_ = f.scene(287071, mana={"U": 1})
        f.charge(game, card, "U")
        game = f.replay(game, load=True)
        source = f.current(game, card)
        note = source.annotations[NOTED_MANA_ANNOTATION]
        reader = game.engine.semantics.get(note["spend"])
        catalog, = (h["ability"] for h in reader.handlers if h["handler_id"] == ACTIVATED_ABILITY_CATALOG_HANDLER_ID)
        ability = ActivatedAbility.from_dict(thaw_value(catalog))
        snapshot = capture_chosen_color_mana_source(source, ability)
        self.assertEqual("U", snapshot.color)
        other = replace(ability, builtin_semantic_key=note["charge"])
        self.assertIsNone(current_noted_mana_type(source, ability=other))
        with self.assertRaises(GameRuleError):
            chosen_color_mana_modes(source, other, source_information=snapshot)
        del source.annotations[NOTED_MANA_ANNOTATION]
        self.assertIsNone(capture_chosen_color_mana_source(source, ability).color)
        self.assertTrue(chosen_color_mana_modes(source, ability, source_information=snapshot))

    def test_repair287_pay_Payments_repeat(self):
        fixture = type("Repeat", (replica.SessionTests,), {})
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        f = fixture()
        game = f.session(287072)
        card = f.add(game.engine, "Pyromatics", zone="hand", ref="pay287")
        f.prepare(game, mana={"C": 3, "R": 3})
        f.checkpoint(game)
        action = "cast:" + card.ref
        offer = next(r for r in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                     if r["id"] == action)
        option = next(r["id"] for r in offer["cost_options"] if "+replicate:" in r["id"])
        f.reject(game, action, cost_option=option, replicate_count=2, targets=["D"], pay="manual",
                 payment={"C": 2, "R": 2}, allow_mana_abilities=False)
        f.replicated_cast(game, card, 2, ["D"], pay="manual", payment={"C": 3, "R": 3},
                          allow_mana_abilities=False)
        for state in (game.state, f.replay(game, load=True).state):
            self.assertEqual(2, state.stack[-1].context["copy_count"])
            self.assertEqual(0, sum(state.players["A"].mana_pool.values()))
