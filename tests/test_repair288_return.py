import unittest
from unittest.mock import patch

from tests import test_champion_native as native


class ReturnTests(unittest.TestCase):
    def test_champion_event_survives_return_and_token_departure(self):
        fixture = native.ChampionNativeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        case = fixture()
        for token in (False, True):
            with self.subTest(token=token):
                session, source, selected, response = case.fixture(702072288 + int(token))
                if token:
                    selected_card = session.state.cards[selected.object_id]
                    selected_card.is_token = True
                    selected_card.object_kind = "token"
                    case.checkpoint(session)
                prior = session.state.cards[selected.object_id].logical_object_id
                case.cast(session, 'A', source)
                self.assertEqual('semantic.choice', case.resolve(session).kind)
                result = session.act('pilot:A', {'action_id': 'choose', 'cards': [selected.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(case.resolve(session))
                case.cast(session, 'A', response, [source.ref])
                self.assertIsNone(case.resolve(session))
                for snapshot in (session, case.replay(session, load=True)):
                    event, = [e for e in snapshot.state.events if e.code == 'champion.exile']
                    self.assertEqual(prior, event.details['subject'])
                    self.assertIs(token, event.details['token'])
                    moved = snapshot.state.cards.get(selected.object_id)
                    self.assertEqual(not token, moved is not None and moved.zone == 'battlefield')

    def test_cascade_clause_requires_trusted_dependency(self):
        from quorune.cascade import CascadeLandHandler
        from quorune.compiler.battlefield_cascade_grants import battlefield_cascade_grant_handler
        from quorune.semantic_runtime import static_cast_rules as rules

        land = CascadeLandHandler()
        clause = 'As you cascade, you may put a land card from among the exiled cards onto the battlefield tapped.'
        real = rules.load_default_capability_registry()
        build = rules.default_static_cast_rule_registry
        self.addCleanup(build.cache_clear)
        for status in (None, 'blocked', 'trusted'):
            def lookup(key):
                if key == land.family:
                    return {'status': status} if status else None
                return real.capability(key)

            build.cache_clear()
            with patch.object(rules, 'load_default_capability_registry') as load:
                load.return_value.capability.side_effect = lookup
                result = battlefield_cascade_grant_handler(clause)
                if status == 'trusted':
                    self.assertEqual((land,), build().lower(result[1], None))
                else:
                    self.assertIsNone(result)
                self.assertIsNone(battlefield_cascade_grant_handler(clause.replace(' tapped', '')))
