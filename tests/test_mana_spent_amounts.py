from __future__ import annotations

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from tests.engine_card_fixture_support import bind_witness_methods
"""Converge rulings: actual paid colors, with zero for an uncast spell copy."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.mana_spent_amounts import MANA_COLOR_AMOUNT_CAPABILITY, resolve_spent_mana_color_amount
from quorune.oracle_ir import compile_oracle_card
from quorune.preflight import card_semantic_status
from quorune.record import authoritative_state_hash
from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
import test_compound_damage_recipients as controls
from common import ROOT, packet_without_decision_capability
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database

NAMES = ('Painful Truths', 'Radiant Flames', 'Kaleidoscorch',
         'Infuse with the Elements', 'Brilliant Spectrum', "Roilmage's Trick")


class ManaSpentAmountValueTests(unittest.TestCase):
    def test_versioned_color_count_rejects_noncolors_duplicates_and_unbound_readers(self):
        spec = ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_MANA_COLOR_COUNT, schema_version=6)
        self.assertEqual(spec, ScalarEffectAmountSpec.from_dict(spec.to_dict()))
        for colors, count in (((), 0), (('B',), 1), (('W', 'U', 'B', 'R', 'G'), 5)):
            self.assertEqual(count, resolve_spent_mana_color_amount(SimpleNamespace(kind='spell', mana_colors_spent=colors)))
        for colors in (None, ['C'], ['W', 'W'], [''], ['WU'], [True], [{}]):
            with self.subTest(colors=colors), self.assertRaises(ValueError):
                resolve_spent_mana_color_amount(SimpleNamespace(kind='spell', mana_colors_spent=colors))
        with self.assertRaises(ValueError):
            resolve_spent_mana_color_amount(SimpleNamespace(kind='trigger', mana_colors_spent=['W']))
        self.assertEqual(0, resolve_spent_mana_color_amount(SimpleNamespace(kind='spell_copy', mana_colors_spent=())))
        with self.assertRaises(ValueError):
            resolve_spent_mana_color_amount(SimpleNamespace(kind='spell_copy', mana_colors_spent=['W']))
        for changed in ({'schema_version': 1}, {'characteristic': 'power'}, {'unknown': 1}, {'history_fact': 'cards_drawn'}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                ScalarEffectAmountSpec.from_dict({**spec.to_dict(), **changed})
        from quorune.mana_spent_amounts import mana_color_amount_runtime_dependencies, MANA_COLOR_AMOUNT_MECHANIC
        with self.assertRaises(ValueError):
            mana_color_amount_runtime_dependencies(SimpleNamespace(
                effects=({'op': 'draw', 'count': spec.to_dict()},),
                coverage=('scalar-effect-amount', MANA_COLOR_AMOUNT_MECHANIC)))


@bind_witness_methods(controls.CompoundDamageRuntimeTests, "session", "add", "prepare", "checkpoint", "cast", "resolve", "replay", "binding", "actions", "action", "private_replay")
class ManaSpentAmountRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    setUpClass = native_fixture.bound_native_database_setup(
        filename='mana-spent.sqlite3',
        sources=('bound-effect-program-cards.json', 'mana-color-result-cards.json'),
        deck_name='Spent-color witnesses',
    )

    tearDownClass = native_database_teardown()

    def manual_cast(self, session, source, payment, *, targets=(), option=None):
        source = session.state.cards[source.object_id]
        action = self.action(session, source)
        command = {'action_id': action['id'], 'pay': 'manual', 'payment': dict(payment), 'targets': list(targets)}
        if option is not None:
            command['cost_option'] = option
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:D', command)
        result = scenario.accepted_action(self, session.act, 'pilot:A', command)
        return next(item for item in session.state.stack if item.card_object_id == source.object_id)

    def test_original_spell_consumers_keep_nonempty_programs_and_whole_source_admission(self):
        for index, name in enumerate(NAMES):
            session = self.session(732000 + index)
            source = self.add(session.engine, name, zone='hand')
            card = self.db.lookup(name)
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
            self.assertEqual('exact', ir.status, (name, ir.material_residuals))
            node = next(node for node in ir.faces[0].nodes if node.template_id == 'spent-mana-color-count-result-v1')
            self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
            self.assertTrue(any(program.effects and MANA_COLOR_AMOUNT_CAPABILITY in program.capability_dependencies
                for program in session.engine.semantics.programs_for_oracle(card.oracle_id)), name)
            binding = self.binding(session, source)
            self.assertTrue(binding['strict_capability_ready'], (name, binding))
            preflight = card_semantic_status(card, session.engine.semantics, db=self.db,
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertEqual('fully_playable', preflight['status'], (name, preflight['unresolved']))

    def test_actual_painful_truths_uses_distinct_paid_colors_and_tax_without_overpay(self):
        for payment in ({'C': 2, 'B': 1}, {'W': 1, 'U': 1, 'B': 1}, {'W': 1, 'U': 1, 'B': 1, 'R': 1}):
            count = len(set(payment) - {'C'})
            session = self.session(732020 + count)
            source = self.add(session.engine, 'Painful Truths', zone='hand')
            if count == 4:
                sphere = self.add(session.engine, 'Sphere of Resistance', seat='B')
                self.assertTrue(self.binding(session, sphere)['strict_capability_ready'])
            private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
            self.prepare(session, mana={**payment, 'G': 1})
            self.checkpoint(session)
            action = self.action(session, source)
            before = authoritative_state_hash(session.state)
            overpaid = session.act('pilot:A', {'action_id': action['id'], 'pay': 'manual', 'payment': {**payment, 'G': 1}})
            self.assertFalse(overpaid.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            hand = len(session.state.players['A'].zones['hand'])
            item = self.manual_cast(session, source, payment)
            self.assertEqual(count, len(item.mana_colors_spent))
            self.assertEqual(1, session.state.players['A'].mana_pool['G'])
            session = self.replay(session, load=True)
            self.assertIsNone(self.resolve(session))
            self.assertEqual(hand - 1 + count, len(session.state.players['A'].zones['hand']))
            self.assertEqual([40 - count, 40, 40, 40], [session.state.players[seat].life for seat in 'ABCD'])
            self.private_replay(session, private)

    def test_actual_spell_copy_uses_zero_spent_colors_and_original_keeps_three(self):
        session = self.session(732040)
        source = self.add(session.engine, 'Painful Truths', zone='hand')
        copy = self.add(session.engine, 'Reverberate', seat='B', zone='hand')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        session.state.players['B'].mana_pool['R'] = 2
        scenario.prepare_checkpoint(self, session, mana={'W': 1, 'U': 1, 'B': 1})
        hand_a = len(session.state.players['A'].zones['hand'])
        hand_b = len(session.state.players['B'].zones['hand'])
        original = self.manual_cast(session, source, {'W': 1, 'U': 1, 'B': 1})
        self.cast(session, 'B', copy, [original.ref])
        pending = self.resolve(session)
        if pending is not None:
            self.assertEqual('semantic.choice', pending.kind)
            self.assertTrue(session.act('pilot:B', {'action_id': 'choose', 'targets': []}).ok)
            self.assertIsNone(self.resolve(session))
        self.assertEqual([37, 40, 40, 40], [session.state.players[seat].life for seat in 'ABCD'])
        self.assertEqual(hand_a + 2, len(session.state.players['A'].zones['hand']))
        self.assertEqual(hand_b - 1, len(session.state.players['B'].zones['hand']))
        self.assertEqual(2, len(session.engine._current_turn_history('spell_cast')))
        self.private_replay(session, private)

    def test_fresh_native_painful_truths_kills_omitted_spent_color_amount(self):
        method = 'test_actual_painful_truths_uses_distinct_paid_colors_and_tax_without_overpay'
        with patch('quorune.mana_spent_amounts.resolve_spent_mana_color_amount', return_value=0):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()

    def test_actual_kaleidoscorch_normal_and_flashback_payments_use_two_and_five_colors(self):
        from quorune.flashback import FLASHBACK_CAST_OPTION_ID
        session = self.session(732050)
        source = self.add(session.engine, 'Kaleidoscorch', zone='hand')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, session, mana={'W': 1, 'U': 2, 'B': 1, 'R': 2, 'G': 1})
        item = self.manual_cast(session, source, {'U': 1, 'R': 1}, targets=['D'])
        self.assertEqual(2, len(item.mana_colors_spent))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(38, session.state.players['D'].life)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        source = session.state.cards[source.object_id]
        action = self.action(session, source)
        option = next(row['id'] for row in action['cost_options'] if row['id'] == FLASHBACK_CAST_OPTION_ID)
        item = self.manual_cast(session, source, {'W': 1, 'U': 1, 'B': 1, 'R': 1, 'G': 1},
            targets=['D'], option=option)
        self.assertEqual(5, len(item.mana_colors_spent))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([40, 40, 40, 33], [session.state.players[seat].life for seat in 'ABCD'])
        self.assertEqual('exile', session.state.cards[source.object_id].zone)
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.private_replay(session, private)

    def test_actual_radiant_flames_copy_zero_preserves_paid_damage_to_all_creatures_only(self):
        session = self.session(732060)
        source = self.add(session.engine, 'Radiant Flames', zone='hand')
        copy = self.add(session.engine, 'Reverberate', seat='B', zone='hand')
        bodies = [self.add(session.engine, 'Generic Bound Body', seat=seat, ref='flames-' + seat) for seat in 'ABCD']
        bodies[1].counters['hexproof'] = 1
        bodies[3].counters['flying'] = 1
        phased = self.add(session.engine, 'Generic Bound Body', seat='D', ref='flames-phased')
        phased.phased_out = True
        weak = self.add(session.engine, 'Grizzly Bears', seat='C')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        session.state.players['B'].mana_pool['R'] = 2
        scenario.prepare_checkpoint(self, session, mana={'W': 1, 'B': 1, 'R': 1})
        original = self.manual_cast(session, source, {'W': 1, 'B': 1, 'R': 1})
        self.cast(session, 'B', copy, [original.ref])
        pending = self.resolve(session)
        if pending is not None:
            self.assertEqual('semantic.choice', pending.kind)
            self.assertTrue(session.act('pilot:B', {'action_id': 'choose', 'targets': []}).ok)
            self.assertIsNone(self.resolve(session))
        for body in bodies:
            self.assertEqual('battlefield', session.state.cards[body.object_id].zone)
            self.assertEqual(3, session.state.cards[body.object_id].marked_damage)
        self.assertEqual('graveyard', session.state.cards[weak.object_id].zone)
        self.assertEqual(0, session.state.cards[phased.object_id].marked_damage)
        self.assertEqual([40] * 4, [session.state.players[seat].life for seat in 'ABCD'])
        self.private_replay(session, private)

    def test_actual_infuse_copy_zero_still_grants_trample_and_paid_counters_use_replacement(self):
        session = self.session(732070)
        source = self.add(session.engine, 'Infuse with the Elements', zone='hand')
        copy = self.add(session.engine, 'Reverberate', seat='B', zone='hand')
        target = self.add(session.engine, 'Generic Bound Body', ref='infuse-paid-target')
        other = self.add(session.engine, 'Generic Bound Body', seat='D', ref='infuse-copy-target')
        scales = self.add(session.engine, 'Hardened Scales')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        self.assertTrue(self.binding(session, scales)['strict_capability_ready'])
        session.state.players['B'].mana_pool['R'] = 2
        scenario.prepare_checkpoint(self, session, mana={'W': 1, 'U': 1, 'B': 1, 'G': 1})
        original = self.manual_cast(session, source, {'W': 1, 'U': 1, 'B': 1, 'G': 1}, targets=[target.ref])
        self.cast(session, 'B', copy, [original.ref])
        pending = self.resolve(session)
        self.assertEqual('semantic.choice', pending.kind)
        session = self.replay(session, load=True)
        command = {'action_id': 'choose', 'targets': [other.ref]}
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:A', command)
        self.assertTrue(session.act('pilot:B', command).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(5, session.state.cards[target.object_id].counters.get('+1/+1', 0))
        self.assertEqual(0, session.state.cards[other.object_id].counters.get('+1/+1', 0))
        for body in (target, other):
            self.assertIn('trample', session.engine._combat_keywords(session.state.cards[body.object_id]))
        self.private_replay(session, private)

    def test_actual_roilmage_copy_zero_keeps_each_controller_scope_and_both_fixed_draws(self):
        session = self.session(732080)
        source = self.add(session.engine, "Roilmage's Trick", zone='hand')
        copy = self.add(session.engine, 'Reverberate', seat='B', zone='hand')
        bodies = [self.add(session.engine, 'Generic Bound Body', seat=seat, ref='roilmage-' + seat) for seat in 'ABCD']
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        session.state.players['B'].mana_pool['R'] = 2
        scenario.prepare_checkpoint(self, session, mana={'W': 1, 'U': 1, 'B': 1, 'R': 1})
        hand_a = len(session.state.players['A'].zones['hand'])
        hand_b = len(session.state.players['B'].zones['hand'])
        original = self.manual_cast(session, source, {'W': 1, 'U': 1, 'B': 1, 'R': 1})
        self.cast(session, 'B', copy, [original.ref])
        pending = self.resolve(session)
        if pending is not None:
            self.assertEqual('semantic.choice', pending.kind)
            self.assertTrue(session.act('pilot:B', {'action_id': 'choose', 'targets': []}).ok)
            self.assertIsNone(self.resolve(session))
        self.assertEqual([2, -2, -2, -2], [session.engine._numeric_stat(body.object_id, 'power') for body in bodies])
        self.assertEqual([6] * 4, [session.engine._numeric_stat(body.object_id, 'toughness') for body in bodies])
        self.assertEqual(hand_a, len(session.state.players['A'].zones['hand']))
        self.assertEqual(hand_b, len(session.state.players['B'].zones['hand']))
        self.private_replay(session, private)

    def test_brilliant_spectrum_zero_free_base_seam_and_four_colors_keep_fixed_private_discard(self):
        from quorune.impulse_access import grant_temporary_cast_permission
        from quorune.impulse_access_model import TemporaryCastPermissionGrant, ImpulseAccessDuration
        for free in (False, True):
            session = self.session(732090 + free)
            source = self.add(session.engine, 'Brilliant Spectrum', zone='hand')
            private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
            if free:
                grant_temporary_cast_permission(session.engine, card=source,
                    grant=TemporaryCastPermissionGrant(player='A', duration=ImpulseAccessDuration.END_OF_TURN,
                        not_before_turn_sequence=None, without_mana_cost=True, source='existing-free-base-seam'),
                    reason='Existing typed free-cost seam; no new free-cast producer claim')
            payment = {} if free else {'W': 1, 'U': 1, 'B': 1, 'R': 1}
            scenario.prepare_checkpoint(self, session, mana=payment)
            before_hand = len(session.state.players['A'].zones['hand'])
            option = None
            if free:
                option = next(row['id'] for row in self.action(session, source)['cost_options'] if not any(row['requirements'].values()))
            self.manual_cast(session, source, payment, option=option)
            pending = self.resolve(session)
            self.assertEqual('choice.apnap', pending.kind)
            self.assertEqual(['pilot:A'], session.pending_principals())
            self.assertEqual(before_hand - 1 + len(payment), len(session.state.players['A'].zones['hand']))
            choices = [session.state.cards[object_id].ref for object_id in session.state.players['A'].zones['hand']][:2]
            self.assertEqual(2, len(choices))
            command = {'action_id': 'choose', 'cards': choices}
            before = authoritative_state_hash(session.state)
            for actor, bad in (('pilot:B', command), ('pilot:A', {'action_id': 'choose', 'cards': [choices[0], choices[0]]}),
                               ('pilot:A', {'action_id': 'choose', 'cards': [choices[0], private.ref]})):
                self.assertFalse(session.act(actor, bad).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
            session = self.replay(session, load=True)
            self.assertTrue(session.act('pilot:A', command).ok)
            self.assertIsNone(self.resolve(session))
            self.assertEqual(before_hand - 3 + len(payment), len(session.state.players['A'].zones['hand']))
            self.private_replay(session, private)

    def test_source_grammar_keeps_unsupported_entry_antecedents_targets_and_siblings_residual(self):
        card = self.db.lookup('Painful Truths')
        for changed in (
            replace(card, oracle_text=card.oracle_text.replace('this spell', 'that spell')),
            replace(card, oracle_text=card.oracle_text + '\nWhenever a player sneezes, draw a card.'),
            replace(card, oracle_text=card.oracle_text + ' Then discard X cards.'),
            replace(card, mana_cost='{X}{B}'),
            replace(card, oracle_text='Converge — Destroy up to X target artifacts, where X is the number of colors of mana spent to cast this spell.'),
            replace(card, type_line='Creature', oracle_text='When this creature enters, draw X cards, where X is the number of colors of mana spent to cast this spell.'),
        ):
            self.assertNotEqual('exact', compile_oracle_card(changed, capability_registry=self.registry,
                capability_profile='commander_review').status)
        plain = replace(card, oracle_text=card.oracle_text.removeprefix('Converge — '))
        self.assertEqual('exact', compile_oracle_card(plain, capability_registry=self.registry,
            capability_profile='commander_review').status)

    def test_runtime_cannot_omit_spent_color_or_scalar_authority_or_change_to_a_trigger(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session = self.session(732110)
        source = self.add(session.engine, 'Painful Truths', zone='hand')
        program = next(program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if program.event == 'resolve')
        for omitted in (MANA_COLOR_AMOUNT_CAPABILITY, 'quantity_expression.scalar_effect_amount'):
            dependencies = tuple(cap for cap in program.capability_dependencies if cap != omitted)
            changed = replace(program, capability_dependencies=dependencies,
                capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict())
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile='commander_review')
            self.assertFalse(bound['strict'])
            self.assertIn('capability:undeclared_runtime_dependency:' + omitted, bound['blockers'])
        bound = bind_semantic_program_runtime(replace(program, event='creature.enter.self'),
            capability_registry=self.registry, profile='commander_review')
        self.assertFalse(bound['strict'])
        self.assertIn('resolving spell', str(bound['blockers']))

    def test_fresh_original_admission_kills_omitted_spent_color_compiler(self):
        method = 'test_original_spell_consumers_keep_nonempty_programs_and_whole_source_admission'
        with patch('quorune.compiler.mana_color_result_nodes.mana_color_result_node', return_value=None):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()

    def test_fresh_native_copy_kills_inherited_original_spending(self):
        from quorune.mana_spent_amounts import resolve_spent_mana_color_amount
        method = 'test_actual_spell_copy_uses_zero_spent_colors_and_original_keeps_three'
        def inherited(item):
            return 3 if item.kind == 'spell_copy' else resolve_spent_mana_color_amount(item)
        with patch('quorune.mana_spent_amounts.resolve_spent_mana_color_amount', side_effect=inherited):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()


_CONVERGE_TOKEN_FIXTURE = {
    'schema_version': 1,
    'source': 'pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813',
    'cards': [
        {
            'oracle_id': '1f514b02-7827-4087-a6b7-bd6a3f520a64',
            'name': 'Unified Front', 'mana_cost': '{3}{W}', 'type_line': 'Sorcery', 'cmc': 4.0,
            'oracle_text': (
                'Converge — Create a 1/1 white Kor Ally creature token for each color of mana spent to '
                'cast this spell.'
            ),
            'power': None, 'toughness': None, 'loyalty': None, 'defense': None,
            'layout': 'normal', 'released_at': '2015-10-02', 'faces': [],
            'colors': ['W'], 'color_identity': ['W'], 'keywords': ['Converge'], 'produced_mana': [],
            'legalities': {
                'alchemy': 'not_legal', 'brawl': 'not_legal', 'commander': 'legal',
                'competitivebrawl': 'not_legal', 'duel': 'legal', 'future': 'not_legal',
                'gladiator': 'not_legal', 'historic': 'not_legal', 'legacy': 'legal',
                'modern': 'legal', 'oathbreaker': 'legal', 'oldschool': 'not_legal',
                'pauper': 'not_legal', 'paupercommander': 'not_legal', 'penny': 'not_legal',
                'pioneer': 'legal', 'predh': 'not_legal', 'premodern': 'not_legal',
                'standard': 'not_legal', 'standardbrawl': 'not_legal', 'timeless': 'not_legal',
                'tlr': 'not_legal', 'vintage': 'legal',
            },
        },
        {
            'oracle_id': '7596fe49-c9cf-4415-ac1b-156cbbf9604e',
            'name': 'Sweep the Skies', 'mana_cost': '{X}{U}{U}', 'type_line': 'Sorcery', 'cmc': 2.0,
            'oracle_text': (
                'Converge — Create a 1/1 colorless Thopter artifact creature token with flying for each '
                'color of mana spent to cast this spell.'
            ),
            'power': None, 'toughness': None, 'loyalty': None, 'defense': None,
            'layout': 'normal', 'released_at': '2021-06-18', 'faces': [],
            'colors': ['U'], 'color_identity': ['U'], 'keywords': ['Converge'], 'produced_mana': [],
            'legalities': {
                'alchemy': 'not_legal', 'brawl': 'not_legal', 'commander': 'legal',
                'competitivebrawl': 'not_legal', 'duel': 'legal', 'future': 'not_legal',
                'gladiator': 'not_legal', 'historic': 'not_legal', 'legacy': 'legal',
                'modern': 'legal', 'oathbreaker': 'legal', 'oldschool': 'not_legal',
                'pauper': 'not_legal', 'paupercommander': 'not_legal', 'penny': 'not_legal',
                'pioneer': 'not_legal', 'predh': 'not_legal', 'premodern': 'not_legal',
                'standard': 'not_legal', 'standardbrawl': 'not_legal', 'timeless': 'not_legal',
                'tlr': 'legal', 'vintage': 'legal',
            },
        },
    ],
    'rulings': [
        {
            'oracle_id': '1f514b02-7827-4087-a6b7-bd6a3f520a64',
            'published_at': '2015-08-25', 'source': 'wotc',
            'comment': (
                'If a spell with a converge ability is copied, no mana was spent to cast the copy, so the '
                'number of colors of mana spent to cast the spell will be zero. The number of colors '
                'spent to cast the original spell is not copied.'
            ),
        },
        {
            'oracle_id': '1f514b02-7827-4087-a6b7-bd6a3f520a64',
            'published_at': '2015-08-25', 'source': 'wotc',
            'comment': (
                'If there are any alternative or additional costs to cast a spell with a converge '
                'ability, the mana spent to pay those costs will count. For example, if an effect makes '
                'sorcery spells cost {1} more to cast, you could pay {W}{U}{B}{R} to cast Radiant Flames '
                'and deal 4 damage to each creature.'
            ),
        },
        {
            'oracle_id': '1f514b02-7827-4087-a6b7-bd6a3f520a64',
            'published_at': '2015-08-25', 'source': 'wotc',
            'comment': (
                'If you cast a spell with converge without spending any mana to cast it (perhaps because '
                'an effect allowed you to cast it without paying its mana cost), then the number of '
                'colors spent to cast it will be zero.'
            ),
        },
        {
            'oracle_id': '1f514b02-7827-4087-a6b7-bd6a3f520a64',
            'published_at': '2015-08-25', 'source': 'wotc',
            'comment': (
                'The maximum number of colors of mana you can spend to cast a spell is five. Colorless is '
                'not a color. Note that the cost of a spell with converge may limit how many colors of '
                'mana you can spend.'
            ),
        },
        {
            'oracle_id': '1f514b02-7827-4087-a6b7-bd6a3f520a64',
            'published_at': '2015-08-25', 'source': 'wotc',
            'comment': (
                'Unless a spell or ability allows you to, you can’t choose to pay more mana for a spell '
                'with a converge ability just to spend more colors of mana. Likewise, if a spell or '
                'ability reduces the amount of mana it costs you to cast a spell with converge, you can’t '
                'ignore that cost reduction in order to spend more colors of mana.'
            ),
        },
        {
            'oracle_id': '7596fe49-c9cf-4415-ac1b-156cbbf9604e',
            'published_at': '2021-06-18', 'source': 'wotc',
            'comment': (
                'If a spell with a converge ability is copied, no mana was spent to cast the copy, so the '
                'number of colors of mana spent to cast the spell will be zero. The number of colors '
                'spent to cast the original spell is not copied.'
            ),
        },
        {
            'oracle_id': '7596fe49-c9cf-4415-ac1b-156cbbf9604e',
            'published_at': '2021-06-18', 'source': 'wotc',
            'comment': (
                'If there are any alternative or additional costs to cast a spell with a converge '
                'ability, the colors of mana spent to pay those costs will count.'
            ),
        },
        {
            'oracle_id': '7596fe49-c9cf-4415-ac1b-156cbbf9604e',
            'published_at': '2021-06-18', 'source': 'wotc',
            'comment': (
                'If you cast a spell with converge without spending any mana to cast it (perhaps because '
                'an effect allowed you to cast it without paying its mana cost), then the number of '
                'colors spent to cast it will be zero.'
            ),
        },
        {
            'oracle_id': '7596fe49-c9cf-4415-ac1b-156cbbf9604e',
            'published_at': '2021-06-18', 'source': 'wotc',
            'comment': (
                'The maximum number of colors of mana you can spend to cast a spell is five. Colorless is '
                'not a color. Note that the cost of a spell with converge may limit how many colors of '
                'mana you can spend.'
            ),
        },
        {
            'oracle_id': '7596fe49-c9cf-4415-ac1b-156cbbf9604e',
            'published_at': '2021-06-18', 'source': 'wotc',
            'comment': (
                "Unless a spell or ability allows you to, you can't choose to pay more mana for a spell "
                'with a converge ability just to spend more colors of mana. Likewise, if a spell or '
                "ability reduces the amount of mana it costs you to cast a spell with converge, you can't "
                'ignore that cost reduction in order to spend more colors of mana.'
            ),
        },
        {
            'oracle_id': '7596fe49-c9cf-4415-ac1b-156cbbf9604e',
            'published_at': '2021-06-18', 'source': 'wotc',
            'comment': (
                'You can choose any value for X. Choosing a higher value for X lets you pay more mana and '
                'thus spend more colors of mana to cast it. For example, if you choose 0 for the value of '
                "X and pay {U}{U} to cast Sweep the Skies, you'll create one Thopter. If you choose 4 for "
                "the value of X and pay {W}{U}{U}{B}{R}{G}, you'll create five Thopters."
            ),
        },
    ],
}


@bind_witness_methods(ManaSpentAmountRuntimeTests, 'session', 'add', 'prepare', 'checkpoint', 'cast',
                      'resolve', 'replay', 'binding', 'actions', 'action', 'private_replay')
class ConvergeTokenRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    resolve_top = InheritedNativeFixture.resolve_top
    tearDownClass = native_database_teardown()

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / 'tests' / 'fixtures'
        shared = json.loads((fixtures / 'shared-card-records.json').read_bytes())['cards']
        support = [shared[name] for name in ('Island', 'Swamp', 'Mountain', 'Wastes', 'Goblin Electromancer')]
        payload = {**_CONVERGE_TOKEN_FIXTURE, 'cards': [*_CONVERGE_TOKEN_FIXTURE['cards'], *support]}
        source = folder / 'converge-tokens.json'
        source.write_text(json.dumps(payload), encoding='utf-8')
        database = folder / 'converge-tokens.sqlite3'
        build_fixture_database([
            fixtures / 'bound-effect-program-cards.json',
            fixtures / 'actual-mana-spent-library-selection-cards.json',
            source,
        ], database)
        native_fixture.finish_bound_native_database(cls, database, deck_name='Converge tokens')

    def test_whole_spell_binds_the_token_definition_and_only_the_paid_color_quantity(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        for index, (name, oracle_id) in enumerate((
            ('Unified Front', '1f514b02-7827-4087-a6b7-bd6a3f520a64'),
            ('Sweep the Skies', '7596fe49-c9cf-4415-ac1b-156cbbf9604e'),
        )):
            with self.subTest(name=name):
                game = self.session(732200 + index)
                spell = self.add(game.engine, name, zone='hand')
                self.assertEqual(oracle_id, spell.oracle_id)
                card = self.db.by_oracle_id(spell.oracle_id)
                self.assertEqual(name, card.name)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.kind == 'spell_ability')
                self.assertEqual('spent-mana-color-count-result-v1', node.template_id)
                self.assertEqual(card.oracle_text, node.text)
                self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                self.assertIsNone(node.target_schema)
                binding = self.binding(game, spell)
                self.assertTrue(binding['strict_capability_ready'], binding)
                self.assertEqual('capability_closed', binding['trust_basis'])
                status = card_semantic_status(card, game.engine.semantics, db=self.db,
                    capability_registry=self.registry, capability_profile='commander_review')
                self.assertEqual('fully_playable', status['status'], status['unresolved'])
                program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                            if p.event == 'resolve')
                effect, = program.effects
                self.assertEqual(('create_token', '$controller'), (effect['op'], effect['controller']))
                self.assertEqual(ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_MANA_COLOR_COUNT, schema_version=6),
                                 ScalarEffectAmountSpec.from_dict(effect['quantity']))
                if name == 'Sweep the Skies':
                    self.assertIn('combat.block.flying', program.capability_dependencies)
                for required in (MANA_COLOR_AMOUNT_CAPABILITY, 'quantity_expression.scalar_effect_amount',
                                 'token.creation.fixed_definition'):
                    self.assertIn(required, program.capability_dependencies)
                    remaining = tuple(c for c in program.capability_dependencies if c != required)
                    changed = replace(program, capability_dependencies=remaining,
                        capability_closure=self.registry.closure(remaining, profile='commander_review').to_dict())
                    bound = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                          profile='commander_review')
                    self.assertFalse(bound['strict'], required)
                    self.assertIn('capability:undeclared_runtime_dependency:' + required, bound['blockers'])
                for text in (card.oracle_text.replace('this spell', 'that spell'),
                             card.oracle_text.replace('for each color', 'for each type'),
                             card.oracle_text + ' Then draw a card for each token created this way.'):
                    changed = compile_oracle_card(replace(card, oracle_text=text),
                        capability_registry=self.registry, capability_profile='commander_review')
                    self.assertTrue(changed.material_residuals, text)

    def lands(self, game, symbols, seat='A'):
        names = dict(zip('WUBRGC', ('Plains', 'Island', 'Swamp', 'Mountain', 'Forest', 'Wastes')))
        return [self.add(game.engine, names[symbol], seat=seat, ref=f'converge-{seat}-{index}')
                for index, symbol in enumerate(symbols)]

    def assert_tokens(self, game, spell, count):
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual(count, len(tokens))
        self.assertEqual(1 if count else 0, len({card.zone_timestamp for card in tokens}))
        name, type_line, colors, flying = {
            'Unified Front': ('Kor Ally Token', 'Token Creature — Kor Ally', ['W'], False),
            'Sweep the Skies': ('Thopter Token', 'Token Artifact Creature — Thopter', [], True),
        }[spell.printed_name]
        for card in tokens:
            self.assertEqual((name, 'A', 'A', False), (card.printed_name, card.owner, card.controller, card.tapped))
            data = game.engine._copyable_characteristics(card)
            self.assertEqual((type_line, colors), (data['type_line'], list(data['colors'])))
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(card.object_id, field)
                                          for field in ('power', 'toughness')))
            self.assertEqual(flying, 'flying' in game.engine._combat_keywords(card))

    def test_copies_spend_nothing_while_originals_keep_their_payment_and_token_properties(self):
        for index, (name, lands, x, colors) in enumerate((
            ('Unified Front', 'WUBR', None, 'WUBR'),
            ('Sweep the Skies', 'WUUBRG', 4, 'WUBRG'),
        )):
            with self.subTest(name=name):
                game = self.session(732210 + index)
                spell = self.add(game.engine, name, zone='hand')
                copy = self.add(game.engine, 'Twincast', seat='B', zone='hand')
                hidden = self.add(game.engine, 'Generic Bound Growth', seat='C', zone='hand')
                self.lands(game, lands)
                self.lands(game, 'UU', seat='B')
                scenario.prepare_checkpoint(self, game)
                command = {'action_id': self.action(game, spell)['id'], 'pay': 'auto'}
                if x is not None:
                    command['x'] = x
                assert_rejected_action_preserves_state_hash(self, game, 'pilot:D', command)
                assert_rejected_action_preserves_state_hash(self, game, 'pilot:A', {**command, 'targets': ['B']})
                scenario.accepted_action(self, game.act, 'pilot:A', command)
                original, = game.state.stack
                self.assertEqual(tuple(colors), original.mana_colors_spent)
                self.cast(game, 'B', copy, [original.ref])
                self.resolve_top(game)
                original, duplicate = game.state.stack
                self.assertEqual(('spell_copy', ()), (duplicate.kind, duplicate.mana_colors_spent))
                if x is not None:
                    self.assertEqual((x, x), (original.x_value, duplicate.x_value))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assert_tokens(game, spell, 0)
                original, = game.state.stack
                self.assertEqual(tuple(colors), original.mana_colors_spent)
                self.assertIsNone(self.resolve(game))
                self.assert_tokens(game, spell, len(colors))
                self.assertEqual('graveyard', game.state.cards[spell.object_id].zone)
                self.private_replay(game, hidden)

    def test_repetition_colorless_and_tax_only_count_distinct_paid_colors(self):
        for index, (name, lands, x, taxed, colors) in enumerate((
            ('Sweep the Skies', 'UU', 0, False, 'U'),
            ('Sweep the Skies', 'UUWWCC', 4, False, 'WU'),
            ('Unified Front', 'WWCC', None, False, 'W'),
            ('Unified Front', 'WUBRG', None, True, 'WUBRG'),
        )):
            with self.subTest(name=name, lands=lands, taxed=taxed):
                game = self.session(732220 + index)
                spell = self.add(game.engine, name, zone='hand')
                if taxed:
                    tax = self.add(game.engine, 'Sphere of Resistance', seat='B')
                    self.assertTrue(self.binding(game, tax)['strict_capability_ready'])
                sources = self.lands(game, lands)
                scenario.prepare_checkpoint(self, game)
                command = {'action_id': self.action(game, spell)['id'], 'pay': 'auto'}
                if x is not None:
                    assert_rejected_action_preserves_state_hash(self, game, 'pilot:A', {**command, 'x': x + 1})
                    command['x'] = x
                scenario.accepted_action(self, game.act, 'pilot:A', command)
                item, = game.state.stack
                self.assertEqual(tuple(colors), item.mana_colors_spent)
                if x is not None:
                    self.assertEqual(x, item.x_value)
                self.assertTrue(all(game.state.cards[land.object_id].tapped for land in sources))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assert_tokens(game, spell, len(colors))
                self.replay(game, load=True)

    def test_free_payment_makes_zero_tokens_and_cannot_inflate_x(self):
        for index, name in enumerate(('Unified Front', 'Sweep the Skies')):
            with self.subTest(name=name):
                game = self.session(732230 + index)
                spell = self.add(game.engine, name, zone='hand')
                grant = self.add(game.engine, 'Omniscience')
                self.assertTrue(self.binding(game, grant)['strict_capability_ready'])
                scenario.prepare_checkpoint(self, game)
                offer = self.action(game, spell)
                option, = (row['id'] for row in offer['cost_options'] if row['id'].startswith('battlefield-alternative:'))
                command = {'action_id': offer['id'], 'pay': 'auto', 'cost_option': option}
                if name == 'Sweep the Skies':
                    assert_rejected_action_preserves_state_hash(self, game, 'pilot:A', {**command, 'x': 4})
                    command['x'] = 0
                scenario.accepted_action(self, game.act, 'pilot:A', command)
                self.assertEqual((), game.state.stack[-1].mana_colors_spent)
                self.assertIsNone(self.resolve(game))
                self.assertEqual('graveyard', game.state.cards[spell.object_id].zone)
                self.assert_tokens(game, spell, 0)
                self.replay(game, load=True)

    def test_mandatory_cost_reduction_rejects_a_fourth_color_even_when_available(self):
        game = self.session(732240)
        spell = self.add(game.engine, 'Unified Front', zone='hand')
        reducer = self.add(game.engine, 'Goblin Electromancer')
        self.assertTrue(self.binding(game, reducer)['strict_capability_ready'])
        lands = self.lands(game, 'WUBR')
        scenario.prepare_checkpoint(self, game)
        for land in lands:
            action, = (row for row in self.actions(game) if row['id'].startswith(f'activate:{land.ref}:'))
            scenario.accepted_action(self, game.act, 'pilot:A', {'action_id': action['id']})
        self.assertEqual([1] * 4, [game.state.players['A'].mana_pool[color] for color in 'WUBR'])
        command = {'action_id': self.action(game, spell)['id'], 'pay': 'manual'}
        assert_rejected_action_preserves_state_hash(self, game, 'pilot:A',
            {**command, 'payment': {'W': 1, 'U': 1, 'B': 1, 'R': 1}})
        scenario.accepted_action(self, game.act, 'pilot:A', {**command, 'payment': {'W': 1, 'U': 1, 'B': 1}})
        self.assertEqual(('W', 'U', 'B'), game.state.stack[-1].mana_colors_spent)
        self.assertEqual(1, game.state.players['A'].mana_pool['R'])
        self.assertIsNone(self.resolve(game))
        self.assert_tokens(game, spell, 3)
        self.replay(game, load=True)


_SHARED_COLOR_RESULT_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [{
        "oracle_id": "234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226",
        "name": "Together as One", "mana_cost": "{6}", "cmc": 6.0, "type_line": "Sorcery",
        "oracle_text": (
            "Converge — Target player draws X cards, Together as One deals X damage to any target, "
            "and you gain X life, where X is the number of colors of mana spent to cast this spell."
        ),
        "power": None, "toughness": None, "loyalty": None, "defense": None,
        "layout": "normal", "released_at": "2026-04-24", "faces": [],
        "colors": [], "color_identity": [], "keywords": ["Converge"], "produced_mana": [],
        "legalities": {
            "alchemy": "legal", "brawl": "legal", "commander": "legal",
            "competitivebrawl": "legal", "duel": "legal", "future": "legal",
            "gladiator": "legal", "historic": "legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
            "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
            "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
            "tlr": "not_legal", "vintage": "legal",
        },
    }],
    "rulings": [
        {
            "oracle_id": "234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "If a spell with a converge ability is copied, no mana was spent to cast the copy, so the "
                "number of colors of mana spent to cast the spell will be zero. The number of colors "
                "spent to cast the original spell is not copied."
            ),
        },
        {
            "oracle_id": "234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "If there are any alternative or additional costs to cast a spell with a converge "
                "ability, the colors of mana spent to pay those costs will count."
            ),
        },
        {
            "oracle_id": "234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "If you cast a spell with converge without spending any mana to cast it (perhaps because "
                "an effect allowed you to cast it without paying its mana cost), then the number of "
                "colors spent to cast it will be zero."
            ),
        },
        {
            "oracle_id": "234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "The maximum number of colors of mana you can spend to cast a spell is five. Colorless is "
                "not a color. Note that the cost of a spell with converge may limit how many colors of "
                "mana you can spend."
            ),
        },
        {
            "oracle_id": "234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "Unless a spell or ability allows you to, you can't choose to pay more mana for a spell "
                "with a converge ability just to spend more colors of mana. Likewise, if a spell or "
                "ability reduces the amount of mana it costs you to cast a spell with converge, you can't "
                "ignore that cost reduction in order to spend more colors of mana."
            ),
        },
    ],
}


class SharedConvergeResultTests(InheritedNativeFixture, unittest.TestCase):
    lands = ConvergeTokenRuntimeTests.lands

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[name] for name in ("Island", "Swamp", "Wastes", "Colossal Dreadmaw",
                                              "Reverberate", "Goblin Electromancer")]
        originals = json.loads((fixtures / "mana-color-result-cards.json").read_bytes())
        releases = {"Painful Truths": "2023-04-21", "Kaleidoscorch": "2021-06-18"}
        controls = [{**row, "faces": [], "released_at": releases[row["name"]]}
                    for row in originals["cards"] if row.get("name") in releases]
        ids = {row["oracle_id"] for row in controls}
        rulings = [row for row in originals["rulings"] if row["oracle_id"] in ids]
        source = root / "shared-converge.json"
        source.write_text(json.dumps({
            **_SHARED_COLOR_RESULT_FIXTURE, "cards": [*_SHARED_COLOR_RESULT_FIXTURE["cards"], *support, *controls],
            "rulings": [*_SHARED_COLOR_RESULT_FIXTURE["rulings"], *rulings],
        }), encoding="utf-8")
        path = root / "shared-converge.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "actual-mana-spent-library-selection-cards.json",
                                fixtures / "lazotep-plating-cards.json", source], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Shared converge results")

    def test_one_committed_count_binds_three_spans_two_independent_targets_and_controller_life(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.program_composition import is_closed_composed_spell_effect_program
        from quorune.compiler.program_generation import _closed_effect_recognizers

        game = self.session(732300)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}

        def compile_spell(name):
            source = self.add(game.engine, name, zone="hand")
            card = self.db.by_oracle_id(source.oracle_id)
            ir = compile_oracle_card(card, **options)
            self.assertEqual("exact", ir.status, (name, ir.material_residuals))
            self.assertFalse(ir.material_residuals)
            self.assert_closed(game, source)
            status = card_semantic_status(card, game.engine.semantics, db=self.db, **options)
            self.assertEqual("fully_playable", status["status"], (name, status["unresolved"]))
            nodes = [node for node in ir.faces[0].nodes if node.kind == "spell_ability"]
            self.assertEqual(3 if name == "Together as One" else 1, len(nodes))
            for node in nodes:
                self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                self.assertIn(MANA_COLOR_AMOUNT_CAPABILITY, node.capability_dependencies)
            return card, nodes

        for control in ("Painful Truths", "Kaleidoscorch"):
            compile_spell(control)
        card, nodes = compile_spell("Together as One")
        self.assertEqual("234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226", card.oracle_id)
        self.assertEqual([
            "Converge — Target player draws X cards",
            "Together as One deals X damage to any target",
            "you gain X life, where X is the number of colors of mana spent to cast this spell.",
        ], [node.text for node in nodes])
        self.assertTrue(all(a.span.end <= b.span.start for a, b in zip(nodes, nodes[1:])))
        program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id) if p.event == "resolve")
        self.assertEqual("composed-spell-effect-sequence-v1", program.provenance["template_id"])
        self.assertEqual([{"start": n.span.start, "end": n.span.end, "line": 1} for n in nodes],
                         program.provenance["source_spans"])
        self.assertEqual(["clause_0", "clause_1"], [g["id"] for g in program.target_schema["groups"]])
        self.assertFalse(program.target_schema.get("globally_distinct"))
        draw, damage, gain = program.effects
        self.assertEqual(("draw", "$target_group.clause_0.0", True),
                         (draw["op"], draw["player"], draw["private"]))
        self.assertEqual(("damage", "$source", "$target_group.clause_1.0"),
                         (damage["op"], damage["source"], damage["target"]))
        self.assertEqual(("life", "$controller"), (gain["op"], gain["player"]))
        for value in (draw["count"], damage["amount"], gain["delta"]):
            self.assertEqual(ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_MANA_COLOR_COUNT, schema_version=6),
                             ScalarEffectAmountSpec.from_dict(value))
        recognizers = _closed_effect_recognizers()
        self.assertTrue(is_closed_composed_spell_effect_program(program, component_recognizers=recognizers))
        changed = [dict(effect) for effect in program.effects]
        changed[1]["target"] = draw["player"]
        self.assertFalse(is_closed_composed_spell_effect_program(
            replace(program, effects=changed), component_recognizers=recognizers))
        remaining = tuple(dep for dep in program.capability_dependencies if dep != MANA_COLOR_AMOUNT_CAPABILITY)
        stripped = replace(program, capability_dependencies=remaining,
            capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
        denied = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(denied["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + MANA_COLOR_AMOUNT_CAPABILITY, denied["blockers"])
        for old, new in (("this spell", "that spell"), ("Together as One deals", "Target creature deals"),
                         ("you gain X life", "you may gain X life"), ("any target", "another target")):
            neighbor = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertTrue(compile_oracle_card(neighbor, **options).material_residuals, new)

    def test_actual_payment_and_private_draw_keep_the_same_count_for_damage_and_life(self):
        for index, (payment, modifier, colors, damage_seat) in enumerate((
            ("WUBRGC", None, "WUBRG", "C"),
            ("WWRRCC", None, "WR", "B"),
            ("CCCCCC", None, "", "C"),
            ("WUBRG", "Goblin Electromancer", "WUBRG", "C"),
            ("WUBRGCC", "Sphere of Resistance", "WUBRG", "C"),
            ("", "Omniscience", "", "C"),
        )):
            with self.subTest(payment=payment, modifier=modifier):
                game = self.session(732310 + index)
                spell = self.add(game.engine, "Together as One", zone="hand")
                if modifier:
                    self.assert_closed(game, self.add(game.engine, modifier))
                lands = self.lands(game, payment)
                top = [self.add(game.engine, "Generic Bound Growth", seat="B", zone="library",
                                ref=f"private-card-{i}") for i in range(5)]
                scenario.prepare_checkpoint(self, game, spell)
                hand = set(game.state.players["B"].zones["hand"])
                offer = self.action(game, "A", spell)
                self.assertEqual([(1, 1), (1, 1)], [(g["min"], g["max"]) for g in offer["target_schema"]["groups"]])
                command = {"action_id": offer["id"], "targets": ["B", damage_seat], "pay": "auto"}
                if modifier == "Omniscience":
                    command["cost_option"], = (row["id"] for row in offer["cost_options"]
                                                if row["id"].startswith("battlefield-alternative:"))
                assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": ["B"]})
                if lands:
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                        {**command, "targets": [lands[0].ref, "B"]})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                original, = game.state.stack
                self.assertEqual(tuple(colors), original.mana_colors_spent)
                self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                count = len(colors)
                drawn = set(game.state.players["B"].zones["hand"]) - hand
                self.assertEqual(count, len(drawn))
                self.assertEqual({card.object_id for card in top[len(top) - count:]}, drawn)
                self.assertEqual([40 + count, 40 - count], [game.state.players[seat].life for seat in ("A", damage_seat)])
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                for seat in "ABCD":
                    packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
                    for oid in drawn:
                        self.assertEqual(seat == "B", game.state.cards[oid].ref in json.dumps(packet))
                self.replay(game, load=True)

    def test_a_fifth_available_color_cannot_be_overpaid_or_counted_without_spending(self):
        game = self.session(732319)
        spell = self.add(game.engine, "Together as One", zone="hand")
        lands = self.lands(game, "WUBRGCC")
        scenario.prepare_checkpoint(self, game, spell)
        for land in lands:
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = (row for row in rows if row["id"].startswith(f"activate:{land.ref}:"))
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"]})
        command = {"action_id": self.action(game, "A", spell)["id"], "pay": "manual", "targets": ["B", "C"]}
        payment = {"W": 1, "U": 1, "B": 1, "R": 1, "C": 2}
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
            {**command, "payment": {**payment, "G": 1}})
        hand = len(game.state.players["B"].zones["hand"])
        scenario.accepted_action(self, game.act, "pilot:A", {**command, "payment": payment})
        self.assertEqual(tuple("WUBR"), game.state.stack[-1].mana_colors_spent)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 4, len(game.state.players["B"].zones["hand"]))
        self.assertEqual([44, 40, 36, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_copy_can_retarget_both_groups_but_inherits_no_spending(self):
        game = self.session(732320)
        spell = self.add(game.engine, "Together as One", zone="hand")
        copy = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        self.lands(game, "WUBRGC")
        self.lands(game, "RR", seat="B")
        scenario.prepare_checkpoint(self, game, spell, copy)
        self.cast_for(game, "A", spell, ["B", "C"])
        self.cast_for(game, "B", copy, [game.state.stack[-1].ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        choose = {"action_id": "choose", "targets": ["D", "A"]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", choose)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {**choose, "targets": ["D"]})
        scenario.accepted_action(self, game.act, "pilot:B", choose)
        original, duplicate = game.state.stack
        self.assertEqual(("spell_copy", ()), (duplicate.kind, duplicate.mana_colors_spent))
        self.assertEqual(tuple("WUBRG"), original.mana_colors_spent)
        before = [len(game.state.players[seat].zones["hand"]) for seat in "ABCD"]
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(before, [len(game.state.players[seat].zones["hand"]) for seat in "ABCD"])
        self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before[1] + 5, len(game.state.players["B"].zones["hand"]))
        self.assertEqual([45, 40, 35, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_one_illegal_target_skips_only_its_clause_and_two_illegal_targets_stop_life_gain(self):
        for index, lost in enumerate(("draw", "damage", "both")):
            with self.subTest(lost=lost):
                game = self.session(732330 + index)
                spell = self.add(game.engine, "Together as One", zone="hand")
                shield = self.add(game.engine, "Lazotep Plating", seat="B", zone="hand")
                creature = self.add(game.engine, "Colossal Dreadmaw", seat="D" if lost == "draw" else "B")
                drawer = "C" if lost == "damage" else "B"
                self.lands(game, "WUBRGC")
                self.lands(game, "UU", seat="B")
                scenario.prepare_checkpoint(self, game, spell, shield)
                self.cast_for(game, "A", spell, [drawer, creature.ref])
                self.cast_for(game, "B", shield)
                self.resolve_top(game)
                hand = len(game.state.players[drawer].zones["hand"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + (5 if lost == "damage" else 0), len(game.state.players[drawer].zones["hand"]))
                self.assertEqual(5 if lost == "draw" else 0, game.state.cards[creature.object_id].marked_damage)
                self.assertEqual(40 if lost == "both" else 45, game.state.players["A"].life)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)
