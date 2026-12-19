import unittest
from dataclasses import replace

from quorune.discover_model import ExileCastProgress
from quorune.semantic_choices.discover import DiscoverScanHandler
from quorune.semantic_choices.discover_cast import DiscoverCastChoiceHandler


class ExhaustedDiscoverTests(unittest.TestCase):
    def test_last_exile_is_independent_of_treasure_authority(self):
        from test_discover_rules import DiscoverStepTests

        for version in (1, 2):
            for ref in ('LAND', 'HIGH'):
                with self.subTest(version=version, ref=ref):
                    context, rows = DiscoverStepTests.context(self)
                    context.query.library[:] = [ref]
                    effect = dict(op='discover', schema_version=version, player='A', amount=3)
                    start = DiscoverScanHandler('discover').prepare(effect, context)
                    step = start.auto_continue.prepend_effects[0]
                    context.query.library.clear()
                    rows[ref] = replace(rows[ref], zone='exile', logical_object_id=ref + '@1')
                    end = DiscoverScanHandler(step['op']).prepare(step, context)
                    finish = end.auto_continue.prepend_effects[0]
                    self.assertEqual('discover_finish', finish['op'])
                    handler = DiscoverCastChoiceHandler(finish['op'])
                    prepared = handler.prepare(finish, context)
                    progress = prepared.preparation_intents[0].progress
                    self.assertIsNone(progress.candidate)
                    self.assertEqual(progress.exiled, progress.cleanup_cards)
                    self.assertEqual(version == 2, progress.recorded_card is not None)
                    self.assertEqual(0 if version == 2 else None,
                                     prepared.auto_continue.committed_effects_from_result)
                    self.assertEqual(progress.exiled[-1] if ref == 'LAND' else None, progress.discovered_card)
                    self.assertEqual(progress, ExileCastProgress.from_dict(progress.to_dict()))
                    if version == 1:
                        self.assertIsNone(progress.step_operation)
                        for value in (None, False, -1, 2):
                            forged = {**finish, 'progress': {**progress.to_dict(), 'exhausted_value': value}}
                            with self.assertRaises(ValueError):
                                handler.prepare(forged, context)
                        self.assertEqual(progress, handler.prepare(finish, context).preparation_intents[0].progress)

    def test_ordinary_final_land_is_bottomed_and_discovered_on_replay(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        from test_discover_rules import DiscoverNativeTests

        self.register_fixture_cards_on_add = True
        DiscoverNativeTests.setUpClass.__func__(type(self))
        self.addCleanup(DiscoverNativeTests.tearDownClass.__func__, type(self))
        session = H.session(self, 949019)
        engine = session.engine
        for oid in tuple(engine.state.players['A'].zones['library']):
            engine.move_card(oid, 'outside', log=False)
        land = H.add(self, engine, 'Forest', zone='library', ref='FINAL-LAND')
        target = H.add(self, engine, 'Generic Bound Body', seat='B', ref='BLOCKER')
        source = H.add(self, engine, 'Daring Discovery', zone='hand')
        action = H.ready(self, session, source, {'R': 2, 'C': 4})
        H.checkpoint(self, session)
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(H.resolve(self, session))
        for run in (session, H.replay(self, session, load=True)):
            event, = [e for e in run.state.events if e.code == 'library.discover']
            self.assertEqual(land.ref, event.details['discovered_card'])
            self.assertEqual(1, event.details['bottom_count'])
            self.assertNotIn('discovered_mana_value', event.details)
            self.assertEqual('library', run.state.cards[land.object_id].zone)
