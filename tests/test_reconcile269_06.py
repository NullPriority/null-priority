from pathlib import Path
import tempfile
import unittest

from common import ROOT
import test_composition_commander_replacement as controls
import test_bound_effect_programs
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.permanent_composition import MergePosition
from quorune.rules.composition_merge import prepare_composition_merge
from quorune.zone_transitions import ZoneTransitionOwner


class TokenCommanderTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    priority = controls.CompositionCommanderReplacementTests.priority
    cast = controls.CompositionCommanderReplacementTests.cast
    select = controls.CompositionCommanderReplacementTests.select

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        path = Path(cls.tmp.name) / 'tokens.sqlite3'
        controls.build_fixture_database([ROOT / 'tests/fixtures' / (name + '.json') for name in (
            'bound-effect-program-cards', 'activation-view-equivalence-cards', 'announced-x-activation-cards',
            'composition-commander-cards', 'composition-commander-replacement-cards', 'face-down-copy-cards',
        )], path)
        cls.db = controls.CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = controls.load_default_capability_registry()
        cls.deck = controls.DeckDefinition('Token commander', [
            controls.DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            controls.DeckEntry('Generic Bound Plains', 30)], ['Isamaru, Hound of Konda'])

    def test_bounce_under_token_preserves_owner_selection_and_replay(self):
        for decline in (False, True):
            with self.subTest(decline=decline):
                session = test_bound_effect_programs.BoundEffectProgramRuntimeTests.session(self, 969360)
                engine = session.engine
                commander = next(c for c in engine.state.cards.values() if c.owner == 'A' and c.is_commander)
                original = test_bound_effect_programs.BoundEffectProgramRuntimeTests.add(self, engine, 'Ornithopter', ref='TOKEN_SOURCE')
                copy = test_bound_effect_programs.BoundEffectProgramRuntimeTests.add(self, engine, 'Cackling Counterpart', zone='hand', ref='COPY')
                offer = test_bound_effect_programs.BoundEffectProgramRuntimeTests.ready(self, session, copy, {'U': 2, 'C': 1})
                self.assertTrue(session.act('pilot:A', {
                    'action_id': offer['id'], 'targets': [original.ref], 'pay': 'auto'}).ok)
                self.assertIsNone(test_bound_effect_programs.BoundEffectProgramRuntimeTests.resolve(self, session))
                token = next(c for c in engine.state.cards.values() if c.is_token and c.zone == 'battlefield')
                self.priority(session, 'A', {'W': 1})
                self.cast(session, 'A', commander)
                ref = next(s.ref for s in engine.state.stack if s.card_object_id == commander.object_id)
                ZoneTransitionOwner(engine).commit_composition_merge(prepare_composition_merge(
                    engine, target=ContinuousObjectIdentity(token.object_id, token.logical_object_id),
                    source=ContinuousObjectIdentity(commander.object_id, commander.logical_object_id),
                    stack_ref=ref, position=MergePosition.BOTTOM))
                self.assertTrue(token.is_token and token.is_commander)
                extra = test_bound_effect_programs.BoundEffectProgramRuntimeTests.add(self, engine, 'Ornithopter', zone='hand', ref='OTHER_CARD')
                self.priority(session, 'A', {})
                self.cast(session, 'A', extra)
                extra_ref = next(s.ref for s in engine.state.stack if s.card_object_id == extra.object_id)
                ZoneTransitionOwner(engine).commit_composition_merge(prepare_composition_merge(
                    engine, target=ContinuousObjectIdentity(token.object_id, token.logical_object_id),
                    source=ContinuousObjectIdentity(extra.object_id, extra.logical_object_id),
                    stack_ref=extra_ref, position=MergePosition.BOTTOM))
                bounce = test_bound_effect_programs.BoundEffectProgramRuntimeTests.add(self, engine, 'Unsummon', seat='C', zone='hand', ref='BOUNCE')
                self.priority(session, 'C', {'U': 1})
                test_bound_effect_programs.BoundEffectProgramRuntimeTests.checkpoint(self, session)
                self.cast(session, 'C', bounce, targets=[token.ref])
                self.assertEqual('replacement.order', test_bound_effect_programs.BoundEffectProgramRuntimeTests.resolve(self, session).kind)
                self.assertIsNone(session.packet('pilot:B', full=True)['decision'])
                session = self.select(session, decline=decline)
                self.assertIsNone(test_bound_effect_programs.BoundEffectProgramRuntimeTests.resolve(self, session))
                self.assertEqual('hand', session.engine.state.cards[extra.object_id].zone)
                returned = session.engine.state.cards[commander.object_id]
                self.assertEqual('hand' if decline else 'command', returned.zone)
                self.assertEqual(commander.commander_designation_id, returned.commander_designation_id)
                test_bound_effect_programs.BoundEffectProgramRuntimeTests.replay(self, session, load=True)
