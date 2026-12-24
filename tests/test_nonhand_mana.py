"""CR 106.6. Preserve spell origin across announcement and movement to the stack."""

import scenario_protocol_fixture as scenario
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.impulse_access import grant_temporary_cast_permission
from quorune.impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
from quorune.mana_restrictions import ability_mana_spend_context, mana_restriction_allows
from quorune.record import authoritative_state_hash


class NonhandManaTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "nonhand-mana-cards.json"

    def test_nonhand_cast_uses_original_zone_and_replays(self):
        for granted in (True, False):
            with self.subTest(granted=granted):
                game = self.session(1061800 + int(granted))
                if granted:
                    grantor = self.add(game.engine, "Mm'menon, the Right Hand")
                    self.assert_closed(game, grantor)
                    source = self.add(game.engine, "Ornithopter")
                    spell = self.add(game.engine, "Bonesplitter", zone="library", ref="private-top")
                else:
                    source = self.add(game.engine, "Heartwood Crafter // Soul Tether")
                    self.assert_closed(game, source)
                    spell = self.add(game.engine, "Bonesplitter", zone="exile", ref="public-exile")
                    grant_temporary_cast_permission(game.engine, card=spell,
                        grant=TemporaryCastPermissionGrant("A", ImpulseAccessDuration.END_OF_TURN,
                                                           None, False, "fixture:nonhand"),
                        reason="Ordinary paid exile permission")
                source.acquired_control_turn_count = -1
                hand = self.add(game.engine, "Bonesplitter", zone="hand", ref="hand-equipment")
                scenario.prepare_checkpoint(self, game)
                ability, = [a for a in game.engine._activated_abilities(source) if a.mana_spend_restriction]
                self.play(game, f"activate:{source.ref}:{ability.ability_id}")
                self.priority(game, "A")
                if granted:
                    self.assertNotIn(spell.ref, str(game.packet("pilot:B", full=True)))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "cast:" + hand.ref, "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.play(game, "cast:" + spell.ref, pay="auto")
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                self.assertEqual("hand", game.state.cards[hand.object_id].zone)
                self.replay(game, load=True)

    def test_nonspell_activation_is_permitted_only_by_the_negative_clause(self):
        context = ability_mana_spend_context("Artifact")
        self.assertFalse(mana_restriction_allows("nonhand_spell_only", context))
        self.assertTrue(mana_restriction_allows("prohibit_spell_from_hand", context))
