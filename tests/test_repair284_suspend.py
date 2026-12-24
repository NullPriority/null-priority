import unittest
from types import SimpleNamespace

import test_stack_rules as stack_rules
from quorune.cost_payments import _requested_cost_plan
from quorune.engine import GameRuleError, TURN_STEPS
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.mana_contribution_draw import MANA_PENDING


class PaymentWindowTests(unittest.TestCase):
    fixture = stack_rules.StackRuleTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    make_session = fixture.make_session
    card = staticmethod(fixture.card)
    put_spell_on_stack = fixture.put_spell_on_stack

    def island(self):
        engine = self.make_session(40506).engine
        land = self.card(engine, "A", "Island")
        engine.move_card(land.object_id, "battlefield", controller="A", log=False)
        land.tapped = False
        return engine, land, [{"source": land.ref, "bundle": {"U": 1}}]

    def test_requested_cost_during_resolution(self):
        engine, land, steps = self.island()
        parent = self.put_spell_on_stack(engine, "A", "Sol Ring", ref="S-parent")
        before = authoritative_state_hash(engine.state)
        for identity in (None, "forged"):
            with self.assertRaises(GameRuleError):
                engine._activate_mana_plan("A", steps, payment_id=identity)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        paid = engine._pay_for_cost("A", {"U": 1}, {
            "pay": "manual", "mana": steps, "payment": {"U": 1},
        })
        self.assertEqual(1, paid.spent["U"])
        self.assertTrue(land.tapped)
        self.assertIsNone(engine.state.priority_player)
        self.assertEqual([parent], engine.state.stack)

    def test_request_exact_once_and_cleanup(self):
        engine, land, steps = self.island()
        with _requested_cost_plan(engine, "A", "cost", steps):
            for actor, identity, plan in (("B", "cost", steps), ("A", "other", steps),
                                          ("A", "cost", steps * 2)):
                with self.assertRaisesRegex(GameRuleError, "requested cost"):
                    engine._activate_mana_plan(actor, plan, payment_id=identity)
            self.assertFalse(land.tapped)
            engine._activate_mana_plan("A", steps, payment_id="cost")
            land.tapped = False
            with self.assertRaisesRegex(GameRuleError, "no matching"):
                engine._activate_mana_plan("A", steps, payment_id="cost")
        engine.state.priority_player = "A"
        engine._activate_mana_plan("A", steps)
        self.assertEqual(2, engine.state.players["A"].mana_pool["U"])

    def test_suspended_cost_blocks_nested_activation(self):
        engine, land, steps = self.island()
        engine.state.priority_player = "A"
        for kind in ("semantic.choice", "replacement.order"):
            engine.state.pending_decision = SimpleNamespace(
                kind=kind, continuation={"effect": {MANA_PENDING: {"payer": "A"}}},
            )
            with self.assertRaisesRegex(GameRuleError, "interrupt"):
                engine._activate_mana_plan("A", steps)
            self.assertFalse(land.tapped)
        engine.state.pending_decision = None
        engine._activate_mana_plan("A", steps)
        self.assertTrue(land.tapped)

    def test_secondary_damage_immediate(self):
        engine = self.make_session(60510).engine
        elves = self.card(engine, "B", "Elves of Deep Shadow")
        engine.move_card(elves.object_id, "battlefield", controller="B", log=False)
        player = engine.state.players["B"]
        player.turns_begun = elves.acquired_control_turn_count + 1
        engine.state.priority_player = "B"
        life = player.life
        ability = next(a for a in engine._activated_abilities(elves) if "Add {B}" in a.effect_text)
        engine._activate("B", {"source": elves.ref, "ability": ability.ability_id})
        self.assertEqual((life - 1, 1), (player.life, player.mana_pool["B"]))
        self.assertEqual("B", engine.state.priority_player)
        self.assertFalse(engine.state.stack)

    def test_land_requires_priority_and_enters_immediately(self):
        engine = self.make_session(40506).engine
        state = engine.state
        state.active_player = "A"
        state.phase, state.step = "precombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        land = self.card(engine, "A", "Island")
        if land.zone != "hand":
            engine.move_card(land.object_id, "hand", log=False)
        with self.assertRaises(GameRuleError):
            engine._play_land("A", {"card": land.ref})
        engine._grant_priority("A")
        engine._play_land("A", {"card": land.ref})
        self.assertEqual("battlefield", land.zone)
        self.assertFalse(state.stack)
        self.assertEqual("A", state.priority_player)

    def test_departure_returns_borrowed_land(self):
        engine = self.make_session(40568, players=3).engine
        land = self.card(engine, "A", "Island")
        engine.move_card(land.object_id, "battlefield", controller="A", log=False)
        engine.change_control(land.object_id, "B", reason="temporary custody")
        self.assertEqual("B", land.controller)
        survivor = self.put_spell_on_stack(engine, "A", "Sol Ring", ref="S-other")
        self.put_spell_on_stack(engine, "B", "Elves of Deep Shadow", ref="S-leaver")
        engine._eliminate_players(["B"], reason="departure")
        self.assertEqual(("battlefield", "A"), (land.zone, land.controller))
        self.assertEqual([survivor], engine.state.stack)

    def test_changed_contribution_payer_cannot_resume(self):
        from quorune.semantic_choices.mana_contribution_steps import _complete_mana_replacement

        pending = {"activation": {"source": "source"}, "payment_id": "contribution:S:1",
                   "selections": {}, "event_id": "cause", "payer": "A"}
        with self.assertRaisesRegex(GameRuleError, "malformed"):
            _complete_mana_replacement(None, None, None, SimpleNamespace(stack_ref="S"),
                                       "B", pending, {})
