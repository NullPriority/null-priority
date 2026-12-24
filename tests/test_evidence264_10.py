"""Combat boundaries and compiled predefined tokens, November CR."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_block_keyword_triggers as declarations
import test_combat_damage_rules as damage
import test_fixed_token_creation_effects as tokens
import test_impl241_02 as entry
from test_reconcile261_06 import runtime
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record


class CombatBoundaryTests(unittest.TestCase):
    def test_wrong_defender_cannot_seal_batch(self):
        with runtime(declarations.BlockKeywordTriggerIntegrationTests) as case:
            game = case.make_session(2641001)
            a, b, first, last = case.prepare_multiplayer_transition(game)
            self.assertTrue(case.submit_block(game, "B", first, a).ok)
            before = authoritative_state_hash(game.state)
            self.assertFalse(case.submit_block(game, "C", last, a).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertFalse(game.state.pending_trigger_batches)
            self.assertFalse(game.state.stack)
            self.assertTrue(case.submit_block(game, "C", last, b).ok)
            self.assertEqual(1, sum(e.code == "combat.block_transition" for e in game.state.events))

    def test_tapped_entry_and_wrong_defender(self):
        with runtime(entry.CombatEntryTests) as case:
            case.setUp()
            attacker = case.token("A", attacking="B")
            tapped, wrong, eligible = case.token("B"), case.token("C"), case.token("B")
            eligible.tapped = False
            case.state.step = "declare_blockers"
            domains = case.engine._block_declaration_problem("B").domains
            self.assertIn(attacker.ref, domains[eligible.ref])
            self.assertNotIn(tapped.ref, domains)
            case.combat.blockers_declared = True
            with patch.object(case.engine, "_dispatch_semantic_event",
                              wraps=case.engine._dispatch_semantic_event) as events:
                self.assertEqual((), case.put(attacker, wrong))
                self.assertEqual(("battlefield", None), (wrong.zone, wrong.blocking))
                events.assert_not_called()
                self.assertEqual(1, len(case.put(attacker, tapped)))
                self.assertTrue(tapped.tapped)
                self.assertEqual(attacker.object_id, tapped.blocking)
                self.assertEqual(["creature.becomes_blocked_by", "creature.becomes_blocked"],
                                 [call.args[0] for call in events.call_args_list])
                case.engine.move_card(attacker.object_id, "exile", log=False)
                self.assertEqual((), case.put(attacker, eligible))
                self.assertEqual(("battlefield", None), (eligible.zone, eligible.blocking))

    def test_lethally_hit_blocker_still_returns_damage(self):
        with runtime(damage.CombatDamageRuleTests) as case:
            game = case.make_session(2641003)
            create = case.token

            def wounded(engine, controller, name, power):
                card = create(engine, controller, name, power)
                if controller == "B" and power == 2:
                    card.marked_damage = 19
                return card

            with patch.object(case, "token", wounded):
                attacker, first, second = case.set_up_multiblock(game)
            self.assertEqual(19, first.marked_damage)
            result = game.act("pilot:A", {"a": "dmg", "assignments": [
                {"source": attacker.ref, "target": first.ref, "amount": 1},
                {"source": attacker.ref, "target": second.ref, "amount": 3},
            ]})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("outside", first.zone)
            self.assertEqual((3, 3), (attacker.marked_damage, second.marked_damage))
            self.assertFalse(game.state.stack)
            self.assertEqual("priority", game.state.pending_decision.kind)


class TokenBoundaryTests(unittest.TestCase):
    def test_creator_marker_control_and_prevented_moves(self):
        with runtime(tokens.FixedTokenCreationRuntimeTests) as case:
            game = case.session(2641004, players=4)
            engine = game.engine
            printed = game.state.cards[game.state.players["B"].zones["command"][0]]
            engine.move_card(printed.object_id, "battlefield", controller="B", log=False)
            case._resolve_compiled_program(engine, "Each player creates a Food token.", 264104)
            food = [card for card in game.state.cards.values() if card.is_token]
            self.assertCountEqual([(s, s, "battlefield") for s in "ABCD"],
                                  [(c.owner, c.controller, c.zone) for c in food])
            self.assertFalse(printed.is_token)
            self.assertTrue(printed.is_card_object)
            token = next(c for c in food if c.owner == "B")
            self.assertFalse(token.is_card_object)
            self.assertTrue(any(e.code == "token.create" for e in game.state.events))
            engine.change_control(token.object_id, "C", reason="Control transfer")
            self.assertEqual(("B", "C"), (token.owner, token.controller))
            engine.move_card(token.object_id, "graveyard", reason="Destroy")
            self.assertIn(token.object_id, game.state.players["B"].zones["graveyard"])
            identity = token.logical_object_id
            for destination in ("hand", "battlefield"):
                engine.move_card(token.object_id, destination, reason="Attempt return")
                self.assertEqual(("graveyard", identity), (token.zone, token.logical_object_id))
                event = game.state.events[-1]
                self.assertEqual("zone.move.prevented", event.code)
                self.assertEqual(("111.8", token.ref, destination),
                                 tuple(event.details[k] for k in ("rule", "object", "requested_destination")))
            engine._stabilize()
            self.assertEqual("outside", token.zone)

    def activation(self, case, name, seed, *, blocked):
        game = case.session(seed)
        engine = game.engine
        adjective = "tapped " if blocked and name == "Treasure" else ""
        case._resolve_compiled_program(engine, f"Create a {adjective}{name} token.", seed)
        card, = [c for c in game.state.cards.values() if c.is_token]
        data = engine._effective_card_data(card)
        self.assertEqual(f"Artifact — {name}", data["type_line"])
        self.assertFalse(data.get("colors"))
        self.assertEqual(bool(adjective), card.tapped)
        ability, = tokens.compiled_activated_abilities(engine, card)
        self.assertTrue(ability.tap_source and ability.sacrifice_source)
        state = game.state
        player = state.players["A"]
        life = player.life
        if name == "Food":
            player.mana_pool["C"] = 1 if blocked else 2
        state.active_player, state.started = "A", True
        state.phase, state.step = "precombat_main", "main"
        engine._grant_priority("A")
        engine.pump()
        game.initial_checkpoint = checkpoint_envelope(state)
        game.commands.clear()
        game.decisions.clear()
        command = {"action_id": f"activate:{card.ref}:{ability.ability_id}"}
        if name == "Treasure":
            command["mana_choice"] = "G"
        else:
            command.update(pay="manual", payment={"C": 2})
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", command)
        if blocked:
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            return
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("outside", card.zone)
        if name == "Treasure":
            self.assertEqual(1, player.mana_pool["G"])
            self.assertFalse(state.stack)
        else:
            self.assertEqual(0, player.mana_pool["C"])
            self.assertEqual(life, player.life)
            self.assertEqual(1, len(state.stack))
            case._pass_until(game, lambda: not game.state.stack)
            self.assertEqual(life + 3, game.state.players["A"].life)
        expected = authoritative_state_hash(game.state)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "activation"
            game.save(path)
            replay = replay_record(path, case.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])

    def test_treasure_tap_cost_and_mana_replay(self):
        with runtime(tokens.FixedTokenCreationRuntimeTests) as case:
            for blocked in (True, False):
                self.activation(case, "Treasure", 264105, blocked=blocked)

    def test_food_payment_and_life_replay(self):
        with runtime(tokens.FixedTokenCreationRuntimeTests) as case:
            for blocked in (True, False):
                self.activation(case, "Food", 264106, blocked=blocked)
