"""CR 708 and 106.6. Face-down casting and turning up are distinct payments."""

import scenario_protocol_fixture as scenario
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.mana_restrictions import mana_restriction_allows, spell_mana_spend_context, with_spell_spend_colors
from quorune.record import authoritative_state_hash


class FaceDownSpendingTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "face-down-spending-cards.json"

    def test_face_down_cast_and_face_up_creature_payment_replay(self):
        for funding_cast in (True, False):
            with self.subTest(funding_cast=funding_cast):
                game = self.session(7081301 + int(funding_cast))
                source = self.add(game.engine, "Tin Street Gossip")
                source.acquired_control_turn_count = -1
                card = self.add(game.engine, "Lumithread Field", zone="hand")
                ordinary = self.add(game.engine, "Grizzly Bears", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1} if funding_cast else {"C": 3, "W": 1})
                self.checkpoint(game)
                ability, = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
                if not funding_cast:
                    self.play(game, "cast-morph:" + card.ref, pay="manual", payment={"C": 3})
                    self.assertIsNone(self.resolve(game))
                self.play(game, f"activate:{source.ref}:{ability.ability_id}")
                game = self.replay(game, load=True)
                self.priority(game, "A")
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "cast:" + ordinary.ref, "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if funding_cast:
                    self.play(game, "cast-morph:" + card.ref, pay="auto")
                    self.assertIsNone(self.resolve(game))
                else:
                    self.play(game, "turn-face-up:" + card.ref)
                self.assertEqual(funding_cast, game.state.cards[card.object_id].face_down)
                self.assertEqual(0 if funding_cast else 1, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)

    def test_ordinary_colorless_spell_and_noncreature_turn_up_are_not_eligible(self):
        restriction = "face_down_or_turn_creature_up"
        context = with_spell_spend_colors(spell_mana_spend_context("Creature"), ())
        self.assertFalse(mana_restriction_allows(restriction, context))
        self.assertFalse(mana_restriction_allows(restriction, "mana-turn-face-up-v1"))

    def test_resolution_counts_current_nontoken_entrants_only(self):
        game = self.session(7081303)
        source = self.add(game.engine, "Spock, Voice of Reason")
        source.acquired_control_turn_count = -1
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand")
        self.add(game.engine, "Grizzly Bears", ref="old-bear")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "G": 1})
        self.play(game, "cast:" + entrant.ref, pay="auto")
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        hand = len(game.state.players["A"].zones["hand"])
        ability, = game.engine._activated_abilities(game.state.cards[source.object_id])
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)
