"""CR 702.166d. Exercise the pending target contract without claiming card admission."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import unittest

import bargain_fixture
from test_qualified_zone_event_queries import query_record
from quorune.bargain_model import FixedBargainSpec
from quorune.declared_cost_conditions import BARGAIN_TARGET_CAPABILITY
from quorune.errors import GameRuleError
from quorune.oracle_ir import _reviewed_effect_template, compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.action_proposals import CastCostOption
from quorune.rules.capabilities import capability_dependencies_for_node, load_default_capability_registry
from quorune.rules.casting.proposal import _cast_offer_payload
from quorune.rules.casting.target_cardinality import bind_target_count_option, validate_multikicker_target_commit
from quorune.semantic_choices.declared_cost_conditions import prepare_declared_cost_condition
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.values import resolve_semantic_value


ONLY = 'If this spell was bargained, target creature gets +3/+3 until end of turn.'
BOTH = 'Target creature gets +1/+1 until end of turn. ' + ONLY.replace(', target', ', another target')


def compiled(text):
    name, effects, schema, mechanics = _reviewed_effect_template(
        text, card_name='Witness', source_is_permanent=False, source_card_types=('instant',),
        bargain_available=True)
    if name != 'linked-bargain-additional-target-v1':
        raise AssertionError((text, name))
    dependencies = capability_dependencies_for_node(
        effects=effects, target_schema=schema, mechanic_ids=mechanics)
    return SimpleNamespace(effects=effects, target_schema=schema, coverage=mechanics,
                           capability_dependencies=dependencies, provenance={})


def option(program, chosen, **updates):
    spec = FixedBargainSpec()
    raw = {'id': 'normal+bargain:' + spec.instance_id if chosen else 'normal',
           'kind': 'normal', 'requirements': {}, 'bargain_spec': spec.to_dict(),
           'declared_cast_costs': spec.declaration(chosen).to_dict(), **updates}
    return bind_target_count_option(program, raw, {}, has_mana_x=False)


class BargainTargetContractTests(unittest.TestCase):
    def test_compiler_retains_unreviewed_dependency_and_declined_default(self):
        for text, count in ((ONLY, 0), ('Draw a card. ' + ONLY, 0), (BOTH, 1)):
            with self.subTest(text=text):
                program = compiled(text)
                self.assertEqual(count, len((program.target_schema or {}).get('groups', [])))
                deps = capability_dependencies_for_node(effects=program.effects,
                    target_schema=program.target_schema, mechanic_ids=program.coverage)
                self.assertIn(BARGAIN_TARGET_CAPABILITY, deps)
                self.assertIn('casting.additional_cost.bargain', deps)
                self.assertIn('target.revalidate_resolution', deps)
                record = replace(query_record('Bargain\n' + text), type_line='Instant', keywords=('Bargain',))
                ir = compile_oracle_card(record, capability_registry=load_default_capability_registry())
                self.assertNotEqual('exact', ir.status)
                self.assertTrue(ir.material_residuals)

    def test_reject_unsupported_grammar_and_unlinked_targets(self):
        for text, available in ((ONLY, False), (ONLY.replace(', target', ', another target'), True),
                                (ONLY.replace('+3/+3', '+X/+X'), True),
                                (ONLY.replace('target creature', 'up to one target creature'), True),
                                (ONLY + ' Draw a card.', True), (ONLY + ' ' + ONLY, True)):
            with self.subTest(text=text):
                name, *_ = _reviewed_effect_template(text, card_name='Witness', source_is_permanent=False,
                                                     bargain_available=available)
                self.assertNotEqual('linked-bargain-additional-target-v1', name)
        program = compiled(ONLY)
        other = FixedBargainSpec('front:bargain:2')
        self.assertIsNone(option(program, True, declared_cast_costs=other.declaration(True).to_dict()))
        self.assertIsNone(option(program, True, bargain_spec=other.to_dict(),
                                 declared_cast_costs=other.declaration(True).to_dict()))
        self.assertIsNone(option(program, True, effects=[]))

    def test_missing_capability_or_detached_instruction_cannot_quote(self):
        original = compiled(BOTH)
        for missing in (BARGAIN_TARGET_CAPABILITY, 'casting.additional_cost.bargain',
                        'target.revalidate_resolution'):
            damaged = deepcopy(original)
            damaged.capability_dependencies = tuple(
                value for value in original.capability_dependencies if value != missing)
            self.assertIsNone(option(damaged, False))
            self.assertIsNone(option(damaged, True))
        original.effects = original.effects[:-1]
        self.assertIsNone(option(original, False))

    def test_commit_rejects_changed_counts_roles_and_payment(self):
        program = compiled(BOTH)
        paid = option(program, True)
        declined = option(program, False)
        validate_multikicker_target_commit(program, paid, ('a', 'b'))
        validate_multikicker_target_commit(program, declined, ('a',))
        for offered, refs in ((paid, ()), (paid, ('a',)), (paid, ('a', 'a')),
                              (declined, ('a', 'b')), (declined, ())):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                validate_multikicker_target_commit(program, offered, refs)
        for stale in (declined['target_schema'], None, {'groups': []}):
            self.assertIsNone(option(program, True, target_schema=stale))
        mutated = deepcopy(paid)
        mutated['target_schema']['groups'][0]['min'] = True
        with self.assertRaises(ValueError):
            validate_multikicker_target_commit(program, mutated, ('a', 'b'))
        with self.assertRaises(ValueError):
            validate_multikicker_target_commit(program, {**paid, 'declared_cast_costs':
                                                declined['declared_cast_costs']}, ('a', 'b'))
        self.assertEqual(paid, option(program, True))

    def test_declined_option_has_no_target_override_or_suppressed_group(self):
        program = compiled(ONLY)
        declined, paid = option(program, False), option(program, True)
        self.assertIsNone(program.target_schema)
        self.assertNotIn('target_schema', declined)
        self.assertEqual(['target_1'], [r['id'] for r in paid['target_schema']['groups']])
        self.assertIsNone(option(program, False, target_schema=paid['target_schema']))
        validate_multikicker_target_commit(program, declined, ())
        validate_multikicker_target_commit(program, paid, ('creature',))
        with self.assertRaises(ValueError):
            validate_multikicker_target_commit(program, declined, ('creature',))
        with self.assertRaises(ValueError):
            validate_multikicker_target_commit(program, paid, ())
        hidden = deepcopy(paid)
        del hidden['target_schema']
        with self.assertRaises(ValueError):
            validate_multikicker_target_commit(program, hidden, ('creature',))

    def test_malformed_wrapper_cannot_hide_group_on_decline(self):
        for mutation in ('position', 'unknown', 'count', 'identity', 'result', 'otherwise', 'mechanics'):
            program = compiled(BOTH)
            wrapper = program.effects[-1]
            if mutation == 'position':
                wrapper['effects'][0]['card'] = '$target.0'
            elif mutation == 'unknown':
                wrapper['target_binding']['groups'][1]['schema']['zone'] = 'library'
            elif mutation == 'count':
                wrapper['target_binding']['groups'][1]['schema']['count'] = True
            elif mutation == 'identity':
                wrapper['condition']['instance_id'] = 'front:bargain:2'
            elif mutation == 'result':
                wrapper['effects'][0]['power'] = True
            elif mutation == 'otherwise':
                wrapper['otherwise_effects'] = deepcopy(wrapper['effects'])
            else:
                wrapper['mechanic_ids'] = []
            with self.subTest(mutation=mutation):
                self.assertIsNone(option(program, False))
                self.assertIsNone(option(program, True))


class BargainTargetSelectionTests(bargain_fixture.BargainFixture, unittest.TestCase):
    def test_public_option_and_live_target_validation_use_same_schema(self):
        session = self.session(702166530)
        source = self.add(session.engine, 'Ice Out', zone='hand')
        target = self.add(session.engine, 'Grizzly Bears', seat='C')
        price = self.add(session.engine, 'Darksteel Relic')
        self.ready(session, {'C': 1, 'U': 2})
        program = compiled(ONLY)
        options = tuple(CastCostOption.from_dict(option(program, chosen)) for chosen in (False, True))
        payload, available = _cast_offer_payload(session.engine, 'A', source, session.engine.card_record(source),
                                                 None, options, program, None)
        self.assertEqual(options, available)
        plain, paid = payload['cost_options']
        self.assertNotIn('target_schema', plain)
        self.assertNotIn('declared_cast_costs', paid)
        self.assertNotIn('bargain_spec', paid)
        self.assertNotIn('target_schema', payload)
        self.assertIn(target.ref, paid['target_schema']['groups'][0]['legal_refs'])

        def validate(chosen, refs):
            schema = options[int(chosen)].to_dict().get('target_schema')
            return session.engine._validate_semantic_targets(
                'A', program, refs, source_ref=source.ref, target_schema=schema,
                announcing_targets=True, record_optimization=False)

        before = authoritative_state_hash(session.state)
        self.assertEqual(([], {}), validate(False, []))
        self.assertEqual(([target.ref], {'target_1': [target.ref]}), validate(True, [target.ref]))
        for chosen, refs in ((False, [target.ref]), (True, []), (True, [price.ref]),
                             (True, [target.ref, target.ref]), (True, [{'group': 'target_0', 'ref': target.ref}])):
            with self.subTest(chosen=chosen, refs=refs), self.assertRaises(GameRuleError):
                validate(chosen, refs)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual('battlefield', session.state.cards[price.object_id].zone)

    def test_admitted_same_target_spell_never_waives_unconditional_target(self):
        # Regression control for the existing same-target v12 family.
        for chosen in (True, False):
            with self.subTest(chosen=chosen):
                s = self.session(702166532 + chosen)
                source = self.add(s.engine, 'Candy Grapple', zone='hand')
                price = self.add(s.engine, 'Fervor')
                target = self.add(s.engine, 'Gigantosaurus', seat='D')
                self.assert_closed(s, source)
                self.ready(s, {'C': 1, 'B': 1})
                action, offer = self.bargain_action(s, source, chosen=chosen)
                before = authoritative_state_hash(s.state)
                for refs in ([], [price.ref], [target.ref, target.ref]):
                    command = {'action_id': action['id'], 'cost_option': offer['id'],
                               'pay': 'auto', 'targets': refs}
                    if chosen:
                        command['sacrifice_cards'] = [price.ref]
                    self.assertFalse(s.act('pilot:A', command).ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
                    self.assertEqual('battlefield', s.state.cards[price.object_id].zone)
                self.cast_bargain(s, source, price, [target.ref], chosen=chosen)
                self.private(s)
                views = {p: s.packet('pilot:' + p, full=True)['view'] for p in 'ABCD'}
                s = self.replay(s, load=True)
                self.assertEqual(views, {p: s.packet('pilot:' + p, full=True)['view'] for p in 'ABCD'})
                self.settle(s)
                self.assertEqual(5 if chosen else 7, s.engine._numeric_stat(target.object_id, 'power'))
                self.assertEqual('graveyard' if chosen else 'battlefield', s.state.cards[price.object_id].zone)
                self.replay(s, load=True)

    def test_resolution_selects_only_paid_current_role(self):
        session = self.session(702166531)
        source = self.add(session.engine, 'Ice Out', zone='hand')
        first = self.add(session.engine, 'Grizzly Bears', seat='B')
        second = self.add(session.engine, 'Grizzly Bears', seat='C')
        program = compiled(BOTH)
        query = SimpleNamespace(seats=tuple('ABCD'), active_seats=tuple('ABCD'))
        context = SimpleNamespace(actor='A', stack_controller='A', query=query)
        for chosen, targets, count in ((True, [first.ref, second.ref], 1),
                                       (True, [first.ref, None], 0), (False, [first.ref], 0)):
            with self.subTest(chosen=chosen, targets=targets):
                item = SimpleNamespace(controller='A', kind='spell', ref='S1', card_object_id=source.object_id,
                    source_object_id=source.object_id, targets=targets, modes=[], x_value=None,
                    context={'declared_cast_costs': FixedBargainSpec().declaration(chosen).to_dict()})
                bound = resolve_semantic_value(session.engine, program.effects[-1], item)
                result = prepare_declared_cost_condition(bound, context)
                self.assertEqual(count, len(result.auto_continue.prepend_effects))
                if count:
                    self.assertEqual(second.ref, result.auto_continue.prepend_effects[0]['card'])
                bound['cast_fact'] = FixedBargainSpec('other').declaration(True).to_dict()
                with self.assertRaises(SemanticChoiceError):
                    prepare_declared_cost_condition(bound, context)
