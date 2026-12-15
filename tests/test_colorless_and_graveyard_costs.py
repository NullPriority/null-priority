"""CR 106.6 and 602.2b. Verify spell colors, activation contexts and subtype costs."""

import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.mana_restrictions import mana_restriction_allows, spell_mana_spend_context
from quorune.record import authoritative_state_hash


class ColorlessAndGraveyardCostsTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "colorless-and-graveyard-costs-cards.json"

    def test_colorless_spell_or_activation_excludes_colored_spells_and_unknown_colors(self):
        self.assertFalse(mana_restriction_allows("colorless_spell_or_ability",
                                                 spell_mana_spend_context("Artifact")))
        for cast in (True, False):
            with self.subTest(cast=cast):
                game = self.session(1061100 + int(cast))
                sage = self.add(game.engine, "Sage of the Unknowable")
                sage.acquired_control_turn_count = -1
                colored = self.add(game.engine, "Grizzly Bears", zone="hand")
                equip = self.add(game.engine, "Bonesplitter", zone="hand" if cast else "battlefield")
                self.assert_closed(game, sage)
                self.prepare(game, mana={"G": 1})
                self.checkpoint(game)
                ability, = game.engine._activated_abilities(sage)
                self.play(game, f"activate:{sage.ref}:{ability.ability_id}")
                game = self.replay(game, load=True)
                self.priority(game, "A")
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "cast:" + colored.ref, "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if cast:
                    self.play(game, "cast:" + equip.ref, pay="manual", payment={"C": 1})
                else:
                    ability, = game.engine._activated_abilities(game.state.cards[equip.object_id])
                    self.play(game, f"activate:{equip.ref}:{ability.ability_id}",
                              targets=[sage.ref], pay="manual", payment={"C": 1})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(1, game.state.players["A"].mana_pool["G"])
                self.replay(game, load=True)

    def test_exile_cost_requires_the_controllers_graveyard_and_correct_subtype(self):
        game = self.session(6021101)
        source = self.add(game.engine, "Scarblade Elite")
        source.acquired_control_turn_count = -1
        legal = self.add(game.engine, "Royal Assassin", zone="graveyard")
        wrong = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        foreign = self.add(game.engine, "Royal Assassin", zone="graveyard", ref="foreign-assassin", seat="B")
        target = self.add(game.engine, "Grizzly Bears", ref="target-bear", seat="C")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        ability, = game.engine._activated_abilities(source)
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        for invalid in (foreign, wrong):
            command = {"action_id": action, "targets": [target.ref], "cost_cards": [invalid.ref]}
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, targets=[target.ref], cost_cards=[legal.ref])
        self.assertEqual("exile", game.state.cards[legal.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)
