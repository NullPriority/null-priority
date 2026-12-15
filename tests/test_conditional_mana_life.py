"""CR 605.3b. Mana production and conditional life gain resolve together."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.errors import GameRuleError
from quorune.fixed_mana_results import GAIN_CONTROLLER_LIFE
from quorune.mana_mode_effects import compile_mana_mode_effects
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash


class ConditionalManaLifeTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "conditional-mana-life-cards.json"

    def test_current_controller_and_other_object_are_required(self):
        for name, witness, color, gain in (
            ("Altar of the Pantheon", "Thassa, God of the Sea", "R", 1),
            ("Avid Reclaimer", "Nissa, Voice of Zendikar", "U", 2),
            ("Black Tom Cassidy", "Changeling Outcast", "G", 1),
        ):
            for controls in (False, True):
                with self.subTest(name=name, controls=controls):
                    game = self.session(6052100 + int(controls))
                    source = self.add(game.engine, name)
                    source.acquired_control_turn_count = -1
                    member = self.add(game.engine, witness, seat="A" if controls else "C")
                    if witness.startswith("Nissa"):
                        member.counters["loyalty"] = 3
                    self.assert_closed(game, source)
                    self.prepare(game)
                    self.checkpoint(game)
                    ability, = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
                    action = f"activate:{source.ref}:{ability.ability_id}"
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {"action_id": action, "mana_output": {"C": 1}}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    life = game.state.players["A"].life
                    self.play(game, action, mana_output={color: 1})
                    self.assertEqual(life + (gain if controls else 0), game.state.players["A"].life)
                    self.assertEqual(1, game.state.players["A"].mana_pool[color])
                    self.assertFalse(game.state.stack)
                    self.replay(game, load=True)

    def test_automatic_payment_checks_another_mutant_and_gains_once(self):
        game = self.session(6052103)
        source = self.add(game.engine, "Black Tom Cassidy")
        source.acquired_control_turn_count = -1
        self.add(game.engine, "Changeling Outcast")
        spell = self.add(game.engine, "Grizzly Bears", zone="hand")
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        life = game.state.players["A"].life
        self.play(game, "cast:" + spell.ref, pay="auto")
        self.assertEqual(life + 1, game.state.players["A"].life)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_amount_and_conditional_output_are_not_interchangeable(self):
        for version, amount in ((13, 2), (14, 2), (15, 1), (True, 1)):
            with self.assertRaises(GameRuleError):
                compile_mana_mode_effects([{"op": GAIN_CONTROLLER_LIFE, "condition": version, "amount": amount}])
        card = self.db.lookup("Avid Reclaimer")
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        for old, new in (("{G} or {U}", "{G}"), ("2 life", "3 life"), ("{T}:", "{1}, {T}:")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)
        with patch("quorune.native_rules.native.conditional_mana_life_clause", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **opts).status)
