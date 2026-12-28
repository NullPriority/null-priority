from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from tests.engine_card_fixture_support import bind_witness_methods

"""CR113.6e/601.2e: intrinsic cast conditions precede payment and cast facts."""

import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.public_history_query_model import (
    PUBLIC_HISTORY_QUERY_CAPABILITY, PublicHistoryQuerySpec, controller_spell_color_query, public_history_query_value,
)
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiled_cast_timing import compiled_self_cast_restriction_reason
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionEffectSource, ResolutionContinuousComponent, create_resolution_continuous_effect_components,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.self_cast_restrictions import (
    SELF_CAST_RESTRICTION_CAPABILITY, SelfCastRestrictionHandler,
)
from scripts.build_test_database import build_fixture_database
import test_compound_damage_recipients as controls
import test_temporary_keyword_removal as turn_controls
from native_database_fixture import native_database_teardown, finish_bound_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


CREATURES = ('Illusory Angel', 'Hewed Stone Retainers', 'Skyshroud Condor')
NAMES = (*CREATURES, 'Blizzard')


@bind_witness_methods(controls.CompoundDamageRuntimeTests, "session", "add", "prepare", "checkpoint", "cast", "resolve", "replay", "binding", "actions", "private_replay")
class SelfCastRestrictionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    advance = turn_controls.TemporaryKeywordRemovalRuntimeTests.advance

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'self-cast-restrictions.sqlite3'
        combat = path.with_suffix('.json')
        cards = []
        for i, (name, qualifier) in enumerate([('Open Combat', ''), ('Other Combat', " on an opponent's turn")]):
            cards.append({
                'oracle_id': f'9529b500-311b-4894-a143-40373412a72{i}', 'name': name,
                'mana_cost': '{R}', 'cmc': 1, 'type_line': 'Instant',
                'oracle_text': f'Cast this spell only during combat{qualifier}.\n{name} deals 3 damage to any target.',
                'colors': ['R'], 'color_identity': ['R'], 'keywords': [], 'layout': 'normal',
                'released_at': '2026-01-01', 'legalities': {'commander': 'legal'},
            })
        combat.write_text(json.dumps({'schema_version': 1, 'fixture_kind': 'public_exact-list_card_data',
            'source': 'Constructed combat-window fixtures', 'cards': cards}), encoding='utf-8')
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/precons-finish-cards.json',
            ROOT/'tests/fixtures/self-cast-restriction-cards.json', combat], path)
        finish_bound_native_database(cls, path, deck_name='Intrinsic casting conditions')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def offered(self, session, source):
        return any(row['id'] == 'cast:' + source.ref for row in self.actions(session))

    def combat_game(self, name, active, phase, *, defer_priority=False):
        from quorune.turn_step_owner import TURN_STEPS

        session = self.session(740210)
        source = self.add(session.engine, name, zone='hand')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        self.prepare(session, mana={'R': 2})
        session.engine.permissions.invalidate_current()
        state = session.state
        state.pending_decision = None
        state.active_player = state.last_normal_turn_player = active
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player=active)
        state.phase_index = next(i for i, pair in enumerate(TURN_STEPS) if pair[0] == phase)
        state.phase, state.step = TURN_STEPS[state.phase_index]
        state.priority_passes = []
        if not defer_priority:
            self.start_combat_priority(session)
        return session, source, private

    def start_combat_priority(self, session):
        # Construct the first offer and replay checkpoint from the same complete fixture.
        session.engine._grant_priority('A')
        session.engine.pump()
        self.assertEqual(['pilot:A'], session.pending_principals())
        self.checkpoint(session)

    def test_protected_goad_combat_replay(self):
        session, source, private = self.combat_game('Take the Bait', 'B', 'combat', defer_priority=True)
        session.state.players['A'].mana_pool.update({'R': 1, 'W': 1, 'C': 2})
        self.start_combat_priority(session)
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:C', {'action_id': 'cast:' + source.ref, 'pay': 'auto'})
        self.assertTrue(self.offered(session, source))
        self.cast(session, 'A', source, [])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, session.state.extra_combat_phases)
        self.assertEqual('B', session.state.active_player)
        self.private_replay(session, private)

    def test_protected_goad_combat_mutation_and_withdrawal(self):
        from quorune.extra_combat_model import protected_goad_combat_effects, protected_goad_combat_dependencies

        effects = protected_goad_combat_effects()
        self.assertTrue(protected_goad_combat_dependencies(effects, None))
        self.assertFalse(protected_goad_combat_dependencies(effects[1:], None))
        self.assertFalse(protected_goad_combat_dependencies(
            ({**effects[0], 'damage_kind': 'any'}, *effects[1:]), None))
        record = self.db.lookup('Take the Bait')
        self.assertEqual('exact', compile_oracle_card(record, capability_registry=self.registry,
            capability_profile='commander_review').status)
        for cap in ('combat.goad.fixed_instruction', 'turn.phase.extra_combat_after_current',
                    'damage.prevention.persistent_amount'):
            raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
            next(row for row in raw['capabilities'] if row['id'] == cap).update(
                status='blocked', blockers=['withdrawn combat authority'])
            self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=CapabilityRegistry(raw),
                capability_profile='commander_review').status)

    def test_end_combat_exiles_stack_and_retains_lock(self):
        from quorune.rules.temporary_cast_restrictions import active_temporary_cast_restrictions

        session, source, private = self.combat_game('Mandate of Peace', 'B', 'combat', defer_priority=True)
        session.state.players['A'].mana_pool.update({'W': 1, 'C': 1})
        self.start_combat_priority(session)
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:C', {'action_id': 'cast:' + source.ref, 'pay': 'auto'})
        self.cast(session, 'A', source, [])
        self.assertFalse(active_temporary_cast_restrictions(session.engine, 'B'))
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertFalse(session.state.stack)
        self.assertEqual('exile', session.state.cards[source.object_id].zone)
        self.assertEqual('postcombat_main', session.state.phase)
        self.assertFalse(active_temporary_cast_restrictions(session.engine, 'A'))
        for seat in 'BCD':
            self.assertTrue(active_temporary_cast_restrictions(session.engine, seat))
        self.private_replay(session, private)

    def test_end_combat_negative_and_withdrawal(self):
        from quorune.rules.extra_turn_shapes import validate_versioned_end_turn
        with self.assertRaises(ValueError):
            validate_versioned_end_turn({'op': 'end_turn', 'end_turn_version': 2, 'extra': True})
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(row for row in raw['capabilities'] if row['id'] == 'turn.phase.end_combat').update(
            status='blocked', blockers=['withdrawn combat authority'])
        self.assertNotEqual('exact', compile_oracle_card(self.db.lookup('Mandate of Peace'),
            capability_registry=CapabilityRegistry(raw), capability_profile='commander_review').status)

    def test_remaining_combat_windows_rollback(self):
        for name, active, phase in (
            ('Spinal Embrace', 'A', 'postcombat_main'),
            ('Cauldron Dance', 'B', 'precombat_main'),
            ('Wake the Dead', 'A', 'combat'),
            ('Take the Bait', 'A', 'combat'),
            ('Mandate of Peace', 'B', 'postcombat_main'),
        ):
            with self.subTest(name=name):
                session, source, _ = self.combat_game(name, active, phase, defer_priority=True)
                session.state.players['A'].mana_pool.update(dict(C=6, U=2, B=2, W=1, R=1))
                seat = 'B' if name == 'Spinal Embrace' else 'A'
                zone = 'battlefield' if seat == 'B' else 'graveyard'
                target = self.add(session.engine, 'Generic Bound Body', seat=seat, zone=zone)
                self.start_combat_priority(session)
                self.assertFalse(self.offered(session, source))
                before = authoritative_state_hash(session.state)
                targets = [] if name in ('Take the Bait', 'Mandate of Peace', 'Wake the Dead') else [target.ref]
                self.assertFalse(session.act('pilot:A', {'action_id': 'cast:' + source.ref,
                    'targets': targets, 'pay': 'auto'}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))

    def test_combat_remaining_originals(self):
        for name in ('Spinal Embrace', 'Wake the Dead', 'Mandate of Peace', 'Cauldron Dance'):
            with self.subTest(name=name):
                ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry,
                    capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)

    def test_combat_normal_action(self):
        for name, active in [('Open Combat', 'A'), ('Open Combat', 'B'), ('Other Combat', 'B')]:
            with self.subTest(name=name, active=active):
                session, source, _ = self.combat_game(name, active, 'combat')
                self.assertTrue(self.offered(session, source))
                self.cast(session, 'A', source, ['B'])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(37, session.state.players['B'].life)

    def test_combat_departure_shape(self):
        from quorune.rules.combat_departure import BODIES, template, node_capabilities

        for body in BODIES:
            with self.subTest(body=body):
                self.assertIsNone(template(body.replace("next end step", "your next end step")))
                _, effects, target, mechanics = template(body).compiled()
                self.assertTrue(node_capabilities(effects=effects, target_schema=target, mechanic_ids=mechanics))
                self.assertFalse(node_capabilities(effects=effects, target_schema={**target, "count": 2},
                                                   mechanic_ids=mechanics))
                self.assertFalse(node_capabilities(effects=effects[:-1], target_schema=target,
                                                   mechanic_ids=mechanics))

    def test_combat_departure_replay(self):
        for name in ("Spinal Embrace", "Wake the Dead", "Cauldron Dance"):
            with self.subTest(name=name):
                session, spell, private = self.combat_game(name, "B", "combat", defer_priority=True)
                steal = name == "Spinal Embrace"
                multiple = name == "Wake the Dead"
                target = self.add(session.engine, "Generic Bound Body", seat="B" if steal else "A",
                                  zone="battlefield" if steal else "graveyard")
                if steal:
                    target.tapped = True
                second = self.add(session.engine, "Generic Bound Body", seat="A",
                                  zone="graveyard" if multiple else "hand", ref="departure-second")
                if multiple:
                    from quorune.rules.fixed_homogeneous_target_set_capability_shapes import (
                        announced_target_runtime_dependencies,
                    )
                    program, = (p for p in session.engine.semantics.programs_for_oracle(spell.oracle_id)
                                if p.event == "resolve")
                    self.assertTrue(announced_target_runtime_dependencies(program))
                    with self.assertRaises(ValueError):
                        announced_target_runtime_dependencies(replace(program, target_schema={**program.target_schema, "count": 1}))
                session.state.players["A"].mana_pool.update(dict(C=6, U=2, B=2, R=1))
                self.start_combat_priority(session)
                command = {"action_id": "cast:" + spell.ref, "pay": "auto", "targets": [target.ref]}
                if multiple:
                    command.update(x=2, targets=[target.ref, second.ref])
                assert_rejected_action_preserves_state_hash(self, session, "pilot:A", {**command, "targets": [second.ref]})
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                session = self.replay(session, load=True)
                choice = self.resolve(session)
                if not steal and not multiple:
                    self.assertIsNotNone(choice)
                    result = session.act("pilot:A", {"action_id": "choose", "card": second.ref})
                    self.assertTrue(result.ok, result.summary)
                cards = session.state.cards
                body = cards[target.object_id]
                self.assertEqual(("battlefield", "A", False), (body.zone, body.controller, body.tapped))
                if not steal:
                    self.assertEqual("battlefield", cards[second.object_id].zone)
                life = session.state.players["A"].life
                gain = session.engine._numeric_stat(body.object_id, "toughness") if steal else 0
                if multiple:
                    self.advance(session, lambda s: s.state.pending_decision is not None
                                 and s.state.pending_decision.kind == "semantic.choice")
                    self.assertEqual(["pilot:A"], session.pending_principals())
                    session = self.replay(session, load=True)
                    frozen = authoritative_state_hash(session.state)
                    duplicate = session.state.cards[target.object_id].ref
                    self.assertFalse(session.act("pilot:A", {"action_id": "choose",
                        "cards": [duplicate, duplicate]}).ok)
                    self.assertEqual(frozen, authoritative_state_hash(session.state))
                    ordered = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": [
                        session.state.cards[second.object_id].ref,
                        session.state.cards[target.object_id].ref,
                    ]})
                self.advance(session, lambda s: s.state.step == "end_step" and not s.state.stack
                             and not s.state.pending_trigger_batches)
                cards = session.state.cards
                self.assertEqual("graveyard" if steal or multiple else "hand", cards[target.object_id].zone)
                if not steal:
                    self.assertEqual("graveyard", cards[second.object_id].zone)
                self.assertEqual(life + gain, session.state.players["A"].life)
                self.private_replay(session, private)

    def test_combat_rejection(self):
        for name, active, phase in [('Open Combat', 'B', 'postcombat_main'),
                                    ('Other Combat', 'A', 'combat'),
                                    ('Other Combat', 'B', 'precombat_main')]:
            with self.subTest(name=name, active=active, phase=phase):
                session, source, _ = self.combat_game(name, active, phase)
                self.assertFalse(self.offered(session, source))
                before = authoritative_state_hash(session.state)
                result = session.act('pilot:A', {'action_id': 'cast:' + source.ref,
                    'targets': ['B'], 'pay': 'auto'})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))

    def test_combat_rollback_replay(self):
        session, source, private = self.combat_game('Other Combat', 'B', 'combat')
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:D', {'action_id': 'cast:' + source.ref,
            'targets': ['B'], 'pay': 'auto'})
        self.cast(session, 'A', source, ['B'])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(37, session.state.players['B'].life)
        self.private_replay(session, private)

    def test_combat_withdrawal(self):
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        raw['capabilities'] = [row for row in raw['capabilities'] if row['id'] != SELF_CAST_RESTRICTION_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        for name in ('Open Combat', 'Other Combat'):
            record = self.db.lookup(name)
            self.assertEqual('exact', compile_oracle_card(record, capability_registry=self.registry,
                capability_profile='commander_review').status)
            self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=withheld,
                capability_profile='commander_review').status)

    def test_combat_mutation(self):
        with patch('quorune.cast_timing.CombatCastWindow.permits', return_value=True):
            session, source, _ = self.combat_game('Other Combat', 'A', 'combat')
            self.assertTrue(self.offered(session, source))

    def test_combat_native_parity(self):
        from quorune.cast_timing import CombatCastWindow, CombatTurn

        for turn in CombatTurn:
            window = CombatCastWindow(turn)
            self.assertEqual(window, CombatCastWindow.from_dict(window.to_dict()))
            for bad in ({'turn': 'own'}, {'schema_version': True}, {'extra': 0}):
                with self.assertRaises(ValueError):
                    CombatCastWindow.from_dict({**window.to_dict(), **bad})
            for active in ('A', 'B'):
                session, _, _ = self.combat_game('Open Combat', active, 'combat')
                for phase in ('combat', 'postcombat_main', 'combat'):
                    session.state.phase = phase
                    expected = phase == 'combat' and (turn == CombatTurn.ANY or active == 'B')
                    self.assertEqual(expected, window.permits(session.state, 'A'))

    def priority(self, session, seat):
        for _ in range(8):
            if session.state.priority_player == seat:
                return
            result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(result.ok, result.summary)
        self.fail('Expected ordinary priority for ' + seat)

    def test_original_creatures_cannot_count_themselves_and_cast_after_real_prior_spell(self):
        for index, name in enumerate(CREATURES):
            with self.subTest(name=name):
                self.creature_witness(name, index)

    def creature_witness(self, name, index):
        session = self.session(740100 + index)
        source = self.add(session.engine, name, zone='hand')
        bolt = self.add(session.engine, 'Lightning Bolt', zone='hand')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, session, mana={'R': 2, 'U': 4, 'C': 8})
        self.assertFalse(self.offered(session, source))
        command = {'action_id': 'cast:' + source.ref, 'pay': 'auto'}
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:A', command)
        self.cast(session, 'A', bolt, ['B'])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(37, session.state.players['B'].life)
        self.assertTrue(self.offered(session, source))
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:D', command)
        result = scenario.accepted_action(self, session.act, 'pilot:A', command)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield', session.state.cards[source.object_id].zone)
        self.private_replay(session, private)

    def test_original_angel_restriction_is_enforced_before_payment(self):
        self.creature_witness('Illusory Angel', 8)

    def test_original_angel_has_complete_nonempty_restriction_program(self):
        session = self.session(740118)
        source = self.add(session.engine, 'Illusory Angel', zone='hand')
        ir = compile_oracle_card(self.db.lookup('Illusory Angel'), capability_registry=self.registry,
            capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertTrue(self.binding(session, source)['strict_capability_ready'])
        self.assertTrue(any(program.event == 'cast.restriction' and program.handlers
            for program in session.engine.semantics.programs_for_oracle(source.oracle_id)))

    def test_fresh_guard_omission_is_killed(self):
        method = 'test_original_angel_restriction_is_enforced_before_payment'
        with patch('quorune.rules.casting.proposal.compiled_self_cast_restriction_reason', return_value=None):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()

    def test_fresh_compiler_omission_is_killed(self):
        method = 'test_original_angel_has_complete_nonempty_restriction_program'
        with patch('quorune.compiler.self_cast_restriction_nodes.self_cast_restriction_nodes', return_value=None):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()

    def test_original_blizzard_uses_current_snow_land_control_and_stale_offers(self):
        for stale in (True, False):
            with self.subTest(stale=stale):
                session = self.session(740140 + stale)
                source = self.add(session.engine, 'Blizzard', zone='hand')
                snow = self.add(session.engine, 'Snow-Covered Plains', seat='B')
                self.add(session.engine, 'Plains')
                annex = self.add(session.engine, 'Annex', zone='hand')
                bounce = self.add(session.engine, 'Boomerang', zone='hand')
                private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
                scenario.prepare_checkpoint(self, session, mana={'G': 2, 'U': 8, 'C': 10})
                command = {'action_id': 'cast:' + source.ref, 'pay': 'auto'}
                self.assertFalse(self.offered(session, source))
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act('pilot:A', command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.cast(session, 'A', annex, [snow.ref])
                self.assertFalse(self.offered(session, source))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(('B', 'A'), (snow.owner, session.state.cards[snow.object_id].controller))
                self.assertTrue(self.offered(session, source))
                if not stale:
                    self.cast(session, 'A', source)
                self.cast(session, 'A', bounce, [snow.ref])
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual('hand', session.state.cards[snow.object_id].zone)
                self.assertEqual('graveyard', session.state.cards[annex.object_id].zone)
                if stale:
                    self.assertFalse(self.offered(session, source))
                    assert_rejected_action_preserves_state_hash(self, session, 'pilot:A', command)
                    self.assertEqual('hand', session.state.cards[source.object_id].zone)
                else:
                    self.assertEqual('battlefield', session.state.cards[source.object_id].zone)
                self.private_replay(session, private)

    def test_opponents_prior_spell_does_not_qualify_but_casters_pending_spell_does(self):
        session = self.session(740160)
        source = self.add(session.engine, 'Illusory Angel', zone='hand')
        foreign = self.add(session.engine, 'Lightning Bolt', seat='B', zone='hand', ref='foreign-prior-bolt')
        own = self.add(session.engine, 'Lightning Bolt', zone='hand', ref='own-prior-bolt')
        self.add(session.engine, 'Vedalken Orrery')
        self.prepare(session, mana={'U': 2, 'R': 1, 'C': 5})
        session.state.players['B'].mana_pool['R'] = 1
        self.checkpoint(session)
        self.priority(session, 'B')
        self.cast(session, 'B', foreign, ['D'])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(37, session.state.players['D'].life)
        self.assertFalse(self.offered(session, source))
        self.cast(session, 'A', own, ['B'])
        self.assertTrue(self.offered(session, source))
        self.cast(session, 'A', source)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield', session.state.cards[source.object_id].zone)
        self.assertEqual(37, session.state.players['B'].life)
        self.replay(session, load=True)

    def test_countered_prior_spell_still_qualifies_original_retainers(self):
        session = self.session(740161)
        source = self.add(session.engine, 'Hewed Stone Retainers', zone='hand')
        bolt = self.add(session.engine, 'Lightning Bolt', zone='hand')
        counter = self.add(session.engine, 'Counterspell', seat='B', zone='hand')
        self.prepare(session, mana={'R': 1, 'C': 5})
        session.state.players['B'].mana_pool['U'] = 2
        self.checkpoint(session)
        self.cast(session, 'A', bolt, ['B'])
        target = session.state.stack[-1].ref
        self.priority(session, 'B')
        self.cast(session, 'B', counter, [target])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(40, session.state.players['B'].life)
        self.assertEqual('graveyard', session.state.cards[bolt.object_id].zone)
        self.assertTrue(self.offered(session, source))
        self.cast(session, 'A', source)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield', session.state.cards[source.object_id].zone)

    def test_registered_adapter_uses_actual_caster_without_changing_card_ownership(self):
        session = self.session(740162)
        source = self.add(session.engine, 'Blizzard', zone='hand')
        self.add(session.engine, 'Snow-Covered Plains', seat='B')
        before = authoritative_state_hash(session.state)
        self.assertEqual('self_cast_condition', compiled_self_cast_restriction_reason(session.engine, 'A', source))
        self.assertIsNone(compiled_self_cast_restriction_reason(session.engine, 'B', source))
        with self.assertRaises(SemanticNodeError):
            compiled_self_cast_restriction_reason(session.engine, 'X', source)
        self.assertEqual(('A', 'A'), (source.owner, source.controller))
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_selected_face_and_face_down_spell_use_their_proposed_characteristics(self):
        session = self.session(740165)
        source = self.add(session.engine, 'Generic Restricted Front // Generic Unrestricted Back', zone='hand')
        scenario.prepare_checkpoint(self, session, mana={'G': 1, 'U': 1, 'C': 3})
        self.assertTrue(self.binding(session, source)['strict_capability_ready'])
        rows = self.actions(session)
        self.assertFalse(any(row['id'] == 'cast:' + source.ref
            or row['id'].endswith(':face:Generic Restricted Front') for row in rows))
        back = next(row for row in rows if row['id'].endswith(':face:Generic Unrestricted Back'))
        result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': back['id'], 'pay': 'auto'})
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield', session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

        session = self.session(740166)
        source = self.add(session.engine, 'Generic Intrinsic Restriction Morph', zone='hand')
        scenario.prepare_checkpoint(self, session, mana={'G': 1, 'C': 3})
        self.assertTrue(self.binding(session, source)['strict_capability_ready'])
        self.assertFalse(self.offered(session, source))
        self.assertTrue(any(row['id'] == 'cast-morph:' + source.ref for row in self.actions(session)))
        result = session.act('pilot:A', {'action_id': 'cast-morph:' + source.ref, 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.state.cards[source.object_id].face_down)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[source.object_id].face_down)
        self.assertEqual('battlefield', session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_original_blizzard_keeps_legality_locked_when_snow_land_pays_mana_cost(self):
        session = self.session(740164)
        source = self.add(session.engine, 'Blizzard', zone='hand')
        snow = self.add(session.engine, 'Wild Cantor', ref='sole-snow-land-mana-source')
        # A legal starting characteristic state uses the existing layer-four owner.
        # The adjacent conditional-Flash witness uses the same represented seam.
        create_resolution_continuous_effect_components(session.engine,
            source=ResolutionEffectSource(stack_ref='S-snow-land-mana-boundary'), targets=(snow,),
            components=(ResolutionContinuousComponent(Layer.TYPE, '4', (
                ContinuousOperation('add_types', ('land',), field='card_types'),
                ContinuousOperation('add_types', ('snow',), field='supertypes'),)),))
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        flyer = self.add(session.engine, 'Grizzly Bears', seat='B', ref='blizzard-flying-bear')
        flyer.counters['flying'] = 1
        flyer.tapped = True
        ground = self.add(session.engine, 'Grizzly Bears', seat='B', ref='blizzard-grounded-bear')
        ground.tapped = True
        scenario.prepare_checkpoint(self, session, mana={'G': 1})
        self.assertIn('Snow', session.engine._effective_card_data(snow)['type_line'])
        self.assertIn('Land', session.engine._effective_card_data(snow)['type_line'])
        self.assertTrue(self.offered(session, source))
        result = session.act('pilot:A', {'action_id': 'cast:' + source.ref, 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('graveyard', session.state.cards[snow.object_id].zone)
        self.assertEqual('stack', session.state.cards[source.object_id].zone)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield', session.state.cards[source.object_id].zone)
        self.advance(session, lambda s: s.state.active_player == 'B' and s.state.step == 'upkeep')
        self.assertTrue(session.state.cards[flyer.object_id].tapped)
        self.assertFalse(session.state.cards[ground.object_id].tapped)
        self.private_replay(session, private)

    def test_minimum_capabilities_and_compiler_producer_cannot_be_omitted(self):
        session = self.session(740163)
        source = self.add(session.engine, 'Blizzard', zone='hand')
        program, = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if p.event == 'cast.restriction']
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict'])
        for cap in (SELF_CAST_RESTRICTION_CAPABILITY, 'continuous.characteristics.fixed_public_state'):
            with self.subTest(cap=cap):
                deps = tuple(x for x in program.capability_dependencies if x != cap)
                changed = replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile='commander_review')
                self.assertFalse(bound['strict'])
                self.assertIn('capability:undeclared_runtime_dependency:' + cap, bound['blockers'])
                raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
                next(row for row in raw['capabilities'] if row['id'] == cap).update(status='blocked', blockers=['withdrawn self-cast authority'])
                ir = compile_oracle_card(self.db.lookup('Blizzard'), capability_registry=CapabilityRegistry(raw),
                    capability_profile='commander_review')
                self.assertNotEqual('exact', ir.status)
        with patch('quorune.compiler.self_cast_restriction_nodes.self_cast_restriction_nodes', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(self.db.lookup('Blizzard'),
                capability_registry=self.registry, capability_profile='commander_review').status)

    def test_closed_descriptors_and_nearest_unrepresented_conditions(self):
        ir = compile_oracle_card(self.db.lookup('Blizzard'), capability_registry=self.registry,
            capability_profile='commander_review')
        descriptor, = next(node for node in ir.faces[0].nodes if node.event == 'cast.restriction').handlers
        handler = SelfCastRestrictionHandler()
        for field, value in (('schema_version', True), ('event', 'cast.permission'), ('future', 1)):
            with self.subTest(field=field), self.assertRaises((ValueError, TypeError)):
                handler.validate({**descriptor, field: value})
        green = "Cast this spell only if you've cast another green spell this turn."
        prior = self.db.lookup('Hewed Stone Retainers')
        self.assertEqual("exact", compile_oracle_card(
            replace(prior, oracle_text=green), capability_registry=self.registry,
            capability_profile='commander_review').status)
        for text in (green.replace("green", "blue"), green.replace("this turn", "last turn"),
                'Cast this spell only if you control a snow creature.',
                'Cast this spell only if you reveal a card.',
                'Cast this spell only if you control a snow land and have gained life this turn.'):
            with self.subTest(text=text):
                row = replace(self.db.lookup('Hewed Stone Retainers'), oracle_text=text)
                self.assertNotEqual('exact', compile_oracle_card(row, capability_registry=self.registry,
                    capability_profile='commander_review').status)

    def test_four_originals_have_complete_admission_with_nonempty_condition_programs(self):
        for index, name in enumerate(NAMES):
            with self.subTest(name=name):
                session = self.session(740120 + index)
                source = self.add(session.engine, name, zone='hand')
                ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry,
                    capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                self.assertTrue(self.binding(session, source)['strict_capability_ready'])
                programs = session.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertTrue(any(program.event == 'cast.restriction' and program.handlers
                    for program in programs))


@bind_witness_methods(SelfCastRestrictionTests, "actions", "offered", "private_replay", "advance")
class PriorSpellColorTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Talara's Battalion"

    def setUp(self):
        self.use_selected_catalog()

    def world(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, self.name, zone="hand")
        self.assertEqual("08c7a6f5-7e25-4f8d-9e4a-aec7248e45fa", source.oracle_id)
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        secret = self.add(game.engine, "Forest", seat="C", zone="hand", ref="prior-color-private")
        return game, source, secret

    def denied(self, game, source):
        self.priority(game, "A")
        self.assertEqual("self_cast_condition", compiled_self_cast_restriction_reason(
            game.engine, "A", game.state.cards[source.object_id]))
        self.assertFalse(self.offered(game, source))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "cast:" + source.ref, "pay": "auto"})

    def test_complete_restriction_requires_precise_controller_history_authority(self):
        from quorune.replacement.immutable import thaw_value

        game, source, _ = self.world(740309)
        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual((), tuple(self.db.rulings(card)))
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "cast.restriction"]
        descriptor, = thaw_value(program.handlers)
        condition = descriptor["source_condition"]
        self.assertEqual(("history_count_at_least", 1), (condition["kind"], condition["amount"]))
        self.assertEqual(controller_spell_color_query("G").to_dict(), condition["history_query"])
        for changed in ({"amount": 0}, {"kind": "history_count_at_most"},
                        {"history_query": controller_spell_color_query("R").to_dict()}):
            with self.subTest(changed=changed), self.assertRaises(SemanticNodeError):
                SelfCastRestrictionHandler().validate({**descriptor, "source_condition": {**condition, **changed}})
        self.assertIn(PUBLIC_HISTORY_QUERY_CAPABILITY, program.capability_dependencies)
        retained = tuple(cap for cap in program.capability_dependencies if cap != PUBLIC_HISTORY_QUERY_CAPABILITY)
        closure = self.registry.closure(retained, profile="commander_review").to_dict()
        stripped = replace(program, capability_dependencies=retained, capability_closure=closure,
                           provenance={**program.provenance, "capability_closure_fingerprint": closure["fingerprint"]})
        bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + PUBLIC_HISTORY_QUERY_CAPABILITY, bound["blockers"])

    def test_controller_color_count_is_sealed_and_old_queries_keep_their_wire_shape(self):
        from types import SimpleNamespace
        from quorune.turn_history_model import TurnHistory, TurnHistoryEvent

        green = controller_spell_color_query("G")
        self.assertEqual(green, PublicHistoryQuerySpec.from_dict(green.to_dict()))
        ordinary = PublicHistoryQuerySpec("spell_cast")
        self.assertNotIn("spell_color", ordinary.to_dict())
        for changes in ({"schema_version": 1}, {"spell_color": "green"}, {"spell_color": None},
                        {"relation": "opponents"}, {"event": "creature_died"}, {"types_any": ["creature"]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                PublicHistoryQuerySpec.from_dict({**green.to_dict(), **changes})
        event = TurnHistoryEvent("spell_cast", actor="A", object_incarnation="first", spell_colors=("W", "G"))
        unknown = replace(event, object_incarnation="unknown", spell_colors=None)
        state = SimpleNamespace(turn_sequence=3, players={"A": SimpleNamespace(in_game=True)})
        for history, expected in (
            (TurnHistory(turn_sequence=3, events=[unknown]), None),
            (TurnHistory(turn_sequence=3, spell_color_history_version=1, events=[event, unknown]), None),
            (TurnHistory(turn_sequence=2, spell_color_history_version=1, events=[event]), None),
            (TurnHistory(turn_sequence=3, spell_color_history_version=1, events=[event]), 1),
            (TurnHistory(turn_sequence=3, spell_color_history_version=1,
                         events=[replace(event, spell_colors=())]), 0),
        ):
            state.turn_history = history
            self.assertEqual(expected, public_history_query_value(state, "A", green))

    def test_paid_cast_after_green_or_multicolor_spell_and_denial_before_payment(self):
        for index, (name, mana) in enumerate((("Grizzly Bears", {"C": 2, "G": 2}),
                                              ("Watchwolf", {"W": 1, "G": 2, "C": 1}))):
            with self.subTest(prior=name):
                game, source, secret = self.world(740310 + index)
                prior = self.add(game.engine, name, zone="hand")
                scenario.prepare_checkpoint(self, game, prior, mana=mana)
                self.denied(game, source)
                self.cast_for(game, "A", prior, reserve={"G": 1, "C": 1})
                self.assertIsNone(compiled_self_cast_restriction_reason(game.engine, "A", source))
                self.assertFalse(self.offered(game, source))  # Still a creature spell without flash.
                self.assertIsNone(self.resolve(game))
                self.assertTrue(self.offered(game, source))
                command = {"action_id": "cast:" + source.ref, "pay": "manual", "payment": {"G": 1, "C": 1}}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "payment": {"G": 1}})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[source.object_id]
                self.assertEqual("battlefield", current.zone)
                self.assertIn("trample", game.engine._combat_keywords(current))
                self.private_replay(game, secret)

    def test_opponents_green_spell_and_own_green_copy_do_not_unlock_casting(self):
        game, source, secret = self.world(740312)
        original = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        copier = self.add(game.engine, "Reverberate", zone="hand")
        self.add(game.engine, "Vedalken Orrery")
        game.state.players["B"].mana_pool.update(G=1)
        scenario.prepare_checkpoint(self, game, mana={"R": 2, "G": 1, "C": 1})
        self.cast_for(game, "B", original, [target.ref])
        self.denied(game, source)
        self.cast_for(game, "A", copier, [game.state.stack[-1].ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose"})
        copy, = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual("A", copy.controller)
        self.assertEqual({"G"}, game.engine._source_colors_for_ref(copy.ref))
        self.denied(game, source)
        self.assertIsNone(self.resolve(game))
        self.denied(game, source)
        self.private_replay(game, secret)

    def test_countered_green_cast_counts_until_the_turn_changes(self):
        game, source, secret = self.world(740313)
        prior = self.add(game.engine, "Grizzly Bears", zone="hand")
        response = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery")
        self.add(game.engine, "Forest")
        self.add(game.engine, "Plains")
        game.state.players["B"].mana_pool.update(U=2)
        scenario.prepare_checkpoint(self, game, mana={"G": 2, "C": 2})
        self.cast_for(game, "A", prior)
        self.cast_for(game, "B", response, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[prior.object_id].zone)
        self.assertTrue(self.offered(game, source))
        turn = game.state.turn_sequence
        self.advance(game, lambda current: current.state.turn_sequence > turn
                     and current.state.pending_decision is not None and current.state.pending_decision.kind == "priority")
        self.denied(game, source)
        self.private_replay(game, secret)

    def test_trample_requires_lethal_to_the_blocker_before_player_damage(self):
        game = self.session(740314)
        source = self.add(game.engine, self.name)
        source.acquired_control_turn_count = -1
        blocker = self.add(game.engine, "Grizzly Bears", seat="B")
        secret = self.add(game.engine, "Forest", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, game, source, blocker)
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": "block", "blocks": {blocker.ref: source.ref}})
        self.until(game, lambda s: s.state.phase == "postcombat_main"
                   or s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.damage")
        if game.state.phase != "postcombat_main":
            assignments = [{"source": source.ref, "target": blocker.ref, "amount": 1},
                           {"source": source.ref, "target": "B", "amount": 3}]
            command = {"a": "dmg", "assignments": assignments}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
            assignments[0]["amount"] = assignments[1]["amount"] = 2
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.assertEqual(2, game.state.cards[source.object_id].marked_damage)
        self.assertEqual(38, game.state.players["B"].life)
        self.private_replay(game, secret)
