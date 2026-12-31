from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardRecord
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown, finish_bound_native_database
from fixture_db_support import attach_fixture_db_deck, write_fixture_card_subset
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


def role_creator(text: str) -> CardRecord:
    return CardRecord(oracle_id='00000000-0000-4000-8000-000000311060', name='Generic Role Creator',
        mana_cost='{G}', mana_value=1, type_line='Sorcery', oracle_text=text,
        power=None, toughness=None, loyalty=None, defense=None, colors=('G',), color_identity=('G',),
        keywords=(), produced_mana=(), layout='normal', released_at='2026-01-01',
        legalities={'commander': 'legal'}, faces=(), raw={})


class PredefinedRoleCompilerTests(unittest.TestCase):
    def test_complete_role_definitions_keep_source_spans_and_child_authority(self):
        from quorune.compiler.role_token_nodes import role_definition_children
        from quorune.compiler.ir_model import SourceSpan
        registry = load_default_capability_registry()
        for role in ('Cursed', 'Monster', 'Royal', 'Sorcerer', 'Virtuous', 'Wicked', 'Young Hero'):
            text = 'Create a ' + role + ' Role token attached to target creature you control.'
            with self.subTest(role=role):
                definition = role_definition_children(role=role, record=role_creator(text), face_id='front',
                    node_id='n1', line=text, span=SourceSpan(0, len(text), 1), capability_registry=registry,
                    capability_profile='commander_review')
                self.assertIsNotNone(definition)
                fragments, nodes = definition
                self.assertTrue(all(n.text == text and n.span.start == 0 and n.span.end == len(text) for n in nodes))
                self.assertTrue(fragments)
                self.assertTrue(all(n.kind.startswith('granted_') for n in nodes))
                from quorune.compiler.generated_program_identity import generated_ability_id
                from quorune.semantic_runtime.ability_fragments import fragments_from_descriptors
                from quorune.ability_fragments import granted_triggered_specs
                child_keys = {'00000000-0000-4000-8000-000000311060:' + generated_ability_id(
                    kind=n.kind, face_id='front', line=1, static_declaration=bool(n.handlers), node_id=n.node_id)
                    for n in nodes}
                for node in nodes:
                    for descriptor in node.handlers:
                        raw = descriptor.get('modifier', {}).get('add_ability_fragments', [])
                        for fragment in granted_triggered_specs(raw):
                            self.assertIn(fragment.semantic_key, child_keys)
                            self.assertTrue(fragment.semantic_key.endswith(':' + fragment.ability_id))

    def test_role_definition_withdrawal_and_creator_fragment_isolation(self):
        from unittest.mock import patch
        from quorune.compiler.role_token_nodes import role_definition_children, role_creation_parts
        from quorune.compiler.ir_model import SourceSpan
        text = 'Create a Monster Role token attached to target creature you control.'
        args = dict(role='Monster', record=role_creator(text), face_id='front', node_id='n1', line=text,
            span=SourceSpan(0, len(text), 1), capability_registry=load_default_capability_registry(),
            capability_profile='commander_review')
        with patch('quorune.oracle_ir.compile_oracle_card') as compiler:
            compiler.return_value.status = 'unresolved'
            self.assertIsNone(role_definition_children(**args))
        for text in ('Create a Unknown Role token attached to target creature you control.',
            'Create a Monster Role token attached to that creature.',
            'Create two Monster Role tokens attached to target creature you control.'):
            self.assertIsNone(role_creation_parts(text))
        from quorune.compiled_ability_fragments import compiled_static_ability_fragments
        from types import SimpleNamespace
        program = SimpleNamespace(key='fixture:static:front:n1:role:1', active_zone='battlefield',
                                  provenance={'granted_only': True})
        registry = SimpleNamespace(runtime_handler_programs_for_oracle=lambda *_args, **_kwargs: (),
            programs_for_oracle=lambda *_args, **_kwargs: (program,))
        host = SimpleNamespace(semantics=registry, card_record=lambda _card: role_creator('Draw a card.'),
            semantic_program_is_current_trusted=lambda _program: self.fail('Granted-only creator child was consulted'))
        program.handlers = ({'handler_id': 'continuous.attached.fixed-characteristics.v1'},)
        card = CardInstance(object_id='role-source', ref='ROLE_SOURCE',
            oracle_id=role_creator('Draw a card.').oracle_id, printed_name='Generic Role Creator',
            owner='A', controller='A', zone='battlefield')
        self.assertEqual((), compiled_static_ability_fragments(host, card))

    def test_royal_treatment_rejects_split_targets_and_kills_order_or_attachment_mutations(self):
        from types import SimpleNamespace
        from quorune.rules.role_token_shapes import SHARED_ROYAL_TARGET_TEMPLATE, shared_royal_target_runtime_dependencies

        text = ("Target creature you control gains hexproof until end of turn. "
                "Create a Royal Role token attached to that creature.")
        registry = load_default_capability_registry()

        def compile_text(value):
            return compile_oracle_card(role_creator(value), capability_registry=registry, capability_profile='commander_review')

        ir = compile_text(text)
        self.assertEqual('exact', ir.status)
        node = next(node for node in ir.faces[0].nodes if node.template_id == SHARED_ROYAL_TARGET_TEMPLATE)
        grant, role = node.effects
        self.assertEqual(1, node.target_schema['count'])
        self.assertEqual(grant['card'], role['aura_target_ref'])
        split_targets = compile_text(text.replace('that creature', 'another target creature'))
        self.assertFalse(any(node.template_id == SHARED_ROYAL_TARGET_TEMPLATE for node in split_targets.faces[0].nodes))

        program = SimpleNamespace(provenance={'template_id': node.template_id}, effects=node.effects,
            coverage=node.mechanics, event='resolve', active_zone='stack', cost_schema=None,
            event_condition=None, handlers=(), target_schema=node.target_schema)
        self.assertIn('token.creation.predefined_role', shared_royal_target_runtime_dependencies(program))
        for effects in ((role, grant), (grant, {**role, 'aura_target_ref': '$target.1'}), (role,)):
            with self.assertRaises(ValueError):
                shared_royal_target_runtime_dependencies(SimpleNamespace(**{**vars(program), 'effects': effects}))

    def test_role_static_children_lower_through_existing_program_identity(self):
        from quorune.compiler.role_token_nodes import role_definition_children
        from quorune.compiler.ir_model import SourceSpan, OracleFaceIR, OracleCardIR
        from quorune.compiler.program_generation import _generated_programs_from_ir
        from types import SimpleNamespace
        text = 'Create a Sorcerer Role token attached to target creature you control.'
        registry = load_default_capability_registry()
        record = role_creator(text)
        fragments, nodes = role_definition_children(role='Sorcerer', record=record, face_id='front', node_id='n1',
            line=text, span=SourceSpan(0, len(text), 1), capability_registry=registry, capability_profile='commander_review')
        ir = OracleCardIR(oracle_id=record.oracle_id, card_name=record.name, schema_version=1,
            compiler_version='oracle-ir-v365', oracle_hash='0' * 64, semantic_hash='0' * 64,
            faces=(OracleFaceIR(face_id='front', face_name=record.name, oracle_text=text, nodes=nodes, residuals=()),))
        db = SimpleNamespace(rulings=lambda _card: ())
        programs = _generated_programs_from_ir(db, record, ir, trust_level='provisional',
            capability_registry=registry, capability_profile='commander_review', has_rules_derived_trust_carrier=False)
        self.assertEqual(2, len(programs))
        self.assertTrue(all(program.provenance['granted_only'] for program in programs))
        self.assertTrue(any(program.ability_id == 'static:front:n1:role:1' for program in programs))
        self.assertTrue(any(program.ability_id == 'trigger:front:n1:granted:token:2' for program in programs))


class RoleTimestampChoiceTests(unittest.TestCase):
    def test_replacement_adjusted_timestamp_choice_requires_exact_permutation(self):
        from types import SimpleNamespace
        from quorune.replacement.immutable import FrozenMap
        from quorune.semantic_choices.role_tokens import RoleTokenChoiceHandler
        from quorune.semantic_choices.model import SemanticChoiceError
        target = SimpleNamespace(logical_object_id='body@1', phased_out=False, types=('creature',))
        preview = (FrozenMap({'name': 'Monster', 'quantity': 2,
            'characteristics': {'type_line': 'Token Enchantment — Aura Role'}}),)
        query = SimpleNamespace(object=lambda *_args, **_kwargs: target, token_creation_preview=lambda: preview)
        context = SimpleNamespace(query=query, actor='A', stack_ref='S1', stack_label='Role creation')
        effect = {'op': 'create_role_token', 'name': 'Monster', 'quantity': 1, 'controller': 'A',
            'aura_target_ref': 'body', 'characteristics': {'type_line': 'Token Enchantment — Aura Role'}}
        handler = RoleTokenChoiceHandler()
        preparation = handler.prepare(effect, context)
        self.assertEqual(('role:0', 'role:1'), preparation.request.choice.legal_refs)
        continuation = SimpleNamespace(effect=preparation.continuation_effect, note='Role creation')
        completion = handler.complete(continuation, {'order': ['role:1', 'role:0']}, query)
        self.assertEqual((1, 0), tuple(completion.intents[0].effect['_role_order']))
        for response in ({'order': ['role:0']}, {'order': ['role:0', 'role:0']}, {'order': ['role:0', 'foreign']}):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, response, query)
        target.logical_object_id = 'body@2'
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {'order': ['role:0', 'role:1']}, query)

    def test_ordered_plans_assign_relative_timestamps_without_guessing(self):
        from dataclasses import dataclass
        from quorune.replacement.immutable import FrozenMap
        from quorune.role_token_creation import ordered_role_plans
        from quorune.token_creation import TokenCreationError
        @dataclass(frozen=True)
        class Plan:
            ref: str
            zone_timestamp: int = 10
            aura_target_ref: str = 'body'
            annotations: object = FrozenMap({'token_characteristics': {'type_line': 'Token Enchantment — Aura Role'}})
        first, second = Plan('first'), Plan('second')
        ordered = ordered_role_plans((first, second), (1, 0), 10)
        self.assertEqual([('first', 11), ('second', 10)], [(plan.ref, plan.zone_timestamp) for plan in ordered])
        for order in ((0,), (0, 0), (True, 0), (0, 2)):
            with self.assertRaises(TokenCreationError):
                ordered_role_plans((first, second), order, 10)


class PredefinedRoleNativeTests(unittest.TestCase):
    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Actions
    session = _Actions.session
    add = _Actions.add
    ready = _Actions.ready
    checkpoint = _Actions.checkpoint
    replay = _Actions.replay
    resolve = _Actions.resolve
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'roles.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/predefined-role-cards.json'], path)
        attach_fixture_db_deck(cls, path, 'Roles')

    tearDownClass = native_database_teardown()

    def assert_strict(self, session, source):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        program = compile_best_available_card_program(self.db, self.db.lookup(source.printed_name),
            semantic_registry=session.engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])

    def test_original_cursed_courtier_creates_attached_role_with_complete_characteristics(self):
        session = self.session(311060)
        engine = session.engine
        source = self.add(engine, 'Cursed Courtier', zone='hand')
        self.assert_strict(session, source)
        offered = self.ready(session, source, {'W': 1, 'C': 2})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.resolve(session)
        tokens = [card for card in engine.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual(1, len(tokens))
        self.assertEqual(source.object_id, tokens[0].attached_to)
        self.assertEqual((1, 1), (engine._numeric_stat(source.object_id, 'power'), engine._numeric_stat(source.object_id, 'toughness')))
        self.assertIn('Lifelink', engine._effective_card_data(source)['keywords'])
        self.replay(session, load=True)

    def test_original_royal_creation_orders_doubled_roles_before_state_based_uniqueness(self):
        from quorune.record import authoritative_state_hash
        session = self.session(311061)
        engine = session.engine
        source = self.add(engine, 'Redtooth Genealogist', zone='hand')
        body = self.add(engine, 'Generic Bound Body', ref='role-subject')
        foreign = self.add(engine, 'Generic Bound Body', seat='B', ref='role-foreign-subject')
        self.add(engine, 'Anointed Procession', ref='role-doubler')
        self.assert_strict(session, source)
        offered = self.ready(session, source, {'G': 1, 'C': 2})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertEqual('semantic.target', self.resolve(session).kind)
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:A', {'action_id': 'choose', 'targets': [foreign.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:A', {'action_id': 'choose', 'targets': [source.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act('pilot:A', {'action_id': 'choose', 'targets': [body.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        session = self.replay(session, load=True)
        for principal, order in (('pilot:B', ['role:0', 'role:1']), ('pilot:A', ['role:0', 'role:0'])):
            before = authoritative_state_hash(session.state)
            denied = session.act(principal, {'action_id': 'choose', 'order': order})
            self.assertFalse(denied.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act('pilot:A', {'action_id': 'choose', 'order': ['role:1', 'role:0']})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        engine = session.engine
        roles = [card for card in engine.state.cards.values() if card.is_token]
        self.assertEqual(2, len(roles))
        alive = [card for card in roles if card.zone == 'battlefield']
        self.assertEqual(1, len(alive))
        self.assertEqual(min(card.ref for card in roles), alive[0].ref)
        self.assertEqual(body.object_id, alive[0].attached_to)
        self.assertEqual((3, 7), (engine._numeric_stat(body.object_id, 'power'), engine._numeric_stat(body.object_id, 'toughness')))
        self.assertIn('Ward {1}', engine._effective_card_data(body)['keywords'])
        self.replay(session)

    def test_typed_role_spells_execute_monster_virtuous_and_young_hero_children(self):
        from test_source_pronoun_results import SourcePronounRuntimeTests
        for role in ('Monster', 'Virtuous', 'Young Hero'):
            with self.subTest(role=role):
                session = self.session(311070 + ('Monster', 'Virtuous', 'Young Hero').index(role))
                engine = session.engine
                body = self.add(engine, 'Generic Role Small Creature', ref='role-body')
                spell = self.add(engine, 'Generic ' + role + ' Role Spell', zone='hand')
                self.assert_strict(session, spell)
                offered = self.ready(session, spell, {'G': 1})
                self.checkpoint(session)
                accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [body.ref], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                expected = 2 if role == 'Young Hero' else 3
                self.assertEqual(expected, engine._numeric_stat(body.object_id, 'power'))
                if role == 'Monster':
                    self.assertIn('Trample', engine._effective_card_data(body)['keywords'])
                if role == 'Young Hero':
                    SourcePronounRuntimeTests.start_source_combat(self, session)
                    self.checkpoint(session)
                    accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {body.ref: 'B'}})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertEqual(1, len(engine.state.stack))
                    session = self.replay(session, load=True)
                    self.resolve(session)
                    self.assertEqual(1, session.state.cards[body.object_id].counters.get('+1/+1', 0))
                self.replay(session)

    def test_wicked_replaced_role_loses_each_opponents_life_with_lki_and_replay(self):
        session = self.session(311073)
        engine = session.engine
        body = self.add(engine, 'Generic Role Small Creature', ref='wicked-body')
        wicked = self.add(engine, 'Generic Wicked Role Spell', zone='hand')
        monster = self.add(engine, 'Generic Monster Role Spell', zone='hand')
        offered = self.ready(session, wicked, {'G': 2})
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [body.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.replay(session)
        offered = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == monster.ref)
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [body.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual(40, engine.state.players['A'].life)
        for seat in 'BCD':
            self.assertEqual(39, engine.state.players[seat].life)
        self.assertEqual(1, sum(card.is_token and card.zone == 'battlefield' for card in engine.state.cards.values()))
        self.replay(session, load=True)

    def test_sorcerer_grant_attacks_for_private_scry_and_other_controller_role_coexists(self):
        from test_source_pronoun_results import SourcePronounRuntimeTests
        session = self.session(311080)
        engine = session.engine
        body = self.add(engine, 'Generic Role Small Creature', ref='sorcerer-body')
        spell = self.add(engine, 'Generic Sorcerer Role Spell', zone='hand')
        other = self.add(engine, 'Generic Public Monster Role Spell', seat='B', zone='hand', ref='other-controller-role')
        offered = self.ready(session, spell, {'G': 1})
        engine.state.players['B'].mana_pool['G'] = 1
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [body.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.replay(session)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = 'B'
        engine._grant_priority('B')
        engine.pump()
        self.checkpoint(session)
        offered = next(a for a in session.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == other.ref)
        accepted = session.act('pilot:B', {'action_id': offered['id'], 'targets': [body.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        roles = [card for card in engine.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual({'A', 'B'}, {card.controller for card in roles})
        self.assertEqual(4, engine._numeric_stat(body.object_id, 'power'))
        self.replay(session)
        SourcePronounRuntimeTests.start_source_combat(self, session)
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {body.ref: 'C'}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(1, len(engine.state.stack))
        decision = self.resolve(session)
        self.assertEqual('semantic.choice', decision.kind)
        session = self.replay(session, load=True)
        packet = session.packet('pilot:A', full=True)
        looked = packet['decision']['ctx']['objects'][0]['id']
        for seat in 'BCD':
            self.assertNotIn(looked, str(session.packet('pilot:' + seat, full=True)))
        accepted = session.act('pilot:A', {'action_id': 'choose', 'cards': {'top': [looked], 'bottom': []}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.replay(session)

    def test_original_target_blink_prevents_role_attachment_to_new_incarnation(self):
        session = self.session(311081)
        engine = session.engine
        source = self.add(engine, 'Redtooth Genealogist', zone='hand')
        body = self.add(engine, 'Generic Role Small Creature', ref='role-blink-subject')
        blink = self.add(engine, 'Cloudshift', zone='hand')
        offered = self.ready(session, source, {'G': 1, 'C': 2, 'W': 3})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.resolve(session)
        accepted = session.act('pilot:A', {'action_id': 'choose', 'targets': [body.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(8):
            if session.pending_principals()[0] == 'pilot:A':
                break
            accepted = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(accepted.ok, accepted.summary)
        offered = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == blink.ref)
        old = body.logical_object_id
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [body.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertNotEqual(old, session.state.cards[body.object_id].logical_object_id)
        self.assertFalse(any(card.is_token for card in session.state.cards.values()))
        self.replay(session)

    def test_royal_treatment_grants_hexproof_and_creates_royal_role_on_one_legal_target(self):
        from quorune.record import authoritative_state_hash

        session = self.session(311086)
        engine = session.engine
        spell = self.add(engine, 'Royal Treatment', zone='hand', ref='treatment-spell')
        target = self.add(engine, 'Generic Role Small Creature', ref='treatment-target')
        other = self.add(engine, 'Generic Role Small Creature', ref='treatment-other')
        opponent = self.add(engine, 'Generic Role Small Creature', seat='B', ref='treatment-opponent')
        self.assert_strict(session, spell)
        offered = self.ready(session, spell, {'G': 1})
        self.checkpoint(session)
        for targets in ([opponent.ref], [target.ref, other.ref]):
            before = authoritative_state_hash(session.state)
            rejected = session.act('pilot:A', {'action_id': offered['id'], 'targets': targets, 'pay': 'auto'})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        session = self.replay(session, load=True)
        self.resolve(session)
        engine = session.engine
        roles = [card for card in session.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual(1, len(roles))
        self.assertEqual(target.object_id, roles[0].attached_to)
        target_keywords = engine._effective_card_data(session.state.cards[target.object_id])['keywords']
        self.assertIn('Hexproof', target_keywords)
        self.assertIn('Ward {1}', target_keywords)
        self.assertNotIn('Hexproof', engine._effective_card_data(session.state.cards[other.object_id])['keywords'])
        self.replay(session, load=True)

    def test_original_embereth_veteran_pays_sacrifice_and_grants_young_hero_attack(self):
        from test_source_pronoun_results import SourcePronounRuntimeTests
        session = self.session(311085)
        engine = session.engine
        veteran = self.add(engine, 'Embereth Veteran')
        body = self.add(engine, 'Generic Role Small Creature', ref='hero-body')
        self.assert_strict(session, veteran)
        offered = self.ready(session, veteran, {'C': 1})
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [body.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual('graveyard', engine.state.cards[veteran.object_id].zone)
        self.assertEqual(0, sum(engine.state.players['A'].mana_pool.values()))
        session = self.replay(session, load=True)
        self.resolve(session)
        roles = [card for card in session.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual(1, len(roles))
        self.assertEqual(body.object_id, roles[0].attached_to)
        self.replay(session)
        SourcePronounRuntimeTests.start_source_combat(self, session)
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {body.ref: 'B'}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual(1, session.state.cards[body.object_id].counters.get('+1/+1', 0))
        self.replay(session)


class IndependentWickedRoleTests(InheritedNativeFixture, unittest.TestCase):
    """Each target is revalidated separately. A Role must enter legally attached."""

    originals = (
        ("f545870d-b628-4acb-88c7-37c2d72a5a85", "Shatter the Oath", "{3}{B}{B}", 5.0,
         "Destroy target creature or enchantment.",
         "If you don't choose a second target for Shatter the Oath or that target is illegal as the spell "
         "resolves, the Wicked Role token won't be created."),
        ("27ca3201-a374-4a9d-b0ba-93b391f36844", "Eriette's Whisper", "{3}{B}", 4.0,
         "Target opponent discards two cards.",
         "If you don't choose a target creature, the Wicked Role token won't be created."),
    )
    role_text = (
        "Create a Wicked Role token attached to up to one target creature you control. (If you control "
        "another Role on it, put that one into the graveyard. Enchanted creature gets +1/+1. When this "
        "token is put into a graveyard, each opponent loses 1 life.)"
    )

    @staticmethod
    def _comments(specific):
        return (
            "A permanent can have multiple Roles attached to it if each one is controlled by a different "
            "player.",
            "Cards in the Wilds of Eldraine main set create six different Role tokens: Cursed, Monster, "
            "Royal, Sorcerer, Wicked, and Young Hero. A seventh Role token, Virtuous, is created by Ellivere "
            "of the Wild Court, the commander of the \"Virtue and Valor\" Commander Deck.",
            "Hexproof and shroud won't prevent a Role from becoming attached to a permanent if the ability "
            "creating that Role attached to that permanent doesn't target it.",
            "If a permanent has more than one Role attached to it controlled by the same player, each of "
            "those Roles except the one with the most recent timestamp is put into its owner's graveyard. "
            "This is a state-based action.",
            "If two or more Roles controlled by the same player become attached to a permanent at the same "
            "time (perhaps due to an effect such as that of Doubling Season), that player chooses which one "
            "to keep and which are put into their owners' graveyards.",
            specific,
            "In rare cases, a spell or ability might attempt to create a Role token enchanting a permanent "
            "that it can't legally enchant (because of an ability like protection from enchantments). In "
            "such cases, the Role token isn't created.",
            "Roles are colorless enchantment tokens. Each one has the Aura and Role subtypes and the enchant "
            "creature ability.",
            "Some spells and abilities that create Role tokens require targets. If each target chosen is an "
            "illegal target as that spell or ability tries to resolve, it won't resolve. The Role token "
            "won't be created.",
        )

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        formats = ("alchemy brawl commander competitivebrawl duel future gladiator historic legacy modern "
                   "oathbreaker oldschool pauper paupercommander penny pioneer predh premodern standard "
                   "standardbrawl timeless tlr vintage").split()
        excluded = {"alchemy", "future", "oldschool", "predh", "premodern", "tlr"}
        cards = [
            {"oracle_id": oid, "name": name, "mana_cost": cost, "cmc": cmc, "type_line": "Sorcery",
             "oracle_text": first + " " + cls.role_text, "layout": "normal", "released_at": "2023-09-08",
             "colors": ["B"], "color_identity": ["B"], "keywords": ["Role token"], "produced_mana": [],
             "power": None, "toughness": None, "loyalty": None, "defense": None, "faces": [],
             "legalities": {fmt: "not_legal" if fmt in excluded else "legal" for fmt in formats}}
            for oid, name, cost, cmc, first, _ in cls.originals
        ]
        rulings = [
            {"oracle_id": oid, "published_at": "2023-09-01", "source": "wotc", "comment": comment}
            for oid, *_, specific in cls.originals for comment in cls._comments(specific)
        ]
        fixture = folder / "independent-wicked-role.json"
        fixture.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }), encoding="utf-8")
        database = folder / "independent-wicked-role.sqlite3"
        build_fixture_database([
            fixture, fixtures / "bound-effect-program-cards.json", fixtures / "predefined-role-cards.json",
            write_fixture_card_subset(fixtures, folder, "any-number-sacrifice-resolution-cards.json", {"Island", "Swamp"}),
            write_fixture_card_subset(fixtures, folder, "fixed-type-aura-protection-cards.json", {"Tattoo Ward"}),
            write_fixture_card_subset(fixtures, folder, "activation-target-view-cards.json", {"Vedalken Orrery"}),
            write_fixture_card_subset(fixtures, folder, "gonti-native-cards.json", {"Veil of Summer"}),
        ], database)
        finish_bound_native_database(cls, database, deck_name="Independent Role attachments")

    def test_exact_components_keep_separate_source_spans_and_target_groups(self):
        from quorune.compiler.program_composition import is_closed_composed_spell_effect_program
        from quorune.compiler.program_generation import _closed_effect_recognizers

        for oid, name, _cost, _cmc, first, _ruling in self.originals:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oid, card.oracle_id)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                required, creation, *children = ir.faces[0].nodes
                self.assertEqual((first, self.role_text), (required.text, creation.text))
                self.assertEqual((0, len(first), len(first) + 1, len(card.oracle_text)),
                                 (required.span.start, required.span.end, creation.span.start, creation.span.end))
                self.assertEqual({"granted_static_ability", "granted_triggered_ability"},
                                 {child.kind for child in children})
                self.assertTrue(all(child.span == creation.span and child.text == self.role_text for child in children))
                bound, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                spell, = (p for p in semantics.programs_for_oracle(oid) if p.event == "resolve")
                self.assertEqual("composed-spell-effect-sequence-v1", spell.provenance["template_id"])
                primary, optional = spell.target_schema["groups"]
                self.assertEqual((1, 1, 0, 1), (primary["min"], primary["max"], optional["min"], optional["max"]))
                self.assertEqual((["creature"], "you"), (optional["types_any"], optional["controller_relation"]))
                initial, role = spell.effects
                self.assertEqual(("create_role_token", "Wicked", 1, "$target_group.clause_1.0"),
                                 (role["op"], role["name"], role["quantity"], role["aura_target_ref"]))
                self.assertIn("token.creation.predefined_role", spell.capability_dependencies)
                if first.startswith("Destroy"):
                    self.assertEqual({"creature", "enchantment"}, set(primary["types_any"]))
                    self.assertEqual({"op": "destroy", "card": "$target_group.clause_0.0"}, initial)
                    self.assertIn("permanent.destroy.effect", spell.capability_dependencies)
                else:
                    self.assertEqual("opponent", primary["player_relation"])
                    self.assertEqual(("choose_cards_apnap", "discard", 2, True, ["$target_group.clause_0.0"]),
                                     (initial["op"], initial["then"], initial["count"], initial["hidden"], initial["players"]))
                    self.assertIn("choice.affected_player.fixed_discard", spell.capability_dependencies)
                forged = replace(spell, effects=[initial, {**role, "aura_target_ref": "$target_group.clause_0.0"}])
                self.assertFalse(is_closed_composed_spell_effect_program(
                    forged, component_recognizers=_closed_effect_recognizers(),
                ))
                for phrase in ("up to two target creatures you control", "up to one target creature an opponent controls"):
                    neighbor = replace(card, oracle_text=card.oracle_text.replace("up to one target creature you control", phrase))
                    rejected = compile_oracle_card(neighbor, capability_registry=self.registry,
                                                   capability_profile="commander_review")
                    self.assertTrue(rejected.material_residuals, phrase)

    def _scene(self, name, seed, *, swamps=5):
        game = self.session(seed)
        spell = self.add(game.engine, name, zone="hand")
        own = self.add(game.engine, "Generic Role Small Creature", ref="friendly")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing")
        for index in range(swamps):
            self.add(game.engine, "Swamp", ref=f"black-mana-{index}")
        return game, spell, own, enemy

    @staticmethod
    def _targets(first, second=None):
        targets = [{"group": "clause_0", "ref": first}]
        if second is not None:
            targets.append({"group": "clause_1", "ref": second})
        return targets

    @staticmethod
    def _tokens(game):
        return [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]

    def _check_wicked(self, game, recipient):
        token, = self._tokens(game)
        self.assertEqual(("A", recipient.object_id), (token.controller, token.attached_to))
        data = token.annotations["token_characteristics"]
        self.assertEqual("Token Enchantment — Aura Role", data["type_line"])
        self.assertEqual([], list(data["colors"]))
        self.assertEqual((3, 3), tuple(game.engine._numeric_stat(recipient.object_id, key)
                                      for key in ("power", "toughness")))
        return token

    def _finish(self, game, spell):
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        resumed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        return resumed

    def test_shatter_uses_independent_targets_and_never_attaches_to_a_departed_creature(self):
        for index, case in enumerate(("both", "omit", "same", "first_left", "second_left", "both_left")):
            with self.subTest(case=case):
                game, spell, own, enemy = self._scene("Shatter the Oath", 7045100 + index)
                response = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                self.add(game.engine, "Island", seat="C")
                scenario.prepare_checkpoint(self, game, spell, response)
                for bad in ([], self._targets("black-mana-0", own.ref), self._targets(enemy.ref, enemy.ref)):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                        "action_id": "cast:" + spell.ref, "targets": bad, "pay": "auto",
                    })
                victim = own if case in ("same", "both_left") else enemy
                self.cast(game, "A", spell, self._targets(victim.ref, None if case == "omit" else own.ref))
                if case.endswith("_left"):
                    self.cast(game, "C", response, [enemy.ref if case == "first_left" else own.ref])
                    self.resolve_top(game)
                game = self._finish(self.replay(game, load=True), spell)
                victim_zone = "hand" if case in ("first_left", "both_left") else "graveyard"
                self.assertEqual(victim_zone, game.state.cards[victim.object_id].zone)
                if case in ("both", "first_left"):
                    self._check_wicked(game, own)
                else:
                    self.assertFalse(any(c.is_token for c in game.state.cards.values()))
                    self.assertTrue(all(game.state.players[s].life == 40 for s in "ABCD"))

    def test_whisper_discards_privately_before_the_optional_role_even_if_its_recipient_leaves(self):
        for index, case in enumerate(("both", "omit", "second_left")):
            with self.subTest(case=case):
                game, spell, own, enemy = self._scene("Eriette's Whisper", 7045110 + index)
                for oid in tuple(game.state.players["B"].zones["hand"]):
                    game.engine.move_card(oid, "library", log=False)
                hand = [self.add(game.engine, name, seat="B", zone="hand", ref=f"private-discard-{i}")
                        for i, name in enumerate(("Island", "Forest", "Swamp"))]
                response = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                self.add(game.engine, "Island", seat="C")
                scenario.prepare_checkpoint(self, game, spell, response)
                for bad in (self._targets("A", own.ref), self._targets("B", enemy.ref)):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                        "action_id": "cast:" + spell.ref, "targets": bad, "pay": "auto",
                    })
                self.cast(game, "A", spell, self._targets("B", None if case == "omit" else own.ref))
                if case == "second_left":
                    self.cast(game, "C", response, [own.ref])
                    self.resolve_top(game)
                self.assertEqual("choice.apnap", self.resolve(game).kind)
                self.assertEqual(["pilot:B"], list(game.pending_principals()))
                self.assertFalse(self._tokens(game))
                for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(viewer, full=True)
                    self.assertIsNone(packet.get("decision"))
                    self.assertNotIn("private-discard-", json.dumps(packet))
                game = self.replay(game, load=True)
                selected = [hand[0].ref, hand[2].ref]
                for who, refs in (("A", selected), ("B", [hand[0].ref]), ("B", [hand[0].ref] * 2)):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:" + who, {"action_id": "choose", "cards": refs},
                    )
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "cards": selected})
                game = self._finish(game, spell)
                self.assertEqual(["graveyard", "hand", "graveyard"],
                                 [game.state.cards[c.object_id].zone for c in hand])
                self.assertNotIn(hand[1].ref, json.dumps(game.packet("pilot:A", full=True)))
                if case == "both":
                    self._check_wicked(game, own)
                else:
                    self.assertFalse(self._tokens(game))

    def test_whisper_still_creates_the_role_when_only_the_targeted_opponent_gains_hexproof(self):
        game, spell, own, _ = self._scene("Eriette's Whisper", 7045113)
        veil = self.add(game.engine, "Veil of Summer", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        scenario.prepare_checkpoint(self, game, spell, veil)
        self.cast(game, "A", spell, self._targets("B", own.ref))
        self.cast(game, "B", veil)
        self.resolve_top(game)
        hand = list(game.state.players["B"].zones["hand"])
        self.assertGreaterEqual(len(hand), 2)
        game = self._finish(game, spell)
        self.assertEqual(hand, game.state.players["B"].zones["hand"])
        self.assertFalse(tuple(game.engine._current_turn_history("card_discarded")))
        self._check_wicked(game, own)

    def test_simultaneous_wicked_roles_order_timestamps_then_lose_one_life_per_opponent(self):
        game, spell, own, enemy = self._scene("Shatter the Oath", 7045120)
        doubler = self.add(game.engine, "Anointed Procession")
        scenario.prepare_checkpoint(self, game, spell, doubler)
        self.cast(game, "A", spell, self._targets(enemy.ref, own.ref))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("graveyard", game.state.cards[enemy.object_id].zone)
        game = self.replay(game, load=True)
        for who, order in (("B", ["role:1", "role:0"]), ("A", ["role:0", "role:0"])):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + who, {"action_id": "choose", "order": order},
            )
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "order": ["role:1", "role:0"]})
        game = self._finish(game, spell)
        kept = self._check_wicked(game, own)
        tokens = [c for c in game.state.cards.values() if c.is_token]
        self.assertEqual(2, len(tokens))
        self.assertEqual(min(c.ref for c in tokens), kept.ref)
        self.assertEqual([40, 39, 39, 39], [game.state.players[s].life for s in "ABCD"])

    def test_different_controllers_coexist_until_an_enchantment_and_the_older_wicked_role_leave(self):
        game, first, own, enemy = self._scene("Shatter the Oath", 7045121, swamps=10)
        second = self.add(game.engine, "Shatter the Oath", zone="hand", ref="second-shatter")
        monster = self.add(game.engine, "Generic Public Monster Role Spell", seat="B", zone="hand")
        orrery = self.add(game.engine, "Vedalken Orrery", seat="B")
        self.add(game.engine, "Forest", seat="B")
        scenario.prepare_checkpoint(self, game, first, second, monster, orrery)
        self.cast(game, "A", first, self._targets(enemy.ref, own.ref))
        self.cast(game, "B", monster, [own.ref])
        game = self._finish(game, first)
        existing = {role.controller: role for role in self._tokens(game)}
        self.assertEqual({"A", "B"}, set(existing))
        self.assertTrue(all(role.attached_to == own.object_id for role in existing.values()))
        self.assertEqual(4, game.engine._numeric_stat(own.object_id, "power"))
        self.cast(game, "A", second, self._targets(existing["B"].ref, own.ref))
        game = self._finish(game, second)
        newest = self._check_wicked(game, own)
        self.assertNotIn(newest.object_id, {role.object_id for role in existing.values()})
        self.assertEqual([40, 39, 39, 39], [game.state.players[s].life for s in "ABCD"])

    def test_protection_from_enchantments_prevents_creation_but_not_the_black_sorcery(self):
        game, spell, own, enemy = self._scene("Shatter the Oath", 7045122)
        ward = self.add(game.engine, "Tattoo Ward", zone="hand")
        for index in range(3):
            self.add(game.engine, "Generic Bound Plains", ref=f"ward-mana-{index}")
        scenario.prepare_checkpoint(self, game, spell, ward)
        self.cast(game, "A", ward, [own.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(own.object_id, game.state.cards[ward.object_id].attached_to)
        self.cast(game, "A", spell, self._targets(enemy.ref, own.ref))
        game = self._finish(game, spell)
        self.assertEqual("graveyard", game.state.cards[enemy.object_id].zone)
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.assertTrue(all(game.state.players[s].life == 40 for s in "ABCD"))


if __name__ == '__main__':
    unittest.main()
