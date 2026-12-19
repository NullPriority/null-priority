from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from common import keep_all, load_assets, make_session
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record

class CleanupStepRuleTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def make_session(self, seed: int, *, players: int=2):
        session = make_session(self.db, self.mishra, self.zimone, players=players, seed=seed, auto_pass_empty=False)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def enter_cleanup(session) -> None:
        engine = session.engine
        engine.state.phase_index = TURN_STEPS.index(('ending', 'cleanup'))
        engine._enter_step()

    def test_cleanup_rejects_stale_offer_even_when_count_is_unchanged(self):
        for corruption in ('hand', 'count', 'phase', 'actor', 'limit', 'priority'):
            with self.subTest(corruption=corruption):
                session = self.make_session(70341)
                state = session.engine.state
                player = state.players['A']
                player.max_hand_size = len(player.zones['hand']) - 1
                self.enter_cleanup(session)
                decision = state.pending_decision
                context = decision.payload_by_actor['A']
                chosen = context['hand'][0]['id']
                if corruption == 'hand':
                    context['hand'][-1]['id'] = chosen
                elif corruption == 'count':
                    context['count'] = True
                elif corruption == 'phase':
                    state.step = 'end_step'
                elif corruption == 'priority':
                    state.priority_player = 'B'
                elif corruption == 'limit':
                    player.max_hand_size += 1
                else:
                    state.active_player = 'B'
                before = authoritative_state_hash(state)
                result = session.act('pilot:A', {'a': 'discard', 'cards': [chosen]})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(session.engine.state))
                self.assertFalse(session.engine.permissions.capability_for('pilot:A').consumed)

    def test_cleanup_rejects_mapping_then_accepts_private_retry(self):
        session = self.make_session(70342)
        engine = session.engine
        player = engine.state.players['A']
        player.max_hand_size = len(player.zones['hand']) - 1
        self.enter_cleanup(session)
        decision = engine.state.pending_decision
        self.assertEqual({'A'}, set(decision.payload_by_actor))
        chosen = decision.payload_by_actor['A']['hand'][0]['id']
        before = authoritative_state_hash(engine.state)
        result = session.act('pilot:A', {'a': 'discard', 'cards': {chosen: False}})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(engine.permissions.capability_for('pilot:A').consumed)
        retry = session.act('pilot:A', {'a': 'discard', 'cards': [chosen]})
        self.assertTrue(retry.ok, retry.summary)
        self.assertEqual('B', engine.state.active_player)
        self.assertEqual(1, sum((event.code == 'cleanup.discard' and event.actor == 'A' for event in engine.state.events)))

    def test_cleanup_private_active_offer_preserves_over_limit_opponents(self):
        session = self.make_session(70343, players=4)
        engine = session.engine
        state = engine.state
        hands = {seat: tuple(player.zones['hand']) for seat, player in state.players.items()}
        for seat, player in state.players.items():
            player.max_hand_size = len(hands[seat]) - 1
        self.enter_cleanup(session)
        self.assertEqual(['pilot:A'], session.pending_principals())
        self.assertIsNone(state.priority_player)
        self.assertFalse(state.stack)
        self.assertEqual({'A'}, set(state.pending_decision.payload_by_actor))
        context = state.pending_decision.payload_by_actor['A']
        self.assertEqual(1, context['count'])
        self.assertEqual([state.cards[oid].ref for oid in hands['A']], [row['id'] for row in context['hand']])
        self.assertTrue(all((tuple(state.players[s].zones['hand']) == hands[s] for s in hands)))
        session.initial_checkpoint = checkpoint_envelope(state)
        result = session.act('pilot:A', {'a': 'discard', 'cards': [context['hand'][0]['id']]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('B', engine.state.active_player)
        for seat in ('B', 'C', 'D'):
            self.assertEqual(hands[seat], tuple(engine.state.players[seat].zones['hand']))
        self.assertEqual('graveyard', engine.state.cards[hands['A'][0]].zone)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / 'cleanup-four'
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay['ok'], replay)
            self.assertEqual(1, replay['commands'])
