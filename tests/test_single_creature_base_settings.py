"""Layer 7b sets the specified base characteristics and preserves later counters."""

import scenario_protocol_fixture as scenario
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.record import authoritative_state_hash
from quorune.resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, fixed_resolution_characteristic_instruction,
)


class SingleCreatureBaseSettingsTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "single-creature-base-settings-cards.json"

    def check_setting(self, name, *, attacking=False, flying=False):
        game = self.session(613712)
        source = self.add(game.engine, name)
        source.acquired_control_turn_count = -1
        target = self.add(game.engine, "Air Elemental" if flying else "Colossal Dreadmaw")
        target.acquired_control_turn_count = -1
        target.counters["+1/+1"] = 1
        scenario.prepare_checkpoint(self, game, source)
        if attacking:
            self.attack(game, [(target, "B")])
        self.priority(game, "A")
        ability, = game.engine._activated_abilities(game.state.cards[source.object_id])
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "targets": [source.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, targets=[target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.engine._numeric_stat(target.object_id, "power"))
        expected = 5 if flying else 7 if attacking else 3
        self.assertEqual(expected, game.engine._numeric_stat(target.object_id, "toughness"))
        self.replay(game, load=True)

    def test_other_creature_excludes_source_and_sets_both_base_stats(self):
        for name in ("Serendib Sorcerer", "Sorceress Queen"):
            with self.subTest(name=name):
                self.check_setting(name)

    def test_zero_base_power_keeps_toughness_on_attackers_and_flyers(self):
        self.check_setting("Singing Tree", attacking=True)
        self.check_setting("Island of Wak-Wak", flying=True)

    def test_zero_power_rejects_additional_stats_or_unbound_selection(self):
        result = {"op": CHARACTERISTIC_OPERATION, "schema_version": 2, "card": "$target.0",
                  "characteristics": {"schema_version": 3, "base_power": 0}}
        fixed_resolution_characteristic_instruction(result)
        for fields in ({"base_power": False}, {"base_power": 1}, {"base_toughness": 0}):
            with self.assertRaises(ValueError):
                fixed_resolution_characteristic_instruction({
                    **result, "characteristics": {**result["characteristics"], **fields},
                })
        with self.assertRaises(ValueError):
            fixed_resolution_characteristic_instruction({**result, "card": "$source.zone_object"})
