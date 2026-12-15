"""Activation price, current library top and power-up spending boundaries."""

from dataclasses import replace
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.mana_restrictions import ability_mana_spend_context, mana_restriction_allows
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash


class PowerUpAndExileCostsTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "power-up-and-exile-costs-cards.json"

    def test_generic_price_exiles_current_top_without_tapping_and_replays(self):
        game = self.session(6021001)
        source = self.add(game.engine, "Precognition Field")
        top = self.add(game.engine, "Grizzly Bears", zone="library", ref="field-private-top")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.assertNotIn(top.ref, str(game.packet("pilot:C", full=True)))
        ability, = game.engine._activated_abilities(source)
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "pay": "manual", "payment": {"C": 2}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        life = game.state.players["A"].life
        self.play(game, action, pay="auto")
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual(life, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_top_exile_price_rejects_unsupported_neighbors(self):
        record = self.db.lookup("Precognition Field")
        for cost in ("{2}", "{3}, {T}", "{3}, Pay 1 life"):
            changed = replace(record, oracle_text=record.oracle_text.replace("{3}:", cost + ":"))
            ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

    def test_power_up_spending_requires_typed_ability_and_replays(self):
        game = self.session(6021002)
        source = self.add(game.engine, "Quinjet Technician")
        source.acquired_control_turn_count = -1
        receiver = self.add(game.engine, "Volcanic Villain")
        self.assert_closed(game, source)
        self.assert_closed(game, receiver)
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)
        ability, = [a for a in game.engine._activated_abilities(source) if a.mana_spend_restriction]
        self.assertFalse(mana_restriction_allows(ability.mana_spend_restriction,
                                                ability_mana_spend_context("Creature")))
        self.play(game, f"activate:{source.ref}:{ability.ability_id}")
        game = self.replay(game, load=True)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        power, = [a for a in actions if a["id"].startswith(f"activate:{receiver.ref}:")]
        self.play(game, power["id"], cost_option=power["cost_options"][0]["id"], pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[receiver.object_id].counters["+1/+1"])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)
