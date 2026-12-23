"""Independent printed ripple instances and hand-only reinforce descriptors."""
import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import test_announced_reinforce as reinforce
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_ripple import RippleNativeFixture
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash


class ReinforcePresence(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(reinforce.AnnouncedReinforceTests.setUpClass.__func__)

    def test_battlefield_descriptor_is_distinct_from_permission(self):
        from quorune.abilities import read_compiled_activated_ability
        s = self.session(702770275)
        cards = [self.add(s.engine, name, zone='battlefield') for name in
                 ('Burrenton Bombardier', "Wren's Run Hydra", 'Grizzly Bears')]
        cards[1].counters['+1/+1'] = 2
        self.prepare(s, mana={'W': 5, 'G': 5})
        self.priority(s, 'A')
        actions = s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        for card in cards:
            rows = s.engine._effective_card_data(card)['activated_abilities']
            if card is cards[-1]:
                self.assertFalse(rows)
                continue
            ability, = map(read_compiled_activated_ability, rows)
            self.assertEqual(('hand',), ability.zones)
            self.assertTrue(ability.discard_source)
            self.assertFalse(any(a['id'].startswith('activate:' + card.ref + ':') for a in actions))


class DualRipple(RippleNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        from scripts.build_test_database import read_card_fixture
        raw = read_card_fixture(ROOT / 'tests/fixtures/ripple-cards.json')
        card = next(row for row in raw['cards'] if row['name'] == 'Surging Flame')
        card.update(name='Twin Echo', oracle_id='bd81f788-1894-4252-84cd-f6f64e5bb104',
                    oracle_text='Ripple 2\nRipple 2\nTwin Echo deals 2 damage to any target.')
        path = Path(folder.name) / 'echo.json'
        path.write_text(json.dumps(dict(raw, cards=[card], rulings=[])), encoding='utf-8')
        cls.extra_ripple_fixtures = (path,)
        super().setUpClass()

    def start_pair(self):
        s = self.session(702600275)
        source = self.add(s.engine, 'Twin Echo', zone='hand')
        counter = self.add(s.engine, 'Stifle', seat='B', zone='hand')
        s.state.players['B'].mana_pool.update({'U': 1})
        cards = [self.add(s.engine, name, zone='library', ref='twin-' + str(i))
                 for i, name in enumerate(('Wastes', 'Island', 'Grizzly Bears', 'Forest'))]
        scenario.prepare_checkpoint(self, s, source, mana={'C': 1, 'R': 1})
        self.cast_for(s, 'A', source, ['C'])
        if s.state.pending_decision.kind == 'trigger.order':
            rows = s.packet('pilot:A', full=True)['decision']['ctx']['triggers']
            result = s.act('pilot:A', {'action_id': 'order', 'triggers': [r['id'] for r in rows]})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, self.trigger_count(s, source))
        self.assertNotEqual(s.state.stack[-1].ref, s.state.stack[-2].ref)
        return s, source, cards, counter

    def test_each_instance_reads_current_prefix(self):
        s, source, cards, _ = self.start_pair()
        for index, pair in enumerate((cards[2:], cards[:2])):
            self.assertEqual('semantic.choice', self.resolve(s).kind)
            result = s.act('pilot:A', {'action_id': 'choose', 'choice': 'reveal'})
            self.assertTrue(result.ok, result.summary)
            if index == 0:
                for viewer in 'BCD':
                    self.assertNotIn(cards[0].ref, json.dumps(s.packet('pilot:' + viewer, full=True)))
            before = authoritative_state_hash(s.state)
            stale = cards[:2] if index == 0 else cards[2:]
            wrong = s.act('pilot:A', {'action_id': 'choose', 'order': [c.ref for c in stale]})
            self.assertFalse(wrong.ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
            result = s.act('pilot:A', {'action_id': 'choose', 'order': [c.ref for c in pair]})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual([c.object_id for c in pair], s.state.players['A'].zones['library'][:2])
            self.assertEqual(1 - index, self.trigger_count(s, source))
        self.assertIsNone(self.resolve(s))
        self.assertEqual(38, s.state.players['C'].life)
        self.replay(s, load=True)

    def test_stifle_only_removes_selected_instance(self):
        s, source, cards, counter = self.start_pair()
        survivor = s.state.stack[-2].ref
        self.cast_for(s, 'B', counter, [s.state.stack[-1].ref])
        self.resolve_top(s)
        self.assertEqual(1, self.trigger_count(s, source))
        self.assertEqual(survivor, s.state.stack[-1].ref)
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        result = s.act('pilot:A', {'action_id': 'choose', 'choice': 'decline'})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(38, s.state.players['C'].life)
        self.replay(s, load=True)


class RippleScope(unittest.TestCase):
    def test_rejects_nontrigger_duplicate_or_sibling(self):
        from quorune.ripple_model import RippleCastSnapshot, RippleSpec
        from quorune.rules.ripple_casting import _live_item
        from quorune.rules.ripple_resolution_model import RippleResolutionState
        source = RippleCastSnapshot('A', 'SPELL', ('Twin Echo',))
        state = RippleResolutionState(RippleSpec(2), source, 'FIRST', ())
        item = SimpleNamespace(ref='FIRST', controller='A', kind='spell',
                               context={'currently_resolving': True, 'ripple_cast_snapshot': source.to_dict()})
        host = SimpleNamespace(active_seats=('A', 'B'), state=SimpleNamespace(stack=[item]))
        with self.assertRaises(GameRuleError):
            _live_item(host, 'A', 'FIRST', state)
        item.kind = 'triggered_ability'
        host.state.stack.append(item)
        with self.assertRaises(GameRuleError):
            _live_item(host, 'A', 'FIRST', state)
        host.state.stack.pop()
        item.ref = 'SECOND'
        with self.assertRaises(GameRuleError):
            _live_item(host, 'A', 'SECOND', state)
