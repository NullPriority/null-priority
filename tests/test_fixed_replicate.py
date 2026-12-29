from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

"""Pinned CR 702.56: repeated additional payments and one copy trigger."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT
from quorune.carddb import CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.replicate_model import FixedManaReplicateSpec, REPLICATE_CAPABILITY
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.util import mana_cost_to_vector
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
import test_spree_mode_costs as actions
import test_fixed_stack_spell_copy as copy_actions
import test_self_public_zone_casting as zone_actions
from native_database_fixture import native_database_teardown, finish_bound_native_database


FIXTURE = ROOT / 'tests/fixtures/fixed-replicate-cards.json'


class FixedReplicateModelCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def record(self, cost='Replicate {1}{U}', body='Draw a card.', **changes):
        return replace(CardRecord(oracle_id='fixture:replicate-boundary', name='Replicate Witness',
            mana_cost='{1}{U}', mana_value=2, type_line='Sorcery', oracle_text=cost + '\n' + body,
            power=None, toughness=None, loyalty=None, defense=None, colors=('U',), color_identity=('U',),
            keywords=('Replicate',), produced_mana=(), layout='normal', released_at=None,
            legalities={'commander': 'legal'}, faces=(), raw={}), **changes)

    def compile(self, record=None, registry=None):
        return compile_oracle_card(record or self.record(), capability_registry=registry or self.registry,
            capability_profile='commander_review')

    def test_replicate_spec_is_immutable_and_payment_count_is_instance_correlated(self):
        vector = mana_cost_to_vector('{1}{U}')[0]
        spec = FixedManaReplicateSpec('front:replicate:line:1', vector)
        vector['U'] = 99
        self.assertEqual(1, spec.requirements['U'])
        self.assertEqual(spec, FixedManaReplicateSpec.from_dict(spec.to_dict()))
        self.assertEqual(3, spec.payment_fact(3)['count'])
        for change in ({'schema_version': True}, {'extra': 1}, {'requirements': {'U': 1}},
                {'requirements': mana_cost_to_vector('{0}')[0]},
                {'requirements': {**dict(spec.requirements), 'U': True}}):
            with self.assertRaises(ValueError):
                FixedManaReplicateSpec.from_dict({**spec.to_dict(), **change})
        for count in (0, -1, True, 1.5, '2'):
            with self.assertRaises(ValueError):
                spec.payment_fact(count)

    def test_replicate_source_span_and_paired_dependency_boundary(self):
        from quorune.semantic_runtime.replicate import FixedManaReplicateHandler
        ir = self.compile()
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual('Replicate {1}{U}', node.text)
        self.assertEqual((0, len(node.text)), (node.span.start, node.span.end))
        self.assertIn(REPLICATE_CAPABILITY, node.capability_dependencies)
        handler = FixedManaReplicateHandler()
        self.assertEqual(1, handler.validate(node.handlers[0]).requirements['U'])
        for field, value in [('schema_version', True), ('requires_complete_card_program', False), ('extra', 1)]:
            with self.assertRaises(SemanticNodeError):
                handler.validate({**node.handlers[0], field: value})
        for cost in ('Replicate {X}', 'Replicate {U/R}', 'Replicate {0}', 'Replicate—Pay {E}{E}{E}.',
                'Replicate {1}\nReplicate {U}'):
            self.assertNotEqual('exact', self.compile(self.record(cost=cost)).status)
        self.assertNotEqual('exact', self.compile(self.record(body='Invent an unrepresented sibling.')).status)
        self.assertNotEqual('exact', self.compile(self.record(type_line='Creature — Wizard', power='1', toughness='1')).status)
        value = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        for cap in (REPLICATE_CAPABILITY, 'target.revalidate_resolution', 'trigger.placement.apnap'):
            changed = deepcopy(value)
            next(row for row in changed['capabilities'] if row['id'] == cap).update(status='blocked', blockers=['Replicate dependency withdrawn'])
            self.assertNotEqual('exact', self.compile(registry=CapabilityRegistry(changed)).status)

    def test_replicate_producer_omission_is_detected_by_independent_positive_contract(self):
        with mock.patch('quorune.compiler.replicate_nodes.printed_replicate_spec', return_value=None):
            with self.assertRaises(AssertionError):
                self.test_replicate_source_span_and_paired_dependency_boundary()


class FixedReplicateRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    replay = actions.SpreeModeCostRuntimeTests.replay
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed
    reject = actions.SpreeModeCostRuntimeTests.reject
    cast = zone_actions.SelfPublicZoneRuntimeTests.cast
    resolve_top = copy_actions.FixedStackSpellCopyRuntimeTests.resolve_top

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'replicate.sqlite3'
        fixtures = ROOT / 'tests' / 'fixtures'
        support = json.loads((fixtures / 'shared-card-records.json').read_bytes())['cards']
        responses = path.with_name('aura-responses.json')
        responses.write_text(json.dumps({
            'schema_version': 1, 'source': 'Shared mana and stack responses for Replicate',
            'cards': [support[name] for name in ('Plains', 'Swamp', 'Island', 'Stifle')], 'rulings': [],
        }), encoding='utf-8')
        build_fixture_database([fixtures / 'bound-effect-program-cards.json', FIXTURE, responses], path)
        finish_bound_native_database(cls, path, deck_name='Replicate witness')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def replicated_cast(self, session, source, count, targets=(), *, cost_base=None, **payment):
        for _ in range(16):
            if session.state.priority_player == 'A':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        current = session.state.cards[source.object_id]
        offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if row['id'] == 'cast:' + current.ref)
        option = next(row['id'] for row in offered['cost_options'] if '+replicate:' in row['id']
            and (cost_base is None or row['id'].startswith(cost_base + '+replicate:')))
        result = session.act('pilot:A', {'action_id': offered['id'], 'cost_option': option,
            'replicate_count': count, 'targets': list(targets), 'pay': 'auto', **payment})
        self.assertTrue(result.ok, result.summary)

    def test_actual_pyromatics_pays_repeated_total_cost_and_retargets_independent_copies(self):
        session = self.session(70256001)
        engine = session.engine
        source = self.add(engine, 'Pyromatics', zone='hand', ref='replicate-pyromatics')
        self.add(engine, 'Sphere of Resistance', ref='replicate-increase')
        self.add(engine, 'Ruby Medallion', ref='replicate-reduction')
        private = self.add(engine, 'Generic Bound Growth', seat='C', zone='hand', ref='replicate-private')
        self.assert_closed(session, source)
        self.prepare(session, mana={'C': 3, 'R': 3})
        before = {seat: engine.state.players[seat].life for seat in 'BCD'}
        self.checkpoint(session)
        self.assertNotIn(private.ref, json.dumps(session.packet('pilot:B', full=True)))
        self.reject(session, 'cast:' + source.ref, 'D', replicate_count=2, targets=['D'], pay='auto')
        offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if row['id'] == 'cast:' + source.ref)
        paid_option = next(row['id'] for row in offered['cost_options'] if '+replicate:' in row['id'])
        self.reject(session, 'cast:' + source.ref, cost_option=paid_option, replicate_count=2,
            targets=['D'], pay='manual', payment={})
        self.replicated_cast(session, source, 2, ['D'])
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.assertEqual(2, len(session.state.stack))
        pending = self.resolve(session)
        self.assertEqual('semantic.storm', pending.kind)
        self.reject(session, 'choose', 'B', copy_targets=[['B'], ['C']])
        self.reject(session, 'choose', copy_targets=[['B']])
        result = session.act('pilot:A', {'action_id': 'choose', 'copy_targets': [['B'], ['C']]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, sum(item.kind == 'spell_copy' for item in session.state.stack))
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual({seat: value - 1 for seat, value in before.items()},
            {seat: session.state.players[seat].life for seat in 'BCD'})
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertFalse(session.state.stack)
        self.replay(session)

    def test_countered_original_retains_paid_copy_trigger_without_recursive_casts(self):
        session = self.session(70256002)
        engine = session.engine
        source = self.add(engine, 'Pyromatics', zone='hand', ref='replicate-countered-original')
        counter = self.add(engine, 'Counterspell', seat='B', zone='hand', ref='replicate-original-counter')
        self.assert_closed(session, source)
        engine.state.players['B'].mana_pool['U'] = 2
        self.prepare(session, mana={'C': 3, 'R': 3})
        before = {seat: engine.state.players[seat].life for seat in 'BCD'}
        self.checkpoint(session)
        self.replicated_cast(session, source, 2, ['D'])
        original = next(item for item in session.state.stack if item.kind == 'spell')
        self.cast(session, 'B', counter, [original.ref])
        session = self.replay(session, load=True)
        pending = self.resolve(session)
        self.assertEqual('semantic.storm', pending.kind)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual(1, len(session.state.stack))
        result = session.act('pilot:A', {'action_id': 'choose', 'copy_targets': [['B'], ['C']]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, len(session.state.stack))
        self.assertTrue(all(item.kind == 'spell_copy' for item in session.state.stack))
        self.resolve(session)
        self.assertEqual(before['B'] - 1, session.state.players['B'].life)
        self.assertEqual(before['C'] - 1, session.state.players['C'].life)
        self.assertEqual(before['D'], session.state.players['D'].life)
        self.assertEqual(2, len(session.engine._current_turn_history('spell_cast')))
        self.assertFalse(session.state.stack)
        self.replay(session)

    def test_free_base_retains_optional_replicate_cost_and_zero_creates_no_trigger(self):
        from quorune.impulse_access import grant_temporary_cast_permission
        from quorune.impulse_access_model import TemporaryCastPermissionGrant, ImpulseAccessDuration
        for count in (0, 2):
            with self.subTest(count=count):
                session = self.session(70256003 + count)
                engine = session.engine
                source = self.add(engine, 'Train of Thought', zone='hand', ref='replicate-free-draw')
                self.assert_closed(session, source)
                grant_temporary_cast_permission(engine, card=source,
                    grant=TemporaryCastPermissionGrant(player='A', duration=ImpulseAccessDuration.END_OF_TURN,
                        not_before_turn_sequence=None, without_mana_cost=True, source='replicate-free-base-contract'),
                    reason='Free base retains independently optional additional Replicate payments')
                self.prepare(session, mana={'C': count, 'U': count})
                drawn = [session.state.cards[oid].ref for oid in session.state.players['A'].zones['library'][-(count + 1):]]
                hand_before = len(session.state.players['A'].zones['hand'])
                self.checkpoint(session)
                if count:
                    for invalid in (-1, True, '2', 1.5):
                        self.reject(session, 'cast:' + source.ref, replicate_count=invalid, pay='auto')
                    self.reject(session, 'cast:' + source.ref, replicate_count=1, cost_option='without_mana_cost', pay='auto')
                    self.replicated_cast(session, source, count, cost_base='without_mana_cost')
                else:
                    result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'cast:' + source.ref,
                        'cost_option': 'without_mana_cost', 'replicate_count': 0, 'pay': 'auto'})
                    self.assertEqual(1, len(session.state.stack))
                self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
                session = self.replay(session, load=True)
                self.resolve(session)
                self.assertEqual(hand_before + count, len(session.state.players['A'].zones['hand']))
                hand_refs = {session.state.cards[oid].ref for oid in session.state.players['A'].zones['hand']}
                self.assertTrue(set(drawn).issubset(hand_refs))
                for seat in 'BCD':
                    packet = json.dumps(session.packet('pilot:' + seat, full=True))
                    for ref in drawn:
                        self.assertNotIn(ref, packet)
                self.assertFalse(session.state.stack)
                self.replay(session)

    def test_replicate_copies_revalidate_departed_targets_and_reject_illegal_new_targets(self):
        session = self.session(70256006)
        engine = session.engine
        source = self.add(engine, 'Gigadrowse', zone='hand', ref='replicate-tap')
        first = self.add(engine, 'Generic Bound Body', seat='B', ref='replicate-stale-target')
        second = self.add(engine, 'Generic Bound Body', seat='C', ref='replicate-live-target')
        bounce = self.add(engine, 'Unsummon', seat='B', zone='hand', ref='replicate-stale-bounce')
        self.assert_closed(session, source)
        engine.state.players['B'].mana_pool['U'] = 1
        scenario.prepare_checkpoint(self, session, mana={'U': 3})
        self.replicated_cast(session, source, 2, [first.ref])
        pending = self.resolve(session)
        self.assertEqual('semantic.storm', pending.kind)
        self.reject(session, 'choose', copy_targets=[['D'], [second.ref]])
        result = session.act('pilot:A', {'action_id': 'choose', 'copy_targets': [[first.ref], [second.ref]]})
        self.assertTrue(result.ok, result.summary)
        self.cast(session, 'B', bounce, [first.ref])
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[first.object_id].zone)
        self.assertTrue(session.state.cards[second.object_id].tapped)
        self.assertFalse(session.state.cards[first.object_id].tapped)
        self.assertFalse(session.state.stack)
        self.replay(session)

    def test_original_replicate_cards_require_complete_normal_admission(self):
        expected = {'Lose Focus', 'Super Combo', 'Train of Thought', 'Pyromatics', 'Gigadrowse',
            'Leap of Flame', 'Vacuumelt', 'Shattering Spree','Consign to Memory','Thunderheads',
            'Exterminate!', 'Hatchery Sliver', 'Changing Loyalty'}
        # Psionic Ritual has trusted capability declarations in shard-02, so an empty
        # SemanticRegistry binds it capability_closed, while register_generated_programs
        # keeps spell:front provisional until a closed effect proof recognizes p2_b3_41.
        capability_only_promoted = {'Psionic Ritual'}
        rows = [r for r in json.loads(FIXTURE.read_text(encoding='utf-8'))['cards']
            if 'Replicate' in r.get('keywords', ())]
        self.assertEqual(19, len(rows))
        for row in rows:
            with self.subTest(name=row['name']):
                record = self.db.by_oracle_id(row['oracle_id'])
                program = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile='commander_review')
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                if row['name'] in capability_only_promoted:
                    self.assertTrue(binding['strict_capability_ready'], binding)
                    session = self.session(70256007)
                    source = self.add(session.engine, row['name'], zone='hand', ref='replicate-original-table')
                    session_prog = compile_best_available_card_program(self.db, record,
                        semantic_registry=session.engine.semantics, capability_registry=self.registry,
                        capability_profile='commander_review')
                    session_binding = bind_card_program_runtime(session_prog, capability_registry=self.registry,
                        profile='commander_review')
                    self.assertFalse(session_binding['strict_capability_ready'], session_binding)
                    self.assertIn('trust_basis:unresolved', session_binding['blockers'])
                    continue
                self.assertEqual(row['name'] in expected, binding['strict_capability_ready'], binding)
                if row['name'] in expected:
                    session = self.session(70256007)
                    source = self.add(session.engine, row['name'], zone='hand', ref='replicate-original-table')
                    self.assert_closed(session, source)

    def _replicated_aura_scene(self, seed, count):
        session = self.session(seed)
        engine = session.engine
        source = self.add(engine, 'Changing Loyalty', zone='hand', ref='cl-aura')
        first = self.add(engine, 'Generic Bound Body', seat='B', ref='cl-target-1')
        second = self.add(engine, 'Generic Bound Body', seat='C', ref='cl-target-2')
        private = self.add(engine, 'Generic Bound Growth', seat='D', zone='hand', ref='cl-private')
        self.add(engine, 'Plains', ref='cl-white')
        for i in range(1 + 2 * count):
            self.add(engine, 'Swamp', ref=f'cl-black-{i}')
        return session, source, first, second, private

    def _finish_replicated_aura(self, session, private):
        self.assertFalse(session.state.stack)
        for seat in 'ABC':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + seat, full=True)))
        self.replay(session, load=True)

    def test_changing_loyalty_binds_flash_replicate_enchant_and_attached_death_return(self):
        record = self.db.lookup('Changing Loyalty', fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile': 'commander_review'}
        ir = compile_oracle_card(record, **options)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        face, = ir.faces
        self.assertEqual({1, 2, 3, 4}, {node.span.line for node in face.nodes})
        replicate, = (node for node in face.nodes if REPLICATE_CAPABILITY in node.capability_dependencies)
        self.assertEqual(2, replicate.span.line)
        spec = FixedManaReplicateSpec.from_dict(replicate.handlers[0]['replicate'])
        self.assertEqual(2, spec.requirements['GENERIC'])
        self.assertTrue(spec.aura_spell)
        self.assertEqual(set(spec.required_capabilities), set(replicate.capability_dependencies))
        with self.assertRaises(ValueError):
            FixedManaReplicateSpec.from_dict({**spec.to_dict(), "aura_spell": 1})
        death, = (node for node in face.nodes if node.event == 'creature.dies')
        self.assertIsNone(death.target_schema)
        self.assertEqual({'field': 'attachments', 'op': 'contains_any', 'value': ['$source.ref']},
                         death.event_condition)
        self.assertIn('attachment.reference.current_or_lki', death.capability_dependencies)
        self.assertIn('zone.return.fixed_event_battlefield', death.capability_dependencies)
        result, = death.effects
        self.assertEqual(('$context.card', '$controller', '$context.card_zone_change_counter'),
                         (result['card'], result['controller'], result['expected_zone_change_counter']))
        self.assertFalse(result['tapped'])
        invalid = replace(record, oracle_text=record.oracle_text.replace('Replicate {2}', 'Replicate {X}'))
        self.assertNotEqual('exact', compile_oracle_card(invalid, **options).status)

    def test_aura_copy_binding_requires_the_extension_even_with_recomputed_closure(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replicate_model import AURA_REPLICATE_CAPABILITY, REPLICATE_HANDLER
        from test_controller_creature_keyword_absence import register_card

        report, registry = register_card(self.db, self.registry, "Changing Loyalty")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (p for p in registry.programs_for_oracle(report["oracle_id"])
                    if any(h["handler_id"] == REPLICATE_HANDLER for h in p.handlers))
        options = {"capability_registry": self.registry, "profile": "commander_review"}
        original = bind_semantic_program_runtime(program, **options)
        self.assertTrue(original["strict"], original)
        for removed in (REPLICATE_CAPABILITY, AURA_REPLICATE_CAPABILITY, "trigger.placement.apnap"):
            with self.subTest(removed=removed):
                self.assertIn(removed, original["required_registered_capabilities"])
                remaining = tuple(d for d in program.capability_dependencies if d != removed)
                closure = self.registry.closure(remaining, profile="commander_review")
                self.assertTrue(closure.trusted)
                changed = replace(program, capability_dependencies=remaining, capability_closure=closure.to_dict())
                rejected = bind_semantic_program_runtime(changed, **options)
                self.assertFalse(rejected["strict"], rejected)
                self.assertIn("capability:undeclared_runtime_dependency:" + removed, rejected["blockers"])

    def test_actual_changing_loyalty_replicates_aura_token_copies_and_retargets(self):
        session, source, first, second, private = self._replicated_aura_scene(70256009, 1)
        ordinary = self.add(session.engine, 'Generic Bound Body', zone='hand', ref='cl-no-flash')
        removals = []
        for seat in ('B', 'C'):
            removals.append(self.add(session.engine, 'Murder', seat=seat, zone='hand', ref=f'cl-kill-{seat}'))
            for i in range(3):
                self.add(session.engine, 'Swamp', seat=seat, ref=f'cl-kill-land-{seat}-{i}')
        scenario.prepare_checkpoint(self, session, source, actor='A', active='B')
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertNotIn('cast:' + ordinary.ref, {row['id'] for row in actions})
        self.reject(session, 'cast:' + ordinary.ref, pay='auto')
        offered = next(row for row in actions if row['id'] == 'cast:' + source.ref)
        paid = next(row['id'] for row in offered['cost_options'] if '+replicate:' in row['id'])
        for option in ({}, {'cost_option': paid}):
            self.reject(session, 'cast:' + source.ref, replicate_count=2, targets=[first.ref], pay='auto', **option)
            self.reject(session, 'cast:' + source.ref, replicate_count=1, targets=['D'], pay='auto', **option)
        self.replicated_cast(session, source, 1, [first.ref])
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.assertEqual(4, sum(session.state.cards[oid].tapped
                                for oid in session.state.players['A'].zones['battlefield']))
        self.assertEqual(2, len(session.state.stack))
        original, trigger = session.state.stack
        self.assertEqual([first.ref], original.targets)
        self.assertEqual('builtin:replicate', trigger.semantic_key)
        self.assertTrue(trigger.context['copy_template'].get('copy_permanent_spell'))
        pending = self.resolve(session)
        self.assertEqual('semantic.storm', pending.kind)
        for seat in 'BCD':
            self.assertIsNone(session.packet('pilot:' + seat, full=True)['decision'])
        self.reject(session, 'choose', 'B', copy_targets=[[second.ref]])
        self.reject(session, 'choose', copy_targets=[['D']])
        result = session.act('pilot:A', {'action_id': 'choose', 'copy_targets': [[second.ref]]})
        self.assertTrue(result.ok, result.summary)
        original, copied = session.state.stack
        self.assertEqual(('spell', 'spell_copy'), (original.kind, copied.kind))
        self.assertEqual(([first.ref], [second.ref]), (original.targets, copied.targets))
        self.assertFalse(session.state.cards[copied.card_object_id].is_token)
        self.assertEqual(1, len(session.engine._current_turn_history('spell_cast')))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        orig_card = session.state.cards[source.object_id]
        self.assertEqual('battlefield', orig_card.zone)
        self.assertFalse(orig_card.is_token)
        self.assertEqual(first.object_id, orig_card.attached_to)
        tokens = [card for card in session.state.cards.values()
            if card.is_token and card.zone == 'battlefield' and card.printed_name == 'Changing Loyalty']
        self.assertEqual(1, len(tokens))
        self.assertEqual(second.object_id, tokens[0].attached_to)
        self.assertEqual(copied.card_object_id, tokens[0].object_id)
        self.assertFalse(session.state.stack)
        self.assertEqual(1, len(session.engine._current_turn_history('spell_cast')))

        # The first Aura has already left play when the token's own trigger is needed.
        for removal, body, aura in zip(removals, (first, second), (orig_card, tokens[0]), strict=True):
            before = session.state.cards[body.object_id].zone_change_counter
            self.cast(session, body.owner, removal, [body.ref])
            self.resolve_top(session)
            self.assertEqual('graveyard', session.state.cards[body.object_id].zone)
            self.assertEqual('outside' if aura.is_token else 'graveyard', session.state.cards[aura.object_id].zone)
            death, = session.state.stack
            self.assertEqual(('triggered_ability', 'A', aura.object_id),
                             (death.kind, death.controller, death.source_object_id))
            self.assertEqual((body.ref, before + 1), (death.context['card'], death.context['card_zone_change_counter']))
            self.assertFalse(death.targets)
            session = self.replay(session, load=True)
            self.assertIsNone(self.resolve(session))
            returned = session.state.cards[body.object_id]
            self.assertEqual(('battlefield', body.owner, 'A', before + 2),
                             (returned.zone, returned.owner, returned.controller, returned.zone_change_counter))
            self.assertFalse(returned.tapped)
            self.assertFalse(returned.attachments)
        self.assertEqual(3, len(session.engine._current_turn_history('spell_cast')))
        self._finish_replicated_aura(session, private)

    def test_changing_loyalty_countering_replicate_leaves_only_the_original_aura(self):
        session, source, first, second, private = self._replicated_aura_scene(70256010, 1)
        stifle = self.add(session.engine, 'Stifle', seat='B', zone='hand')
        self.add(session.engine, 'Island', seat='B')
        scenario.prepare_checkpoint(self, session, source, stifle)
        self.replicated_cast(session, source, 1, [first.ref])
        original, trigger = session.state.stack
        self.cast(session, 'B', stifle, [trigger.ref])
        self.resolve_top(session)
        self.assertEqual([original.ref], [item.ref for item in session.state.stack])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(first.object_id, session.state.cards[source.object_id].attached_to)
        self.assertFalse(session.state.cards[second.object_id].attachments)
        self.assertFalse(any(card.is_token for card in session.state.cards.values() if card.zone == 'battlefield'))
        self.assertEqual(2, len(session.engine._current_turn_history('spell_cast')))
        self._finish_replicated_aura(session, private)

    def test_changing_loyalty_countered_original_still_copies_and_each_copy_is_counterable(self):
        session, source, first, second, private = self._replicated_aura_scene(70256011, 2)
        counters = []
        for seat in ('B', 'C'):
            counters.append(self.add(session.engine, 'Counterspell', seat=seat, zone='hand', ref=f'cl-counter-{seat}'))
            for i in range(2):
                self.add(session.engine, 'Island', seat=seat, ref=f'cl-blue-{seat}-{i}')
        scenario.prepare_checkpoint(self, session, source)
        self.replicated_cast(session, source, 2, [first.ref])
        original, trigger = session.state.stack
        self.cast(session, 'B', counters[0], [original.ref])
        self.resolve_top(session)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual([trigger.ref], [item.ref for item in session.state.stack])
        session = self.replay(session, load=True)
        self.assertEqual('semantic.storm', self.resolve(session).kind)
        self.reject(session, 'choose', copy_targets=[[first.ref]])
        scenario.accepted_action(self, session.act, 'pilot:A', {
            'action_id': 'choose', 'copy_targets': [[first.ref], [second.ref]],
        })
        lower, upper = session.state.stack
        self.assertEqual(['spell_copy', 'spell_copy'], [lower.kind, upper.kind])
        self.assertEqual(([first.ref], [second.ref]), (lower.targets, upper.targets))
        self.assertEqual(2, len(session.engine._current_turn_history('spell_cast')))
        self.cast(session, 'C', counters[1], [lower.ref])
        self.resolve_top(session)
        self.assertEqual([upper.ref], [item.ref for item in session.state.stack])
        self.assertIsNone(self.resolve(session))
        token, = (card for card in session.state.cards.values() if card.zone == 'battlefield' and card.is_token)
        self.assertEqual((upper.card_object_id, second.object_id), (token.object_id, token.attached_to))
        self.assertFalse(session.state.cards[first.object_id].attachments)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual(3, len(session.engine._current_turn_history('spell_cast')))
        self._finish_replicated_aura(session, private)

    def test_replicate_repeat_price_omission_preserves_admission_but_changes_native_payment(self):
        from quorune.rules.casting import replicate_costs as owner
        original = owner.expand_repeated_mana_costs
        changed_prices = []
        def omitted(options, schema, **kwargs):
            result = original(options, schema, **kwargs)
            if kwargs['suffix_name'] == 'replicate':
                for option in result:
                    fact = option.get('replicate_paid')
                    if fact is not None:
                        changed_prices.append((dict(option['requirements']), fact['count']))
                        for symbol, amount in schema['replicate_paid']['requirements'].items():
                            option['requirements'][symbol] -= amount * fact['count']
            return result
        result = unittest.TestResult()
        witness = type(self)('test_actual_pyromatics_pays_repeated_total_cost_and_retargets_independent_copies')
        with mock.patch.object(owner, 'expand_repeated_mana_costs', omitted):
            witness.run(result)
        self.assertFalse(result.errors)
        self.assertTrue(changed_prices)
        self.assertEqual(1, len(result.failures))
        self.assertIn("sum(session.state.players['A'].mana_pool.values())", result.failures[0][1])


class GrantedReplicateArtifactTests(unittest.TestCase):
    """A live grant, independent payments, and CR 608.3f permanent spell copies."""

    register_fixture_cards_on_add = True
    session = FixedReplicateRuntimeTests.session
    add = FixedReplicateRuntimeTests.add
    checkpoint = FixedReplicateRuntimeTests.checkpoint
    prepare = FixedReplicateRuntimeTests.prepare
    assert_closed = FixedReplicateRuntimeTests.assert_closed
    cast = FixedReplicateRuntimeTests.cast
    reject = FixedReplicateRuntimeTests.reject
    resolve = FixedReplicateRuntimeTests.resolve
    replay = FixedReplicateRuntimeTests.replay
    replicated_cast = FixedReplicateRuntimeTests.replicated_cast
    resolve_top = copy_actions.FixedStackSpellCopyRuntimeTests.resolve_top

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = cls.enterClassContext(CardDatabase(DB_PATH))
        cls.registry = load_default_capability_registry()
        leader = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Replicate", [DeckEntry(leader, 1, "commander"), DeckEntry("Plains", 99)], [leader])

    def grant(self, game, *, zone="battlefield", ref="grant", seat="A"):
        source = self.add(game.engine, "Hugh, First of Many", zone=zone, ref=ref, seat=seat)
        self.assert_closed(game, source)
        return source

    def offers(self, game, card):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"] == "cast:" + card.ref)
        return [row["id"] for row in offer.get("cost_options") or () if "+replicate:" in row["id"]]

    def copies(self, game, source):
        return [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"
                and game.engine.display_name(card.object_id) == source.printed_name]

    def _check_grant_dependencies(self, game, source):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replicate_model import ARTIFACT_REPLICATE_CAPABILITY
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        profile = "commander_review"
        direct = {ARTIFACT_REPLICATE_CAPABILITY, REPLICATE_CAPABILITY}
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(bound["strict"], bound["blockers"])
        self.assertEqual(direct, set(bound["declared_capabilities"]))
        self.assertLessEqual(direct, set(bound["required_registered_capabilities"]))
        # Both direct declarations are mandatory, even when the other one
        # still transitively reaches the missing component.
        for missing in sorted(direct):
            with self.subTest(omit_declaration=missing):
                keep = [cap for cap in program.capability_dependencies if cap != missing]
                detached = replace(program, capability_dependencies=keep,
                                   capability_closure=self.registry.closure(keep, profile=profile).to_dict())
                denied = bind_semantic_program_runtime(detached, capability_registry=self.registry, profile=profile)
                self.assertFalse(denied["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])

        # Preserve edges and all unrelated evidence. A missing registry
        # fingerprint or a stale program alone would be a vacuous negative.
        document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        evidence = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        original = self.registry.closure(direct, profile=profile)
        self.assertTrue(original.trusted, original.blockers)
        owners = direct | {"target.revalidate_resolution", "trigger.event.normalized_spell_cast",
                           "trigger.placement.apnap"}
        self.assertLessEqual(owners, set(original.reachable))
        for missing in sorted(owners):
            with self.subTest(block_authority=missing):
                changed = deepcopy(document)
                row = next(r for r in changed["capabilities"] if r["id"] == missing)
                row.update(status="blocked", blockers=["Isolated grant dependency withdrawal"])
                registry = build_verified_capability_registry(
                    changed, declaration_source=evidence, discovered_test_ids=known)
                closure = registry.closure(direct, profile=profile)
                self.assertFalse(closure.trusted)
                self.assertIn("status:" + missing + ":blocked", closure.blockers)
                self.assertNotIn("evidence_index:unverified", closure.blockers)
                ir = compile_oracle_card(self.db.by_oracle_id(source.oracle_id),
                                         capability_registry=registry, capability_profile=profile)
                self.assertNotEqual("exact", ir.status)
                # A trusted program must reject the withdrawn closure at construction.
                current = closure.to_dict()
                with self.assertRaisesRegex(ValueError, "Trusted semantics require a trusted unblocked"):
                    replace(program, capability_closure=current)
                # Bind a provisional value without installing it in the game registry.
                candidate = replace(program, trust_level="provisional", capability_closure=current)
                denied = bind_semantic_program_runtime(
                    candidate, capability_registry=registry, profile=profile)
                self.assertFalse(denied["strict"])
                self.assertEqual(current, denied["capability_closure"])
                self.assertIn("capability:closure_untrusted", denied["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", denied["blockers"])
        self.assertEqual(bound, bind_semantic_program_runtime(
            program, capability_registry=self.registry, profile=profile))

    def test_replicate_original(self):
        from quorune.replicate_model import ARTIFACT_REPLICATE_CAPABILITY, ARTIFACT_REPLICATE_TEMPLATE
        from quorune.rules.casting.replicate_costs import compiled_replicate_specs
        from quorune.semantic_runtime.replicate import ArtifactReplicateGrantHandler, FixedManaReplicateHandler
        from capability_registry_support import registry_without_caps

        record = self.db.by_oracle_id("9964f2fe-b7f4-40f5-8e71-948756d27f0a")
        self.assertEqual("Hugh, First of Many", record.name)
        self.assertEqual("Artifact spells you cast have replicate {2}{U}.", record.oracle_text.split(" (")[0])
        self.assertTrue(any("countered individually" in ruling.comment for ruling in self.db.rulings(record)))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual((ARTIFACT_REPLICATE_TEMPLATE, "battlefield", "cast.cost"),
                         (node.template_id, node.active_zone, node.event))
        self.assertEqual({REPLICATE_CAPABILITY, ARTIFACT_REPLICATE_CAPABILITY}, set(node.capability_dependencies))
        descriptor, = node.handlers
        handler = ArtifactReplicateGrantHandler()
        self.assertEqual({"scope": "artifact_spells_you_cast", "cost": "{2}{U}"}, handler.validate(descriptor).to_dict())
        with self.assertRaises(SemanticNodeError):
            FixedManaReplicateHandler().validate(descriptor)
        with self.assertRaises(SemanticNodeError):
            handler.validate({**descriptor, "grant": {**descriptor["grant"], "cost": "{U}"}})
        for cap in node.capability_dependencies:
            withdrawn = registry_without_caps(self.registry, cap)
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=withdrawn,
                                capability_profile="commander_review").status)
        for changed in ("Creature spells you cast have replicate {2}{U}.",
                        "Artifact spells your opponents cast have replicate {2}{U}.",
                        "Artifact spells you cast have replicate {X}."):
            control = replace(record, name="Grant boundary", oracle_id="fixture:grant-boundary", oracle_text=changed)
            result = compile_oracle_card(control, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotIn(ARTIFACT_REPLICATE_TEMPLATE, {n.template_id for n in result.faces[0].nodes})

        game = self.session(70256101)
        source = self.grant(game, zone="hand")
        self._check_grant_dependencies(game, source)
        artifact = self.add(game.engine, "Memnite", zone="hand")
        other = self.add(game.engine, "Grizzly Bears", zone="hand")
        foreign = self.add(game.engine, "Sol Ring", zone="hand", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 6, "W": 1, "U": 3, "B": 1, "G": 1})
        self.assertFalse(self.offers(game, source))
        self.assertFalse(self.offers(game, artifact))
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.offers(game, artifact)))
        self.assertFalse(self.offers(game, other))
        self.assertFalse(compiled_replicate_specs(game.engine, foreign, seat="B"))
        self.assertFalse(compiled_replicate_specs(game.engine, artifact, seat="A", cast_type_line="Creature"))
        self.assertEqual(1, len(compiled_replicate_specs(game.engine, other, seat="A", cast_type_line="Artifact Creature")))
        self.reject(game, "cast:" + other.ref, replicate_count=1, pay="auto")
        self.replay(game)

    def test_replicate_payments(self):
        for count in (0, 2):
            with self.subTest(count=count):
                game = self.session(70256102 + count)
                self.grant(game)
                source = self.add(game.engine, "Sol Ring", zone="hand")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 5, "U": 2})
                paid, = self.offers(game, source)
                for bad in (-1, True, "2", 1.5, 3, 0):
                    self.reject(game, "cast:" + source.ref, cost_option=paid, replicate_count=bad, pay="auto")
                self.reject(game, "cast:" + source.ref, cost_option=paid, replicate_count=2, pay="manual", payment={"C": 5})
                if count:
                    self.replicated_cast(game, source, count)
                    trigger = game.state.stack[-1]
                    self.assertEqual(("builtin:replicate", count), (trigger.semantic_key, trigger.context["copy_count"]))
                    self.assertEqual((2, 1), tuple(trigger.context["replicate_spec"]["requirements"][k]
                                                   for k in ("GENERIC", "U")))
                else:
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": "cast:" + source.ref, "replicate_count": 0, "pay": "auto"})
                    self.assertNotIn("replicate_paid", game.state.stack[0].context)
                self.assertEqual(1 + int(bool(count)), len(game.state.stack))
                self.assertEqual(6 - 3 * count, sum(game.state.players["A"].mana_pool.values()))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(count, len(self.copies(game, source)))
                self.assertEqual(1, len(game.engine._current_turn_history("spell_cast")))
                self.replay(game)

    def _check_live_grant_omission(self, expected):
        from quorune.rules.casting import replicate_costs

        read_grants = replicate_costs._artifact_grants

        def quoted(limit):
            # A fresh priority decision must exercise the real cast-cost
            # builder, even if a prior game cached its legal actions.
            game = self.session(70256105)
            gallery = self.add(game.engine, "Mirror Gallery")
            self.grant(game)
            second = self.grant(game, seat="B", ref="other-grant")
            game.engine.change_control(second.object_id, "A", reason="Second live grant")
            card = self.add(game.engine, "Memnite", zone="hand")
            observed = []

            def omit(host, candidate, seat, cast_type_line):
                grants = read_grants(host, candidate, seat, cast_type_line)
                if candidate.object_id != card.object_id:
                    return grants
                observed.append(tuple(g.instance_id for g in grants))
                return grants[:limit]

            with mock.patch.object(replicate_costs, "_artifact_grants", side_effect=omit):
                scenario.prepare_checkpoint(self, game, gallery, mana={"C": 6, "U": 3})
                offers = self.offers(game, card)
            self.assertTrue(observed)
            self.assertTrue(all(len(pair) == 2 for pair in observed), observed)
            self.assertEqual({s.rsplit("+replicate:", 1)[1] for s in expected}, set(observed[0]))
            return offers

        # Omitting one instance must leave the other exactly once. Omitting
        # both removes the paid options but leaves the ordinary cast legal.
        self.assertEqual([expected[0]], quoted(1))
        self.assertEqual([], quoted(0))

    def _check_paid_trigger_omission(self, game, action, first):
        from quorune.rules.casting import commit

        # Restore the same real pending payment prompt. Only the delivered
        # trigger batch changes; both payments must still be committed.
        branch = self.replay(game, load=True)
        build = commit.replicate_trigger_items
        observed = []

        def omit_last(host, *, spell, card, program):
            items = build(host, spell=spell, card=card, program=program)
            if len(items) != 2:
                return items
            observed.append(tuple(t.context["copy_count"] for t in items))
            return items[:1]

        with mock.patch.object(commit, "replicate_trigger_items", side_effect=omit_last):
            scenario.accepted_action(self, branch.act, "pilot:A", {
                "action_id": action, "cost_option": first, "replicate_count_1": 1,
                "replicate_count_2": 2, "pay": "auto",
            })
        self.assertTrue(observed)
        self.assertEqual({(1, 2)}, set(observed))
        spell, remaining = branch.state.stack
        facts = spell.context["replicate_paid"]["instances"]
        self.assertEqual([1, 2], [f["count"] for f in facts])
        self.assertEqual(0, sum(branch.state.players["A"].mana_pool.values()))
        self.assertEqual(facts[0], remaining.context["replicate_paid"])
        self.assertEqual(1, remaining.context["copy_count"])

    def test_replicate_independent(self):
        game = self.session(70256105)
        gallery = self.add(game.engine, "Mirror Gallery")
        self.grant(game)
        second = self.grant(game, seat="B", ref="other-grant")
        game.engine.change_control(second.object_id, "A", reason="Second live grant")
        source = self.add(game.engine, "Memnite", zone="hand")
        scenario.prepare_checkpoint(self, game, gallery, mana={"C": 6, "U": 3})
        first, other = self.offers(game, source)
        self.assertNotEqual(first, other)
        action = "cast:" + source.ref
        self._check_live_grant_omission((first, other))
        self._check_paid_trigger_omission(game, action, first)
        for wrong in ({"replicate_count": 1}, {"replicate_count_1": 1, "replicate_count_3": 1},
                      {"replicate_count_1": 1, "replicate_count_2": -1}, {"replicate_count_2": 2}):
            self.reject(game, action, cost_option=first, pay="auto", **wrong)
        # Pay the second grant alone on an independent replay branch.
        branch = self.replay(game, load=True)
        scenario.accepted_action(self, branch.act, "pilot:A", {"action_id": action, "cost_option": other,
            "replicate_count_2": 1, "pay": "auto"})
        original, trigger = branch.state.stack
        fact, = original.context["replicate_paid"]["instances"]
        self.assertEqual(fact, trigger.context["replicate_paid"])
        self.assertTrue(other.endswith("+replicate:" + fact["instance_id"]))
        self.assertEqual(6, sum(branch.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(branch))
        self.assertEqual(1, len(self.copies(branch, source)))
        self.replay(branch)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "cost_option": first,
            "replicate_count_1": 1, "replicate_count_2": 2, "pay": "auto"})
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        decision = game.state.pending_decision
        self.assertEqual("trigger.order", decision.kind)
        refs = [r["id"] for r in game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]]
        self.assertEqual(2, len(set(refs)))
        self.reject(game, "order", "B", triggers=refs)
        self.reject(game, "order", triggers=[refs[0], refs[0]])
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs[::-1]})
        spell, lower, upper = game.state.stack
        self.assertEqual(refs[::-1], [lower.ref, upper.ref])
        facts = spell.context["replicate_paid"]["instances"]
        self.assertEqual([1, 2], [f["count"] for f in facts])
        self.assertEqual(2, len({f["instance_id"] for f in facts}))
        self.assertCountEqual(facts, [t.context["replicate_paid"] for t in (lower, upper)])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, len(self.copies(game, source)))
        self.assertEqual(1, len(game.engine._current_turn_history("spell_cast")))
        self.replay(game)

    def test_replicate_departure(self):
        game = self.session(70256106)
        grant = self.grant(game)
        source = self.add(game.engine, "Memnite", zone="hand")
        next_spell = self.add(game.engine, "Sol Ring", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        counter = self.add(game.engine, "Counterspell", zone="hand", seat="B")
        game.state.players["B"].mana_pool["U"] = 3
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "U": 2})
        self.replicated_cast(game, source, 1)
        original, trigger = game.state.stack
        self.cast(game, "B", bounce, [grant.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[grant.object_id].zone)
        self.cast(game, "B", counter, [original.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual([trigger.ref], [t.ref for t in game.state.stack])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.copies(game, source)))
        self.assertFalse(self.offers(game, next_spell))
        self.assertEqual(3, len(game.engine._current_turn_history("spell_cast")))
        self.replay(game)

    def test_replicate_copy(self):
        game = self.session(70256107)
        self.grant(game)
        doubler = self.add(game.engine, "Anointed Procession")
        source = self.add(game.engine, "Memnite", zone="hand")
        counter = self.add(game.engine, "Counterspell", zone="hand", seat="B")
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, doubler, mana={"C": 4, "U": 2})
        self.replicated_cast(game, source, 2)
        self.resolve_top(game)
        original, one, two = game.state.stack
        self.assertEqual(["spell", "spell_copy", "spell_copy"], [x.kind for x in game.state.stack])
        for item in (one, two):
            copy = game.state.cards[item.card_object_id]
            self.assertTrue(copy.is_spell_copy)
            self.assertFalse(copy.is_token)
        self.cast(game, "B", counter, [one.ref])
        self.resolve_top(game)
        self.assertEqual([original.ref, two.ref], [x.ref for x in game.state.stack])
        self.assertIsNone(self.resolve(game))
        token, = self.copies(game, source)
        self.assertEqual(two.card_object_id, token.object_id)
        self.assertFalse(game.state.cards[source.object_id].is_token)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(2, len(game.engine._current_turn_history("spell_cast")))
        self.replay(game)

    def test_replicate_decisions(self):
        from quorune.impulse_access import grant_temporary_cast_permission
        from quorune.impulse_access_model import TemporaryCastPermissionGrant, ImpulseAccessDuration

        game = self.session(70256108)
        self.grant(game)
        ballista = self.add(game.engine, "Walking Ballista", seat="B", zone="exile")
        private = self.add(game.engine, "Island", seat="D", zone="hand", ref="hidden-replicate-control")
        grant_temporary_cast_permission(game.engine, card=ballista,
            grant=TemporaryCastPermissionGrant(player="A", duration=ImpulseAccessDuration.END_OF_TURN,
                not_before_turn_sequence=None, without_mana_cost=False, source="permission"),
            reason="Cast another player's artifact")
        scenario.prepare_checkpoint(self, game, ballista, mana={"C": 6, "U": 1})
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        option, = self.offers(game, ballista)
        action = "cast:" + ballista.ref
        self.reject(game, action, "B", cost_option=option, x=2, replicate_count=1, pay="auto")
        self.reject(game, action, cost_option=option, x=3, replicate_count=1, pay="auto")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "cost_option": option,
            "x": 2, "replicate_count": 1, "pay": "auto"})
        self.resolve_top(game)
        original, copy = game.state.stack
        self.assertEqual(("spell_copy", "A", 2, 2), (copy.kind, copy.controller, original.x_value, copy.x_value))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        token, = self.copies(game, ballista)
        self.assertEqual(("A", "A"), (token.owner, token.controller))
        self.assertEqual("B", game.state.cards[ballista.object_id].owner)
        for card in (token, game.state.cards[ballista.object_id]):
            self.assertEqual(2, card.counters.get("+1/+1", 0))
        self.assertEqual(1, len(game.engine._current_turn_history("spell_cast")))
        self.replay(game)
