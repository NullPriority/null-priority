"""CR 503 and 602.1b. Any upkeep changes the window, not the activating player."""

import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.record import authoritative_state_hash


class AnyUpkeepActivationTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "any-upkeep-activation-cards.json"

    def test_controller_can_pay_during_each_upkeep_but_not_in_main_phase(self):
        for active, phase, step in (("A", "beginning", "upkeep"), ("C", "beginning", "upkeep"),
                                    ("C", "precombat_main", "main")):
            with self.subTest(active=active, step=step):
                game = self.session(503602)
                source = self.add(game.engine, "Dwarven Armory")
                land = self.add(game.engine, "Forest")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                self.assert_closed(game, source)
                engine = game.engine
                engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.started = True
                game.state.active_player = active
                game.state.phase = phase
                game.state.step = step
                game.state.players["A"].mana_pool.update({"C": 2})
                engine._grant_priority("A")
                engine.pump()
                self.checkpoint(game)
                ability, = engine._activated_abilities(source)
                action = f"activate:{source.ref}:{ability.ability_id}"
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                command = {"action_id": action, "cost_cards": [land.ref], "targets": [target.ref], "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:C", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if step == "main":
                    self.assertFalse(game.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    continue
                self.assertIn(action, [a["id"] for a in actions])
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, game.state.cards[target.object_id].counters["+2/+2"])
                self.replay(game, load=True)
