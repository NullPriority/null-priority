"""CR 113.2c, 205.1b, 508.1 and 611.2a. Each resolution grants an attack trigger."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.temporary_ability_grant import TEMPORARY_QUOTED_GRANT_CAPABILITY

ORACLE = "8d38194e-b607-4ff4-9c19-0e8636d463bf"


class RetainingAttackGrantTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "precons-wave3-cards.json"

    def test_withdrawal_and_mutated_grant(self):
        self.assert_shared_capability_required(ORACLE, TEMPORARY_QUOTED_GRANT_CAPABILITY)
        record = self.db.by_oracle_id(ORACLE)
        for old, new in (("attacks,", "attacks twice,"), ("still a land.", "still a land. Draw two cards instead.")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

    def test_two_grants_pay_separately_and_expire_but_counters_remain(self):
        game = self.session(611202615)
        land = self.add(game.engine, "Raging Ravine")
        land.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, land, mana={"C": 4, "R": 2, "G": 2})
        ability, = (item for item in game.engine._activated_abilities(land) if item.cost_text == "{2}{R}{G}")
        action = f"activate:{land.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for _ in range(2):
            self.play(game, action, pay="auto")
            self.resolve_top(game)
        current = game.state.cards[land.object_id]
        types, subtypes, _ = game.engine._effective_type_parts(current)
        self.assertTrue({"land", "creature"} <= types)
        self.assertIn("elemental", subtypes)
        self.assertEqual({"R", "G"}, set(game.engine._effective_card_data(current)["colors"]))
        self.assertEqual(3, game.engine._numeric_stat(current.object_id, "power"))
        self.attack(game, [(current, "C")])
        self.assertEqual(2, self.trigger_count(game, current))
        game = self.replay(game, load=True)
        for count in (1, 2):
            self.resolve_top(game)
            self.assertEqual(count, game.state.cards[land.object_id].counters["+1/+1"])
            self.assertEqual(3 + count, game.engine._numeric_stat(land.object_id, "toughness"))
        self.until(game, lambda s: s.state.active_player == "B")
        game = self.replay(game, load=True)
        current = game.state.cards[land.object_id]
        self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
        self.assertEqual(2, current.counters["+1/+1"])
