"""CR 106.6 and 611.2. Observe the spell cost and freeze the resolving Gate count."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.resolution_characteristic_shapes import counted_land_animation_runtime_dependencies


class ThresholdAndCountedLandTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "threshold-and-counted-land-cards.json"

    def test_gate_count_is_controlled_and_expires_after_cleanup(self):
        game = self.session(6112001)
        source = self.add(game.engine, "Sage of the Maze")
        source.acquired_control_turn_count = -1
        target = self.add(game.engine, "Forest")
        self.add(game.engine, "Azorius Guildgate")
        self.add(game.engine, "Simic Guildgate")
        foreign = self.add(game.engine, "Azorius Guildgate", ref="foreign-gate", seat="C")
        hidden = self.add(game.engine, "Simic Guildgate", ref="hidden-gate", seat="D", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, str(game.packet(viewer, full=True)))
        ability, = [a for a in game.engine._activated_abilities(source) if a.sorcery_speed]
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "targets": [foreign.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, targets=[target.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        land = game.state.cards[target.object_id]
        types, subtypes, _ = game.engine._effective_type_parts(land)
        self.assertTrue({"creature", "land"} <= types)
        self.assertTrue({"forest", "citizen"} <= subtypes)
        self.assertEqual("A", land.controller)
        self.assertIn("haste", game.engine._combat_keywords(land))
        self.assertNotIn("trample", game.engine._combat_keywords(land))
        for field in ("power", "toughness"):
            self.assertEqual(4, game.engine._numeric_stat(land.object_id, field))
        self.until(game, lambda s: s.state.active_player == "B")
        types, subtypes, _ = game.engine._effective_type_parts(game.state.cards[land.object_id])
        self.assertIn("land", types)
        self.assertNotIn("creature", types)
        self.assertNotIn("citizen", subtypes)
        self.replay(game, load=True)

    def test_gate_output_and_price_reject_omission(self):
        game = self.session(6112002)
        source = self.add(game.engine, "Sage of the Maze")
        cap = "continuous.resolution.gate_count_land_animation"
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if cap in p.capability_dependencies]
        self.assertIn(cap, counted_land_animation_runtime_dependencies(program))
        with self.assertRaises(ValueError):
            counted_land_animation_runtime_dependencies(replace(program, cost_schema={}))
        record = self.db.lookup(source.printed_name)
        args = dict(capability_registry=self.registry, capability_profile="commander_review")
        with patch("quorune.native_rules.native.counted_land_animation_form", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **args).status)
        for changed in ("three times the number", "half the number"):
            altered = replace(record, oracle_text=record.oracle_text.replace("twice the number", changed))
            self.assertNotEqual("exact", compile_oracle_card(altered, **args).status)

    def test_small_creature_is_rejected_but_x_and_large_creatures_accept_the_mana(self):
        for helga in (False, True):
            for use_x in (True, False):
                with self.subTest(helga=helga, use_x=use_x):
                    game = self.session(1062003)
                    name = "Helga, Skittish Seer" if helga else "Troyan, Gutsy Explorer"
                    source = self.add(game.engine, name)
                    source.acquired_control_turn_count = -1
                    small = self.add(game.engine, "Grizzly Bears", zone="hand")
                    spell = self.add(game.engine, "Stonecoil Serpent" if use_x else "Colossal Dreadmaw", zone="hand")
                    self.assert_closed(game, source)
                    mana = {"C": int(helga)} if use_x else {"C": 3 + int(helga), "G": 1}
                    self.prepare(game, mana=mana)
                    self.checkpoint(game)
                    ability, = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
                    fields = {"mana_output": {"G": 1}} if helga else {}
                    self.play(game, f"activate:{source.ref}:{ability.ability_id}", **fields)
                    self.priority(game, "A")
                    if use_x:
                        before = authoritative_state_hash(game.state)
                        self.assertFalse(game.act("pilot:A", {"action_id": "cast:" + small.ref, "pay": "auto"}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    self.play(game, "cast:" + spell.ref, pay="auto", **({"x": 2} if use_x else {}))
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                    self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                    self.replay(game, load=True)
