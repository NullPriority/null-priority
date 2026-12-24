"""CR 702.166a-d. Declaration before payment and printed-instance identity."""
import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import bargain_fixture
from quorune.bargain_model import FixedBargainSpec
from quorune.compiler.bargain_nodes import bargain_target_binding
from quorune.declared_cast_cost_model import declared_cost_copy_fields
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.casting import bargain_costs as costs
from quorune.selection.target_validation import validate_grouped_target_assignment
from quorune.targets import target_plan


def announced(spec, chosen):
    return {'bargain_spec': spec.to_dict(), 'declared_cast_costs': spec.declaration(chosen).to_dict()}


class BargainBindingTests(unittest.TestCase):
    def test_paid_group_requires_target_and_decline_keeps_only_prefix(self):
        spec = FixedBargainSpec()
        creature = {'types_any': ['creature'], 'count': 1}
        condition, binding = bargain_target_binding(spec, creature, prefix_schema=creature, distinct=True)
        creature['count'] = 2
        schema = costs.bind_bargain_targets(announced(spec, True), condition, binding)
        plan = target_plan(schema)
        candidates = {'target_0': ['a', 'b'], 'target_1': ['a', 'b']}
        for refs in ([], ['a'], ['gone'], ['b', 'a']):
            with self.subTest(refs=refs), self.assertRaises(GameRuleError):
                validate_grouped_target_assignment(None, plan, {'target_0': ['a'], 'target_1': refs}, candidates)
        self.assertEqual(['a', 'b'], validate_grouped_target_assignment(
            None, plan, {'target_0': ['a'], 'target_1': ['b']}, candidates))
        declined = costs.bind_bargain_targets(announced(spec, False), condition, binding)
        self.assertEqual(['target_0'], [g['id'] for g in declined['groups']])
        self.assertEqual(['a'], validate_grouped_target_assignment(
            None, target_plan(declined), {'target_0': ['a']}, {'target_0': ['a']}))
        self.assertEqual(2, len(binding['groups']))
        for chosen, stale in ((True, declined), (False, schema)):
            with self.subTest(chosen=chosen), self.assertRaises(ValueError):
                costs.bind_bargain_targets(
                    {**announced(spec, chosen), 'target_schema': stale}, condition, binding)

    def test_unpaid_only_slot_disappears_and_sibling_cannot_enable_it(self):
        spec = FixedBargainSpec()
        sibling = FixedBargainSpec('front:bargain:2')
        condition, binding = bargain_target_binding(spec, {'count': 1, 'types_any': ['artifact']})
        self.assertIsNone(costs.bind_bargain_targets(announced(spec, False), condition, binding))
        paid = announced(spec, True)
        stale = costs.bind_bargain_targets(paid, condition, binding)
        with self.assertRaises(ValueError):
            costs.bind_bargain_targets(
                {**announced(spec, False), 'target_schema': stale}, condition, binding)
        copied = declared_cost_copy_fields(costs.declared_bargain_context(paid))
        paid['declared_cast_costs']['choices'][0]['chosen'] = False
        self.assertTrue(condition.matches(copied['declared_cast_costs']))
        self.assertEqual(1, costs.bind_bargain_targets({**paid, **copied}, condition, binding)['groups'][0]['min'])
        other = announced(sibling, True)
        for option in (other, {**other, 'bargain_spec': spec.to_dict()}, copied, {},
                       {**paid, 'bargain_spec': {'instance_id': spec.instance_id, 'schema_version': True}}):
            with self.subTest(option=option), self.assertRaises(ValueError):
                costs.bind_bargain_targets(option, condition, binding)
        with self.assertRaises(ValueError):
            bargain_target_binding(spec, {'count': 1}, distinct=True)
        with self.assertRaises(ValueError):
            bargain_target_binding(spec, {'count': 2})
        for zone in ('hand', 'library'):
            with self.subTest(zone=zone), self.assertRaises(ValueError):
                bargain_target_binding(spec, {'count': 1, 'zone': zone})

    def test_copied_spell_retains_declined_printed_link_despite_chosen_sibling(self):
        from quorune.storm import spell_copy_template

        spec = FixedBargainSpec()
        sibling = FixedBargainSpec('front:bargain:2')
        condition, _ = bargain_target_binding(spec, {'count': 1})
        other, _ = bargain_target_binding(sibling, {'count': 1})
        facts = spec.declaration(False).to_dict()
        facts['choices'].extend(sibling.declaration(True).to_dict()['choices'])
        parent = SimpleNamespace(label='Linked spell', ref='S1', controller='A', card_object_id='spell',
                                 semantic_key='test:spell', targets=[], modes=[], x_value=None,
                                 default_destination='graveyard', referred_object_ids=[],
                                 context={'declared_cast_costs': facts})
        template = spell_copy_template(SimpleNamespace(_stack_target_schema=lambda *args: None), parent, None)
        facts['choices'][0]['chosen'] = True
        self.assertFalse(condition.matches(template['declared_cast_costs']))
        self.assertTrue(other.matches(template['declared_cast_costs']))
        self.assertTrue(condition.matches(facts))
        with self.assertRaises(ValueError):
            costs.declared_bargain_context({'bargain_spec': spec.to_dict(), **template})

    def test_finalize_rechecks_current_candidates_and_rejects_spurious_payments(self):
        from quorune.additional_cost_vocabulary import ZONE_CHANGE_COST_KIND

        spec = FixedBargainSpec()
        price = costs.bargain_sacrifice_cost(spec)
        card = SimpleNamespace(object_id='spell')
        payment = {'kind': ZONE_CHANGE_COST_KIND, 'operation': 'sacrifice_one', 'card': 'old', 'cost_position': 0}
        option = {**announced(spec, True), 'additional_costs': [price.to_descriptor()]}
        def valid(value, hint=False):
            return costs.finalize_bargain_option(None, 'A', card, value, hint=hint)
        with patch.object(costs, 'compiled_bargain_spec', return_value=spec), patch(
                'quorune.rules.casting.additional_zone_costs.fixed_zone_change_cost_candidates',
                return_value=('old',)) as candidates:
            self.assertTrue(valid(option, hint=True))
            self.assertFalse(valid(option))
            self.assertTrue(valid(announced(spec, False)))
            self.assertFalse(valid({**announced(spec, False), 'selected_additional_costs': [payment]}))
            paid = {**option, 'selected_additional_costs': [payment]}
            self.assertTrue(valid(paid))
            for malformed in (None, [{}], [None], [payment, payment], [dict(payment, cost_position=False)],
                              [dict(payment, kind='wrong')], [dict(payment, extra=1)]):
                self.assertFalse(valid({**paid, 'selected_additional_costs': malformed}))
            candidates.return_value = ('new',)
            self.assertFalse(valid(paid))
            self.assertTrue(valid({**paid, 'selected_additional_costs': [dict(payment, card='new')]}))


class BargainOfferTests(bargain_fixture.BargainFixture, unittest.TestCase):
    def test_discount_before_sacrifice_stale_ref_rollback_and_replay(self):
        s = self.session(702166215)
        spell = self.add(s.engine, 'Hamlet Glutton', zone='hand')
        price = self.add(s.engine, 'Darksteel Relic')
        backup = self.add(s.engine, 'Sol Ring')
        self.assert_closed(s, spell)
        self.ready(s, {'C': 5, 'G': 2})
        action, paid = self.bargain_action(s, spell)
        _, declined = self.bargain_action(s, spell, chosen=False)
        self.assertEqual((3, 5), (paid['requirements']['GENERIC'], declined['requirements']['GENERIC']))
        old = price.ref
        self.assertIn(old, paid['choice_schema']['sacrifice_cards']['legal_refs'])
        self.assertEqual('battlefield', s.state.cards[price.object_id].zone)
        s.engine.move_card(price.object_id, 'hand', log=False)
        scenario.prepare_checkpoint(self, s, mana={'C': 5, 'G': 2})
        action, refreshed = self.bargain_action(s, spell)
        self.assertEqual(paid['id'], refreshed['id'])
        refs = refreshed['choice_schema']['sacrifice_cards']['legal_refs']
        self.assertNotIn(old, refs)
        self.assertIn(backup.ref, refs)
        before = authoritative_state_hash(s.state)
        result = s.act('pilot:A', {'action_id': action['id'], 'cost_option': paid['id'],
                                    'sacrifice_cards': [old], 'pay': 'auto'})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        self.cast_bargain(s, spell, backup)
        self.assertEqual('hand', s.state.cards[price.object_id].zone)
        self.assertEqual('graveyard', s.state.cards[backup.object_id].zone)
        self.assertEqual(2, sum(s.state.players['A'].mana_pool.values()))
        self.private(s)
        views = {seat: s.packet('pilot:' + seat, full=True)['view'] for seat in 'ABCD'}
        s = self.replay(s, load=True)
        self.assertEqual(views, {seat: s.packet('pilot:' + seat, full=True)['view'] for seat in 'ABCD'})
        self.settle(s)
        self.assertEqual(43, s.state.players['A'].life)
        self.private(s)
        self.replay(s, load=True)

    def test_union_qualified_tokens_only_when_controlled(self):
        s = self.session(702166216)
        spell = self.add(s.engine, 'High Fae Negotiator', zone='hand')
        artifact = self.add(s.engine, 'Sol Ring')
        enchantment = self.add(s.engine, 'Fervor')
        ordinary = self.add(s.engine, 'Grizzly Bears')
        token = self.add(s.engine, 'Grizzly Bears', ref='controlled-copy')
        foreign = self.add(s.engine, 'Grizzly Bears', ref='opponent-copy', seat='C')
        for copy in (token, foreign):
            copy.object_kind = 'token'
            copy.is_token = True
        self.assert_closed(s, spell)
        self.ready(s, {'C': 3, 'B': 2})
        action, option = self.bargain_action(s, spell)
        offered = set(option['choice_schema']['sacrifice_cards']['legal_refs'])
        self.assertTrue({artifact.ref, enchantment.ref, token.ref} <= offered)
        self.assertFalse({ordinary.ref, foreign.ref} & offered)
        before = authoritative_state_hash(s.state)
        for rejected in (ordinary, foreign):
            result = s.act('pilot:A', {'action_id': action['id'], 'cost_option': option['id'],
                                        'sacrifice_cards': [rejected.ref], 'pay': 'auto'})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
        self.cast_bargain(s, spell, token)
        self.settle(s)
        self.assertEqual([43, 37, 37, 37], [s.state.players[p].life for p in 'ABCD'])
        for survivor in (ordinary, artifact, enchantment, foreign):
            self.assertEqual('battlefield', s.state.cards[survivor.object_id].zone)
        self.private(s)
        self.replay(s, load=True)
