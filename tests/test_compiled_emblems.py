from __future__ import annotations

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from raw_semantic_program import raw_semantic_program
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.replacement.immutable import thaw_value
from quorune.rules.conditional_artifact_results import ANIMATION_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from unittest.mock import patch

from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_granted_skulk import record
from quorune.record import authoritative_state_hash
import test_source_self_optional_results as source_fixture
import test_emblem_creation as creation_fixture


class CompiledEmblemValueTests(unittest.TestCase):
    def specification(self):
        from quorune.emblem_program_model import CompiledEmblemSpec, EmblemAbilityProgram
        return CompiledEmblemSpec('fixture:emblem-parent', (EmblemAbilityProgram(
            semantic_key='fixture:emblem-parent:trigger:granted:emblem:1', kind='triggered', event='creature.enter',
            text='Whenever a creature you control enters, draw a card.',
            capabilities=('object.emblem.compiled_abilities', 'zone.draw.library_to_hand')),))

    def test_reference_schema_and_independent_runtime_minimum_are_closed(self):
        from copy import deepcopy
        from quorune.emblem_program_model import CompiledEmblemSpec, compiled_emblem_runtime_dependencies
        spec = self.specification()
        effect = {'op': 'create_compiled_emblem', 'controller': '$controller', 'emblem': spec.to_dict()}
        required = compiled_emblem_runtime_dependencies(raw_semantic_program(effects=(effect,), coverage=(),
            active_zone='battlefield', provenance={}))
        self.assertTrue(set(spec.capabilities) <= set(required))
        for field, value in (('schema_version', True), ('schema_version', 2), ('oracle_id', ''),
                             ('abilities', []), ('unknown', True)):
            data = deepcopy(spec.to_dict());data[field] = value
            with self.subTest(field=field):
                with self.assertRaises((TypeError, ValueError)):
                    CompiledEmblemSpec.from_dict(data)
        for field, value in (('kind', 'activated'), ('event', ''), ('event', 'characteristics.evaluate'), ('capabilities', []), ('unknown', True)):
            data = deepcopy(spec.to_dict());data['abilities'][0][field] = value
            with self.subTest(child_field=field):
                with self.assertRaises((TypeError, ValueError)):
                    CompiledEmblemSpec.from_dict(data)

    def test_unavailable_wrong_source_and_underdeclared_children_fail_before_allocation(self):
        from copy import deepcopy
        from types import SimpleNamespace
        from quorune.emblem_program_model import EMBLEM_CHILD_COVERAGE
        from quorune.emblems import create_compiled_emblem
        from quorune.errors import GameRuleError
        spec = self.specification();reference = spec.abilities[0]
        original = SimpleNamespace(key=reference.semantic_key, oracle_id=spec.oracle_id, active_zone='command',
            event=reference.event, provenance={'granted_only': True}, coverage=(EMBLEM_CHILD_COVERAGE,),
            cost_schema=None, capability_dependencies=reference.capabilities,
            effects=({'op': 'draw', 'player': '$controller', 'count': 1},), handlers=())
        for field, value in (('missing', None), ('key', 'other-program'), ('oracle_id', 'other-source'), ('active_zone', 'battlefield'),
                             ('event', 'spell.cast'), ('coverage', ()), ('provenance', {}),
                             ('capability_dependencies', ('zone.draw.library_to_hand',)), ('trusted', False)):
            host = creation_fixture.EmblemCreationHostFixture();program = deepcopy(original)
            if field not in {'missing', 'trusted'}:
                setattr(program, field, value)
            host.semantics = SimpleNamespace(get=lambda key: None if field == 'missing' else program)
            host.semantic_program_is_current_trusted = lambda p: field != 'trusted'
            before = host.snapshot()
            with self.subTest(field=field):
                with self.assertRaises(GameRuleError):
                    create_compiled_emblem(host, 'A', spec, reason='invalid reference witness')
                self.assertEqual(before, host.snapshot())
        host = creation_fixture.EmblemCreationHostFixture()
        host.semantics = SimpleNamespace(get=lambda key: original)
        host.semantic_program_is_current_trusted = lambda p: True
        create_compiled_emblem(host, 'A', spec, reason='valid reference witness')
        from quorune.emblem_programs import command_emblem_programs
        emblem, = host.state.cards.values()
        self.assertEqual((original,), command_emblem_programs(host.semantics, emblem, program_is_trusted=lambda p: True))
        emblem.object_kind = 'card'
        with self.assertRaises(GameRuleError):
            command_emblem_programs(host.semantics, emblem, program_is_trusted=lambda p: True)

    def test_source_prevention_validates_the_complete_instruction_before_absent_source_noop(self):
        from quorune.source_prevention import source_prevention_dependencies, source_prevention_subject_unavailable
        from quorune.errors import GameRuleError
        descriptor = {'op': 'create_damage_prevention_shield', 'source': '$source', 'subject': '$source.zone_object',
                      'mode': 'all', 'duration': 'until_end_of_turn', 'source_subject_version': 1}
        self.assertEqual(('damage.prevention.persistent_amount',), source_prevention_dependencies(descriptor))
        resolved = {**descriptor, 'source': 'original-source', 'subject': None}
        self.assertTrue(source_prevention_subject_unavailable(None, resolved, actor='A'))
        for field, value in (('source_subject_version', True), ('mode', 'unknown'), ('duration', 'permanent'), ('unknown', True)):
            with self.subTest(field=field):
                with self.assertRaises((TypeError, ValueError)):
                    source_prevention_dependencies({**descriptor, field: value})
                with self.assertRaises(GameRuleError):
                    source_prevention_subject_unavailable(None, {**resolved, field: value}, actor='A')


class CompiledEmblemCompilerTests(unittest.TestCase):
    def test_zero_loyalty_symbol_is_distinct_from_zero_mana(self):
        from quorune.abilities import parse_activated_abilities
        zero, = parse_activated_abilities(card_name='Generic Walker', oracle_text='0: Create a 2/2 white Knight Ally creature token.')
        free, = parse_activated_abilities(card_name='Generic Artifact', oracle_text='{0}: Create a 2/2 white Knight Ally creature token.')
        self.assertEqual(0, zero.loyalty_delta)
        self.assertFalse(zero.uncompiled_costs)
        self.assertIsNone(free.loyalty_delta)

    def test_source_walker_animation_retains_types_and_prevents_damage_to_itself(self):
        text = ('+1: Until end of turn, this planeswalker becomes a 5/5 Human Soldier Ally creature '
                "with indestructible that's still a planeswalker. Prevent all damage that would be dealt to him this turn.")
        ir = compile_oracle_card(record(text, 'Planeswalker — Generic'),
            capability_registry=load_default_capability_registry(), capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(2, len(node.effects))
        self.assertEqual('$source.zone_object', node.effects[0]['card'])

    def test_static_and_triggered_emblem_children_are_bound_to_command_objects(self):
        registry = load_default_capability_registry()
        for body in ('Creatures you control get +1/+1.',
                     'At the beginning of your end step, create a 1/1 white Soldier creature token.'):
            for prefix, type_line in (('', 'Sorcery'), ('−2: ', 'Planeswalker — Generic')):
                with self.subTest(body=body, prefix=prefix):
                    ir = compile_oracle_card(record(prefix + 'You get an emblem with "' + body + '"', type_line),
                        capability_registry=registry, capability_profile='commander_review')
                    self.assertEqual('exact', ir.status, ir.material_residuals)
                    parent, child = ir.faces[0].nodes
                    self.assertEqual('create_compiled_emblem', parent.effects[0]['op'])
                    self.assertEqual('command', child.active_zone)
                    self.assertTrue(child.kind.startswith('granted_'))
                    self.assertIn('compiled-emblem-child', child.runtime_coverage)
                    self.assertEqual(body, child.text)
                    self.assertIn('object.emblem.compiled_abilities', parent.capability_dependencies)

    def test_unknown_emblem_child_keeps_the_whole_parent_residual(self):
        registry = load_default_capability_registry()
        for body in ('Perform an unsupported action.', "Your opponents can't cast noncreature spells."):
            with self.subTest(body=body):
                ir = compile_oracle_card(record('You get an emblem with "' + body + '"', 'Sorcery'),
                    capability_registry=registry, capability_profile='commander_review')
                self.assertNotEqual('exact', ir.status)

    def test_emblem_compiler_omission_is_killed(self):
        from unittest.mock import patch
        with patch('quorune.compiler.emblem_nodes.compiled_emblem_nodes', return_value=None):
            ir = compile_oracle_card(record('You get an emblem with "Creatures you control get +1/+1."', 'Sorcery'),
                capability_registry=load_default_capability_registry(), capability_profile='commander_review')
        self.assertNotEqual('exact', ir.status)


class CompiledEmblemRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(source_fixture.SourceSelfOptionalRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(source_fixture.SourceSelfOptionalRuntimeTests.tearDownClass.__func__)
    session = source_fixture.SourceSelfOptionalRuntimeTests.session
    add = source_fixture.SourceSelfOptionalRuntimeTests.add
    checkpoint = source_fixture.SourceSelfOptionalRuntimeTests.checkpoint
    resolve = source_fixture.SourceSelfOptionalRuntimeTests.resolve
    replay = source_fixture.SourceSelfOptionalRuntimeTests.replay
    prepare = source_fixture.SourceSelfOptionalRuntimeTests.prepare
    cast = source_fixture.SourceSelfOptionalRuntimeTests.cast
    choose = source_fixture.SourceSelfOptionalRuntimeTests.choose
    def assert_closed(self, session, card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        program = compile_best_available_card_program(self.db, self.db.lookup(card.printed_name),
            semantic_registry=session.engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], {
            'card': card.printed_name, 'trust_basis': binding['trust_basis'], 'blockers': binding['blockers'],
            'programs': [(p.ability_id, p.trust_level) for p in session.engine.semantics.programs_for_oracle(card.oracle_id)]})

    def activate(self, session, source, ability):
        for _ in range(12):
            if session.state.priority_player == 'A':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        rows = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered, = [row for row in rows if row['id'] == 'activate:' + source.ref + ':' + ability]
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', {'action_id': offered['id'], 'pay': 'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)

    def test_original_emblem_parents_and_children_have_complete_bindings(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry
        semantics = SemanticRegistry()
        for name in ('Huatli, Radiant Champion', 'Gideon, Ally of Zendikar', 'Ajani, Adversary of Tyrants'):
            with self.subTest(name=name):
                card = self.db.lookup(name)
                register_generated_programs(self.db, semantics, (card,), trust_level='provisional',
                    capability_registry=self.registry, capability_profile='commander_review',
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
                program = compile_best_available_card_program(self.db, card, semantic_registry=semantics,
                    capability_registry=self.registry, capability_profile='commander_review')
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                self.assertTrue(binding['strict_capability_ready'], {'card': name, 'blockers': binding['blockers']})

    def test_original_huatli_emblem_triggers_after_creator_dies_and_replays_private_draw(self):
        session = self.session(402140)
        creator = self.add(session.engine, 'Huatli, Radiant Champion', ref='actual-huatli-emblem-creator')
        creator.counters['loyalty'] = 8
        entrant = self.add(session.engine, 'Generic Optional Ground', zone='hand', ref='actual-emblem-entrant')
        private = self.add(session.engine, 'Generic Bound Growth', seat='D', zone='hand', ref='emblem-private-card')
        self.assert_closed(session, creator)
        self.prepare(session)
        self.checkpoint(session)
        self.activate(session, creator, 'ab3')
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        self.resolve(session)
        emblem, = [card for card in session.state.cards.values() if card.object_kind == 'emblem']
        self.assertEqual(('A', 'A', 'command'), (emblem.owner, emblem.controller, emblem.zone))
        session = self.replay(session, load=True)
        before = len(session.state.players['A'].draw_history)
        self.cast(session, 'A', entrant)
        decision = self.resolve(session)
        self.assertIsNotNone(decision, 'The command-zone emblem did not offer its draw')
        self.assertEqual('semantic.choice', decision.kind)
        self.assertEqual(emblem.object_id, session.state.stack[-1].source_object_id)
        session = self.replay(session, load=True)
        self.choose(session, choice='apply')
        self.resolve(session)
        self.assertEqual(before + 1, len(session.state.players['A'].draw_history))
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        for viewer in 'ABC':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        self.replay(session, load=True)

    def test_command_program_provider_omission_is_killed_by_original_huatli(self):
        from unittest.mock import patch
        with patch('quorune.emblem_programs.command_emblem_programs', return_value=()):
            with self.assertRaises(AssertionError):
                self.test_original_huatli_emblem_triggers_after_creator_dies_and_replays_private_draw()

    def test_original_koth_emblem_is_a_colorless_command_damage_source_after_creator_dies(self):
        session = self.session(402145)
        creator = self.add(session.engine, 'Koth, Fire of Resistance')
        creator.counters['loyalty'] = 7
        mountain = self.add(session.engine, 'Mountain', zone='hand', ref='emblem-triggering-mountain')
        protected = self.add(session.engine, 'Silver Knight', seat='B', ref='red-protected-emblem-target')
        self.assert_closed(session, creator)
        self.assert_closed(session, protected)
        self.prepare(session)
        self.checkpoint(session)
        self.activate(session, creator, 'ab3')
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        emblem, = [c for c in session.state.cards.values() if c.object_kind == 'emblem']
        self.assertEqual([], session.engine._effective_card_data(emblem)['colors'])
        rows = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered, = [row for row in rows if mountain.ref in row['id']]
        accepted = session.act('pilot:A', {'action_id': offered['id']})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        self.assertEqual(emblem.object_id, session.state.stack[-1].source_object_id)
        schema = session.packet('pilot:A', full=True)['decision']['ctx']['target_schema']
        self.assertIn(protected.ref, schema['legal_refs'])
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', {'action_id': 'choose', 'targets': [protected.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.choose(session, targets=[protected.ref])
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[protected.object_id].zone)
        self.replay(session, load=True)

    def test_original_gideon_emblems_stack_after_bounce_and_keep_owner_after_creator_control_change(self):
        session = self.session(402141)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar', ref='actual-gideon-emblem-creator')
        creator.counters['loyalty'] = 5
        creature = self.add(session.engine, 'Generic Optional Ground', ref='friendly-emblem-recipient')
        foreign = self.add(session.engine, 'Generic Optional Ground', seat='B', ref='foreign-emblem-recipient')
        bounce = self.add(session.engine, 'Generic Optional Bounce', zone='hand')
        control = self.add(session.engine, 'Confiscate', seat='B', zone='hand')
        flash = self.add(session.engine, 'Vedalken Orrery', seat='B')
        self.assert_closed(session, creator)
        self.assert_closed(session, control)
        self.assert_closed(session, flash)
        self.prepare(session, mana={'W': 4, 'U': 1})
        session.state.players['B'].mana_pool.update(U=6)
        self.checkpoint(session)
        self.activate(session, creator, 'ab3')
        self.cast(session, 'B', control, [creator.ref])
        self.resolve(session)
        self.assertEqual('B', session.state.cards[creator.object_id].controller)
        self.assertEqual(3, session.engine._numeric_stat(creature.object_id, 'power'))
        self.assertEqual(2, session.engine._numeric_stat(foreign.object_id, 'power'))
        self.cast(session, 'A', bounce, [creator.ref])
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[creator.object_id].zone)
        self.assertEqual(3, session.engine._numeric_stat(creature.object_id, 'power'))
        self.cast(session, 'A', creator)
        self.resolve(session)
        self.activate(session, creator, 'ab3')
        self.resolve(session)
        emblems = [card for card in session.state.cards.values() if card.object_kind == 'emblem']
        self.assertEqual(2, len(emblems))
        self.assertEqual(2, len({card.logical_object_id for card in emblems}))
        self.assertEqual((4, 8), tuple(session.engine._numeric_stat(creature.object_id, stat) for stat in ('power', 'toughness')))
        self.assertEqual((2, 6), tuple(session.engine._numeric_stat(foreign.object_id, stat) for stat in ('power', 'toughness')))
        self.assertEqual('graveyard', session.state.cards[creator.object_id].zone)
        session = self.replay(session, load=True)
        self.assertEqual(4, session.engine._numeric_stat(creature.object_id, 'power'))
        self.assertEqual(2, session.engine._numeric_stat(foreign.object_id, 'power'))
        self.replay(session, load=True)

    def test_original_gideon_zero_loyalty_uses_the_same_permanent_limit_without_changing_counters(self):
        session = self.session(402142)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar')
        creator.counters['loyalty'] = 4
        self.assert_closed(session, creator)
        self.prepare(session)
        self.checkpoint(session)
        self.activate(session, creator, 'ab2')
        self.resolve(session)
        self.assertEqual(4, session.state.cards[creator.object_id].counters['loyalty'])
        tokens = [c for c in session.state.cards.values() if c.is_token and c.zone == 'battlefield']
        self.assertEqual(1, len(tokens))
        self.assertEqual((2, 2), tuple(session.engine._numeric_stat(tokens[0].object_id, stat) for stat in ('power', 'toughness')))
        rows = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('activate:' + creator.ref + ':') for row in rows))
        before = authoritative_state_hash(session.state)
        rejected = session.act('pilot:A', {'action_id': 'activate:' + creator.ref + ':ab2', 'pay': 'auto'})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.replay(session, load=True)

    def test_source_animation_and_shield_do_not_follow_departed_creator(self):
        session = self.session(402144)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar')
        creator.counters['loyalty'] = 4
        bounce = self.add(session.engine, 'Generic Optional Bounce', zone='hand')
        self.assert_closed(session, creator)
        self.prepare(session, mana={'U': 1})
        self.checkpoint(session)
        self.activate(session, creator, 'ab1')
        self.cast(session, 'A', bounce, [creator.ref])
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[creator.object_id].zone)
        self.assertFalse(session.state.damage_prevention_shields)
        self.replay(session, load=True)

    def test_original_gideon_animation_prevents_incoming_damage_but_deals_its_own_combat_damage(self):
        session = self.session(402143)
        creator = self.add(session.engine, 'Gideon, Ally of Zendikar')
        creator.counters['loyalty'] = 4
        creator.acquired_control_turn_count = -1
        blocker = self.add(session.engine, 'Generic Optional Ground', seat='B', ref='gideon-animation-blocker')
        bolt = self.add(session.engine, 'Lightning Bolt', seat='B', zone='hand')
        self.assert_closed(session, creator)
        self.prepare(session)
        session.state.players['B'].mana_pool['R'] = 1
        self.checkpoint(session)
        self.activate(session, creator, 'ab1')
        self.resolve(session)
        self.assertEqual((5, 5), tuple(session.engine._numeric_stat(creator.object_id, stat) for stat in ('power', 'toughness')))
        types, subtypes, _ = session.engine._type_parts(session.engine._effective_card_data(session.state.cards[creator.object_id])['type_line'])
        self.assertTrue({'creature', 'planeswalker'} <= set(types))
        self.assertTrue({'gideon', 'human', 'soldier', 'ally'} <= set(subtypes))
        self.cast(session, 'B', bolt, [creator.ref])
        self.resolve(session)
        self.assertEqual(0, session.state.cards[creator.object_id].marked_damage)
        self.assertEqual(5, session.state.cards[creator.object_id].counters['loyalty'])
        for _ in range(24):
            if session.state.pending_decision.kind == 'combat.attackers':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        else:
            self.fail('The animated planeswalker did not reach its real combat')
        accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {creator.ref: 'B'}})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(16):
            if session.state.pending_decision.kind == 'combat.blockers':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        accepted = session.act('pilot:B', {'action_id': 'block', 'blocks': {blocker.ref: creator.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(24):
            if session.state.cards[blocker.object_id].marked_damage == 5:
                break
            if session.state.pending_decision.kind == 'combat.damage':
                result = session.act(session.pending_principals()[0], {'action_id': 'assign_damage',
                    'assignments': [{'source': creator.ref, 'target': blocker.ref, 'amount': 5}]})
            else:
                result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(5, session.state.cards[blocker.object_id].marked_damage)
        self.assertEqual(0, session.state.cards[creator.object_id].marked_damage)
        self.assertEqual(5, session.state.cards[creator.object_id].counters['loyalty'])
        self.replay(session, load=True)


TEZZERET = "Tezzeret, Cruel Captain"
PROFILE = "commander_review"


class TezzeretArtifactResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "tezzeret-artifact-result.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "conditional-receiver-union-cards.json",
            fixtures / "counter-prohibition-cards.json",
            fixtures / "backup-cards.json",
            fixtures / "activation-result-views-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Artifact loyalty and emblem", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def assert_command(self, game, seat, command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{seat}", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def ready(self, game, source, loyalty, *other, mana=None):
        source.counters["loyalty"] = loyalty
        game.state.config.semantic_policy = "trusted_only"
        for card in (source, *other):
            self.assert_closed(game, card)
        self.prepare(game, mana=mana or {})
        self.checkpoint(game)

    def activate(self, game, source, delta, targets=()):
        self.priority(game, "A")
        abilities = game.engine._activated_abilities(game.state.cards[source.object_id])
        ability, = (ability for ability in abilities if ability.loyalty_delta == delta)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        row, = (row for row in rows if row.get("source") == source.ref and row.get("ability") == ability.ability_id)
        command = {"action_id": row["id"], "targets": list(targets), "pay": "auto"}
        self.reject(game, "B", command)
        self.assert_command(game, "A", command)

    def begin_emblem_combat(self, game, source, target, *, foreign=None):
        self.activate(game, source, -7)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        emblem, = (card for card in game.state.cards.values() if card.object_kind == "emblem")
        self.assertEqual(("A", "command"), (emblem.controller, emblem.zone))
        self.until(game, lambda state: state.state.pending_decision.kind == "semantic.target")
        self.assertEqual("beginning_combat", game.state.step)
        self.assertEqual(emblem.object_id, game.state.stack[-1].source_object_id)
        if foreign is not None:
            self.reject(game, "A", {"action_id": "choose", "targets": [foreign.ref]})
        self.target(game, "A", [target.ref])

    def test_tezzeret_complete_oracle_and_closed_emblem_scope(self):
        card = self.db.lookup(TEZZERET, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        face, = ir.faces
        self.assertEqual({1, 2, 3, 4}, {node.span.line for node in face.nodes})
        report, semantics = register_card(self.db, self.registry, TEZZERET)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = tuple(semantics.programs_for_oracle(card.oracle_id))
        self.assertEqual({-7, -3, 0}, {program.cost_schema["loyalty_delta"] for program in programs
                         if program.event == "activate"})
        child, = (program for program in programs if program.active_zone == "command")
        self.assertEqual("step.begin", child.event)
        self.assertIn(ANIMATION_CAPABILITY, child.capability_dependencies)
        first, result = thaw_value(child.effects)
        self.assertEqual("place_counters", first["op"])
        self.assertEqual(3, first["amount"])
        self.assertEqual("counter_then_animate", result["condition"]["kind"])
        for variant in (replace(child, effects=(result, first)),
                        replace(child, target_schema={**child.target_schema, "controller_relation": "any"}),
                        replace(child, active_zone="battlefield")):
            self.assertFalse(bind_semantic_program_runtime(
                variant, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        declared = tuple(value for value in child.capability_dependencies if value != ANIMATION_CAPABILITY)
        withdrawn = replace(child, capability_dependencies=declared,
                            capability_closure=self.registry.closure(declared, profile=PROFILE).to_dict())
        binding = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(binding["strict"])
        self.assertTrue(binding["blockers"])
        with patch("quorune.compiler.emblem_nodes._artifact_animation_emblem_child", return_value=None):
            omitted = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", omitted.status)

    def test_tezzeret_post_counter_guard_uses_original_incarnation_and_retaining_types(self):
        from types import SimpleNamespace

        from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
        from quorune.object_query import ObjectQueryResult
        from quorune.resolution_characteristic_model import fixed_resolution_characteristic_instruction
        from quorune.rules.conditional_artifact_results import (
            combat_artifact_animation_result, resolve_artifact_target_branch,
        )
        from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution

        effects, target_schema = combat_artifact_animation_result(
            "Put three +1/+1 counters on target artifact you control. "
            "If it's not a creature, it becomes a 0/0 Robot artifact creature."
        )
        self.assertEqual(["artifact"], target_schema["types_any"])
        self.assertEqual("you", target_schema["controller_relation"])
        counter, branch = effects
        self.assertEqual(3, counter["amount"])
        initial = ObjectQueryResult(
            object_id="land", ref="target-ref", printed_name="Artifact Land", owner="A",
            controller="A", zone="battlefield", types=("artifact", "land"),
            subtypes=("forest",), logical_object_id="original-incarnation",
        )
        after_counter = replace(initial, types=("land",), controller="B")
        expected_ref = initial.ref
        card = SimpleNamespace(ref=expected_ref, zone_change_counter=3)
        host = SimpleNamespace(
            state=SimpleNamespace(cards={initial.object_id: card}),
            _semantic_value=lambda value, item: item.targets[0],
        )
        item = SimpleNamespace(targets=[expected_ref], context={"target_snapshots": {
            expected_ref: {"object_id": initial.object_id, "zone_change_counter": 3},
        }})
        self.assertEqual((False, None), prepare_source_bound_resolution(host, item, branch, 1))
        bound_child = {**branch["effects"][0], "card": expected_ref}
        bound = {**branch, "player": "A", "condition_target": expected_ref, "effects": [bound_child]}
        query = SimpleNamespace(object=lambda ref, *, zones: after_counter)
        animation, = resolve_artifact_target_branch(bound, actor="A", stack_controller="A", query=query)
        spec, target = fixed_resolution_characteristic_instruction(animation, resolved=True)
        self.assertEqual(expected_ref, target)
        self.assertEqual(ContinuousEffectDuration.ZONE_OBJECT, spec.duration)
        self.assertEqual((
            (Layer.TYPE, "4", (
                ContinuousOperation("add_types", ("Artifact", "Creature"), field="card_types"),
                ContinuousOperation("add_types", ("Robot",), field="subtypes"),
            )),
            (Layer.POWER_TOUGHNESS, "7b", (
                ContinuousOperation("set_power_toughness", (0, 0)),
            )),
        ), spec.layer_operations())

        after_counter = replace(after_counter, types=("land", "creature"))
        self.assertEqual((), resolve_artifact_target_branch(bound, actor="A", stack_controller="A", query=query))
        card.zone_change_counter = 4
        self.assertEqual((True, None), prepare_source_bound_resolution(host, item, branch, 1))

    def test_tezzeret_zero_untaps_both_legal_types_and_counts_only_artifact_creatures(self):
        for offset, (name, count) in enumerate((
            ("Ornithopter", 1), ("Cultivator's Caravan", 0), ("Grizzly Bears", 0),
        )):
            with self.subTest(target=name):
                game = self.session(77103400 + offset)
                source = self.add(game.engine, TEZZERET)
                target = self.add(game.engine, name, seat="B")
                target.tapped = True
                self.ready(game, source, 5, target)
                self.activate(game, source, 0, [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                moved = game.state.cards[target.object_id]
                self.assertFalse(moved.tapped)
                self.assertEqual(count, moved.counters.get("+1/+1", 0))
                self.assertEqual(5, game.state.cards[source.object_id].counters["loyalty"])
                self.replay(game, load=True)

    def test_tezzeret_zero_revalidates_an_announced_artifact_before_both_instructions(self):
        game = self.session(77103409)
        source = self.add(game.engine, TEZZERET)
        target = self.add(game.engine, "Ornithopter", seat="B")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        target.tapped = True
        game.state.players["B"].mana_pool["U"] = 1
        self.ready(game, source, 5, target, response)
        self.activate(game, source, 0, [target.ref])
        self.cast(game, "B", response, [target.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[target.object_id]
        self.assertEqual("hand", returned.zone)
        self.assertEqual({}, returned.counters)
        self.replay(game, load=True)

    def test_tezzeret_combat_emblem_locks_vehicle_form_through_cleanup_and_expires_on_blink(self):
        game = self.session(77103410)
        source = self.add(game.engine, TEZZERET)
        vehicle = self.add(game.engine, "Cultivator's Caravan")
        blink = self.add(game.engine, "Ephemerate", zone="hand")
        spare = next(oid for oid in game.state.players["A"].zones["hand"] if oid != blink.object_id)
        game.engine.move_card(spare, "graveyard", log=False)
        self.ready(game, source, 7, vehicle, blink)
        self.add(game.engine, "Generic Bound Plains")
        foreign = self.add(game.engine, "Ornithopter", seat="B")
        self.checkpoint(game)
        self.begin_emblem_combat(game, source, vehicle, foreign=foreign)
        self.assertEqual([vehicle.ref], list(game.state.stack[-1].targets))
        self.assertNotIn(foreign.ref, game.state.stack[-1].targets)
        self.assertNotIn(blink.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))

        def assert_form():
            current = game.state.cards[vehicle.object_id]
            types, subtypes, _ = game.engine._effective_type_parts(current)
            self.assertTrue({"artifact", "creature"} <= set(types))
            self.assertTrue({"robot", "vehicle"} <= set(subtypes))
            self.assertEqual((3, 3), tuple(game.engine._numeric_stat(current.object_id, stat)
                                          for stat in ("power", "toughness")))
            self.assertEqual(3, current.counters["+1/+1"])
            self.assertTrue(any(ability.mana_ability for ability in game.engine._activated_abilities(current)))

        assert_form()
        self.until(game, lambda state: state.state.active_player == "B" and
                   state.state.step == "beginning_combat")
        assert_form()
        self.assertFalse(game.state.stack)
        original = game.state.cards[vehicle.object_id].logical_object_id
        self.cast(game, "A", blink, [vehicle.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[vehicle.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
        self.assertEqual(0, current.counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_tezzeret_combat_emblem_preserves_existing_creature_and_animates_after_denied_counters(self):
        for prevent in (False, True):
            with self.subTest(prevent=prevent):
                game = self.session(77103420 + prevent)
                source = self.add(game.engine, TEZZERET)
                if prevent:
                    target = self.add(game.engine, "Cultivator's Caravan")
                    modifier = self.add(game.engine, "Solemnity", seat="B")
                    self.ready(game, source, 7, target, modifier)
                else:
                    target = self.add(game.engine, "Ornithopter")
                    self.ready(game, source, 7, target)
                self.begin_emblem_combat(game, source, target)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[target.object_id]
                if prevent:
                    self.assertEqual("graveyard", current.zone)
                    self.assertEqual(0, current.counters.get("+1/+1", 0))
                else:
                    self.assertEqual((3, 5), tuple(game.engine._numeric_stat(current.object_id, stat)
                                                  for stat in ("power", "toughness")))
                    self.assertIn("flying", game.engine._combat_keywords(current))
                    self.assertNotIn("robot", game.engine._effective_type_parts(current)[1])
                self.replay(game, load=True)


class RecoveryHandLimitEmblemTests(InheritedNativeFixture, unittest.TestCase):
    """CR 113.7a, 306.5d, 514.1, 608.2c, and 903.9b."""

    SOURCE = "Bracken Channelkeeper"
    ORACLE_ID = "bb95ab8c-a378-4b94-b356-5b1ab84756e9"
    COST = "{2}{G}{W}"
    RECOVERY = "Return to your hand all permanent cards in your graveyard."
    EMBLEM = 'You get an emblem with "You have no maximum hand size."'
    BODY = f"−5: {RECOVERY} {EMBLEM}"
    CAP = "object.emblem.recovery_and_no_maximum_hand_size"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixture = scratch / "channelkeeper-witnesses.json"
        defaults = {"layout": "normal", "legalities": {"commander": "legal"}, "mana_cost": "{0}", "cmc": 0}
        cards = [
            {"name": cls.SOURCE, "oracle_id": cls.ORACLE_ID, "mana_cost": cls.COST, "cmc": 4,
             "type_line": "Legendary Planeswalker", "loyalty": "5", "oracle_text": cls.BODY,
             "colors": ["G", "W"], "color_identity": ["G", "W"]},
            {"name": "Cattail Carver", "oracle_id": "9f93b94f-1270-4927-84eb-07b1a0d611f1",
             "type_line": "Artifact Creature", "power": "1", "toughness": "4"},
            {"name": "Quarry Errand", "oracle_id": "fc72c6b0-811d-4156-80e2-3c7ac8cb3bff",
             "type_line": "Sorcery", "oracle_text": "Draw three cards."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [defaults | card for card in cards],
                                      "rulings": []}), encoding="utf-8")
        database = scratch / "channelkeeper.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Channelkeeper contract", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_ordered_permanent_recovery_and_emblem_require_exact_source_and_order(self):
        from quorune.carddb import CardRecord
        from quorune.emblem_program_model import EMBLEM_PROGRAM_CAPABILITY

        source = CardRecord(oracle_id=self.ORACLE_ID, name=self.SOURCE, mana_cost=self.COST, mana_value=4,
                            type_line="Legendary Planeswalker", oracle_text=self.BODY, power=None, toughness=None,
                            loyalty="5", defense=None, colors=("G", "W"), color_identity=("G", "W"), keywords=(),
                            produced_mana=(), layout="normal", released_at=None,
                            legalities={"commander": "legal"}, faces=(), raw={})
        settings = {"capability_registry": self.registry, "capability_profile": self.PROFILE}
        ir = compile_oracle_card(source, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        parent, child = ir.faces[0].nodes
        self.assertEqual(self.BODY, self.BODY[parent.span.start:parent.span.end])
        self.assertIsNone(parent.target_schema)
        self.assertEqual(-5, parent.cost["loyalty_delta"])
        self.assertEqual(("move_public_zone_set", "create_compiled_emblem"), tuple(effect["op"] for effect in parent.effects))
        self.assertEqual(("command", "characteristics.evaluate"), (child.active_zone, child.event))
        self.assertIn(self.CAP, parent.capability_dependencies)
        self.assertIn(self.CAP, child.capability_dependencies)
        for body in (f"−5: {self.EMBLEM} {self.RECOVERY}", self.BODY.replace("permanent cards", "creature cards"),
                     self.BODY + " Rewrite all graveyards."):
            with self.subTest(body=body):
                variant = compile_oracle_card(replace(source, oracle_text=body), **settings)
                self.assertFalse(any(self.CAP in node.capability_dependencies for node in variant.faces[0].nodes))
        standalone = compile_oracle_card(replace(source, oracle_text='−5: You get an emblem with "Creatures you control get +1/+1."'), **settings)
        self.assertEqual("exact", standalone.status, standalone.material_residuals)
        old, _ = standalone.faces[0].nodes
        self.assertIn(EMBLEM_PROGRAM_CAPABILITY, old.capability_dependencies)
        self.assertNotIn(self.CAP, old.capability_dependencies)
        self.assertEqual(("create_compiled_emblem",), tuple(effect["op"] for effect in old.effects))

    def test_native_commander_replacement_precedes_emblem_and_only_owner_skips_cleanup(self):
        from quorune.commander_zones import commit_commander_zone_choice_decline, pending_commander_zone_state_choices
        from quorune.emblem_programs import command_emblem_programs
        from quorune.maximum_hand_size import effective_maximum_hand_size

        game = self.session(903204801)
        source = self.add(game.engine, self.SOURCE)
        source.counters["loyalty"] = 5
        carver = self.add(game.engine, "Cattail Carver", zone="graveyard")
        acres = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="channel-own-land")
        instant_or_sorcery = self.add(game.engine, "Quarry Errand", zone="graveyard")
        other_owner = self.add(game.engine, "Cattail Carver", seat="B", zone="graveyard", ref="channel-other-grave")
        for n in range(2):
            self.add(game.engine, "Generic Bound Plains", seat="B", zone="hand", ref=f"channel-b-private-{n}")
        commander = game.state.cards[game.state.players["A"].zones["command"].pop()]
        commander.zone = "graveyard"
        game.state.players["A"].zones["graveyard"].append(commander.object_id)
        decline, = pending_commander_zone_state_choices((commander,), active_seats=game.engine.active_seats,
                                                        apnap_order=game.engine.apnap_order())
        commit_commander_zone_choice_decline(commander, decline)
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)
        offered, = [action for action in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    if action["id"].startswith(f"activate:{source.ref}:")]
        result = game.act("pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        waiting = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (waiting.kind, waiting.actors))
        self.assertEqual(["graveyard"] * 4, [game.state.cards[card.object_id].zone
                                            for card in (source, carver, acres, commander)])
        self.assertFalse(any(card.object_kind == "emblem" for card in game.state.cards.values()))
        self.assertEqual(7, effective_maximum_hand_size(game.engine, "A"))
        option, = [row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                   if not row.get("decline")]
        command = {"action_id": "choose", "replacement": option}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["hand"] * 3, [game.state.cards[card.object_id].zone for card in (source, carver, acres)])
        self.assertEqual("command", game.state.cards[commander.object_id].zone)
        self.assertEqual(["graveyard", "graveyard"], [game.state.cards[card.object_id].zone
                                                     for card in (instant_or_sorcery, other_owner)])
        recovery, = [event for event in game.state.events if event.code == "effect.public_zone_move_set"]
        creation, = [event for event in game.state.events if event.code == "emblem.create"]
        self.assertEqual({card.object_id for card in (source, carver, acres, commander)}, set(recovery.changed_objects))
        self.assertLess(recovery.event_id, creation.event_id)
        emblem, = [card for card in game.state.cards.values() if card.object_kind == "emblem"]
        programs = command_emblem_programs(game.engine.semantics, emblem,
                                           program_is_trusted=game.engine.semantic_program_is_current_trusted)
        child, = programs
        self.assertIn(self.CAP, child.capability_dependencies)
        self.assertEqual(("A", "A", "command"), (emblem.owner, emblem.controller, emblem.zone))
        self.assertEqual((None, 7, 7, 7), tuple(effective_maximum_hand_size(game.engine, seat) for seat in "ABCD"))

        saved_hand = tuple(game.state.players["A"].zones["hand"])
        self.assertGreater(len(saved_hand), 7)
        self.until(game, lambda current: current.state.active_player == "B")
        self.assertEqual(saved_hand, tuple(game.state.players["A"].zones["hand"]))
        self.until(game, lambda current: current.state.pending_decision.kind == "cleanup.discard")
        self.assertEqual(["pilot:B"], game.pending_principals())
        cleanup = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual(len(game.state.players["B"].zones["hand"]) - 7, cleanup["count"])
        self.assertGreater(cleanup["count"], 0)
        self.assertIsNone(game.packet("pilot:A", full=True)["decision"])
        discard = [row["id"] for row in cleanup["hand"][:cleanup["count"]]]
        result = game.act("pilot:B", {"action_id": "discard", "cards": discard})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(7, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)

    def test_command_cleanup_requires_current_owned_child_and_kills_lookup_omission(self):
        from types import SimpleNamespace

        from quorune import maximum_hand_size as owner
        from quorune.ability_fragments import StaticComponentSpec
        from quorune.emblem_program_model import EMBLEM_PROGRAM_ANNOTATION, compiled_emblem_runtime_dependencies

        report, semantics = register_card(self.db, self.registry, self.SOURCE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        parent, = [program for program in semantics.programs_for_oracle(self.ORACLE_ID) if program.event == "activate"]
        child, = [program for program in semantics.programs_for_oracle(self.ORACLE_ID) if program.active_zone == "command"]
        for changes in ({"active_zone": "command"}, {"effects": tuple(reversed(parent.effects))}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                compiled_emblem_runtime_dependencies(replace(parent, **changes))

        def source(**overrides):
            fields = {"object_kind": "emblem", "zone": "command", "owner": "A", "controller": "A",
                      "phased_out": False, "zone_timestamp": 20,
                      "annotations": {EMBLEM_PROGRAM_ANNOTATION: thaw_value(parent.effects[1]["emblem"])}}
            return SimpleNamespace(**(fields | overrides))

        command = source()
        state = SimpleNamespace(continuous_effects=(), cards={"command": command},
                                players={seat: SimpleNamespace(max_hand_size=7) for seat in "AB"})
        finite = SimpleNamespace(zone="battlefield", object_kind="card", owner="A", controller="A", phased_out=False,
                                 zone_timestamp=10, annotations={})
        finite_program = SimpleNamespace(handlers=(owner.fixed_hand_size_setting_descriptor(owner.FixedHandSizeSettingSpec(4)),))
        host = SimpleNamespace(state=state, semantics={child.key: child, "finite-limit": finite_program},
                               _effective_ability_fragments=lambda row: (StaticComponentSpec("finite-limit"),) if row is finite else (),
                               semantic_program_is_current_trusted=lambda program: program in (child, finite_program))
        self.assertIsNone(owner.effective_maximum_hand_size(host, "A"))
        self.assertEqual(7, owner.effective_maximum_hand_size(host, "B"))
        with patch.object(owner, "_command_emblem_no_maximum", return_value=None):
            self.assertEqual(7, owner.effective_maximum_hand_size(host, "A"))

        state.cards["finite"] = finite
        self.assertIsNone(owner.effective_maximum_hand_size(host, "A"))
        finite.zone_timestamp = 30
        self.assertEqual(4, owner.effective_maximum_hand_size(host, "A"))
        del state.cards["finite"]
        for fields in ({"object_kind": "card"}, {"zone": "battlefield"}, {"controller": "B"},
                       {"owner": "B", "controller": "B"}, {"phased_out": True}, {"annotations": {}},
                       {"annotations": {EMBLEM_PROGRAM_ANNOTATION: {"schema_version": 1}}}):
            with self.subTest(fields=fields):
                state.cards["command"] = source(**fields)
                self.assertEqual(7, owner.effective_maximum_hand_size(host, "A"))
        state.cards["command"] = command
        host.semantic_program_is_current_trusted = lambda _: False
        self.assertEqual(7, owner.effective_maximum_hand_size(host, "A"))
        foreign_scope = replace(child, handlers=(owner.no_maximum_hand_size_handler_descriptor(
            owner.NoMaximumHandSizeSpec(schema_version=2, player_scope="all_players")),))
        host.semantics[child.key] = foreign_scope
        host.semantic_program_is_current_trusted = lambda program: program is foreign_scope
        self.assertEqual(7, owner.effective_maximum_hand_size(host, "A"))
