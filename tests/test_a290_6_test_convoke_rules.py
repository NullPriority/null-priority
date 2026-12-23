from __future__ import annotations
import unittest
from common import keep_all, load_assets, make_session
from quorune.record import authoritative_state_hash
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from native_database_fixture import native_database_teardown

class ConvokeRuntimeTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    @staticmethod
    def card(engine, seat: str, name: str):
        return next((card for card in engine.state.cards.values() if card.owner == seat and card.printed_name == name))

    def fixture(self, seed: int, *, players: int=2, creature_count: int=3):
        session = make_session(self.db, self.mishra, self.zimone, players=players, seed=seed)
        keep_all(session)
        engine = session.engine
        chord = self.card(engine, 'B', 'Chord of Calling')
        engine.move_card(chord.object_id, 'hand', log=False)
        creatures = tuple((engine.create_token('B', name=f'Green Convoke Fixture {index}', characteristics={'type_line': 'Token Creature', 'colors': ['G'], 'power': '1', 'toughness': '1'}, reason='Convoke rules fixture')[0] for index in range(creature_count)))
        engine.state.active_player = 'B'
        engine.state.started = True
        engine.state.phase = 'precombat_main'
        engine.state.step = 'main'
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = 'B'
        engine.permissions.invalidate_current()
        return (session, chord, creatures)

    def test_convoke_selected_tap_and_color_changes_invalidate_only_stale_payments(self):
        for index, mode in enumerate(('untouched', 'tapped', 'phased', 'color')):
            with self.subTest(mode=mode):
                session, chord, creatures = self.fixture(70251110 + index, players=4)
                engine = session.engine
                response = {'card': chord.ref, 'x': 0, 'convoke_cards': list(creatures)}
                proposal = build_cast_proposal(engine, CastProposalRequest.from_submission('B', response))
                cards = {c.ref: c for c in engine.state.cards.values() if c.ref in creatures}
                subject = cards[creatures[1]]
                if mode == 'tapped':
                    subject.tapped = True
                elif mode == 'phased':
                    subject.phased_out = True
                elif mode == 'color':
                    subject.annotations['copy_overrides']['colors'] = ['U']
                engine.permissions.invalidate_current()
                before = authoritative_state_hash(engine.state)
                if mode == 'untouched':
                    commit_cast(engine, proposal, response)
                    self.assertEqual(engine.state.cards[chord.object_id].zone, 'stack')
                    self.assertTrue(all((engine.state.cards[c.object_id].tapped for c in cards.values())))
                else:
                    with self.assertRaisesRegex(CastProposalError, 'changed identity or characteristics'):
                        commit_cast(engine, proposal, response)
                    self.assertEqual(before, authoritative_state_hash(engine.state))
                    self.assertEqual(engine.state.cards[chord.object_id].zone, 'hand')
                    for card in cards.values():
                        self.assertEqual(engine.state.cards[card.object_id].tapped, mode == 'tapped' and card.object_id == subject.object_id)
