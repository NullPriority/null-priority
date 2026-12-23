"""CR 701.67c, rollback and retry of an interrupted Ward payment."""
import scenario_protocol_fixture as scenario
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_ward_waterbend as ward_fixture
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import waterbend_payments


class WardRetryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(ward_fixture.WardWaterbendTests.setUpClass.__func__)

    def test_ward_retry_after_rolled_back_occurrence_or_decline(self):
        original = waterbend_payments.dispatch_waterbend_occurrence

        def interrupt(*args, **kwargs):
            original(*args, **kwargs)
            raise GameRuleError('interrupt after Waterbend occurrence')

        for count in (None, 0, 1):
            with self.subTest(taps=count):
                game = self.session(701710 + (count if count is not None else 2))
                ward = self.add(game.engine, 'The Unagi of Kyoshi Island', seat='B')
                spell = self.add(game.engine, 'Ward Removal', zone='hand')
                dual = self.add(game.engine, 'Ward Tap Artifact Creature')
                scenario.prepare_checkpoint(self, game, mana={'C': 5})
                self.cast(game, 'A', spell, [ward.ref])
                self.assertEqual('semantic.choice', self.resolve(game).kind)
                before = authoritative_state_hash(game.state)
                with patch.object(waterbend_payments, 'dispatch_waterbend_occurrence',
                                  side_effect=interrupt) as dispatched:
                    rejected = game.act('pilot:A', {'action_id': 'choose', 'pay': True,
                                                    'waterbend_cards': [dual.ref]})
                    self.assertFalse(rejected.ok, rejected.summary)
                    dispatched.assert_called_once()
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertFalse(game.state.cards[dual.object_id].tapped)
                self.assertFalse(any(e.code == 'cost.waterbend' for e in game.state.events))
                game = self.replay(game, load=True)
                accepted = game.act('pilot:A', {'action_id': 'choose', 'pay': count is not None,
                                                'waterbend_cards': [dual.ref] if count else []})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(bool(count), game.state.cards[dual.object_id].tapped)
                self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.assertEqual(int(count is not None), sum(e.code == 'cost.waterbend' for e in game.state.events))
                self.assertEqual('battlefield' if count is None else 'graveyard', game.state.cards[ward.object_id].zone)
