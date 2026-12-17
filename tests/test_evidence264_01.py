"""Cross-check physical spell cards, damage dealers and suspended turn actions."""
import unittest
from unittest.mock import patch

import test_combat_damage_rules as combat
import test_fixed_control_effects as control
import test_fixed_creature_power_damage as bite
from quorune.model import CombatState
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.untap_step_coordination import coordinate_untap_step


def dealt(dispatch):
    return [call.args[1] for call in dispatch.call_args_list
            if call.args and call.args[0] == "damage.dealt"]


class CombatEvidenceTests(unittest.TestCase):
    fixture = combat.CombatDamageRuleTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    make_session = fixture.make_session
    token = staticmethod(fixture.token)

    def test_reciprocal_power_damage_shares_batch_and_zero_has_no_event(self):
        for power in (3, 0):
            with self.subTest(power=power):
                game = self.make_session(2640100 + power, players=4)
                engine = game.engine
                attacker = self.token(engine, "A", "Attacker", power)
                blocker = self.token(engine, "B", "Blocker", 2)
                attacker.attacking = "B"
                blocker.blocking = attacker.object_id
                game.state.combat = CombatState(
                    attackers_declared=True, blockers_declared=True,
                    attackers={attacker.object_id: "B"}, defending_players=["B"],
                    blockers={attacker.object_id: [blocker.object_id]},
                )
                with patch.object(engine, "_dispatch_semantic_event",
                                  wraps=engine._dispatch_semantic_event) as dispatch:
                    engine._begin_combat_damage()
                hits = dealt(dispatch)
                expected = [(blocker.object_id, attacker.object_id, 2, True)]
                if power:
                    expected.append((attacker.object_id, blocker.object_id, 3, True))
                self.assertCountEqual(expected, [
                    (hit["source_object_id"], hit["target_object_id"], hit["amount"], hit["combat"])
                    for hit in hits
                ])
                self.assertEqual(1, len({hit["event_id"] for hit in hits}))
                self.assertEqual((2, power), (attacker.marked_damage, blocker.marked_damage))
                self.assertEqual("A", game.state.priority_player)


class DealerEvidenceTests(unittest.TestCase):
    fixture = bite.FixedCreaturePowerDamageRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    named_card = staticmethod(fixture.named_card)
    creature = staticmethod(fixture.creature)
    promote = fixture.promote
    ready_spell = fixture.ready_spell
    stage_creatures = fixture.stage_creatures
    resolve_all = fixture.resolve_all
    assert_replays = fixture.assert_replays

    def test_targeted_bite_dealer_is_selected_creature_not_spell(self):
        name = "Targeted Creature Bite"
        game = self.session(2640104, card_name=name)
        engine = game.engine
        self.promote(engine, name)
        source, target = self.stage_creatures(game, source_power=4, target_power=2)
        mana = {"C": 1, "G": 1}
        spell, action = self.ready_spell(game, name, mana)
        game.initial_checkpoint = checkpoint_envelope(game.state)
        result = game.act("pilot:A", {"action_id": action["id"], "pay": "manual",
                                      "payment": mana, "targets": [source.ref, target.ref]})
        self.assertTrue(result.ok, result.summary)
        with patch.object(engine, "_dispatch_semantic_event",
                          wraps=engine._dispatch_semantic_event) as dispatch:
            self.assertIsNone(self.resolve_all(game))
        hit, = dealt(dispatch)
        self.assertNotEqual(spell.object_id, hit["source_object_id"])
        self.assertEqual((source.object_id, source.logical_object_id, target.object_id, 4, False),
                         (hit["source_object_id"], hit["source_logical_object_id"],
                          hit["target_object_id"], hit["amount"], hit["combat"]))
        self.assertEqual((0, 4), (source.marked_damage, target.marked_damage))
        self.assert_replays(game, "bite-dealer")


class PriorityEvidenceTests(unittest.TestCase):
    fixture = control.FixedControlGameplayTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    card = fixture.card
    priority = fixture.priority
    checkpoint = fixture.checkpoint
    replay = fixture.replay

    def test_stack_card_and_cardless_trigger_and_activation(self):
        game = self.session(2640105)
        sai = self.card(game, "Sai, Master Thopterist", "A")
        ring = self.card(game, "Sol Ring", "A", "hand")
        rubinia = self.card(game, "Rubinia Soulsinger", "A")
        target = self.card(game, "Llanowar Elves", "B")
        game.state.players["A"].turns_begun = 1
        game.state.players["A"].mana_pool["C"] = 1
        self.priority(game)
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": f"cast:{ring.ref}", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (a["id"] for a in actions if a["id"].startswith(f"activate:{rubinia.ref}:"))
        result = game.act("pilot:A", {"action_id": activation, "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        spell, trigger, ability = game.state.stack
        self.assertEqual(("spell", ring.object_id, "stack"), (spell.kind, spell.card_object_id, ring.zone))
        for item, kind, source in ((trigger, "triggered_ability", sai),
                                   (ability, "activated_ability", rubinia)):
            self.assertEqual((kind, source.object_id, None, "battlefield"),
                             (item.kind, item.source_object_id, item.card_object_id, source.zone))
        self.assertEqual("B", target.controller)
        self.replay(game)

    def test_pending_untap_refuses_spell_activation_and_pass_before_upkeep(self):
        game = self.session(2640106)
        engine = game.engine
        source = self.card(game, "Rubinia Soulsinger", "A", tapped=True)
        assassin = self.card(game, "Royal Assassin", "A")
        target = self.card(game, "Royal Assassin", "B", tapped=True)
        bolt = self.card(game, "Lightning Bolt", "A", "hand")
        state = game.state
        state.started = True
        state.active_player = "A"
        state.phase, state.step, state.phase_index = "beginning", "untap", 0
        state.players["A"].turns_begun = 1
        state.players["A"].mana_pool["R"] = 1
        coordinate_untap_step(engine, phase="beginning", step="untap", active_player="A")
        self.assertEqual("untap.optional_source", state.pending_decision.kind)
        self.assertIsNone(state.priority_player)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.checkpoint(game)
        before = authoritative_state_hash(state)
        for action in (f"cast:{bolt.ref}", f"activate:{assassin.ref}:ab1", "pass"):
            payload = {"action_id": action}
            if action != "pass":
                payload.update(targets=[target.ref], pay="auto")
            self.assertFalse(game.act("pilot:A", payload).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "refs": []})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("upkeep", "A"), (game.state.step, game.state.priority_player))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.replay(game)

    def test_direct_burn_uses_stack_incarnation_of_spell(self):
        game = self.session(2640107)
        engine = game.engine
        bolt = self.card(game, "Lightning Bolt", "A", "hand")
        target = self.card(game, "Llanowar Elves", "B")
        game.state.players["A"].mana_pool["R"] = 1
        self.priority(game)
        self.checkpoint(game)
        cast = game.act("pilot:A", {"action_id": f"cast:{bolt.ref}",
                                    "targets": [target.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        incarnation = bolt.logical_object_id
        self.assertEqual("stack", bolt.zone)
        with patch.object(engine, "_dispatch_semantic_event",
                          wraps=engine._dispatch_semantic_event) as dispatch:
            for _ in range(12):
                if not game.state.stack:
                    break
                control.pass_current(game)
        hit, = dealt(dispatch)
        self.assertEqual((bolt.object_id, incarnation, "stack", target.object_id, 3, False),
                         (hit["source_object_id"], hit["source_logical_object_id"], hit["source_zone"],
                          hit["target_object_id"], hit["amount"], hit["combat"]))
        self.assertEqual(("graveyard", "graveyard"), (bolt.zone, target.zone))
        self.replay(game)

    def test_designated_mishra_obeys_main_phase_timing(self):
        for phase, step, allowed in (("beginning", "upkeep", False), ("precombat_main", "main", True)):
            with self.subTest(step=step):
                game = self.session(2640108)
                engine = game.engine
                state = game.state
                leader_id, = state.players["A"].zones["command"]
                leader = state.cards[leader_id]
                self.assertTrue(leader.is_commander)
                self.assertEqual("Mishra, Eminent One", leader.printed_name)
                state.players["A"].mana_pool.update(C=2, U=1, B=1, R=1)
                state.started = True
                state.active_player = "A"
                state.phase, state.step = phase, step
                state.priority_player = "A"
                hints = engine._priority_action_hints("A")
                action = f"cast:{leader.ref}"
                self.assertEqual(allowed, action in {row["id"] for row in hints["actions"]})
                engine._issue_priority("A", hints)
                self.checkpoint(game)
                before = authoritative_state_hash(state)
                cast = game.act("pilot:A", {"action_id": action, "pay": "auto"})
                self.assertEqual(allowed, cast.ok, cast.summary)
                if allowed:
                    self.assertEqual(leader_id, game.state.stack[-1].card_object_id)
                    self.assertEqual("stack", game.state.cards[leader_id].zone)
                    self.replay(game)
                else:
                    self.assertEqual(before, authoritative_state_hash(game.state))
