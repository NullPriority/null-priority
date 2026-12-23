"""Independent CR400.7f contracts for attachment-source returns."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import FrozenInstanceError, replace
import unittest

from quorune.attachment_source_return_model import (
    AttachmentSourceReturnSpec,
    compile_attachment_source_return_body,
    AttachmentDepartureSource, OPERATION, SOURCE_FIELD, validate_attachment_source_return,
)


class AttachmentSourceReturnModelTests(unittest.TestCase):
    def test_controller_graveyard_restriction_does_not_become_an_owner_search(self):
        spec = compile_attachment_source_return_body(
            'Return this card from your graveyard to the battlefield.')
        self.assertTrue(spec.allows_graveyard(graveyard_owner='A', trigger_controller='A'))
        self.assertFalse(spec.allows_graveyard(graveyard_owner='B', trigger_controller='A'))
        for player in ('', None, False):
            with self.assertRaises(ValueError):
                spec.allows_graveyard(graveyard_owner=player, trigger_controller='A')

    def test_unqualified_returns_keep_borrowed_auras_and_distinct_entry_instructions(self):
        delayed = compile_attachment_source_return_body(
            'Return this card to the battlefield at the beginning of the next end step.')
        transformed = compile_attachment_source_return_body(
            'Return this card to the battlefield transformed under your control.')
        self.assertTrue(delayed.allows_graveyard(graveyard_owner='B', trigger_controller='A'))
        self.assertTrue(transformed.allows_graveyard(graveyard_owner='B', trigger_controller='A'))
        self.assertEqual(('next_end_step', False), (delayed.timing, delayed.transformed))
        self.assertEqual(('immediate', True), (transformed.timing, transformed.transformed))

    def test_return_specification_is_immutable_and_rejects_unrepresented_combinations(self):
        spec = AttachmentSourceReturnSpec('controller', 'immediate')
        with self.assertRaises(FrozenInstanceError):
            spec.timing = 'next_end_step'
        for changes in ({'schema_version': True}, {'schema_version': 1.0},
                        {'schema_version': 0}, {'timing': 'next_end_step'},
                        {'transformed': 1}, {'transformed': True},
                        {'graveyard_scope': 'owner'}, {'graveyard_scope': []},
                        {'timing': []}, {'timing': 'cleanup'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(spec, **changes)

    def test_closed_codec_preserves_each_semantic_scope_and_refuses_extra_authority(self):
        for spec in (AttachmentSourceReturnSpec('controller', 'immediate'),
                     AttachmentSourceReturnSpec('any', 'next_end_step'),
                     AttachmentSourceReturnSpec('any', 'immediate', transformed=True)):
            self.assertEqual(spec, AttachmentSourceReturnSpec.from_dict(spec.to_dict()))
            for field in ('origin', 'source', 'controller', 'card_name'):
                with self.assertRaises(ValueError):
                    AttachmentSourceReturnSpec.from_dict({**spec.to_dict(), field: 'B'})
            with self.assertRaises(ValueError):
                AttachmentSourceReturnSpec.from_dict({k: v for k, v in spec.to_dict().items()
                                                      if k != 'schema_version'})

    def test_adjacent_optional_linked_or_unrepresented_return_grammar_remains_closed(self):
        for text in ('Return it from your graveyard to the battlefield.',
                     'You may return this card from your graveyard to the battlefield.',
                     'Return this card to the battlefield under its owner\'s control.',
                     'Return this card to the battlefield transformed at the next end step.',
                     'Return this card from your graveyard to the battlefield. Draw a card.',
                     'Return enchanted creature to the battlefield.', None):
            with self.subTest(text=text):
                self.assertIsNone(compile_attachment_source_return_body(text))


class AttachmentSourceReturnOwnerTests(unittest.TestCase):
    def link(self):
        return AttachmentDepartureSource('aura-id', 'Aura1', 'opaque-battlefield-incarnation', 4, 'B')

    def card(self, **changes):
        from types import SimpleNamespace
        return SimpleNamespace(**{'object_id': 'aura-id', 'ref': 'Aura1', 'owner': 'B',
            'zone': 'graveyard', 'zone_change_counter': 5, 'phased_out': False,
            'object_kind': 'card', **changes})

    def test_original_attachment_can_follow_exactly_one_zone_change_and_no_later_incarnation(self):
        link = self.link()
        self.assertTrue(link.matches_first_graveyard(self.card()))
        for change in ({'zone_change_counter': 4}, {'zone_change_counter': 6},
                       {'zone_change_counter': 7}, {'zone': 'exile'}, {'ref': 'Aura2'},
                       {'object_id': 'different'}, {'owner': 'A'}, {'phased_out': True},
                       {'object_kind': 'token'}):
            with self.subTest(change=change):
                self.assertFalse(link.matches_first_graveyard(self.card(**change)))
        self.assertFalse(link.matches_first_graveyard(None))
        self.assertEqual(link, AttachmentDepartureSource.from_dict(link.to_dict()))
        for change in ({'battlefield_counter': True}, {'battlefield_counter': -1},
                       {'schema_version': 1.0}, {'logical_object_id': ''}):
            with self.assertRaises(ValueError):
                replace(link, **change)

    def test_capture_and_binding_use_the_battlefield_occurrence_without_reacquiring_a_later_source(self):
        from types import SimpleNamespace
        from quorune.attachment_source_return import attachment_source_return_context, bind_attachment_source_return
        spec = AttachmentSourceReturnSpec('controller', 'immediate')
        source = self.card(zone='battlefield', zone_change_counter=4,
                           logical_object_id=self.link().logical_object_id)
        context = attachment_source_return_context(source, SimpleNamespace(effects=[spec.effect()]))
        context['source_logical_object_id'] = source.logical_object_id
        source.zone = 'graveyard'; source.zone_change_counter = 7
        item = SimpleNamespace(source_object_id=source.object_id, context=context)
        bound = bind_attachment_source_return(spec.effect(), item)
        self.assertEqual(4, bound['source']['battlefield_counter'])
        self.assertFalse(AttachmentDepartureSource.from_dict(bound['source']).matches_first_graveyard(source))
        self.assertEqual({}, attachment_source_return_context(source, SimpleNamespace(effects=[{'op': 'draw'}])))
        with self.assertRaises(ValueError):
            bind_attachment_source_return(spec.effect(), SimpleNamespace(source_object_id='other', context=context))

    def test_compiled_and_bound_instructions_cannot_trade_scope_or_transport_authority(self):
        from quorune.attachment_source_return import bind_attachment_source_return
        from types import SimpleNamespace
        spec = AttachmentSourceReturnSpec('any', 'next_end_step')
        self.assertEqual(spec, validate_attachment_source_return(spec.effect(), compiled=True))
        bound = {**spec.effect(), 'source': self.link().to_dict()}
        self.assertEqual(spec, validate_attachment_source_return(bound))
        for change in ({'schema_version': True}, {'phase': 'cleanup'}, {'source': 'Aura1'},
                       {'extra': True}, {'_replacement_selections': 'bad'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_attachment_source_return({**bound, **change})
        with self.assertRaises(ValueError):
            validate_attachment_source_return({**spec.effect(), 'phase': 'return'}, compiled=True)
        with self.assertRaises(ValueError):
            validate_attachment_source_return({**AttachmentSourceReturnSpec('any', 'immediate', True).effect(),
                'source': self.link().to_dict(), '_aura_target_ref': 'target'})
        with self.assertRaises(ValueError):
            bind_attachment_source_return(spec.effect(), SimpleNamespace(source_object_id='aura-id',
                context={'source_logical_object_id': self.link().logical_object_id}))

    def test_borrowed_aura_restriction_precedes_canonical_movement_and_new_incarnations_are_noops(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from quorune.attachment_source_return import apply_attachment_source_return
        card = self.card(); host = SimpleNamespace(active_seats=('A', 'B'),
            state=SimpleNamespace(cards={card.object_id: card}), move_card=Mock(return_value=card))
        effect = {**AttachmentSourceReturnSpec('controller', 'immediate').effect(), 'source': self.link().to_dict()}
        self.assertIsNone(apply_attachment_source_return(host, effect, actor='A', operation=OPERATION, reason='return'))
        host.move_card.assert_not_called()
        apply_attachment_source_return(host, effect, actor='B', operation=OPERATION, reason='return')
        self.assertEqual('B', host.move_card.call_args.kwargs['controller'])
        host.move_card.reset_mock(); card.zone_change_counter = 7
        apply_attachment_source_return(host, effect, actor='B', operation=OPERATION, reason='return')
        host.move_card.assert_not_called()

    def test_delayed_return_uses_the_existing_once_scheduler_with_sealed_source_and_no_movement(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from quorune.attachment_source_return import apply_attachment_source_return
        from quorune.delayed_object_model import OBJECT_TIMINGS
        host = SimpleNamespace(active_seats=('A', 'B'), move_card=Mock())
        effect = {**AttachmentSourceReturnSpec('any', 'next_end_step').effect(), 'source': self.link().to_dict()}
        with patch('quorune.trigger_processing.schedule_delayed_trigger', return_value=SimpleNamespace(ref='DT1')) as schedule:
            self.assertEqual('DT1', apply_attachment_source_return(host, effect, actor='A', operation=OPERATION, reason='return'))
        host.move_card.assert_not_called()
        values = schedule.call_args.kwargs
        self.assertEqual(OBJECT_TIMINGS['next_end_step'], values['condition']); self.assertIs(values['once'], True)
        self.assertEqual(('A', self.link().logical_object_id), (values['controller'], values['source_logical_object_id']))
        future, = values['stack_template']['context']['dynamic_effects']
        self.assertEqual(('return', self.link().to_dict()), (future['phase'], future['source']))

    def test_runtime_minima_are_derived_without_mechanic_annotations_and_reject_unrelated_sources(self):
        from types import SimpleNamespace
        from quorune.rules.attachment_source_return import attachment_source_return_runtime_dependencies, ATTACHMENT_DEATH
        spec = AttachmentSourceReturnSpec('any', 'immediate', True)
        values = dict(effects=[spec.effect()], target_schema=None, cost_schema=None,
            event='creature.dies', active_zone='battlefield', event_condition=ATTACHMENT_DEATH, coverage=())
        self.assertEqual(spec.capabilities, attachment_source_return_runtime_dependencies(SimpleNamespace(**values)))
        for change in ({'event': 'creature.dies.self'}, {'active_zone': 'graveyard'},
                       {'event_condition': None}, {'target_schema': {'kind': 'creature'}},
                       {'cost_schema': {'mana': '{1}'}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                attachment_source_return_runtime_dependencies(SimpleNamespace(**{**values, **change}))

    def test_fresh_pure_first_graveyard_counter_omission_mutant_is_killed(self):
        from unittest.mock import patch
        def omission(link, card):
            return card is not None and card.object_id == link.object_id and card.zone == 'graveyard'
        with patch.object(AttachmentDepartureSource, 'matches_first_graveyard', omission):
            result = unittest.TestResult()
            type(self)('test_original_attachment_can_follow_exactly_one_zone_change_and_no_later_incarnation').run(result)
        self.assertFalse(result.errors, result.errors); self.assertTrue(result.failures)

    def test_token_attachment_occurrence_is_retained_but_departed_token_cannot_return(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from quorune.attachment_source_return import (
            attachment_source_return_context, bind_attachment_source_return, apply_attachment_source_return,
        )
        spec = AttachmentSourceReturnSpec('controller', 'immediate')
        source = self.card(zone='battlefield', zone_change_counter=4, owner='A',
                           object_kind='token', logical_object_id=self.link().logical_object_id)
        captured = attachment_source_return_context(source, SimpleNamespace(effects=[spec.effect()]))
        item = SimpleNamespace(source_object_id=source.object_id, context={**captured,
            'source_logical_object_id': source.logical_object_id})
        source.zone = 'outside'; source.zone_change_counter = 5
        host = SimpleNamespace(active_seats=('A', 'B'), state=SimpleNamespace(cards={source.object_id: source}), move_card=Mock())
        result = apply_attachment_source_return(host, bind_attachment_source_return(spec.effect(), item),
            actor='A', operation=OPERATION, reason='Token Aura return')
        self.assertIsNone(result); host.move_card.assert_not_called()

    def test_single_faced_physical_copy_instructed_to_return_transformed_stays_in_graveyard(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from quorune.attachment_source_return import apply_attachment_source_return
        source = self.card()
        host = SimpleNamespace(active_seats=('A', 'B'), state=SimpleNamespace(cards={source.object_id: source}),
            move_card=Mock(), card_record=Mock(return_value=SimpleNamespace(layout='normal', faces=())))
        effect = {**AttachmentSourceReturnSpec('any', 'immediate', True).effect(), 'source': self.link().to_dict()}
        self.assertIsNone(apply_attachment_source_return(host, effect, actor='A', operation=OPERATION, reason='Copied return'))
        host.move_card.assert_not_called(); self.assertEqual('graveyard', source.zone)


from inherited_composition_fixture import InheritedNativeFixture
import test_target_recipient_results as recipients

NAMES = ('Screams from Within', 'Ghoulish Impetus', 'Skin Invasion')


class AttachmentSourceReturnFixture(InheritedNativeFixture):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory(); path = Path(cls.temporary.name) / 'attachment-return.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/attachment-source-return-cards.json'], path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Attachment source returns',
            [DeckEntry('Sliver Hivelord', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)], ['Sliver Hivelord'])


class AttachmentSourceReturnCompilerTests(AttachmentSourceReturnFixture, unittest.TestCase):
    def test_three_complete_originals_close_and_concrete_return_data_cannot_lose_its_owner(self):
        from quorune.oracle_ir import compile_oracle_card, register_generated_programs
        from quorune.semantics import SemanticRegistry
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.attachment_source_return_model import CAPABILITY
        cards = [self.db.lookup(n, fuzzy=False) for n in NAMES]; semantics = SemanticRegistry()
        register_generated_programs(self.db, semantics, cards, trust_level='provisional',
            capability_registry=self.registry, capability_profile='commander_review',
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        for card in cards:
            with self.subTest(card=card.name):
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                program = compile_best_available_card_program(self.db, card, semantic_registry=semantics,
                    capability_registry=self.registry, capability_profile='commander_review')
                bound = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                self.assertTrue(bound['strict_capability_ready'], bound['blockers'])
                trigger = next(p for p in semantics.programs_for_oracle(card.oracle_id)
                               if any(e.get('op') == OPERATION for e in p.effects))
                deps = tuple(c for c in trigger.capability_dependencies if c != CAPABILITY)
                changed = replace(trigger, coverage=(), handlers=(), capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile='commander_review')
                self.assertFalse(result['strict']); self.assertTrue(any(CAPABILITY in b for b in result['blockers']), result['blockers'])

    def test_verified_attachment_source_withdrawal_keeps_unrelated_original_consumers(self):
        import json
        from common import ROOT
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests
        from quorune.attachment_source_return_model import CAPABILITY
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        next(r for r in raw['capabilities'] if r['id'] == CAPABILITY).update(status='blocked', blockers=['Aura return owner withdrawn'])
        registry = CapabilityRegistry(raw)
        index = build_index(registry_value=raw, declaration_source=read_evidence_document(ROOT / 'platform/capability-evidence-declarations.json'),
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        for name in NAMES:
            self.assertNotEqual('exact', compile_oracle_card(self.db.lookup(name), capability_registry=registry, capability_profile='commander_review').status)
        for name in ('Memnite', 'Boomerang', 'Steal Enchantment'):
            self.assertEqual('exact', compile_oracle_card(self.db.lookup(name), capability_registry=registry, capability_profile='commander_review').status)


class AttachmentSourceReturnNativeTests(AttachmentSourceReturnFixture, unittest.TestCase):
    reject = recipients.TargetRecipientNativeTests.reject
    finish = recipients.TargetRecipientNativeTests.finish

    def world(self, seed, name, *, kill_seat='A'):
        s = self.session(seed); aura = self.add(s.engine, name, zone='hand')
        carrier = self.add(s.engine, 'Grizzly Bears', seat='B', ref='aura-original-carrier')
        recipient = self.add(s.engine, 'Primal Huntbeast', seat='C', ref='aura-next-hexproof-carrier')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='aura-hidden-control')
        bolt = self.add(s.engine, 'Lightning Bolt', seat=kill_seat, zone='hand', ref='aura-kill-carrier')
        self.assert_closed(s, aura); self.assert_closed(s, recipient)
        return s, aura, carrier, recipient, private, bolt

    def cast_aura(self, s, aura, carrier):
        self.prepare(s, mana={'C': 15, 'B': 12, 'R': 8, 'G': 5, 'U': 5, 'W': 5})
        s.state.players['B'].mana_pool.update({'C': 3, 'U': 5})
        self.checkpoint(s); self.cast_for(s, 'A', aura, [carrier.ref]); self.assertIsNone(self.resolve(s))
        self.assertEqual(carrier.object_id, s.state.cards[aura.object_id].attached_to)

    def kill_carrier(self, s, carrier, bolt, *, actor='A'):
        self.cast_for(s, actor, bolt, [s.state.cards[carrier.object_id].ref]); self.resolve_top(s)

    def enter_aura(self, s, recipient, *, controller='A'):
        decision = self.resolve(s); self.assertEqual('aura.entry', decision.kind)
        self.assertEqual([controller], decision.actors)
        s = self.replay(s, load=True)
        command = {'action_id': 'choose', 'aura_target': s.state.cards[recipient.object_id].ref}
        self.reject(s, 'D', command)
        result = s.act('pilot:' + controller, command); self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(s)); return s

    def next_end_step(self, s):
        self.until(s, lambda ss: ss.state.phase == 'ending' and ss.state.step == 'end_step')

    def test_actual_cast_originals_return_as_nontarget_aura_or_transformed_creature(self):
        for i, name in enumerate(NAMES):
            with self.subTest(card=name):
                s, aura, carrier, recipient, private, bolt = self.world(4007000 + i, name)
                self.cast_aura(s, aura, carrier); old = s.state.cards[aura.object_id].logical_object_id
                self.kill_carrier(s, carrier, bolt)
                if name == 'Skin Invasion':
                    self.assertIsNone(self.resolve(s)); self.assertEqual('Skin Shedder', s.state.cards[aura.object_id].active_face)
                else:
                    if name == 'Ghoulish Impetus':
                        self.assertIsNone(self.resolve(s)); self.assertEqual('graveyard', s.state.cards[aura.object_id].zone)
                        self.assertEqual(1, sum(t.active for t in s.state.delayed_triggers)); self.next_end_step(s)
                    s = self.enter_aura(s, recipient)
                    self.assertEqual(recipient.object_id, s.state.cards[aura.object_id].attached_to)
                self.assertEqual('A', s.state.cards[aura.object_id].controller)
                self.assertEqual('battlefield', s.state.cards[aura.object_id].zone)
                self.assertNotEqual(old, s.state.cards[aura.object_id].logical_object_id); self.finish(s, private)

    def test_actual_screams_without_legal_recipient_stays_in_graveyard(self):
        s, aura, carrier, recipient, private, bolt = self.world(4007010, 'Screams from Within')
        recipient.zone = 'outside'; s.state.players['C'].zones['battlefield'].remove(recipient.object_id)
        self.cast_aura(s, aura, carrier); self.kill_carrier(s, carrier, bolt)
        self.assertIsNone(self.resolve(s)); self.assertEqual('graveyard', s.state.cards[aura.object_id].zone); self.finish(s, private)

    def test_actual_borrowed_aura_uses_trigger_controller_and_the_printed_graveyard_restriction(self):
        for i, name in enumerate(NAMES):
            with self.subTest(card=name):
                s, aura, carrier, recipient, private, bolt = self.world(4007020 + i, name)
                theft = self.add(s.engine, 'Steal Enchantment', seat='B', zone='hand'); self.add(s.engine, 'Vedalken Orrery', seat='B')
                self.assert_closed(s, theft); self.cast_aura(s, aura, carrier)
                self.cast_for(s, 'B', theft, [aura.ref]); self.assertIsNone(self.resolve(s))
                self.assertEqual('B', s.state.cards[aura.object_id].controller); self.kill_carrier(s, carrier, bolt)
                if name == 'Screams from Within':
                    self.assertIsNone(self.resolve(s)); self.assertEqual('graveyard', s.state.cards[aura.object_id].zone)
                elif name == 'Ghoulish Impetus':
                    self.assertIsNone(self.resolve(s)); self.next_end_step(s); s = self.enter_aura(s, recipient, controller='B')
                    self.assertEqual('B', s.state.cards[aura.object_id].controller)
                else:
                    self.assertIsNone(self.resolve(s)); self.assertEqual('Skin Shedder', s.state.cards[aura.object_id].active_face)
                    self.assertEqual('B', s.state.cards[aura.object_id].controller)
                self.assertEqual('A', s.state.cards[aura.object_id].owner); self.finish(s, private)

    def test_actual_removed_source_or_countered_death_trigger_does_not_return(self):
        for i, response in enumerate(('Cremate', 'Stifle')):
            with self.subTest(response=response):
                s, aura, carrier, recipient, private, bolt = self.world(4007030 + i, 'Screams from Within')
                answer = self.add(s.engine, response, zone='hand'); self.cast_aura(s, aura, carrier); self.kill_carrier(s, carrier, bolt)
                target = aura.ref if response == 'Cremate' else next(t.ref for t in s.state.stack if t.source_object_id == aura.object_id)
                self.cast_for(s, 'A', answer, [target]); self.assertIsNone(self.resolve(s))
                self.assertEqual('exile' if response == 'Cremate' else 'graveyard', s.state.cards[aura.object_id].zone); self.finish(s, private)

    def test_actual_delayed_return_uses_next_end_step_once_and_can_be_countered(self):
        s, aura, carrier, recipient, private, bolt = self.world(4007040, 'Ghoulish Impetus')
        self.add(s.engine, 'Island', ref='aura-end-step-island')
        stifle = self.add(s.engine, 'Stifle', zone='hand'); self.cast_aura(s, aura, carrier); self.kill_carrier(s, carrier, bolt)
        self.assertIsNone(self.resolve(s)); s = self.replay(s, load=True); self.next_end_step(s)
        target = next(t.ref for t in s.state.stack if t.context.get('delayed_trigger_ref'))
        self.cast_for(s, 'A', stifle, [target]); self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard', s.state.cards[aura.object_id].zone)
        self.until(s, lambda ss: ss.state.active_player == 'B' and ss.state.phase == 'beginning')
        self.next_end_step(s); self.assertIsNone(self.resolve(s)); self.assertEqual('graveyard', s.state.cards[aura.object_id].zone); self.finish(s, private)

    def test_actual_simultaneous_aura_and_creature_death_returns_the_original_transformed_card(self):
        s, aura, carrier, recipient, private, bolt = self.world(4007050, 'Skin Invasion')
        wipe = self.add(s.engine, 'Planar Cleansing', zone='hand'); self.cast_aura(s, aura, carrier)
        self.cast_for(s, 'A', wipe); self.assertIsNone(self.resolve(s))
        self.assertEqual('battlefield', s.state.cards[aura.object_id].zone)
        self.assertEqual('Skin Shedder', s.state.cards[aura.object_id].active_face)
        self.assertEqual('graveyard', s.state.cards[carrier.object_id].zone); self.finish(s, private)

    def test_actual_return_fault_rolls_back_movement_attachment_and_retries(self):
        from unittest.mock import patch
        from quorune.engine import CommanderEngine
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        s, aura, carrier, recipient, private, bolt = self.world(4007060, 'Screams from Within')
        self.cast_aura(s, aura, carrier); self.kill_carrier(s, carrier, bolt)
        self.assertEqual('aura.entry', self.resolve(s).kind); before = authoritative_state_hash(s.state)
        original = CommanderEngine.move_card; calls = []
        def fault(host, object_id, destination, **kwargs):
            result = original(host, object_id, destination, **kwargs)
            if object_id == aura.object_id and destination == 'battlefield':
                calls.append(True); raise GameRuleError('Attachment return rollback witness')
            return result
        command = {'action_id': 'choose', 'aura_target': recipient.ref}
        with patch.object(CommanderEngine, 'move_card', fault):
            result = s.act('pilot:A', command); self.assertFalse(result.ok); self.assertEqual(before, authoritative_state_hash(s.state))
        self.assertTrue(calls); result = s.act('pilot:A', command); self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(s)); self.assertEqual(recipient.object_id, s.state.cards[aura.object_id].attached_to); self.finish(s, private)

    def test_actual_old_trigger_cannot_return_a_recast_aura_after_a_second_death(self):
        s, aura, carrier, recipient, private, bolt = self.world(4007070, 'Screams from Within')
        other = self.add(s.engine, 'Grizzly Bears', seat='C', ref='aura-second-carrier')
        regrowth = self.add(s.engine, 'Regrowth', zone='hand'); self.add(s.engine, 'Vedalken Orrery')
        second_bolt = self.add(s.engine, 'Lightning Bolt', zone='hand', ref='aura-second-bolt')
        stifle = self.add(s.engine, 'Stifle', seat='B', zone='hand'); self.cast_aura(s, aura, carrier)
        self.kill_carrier(s, carrier, bolt); self.cast_for(s, 'A', regrowth, [aura.ref]); self.resolve_top(s)
        self.cast_for(s, 'A', s.state.cards[aura.object_id], [other.ref]); self.resolve_top(s)
        self.kill_carrier(s, other, second_bolt)
        newest = next(t.ref for t in reversed(s.state.stack) if t.source_object_id == aura.object_id)
        self.cast_for(s, 'B', stifle, [newest]); self.resolve_top(s); self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard', s.state.cards[aura.object_id].zone); self.finish(s, private)

    def test_actual_single_faced_copy_of_skin_stays_in_graveyard_instead_of_returning_transformed(self):
        s, aura, carrier, recipient, private, bolt = self.world(4007080, 'Skin Invasion', kill_seat='C')
        self.add(s.engine, 'Mountain', seat='C', ref='physical-copy-removal-mountain')
        copier = self.add(s.engine, 'Clever Impersonator', zone='hand'); self.assert_closed(s, copier)
        self.cast_aura(s, aura, carrier); self.cast_for(s, 'A', copier)
        self.assertEqual('replacement.order', self.resolve(s).kind)
        option = next(row for row in s.packet('pilot:A', full=True)['decision']['ctx']['options']
                      if aura.ref in row['id'] and not row['id'].startswith('decline:'))
        result = s.act('pilot:A', {'action_id': 'choose', 'replacement': option['id']}); self.assertTrue(result.ok, result.summary)
        s = self.enter_aura(s, recipient); self.assertEqual(recipient.object_id, s.state.cards[copier.object_id].attached_to)
        self.kill_carrier(s, recipient, bolt, actor='C'); self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard', s.state.cards[copier.object_id].zone)
        self.assertEqual('battlefield', s.state.cards[aura.object_id].zone); self.finish(s, private)

    def test_actual_copied_token_aura_queues_death_trigger_and_cannot_return(self):
        from quorune.model import TurnEntry
        s, aura, carrier, recipient, private, bolt = self.world(4007090, 'Skin Invasion', kill_seat='C')
        replication = self.add(s.engine, 'Extravagant Replication'); self.add(s.engine, 'Vedalken Orrery')
        self.add(s.engine, 'Mountain', seat='C', ref='token-aura-bolt-mountain'); self.assert_closed(s, replication)
        s.state.current_turn = TurnEntry('token-aura-initial-D', 'D'); s.state.last_normal_turn_player = 'D'
        self.prepare(s, actor='D', active='D'); s.state.players['A'].mana_pool.update({'R': 2}); self.checkpoint(s)
        self.cast_for(s, 'A', aura, [carrier.ref]); self.assertIsNone(self.resolve(s))
        self.until(s, lambda ss: ss.state.active_player == 'A' and ss.state.phase == 'beginning' and ss.state.step == 'upkeep')
        self.target(s, 'A', [aura.ref]); s = self.enter_aura(s, recipient)
        token = next(c for c in s.state.cards.values() if c.object_kind == 'token' and c.zone == 'battlefield'
                     and c.attached_to == recipient.object_id)
        self.kill_carrier(s, recipient, bolt, actor='C')
        self.assertTrue(any(t.source_object_id == token.object_id for t in s.state.stack))
        self.assertIsNone(self.resolve(s)); self.assertEqual('outside', s.state.cards[token.object_id].zone)
        self.assertEqual('battlefield', s.state.cards[aura.object_id].zone); self.finish(s, private)

    def test_fresh_native_first_graveyard_counter_omission_mutant_is_killed(self):
        from unittest.mock import patch
        def omission(link, card):
            return card is not None and card.object_id == link.object_id and card.zone == 'graveyard'
        with patch.object(AttachmentDepartureSource, 'matches_first_graveyard', omission):
            result = unittest.TestResult()
            type(self)('test_actual_old_trigger_cannot_return_a_recast_aura_after_a_second_death').run(result)
        self.assertFalse(result.errors, result.errors)
        self.assertTrue(result.failures, 'Later Aura incarnation was accepted by the original death trigger')


class GiftOfImmortalityNativeTests(InheritedNativeFixture, unittest.TestCase):
    next_end_step = AttachmentSourceReturnNativeTests.next_end_step
    kill_carrier = AttachmentSourceReturnNativeTests.kill_carrier

    @classmethod
    def setUpClass(cls):
        from os import environ
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / "tests/fixtures"
        chosen = Path(environ.get("QUORUNE_GIFT_IMMORTALITY_FIXTURE", fixtures / "gift-of-immortality-cards.json"))
        path = Path(cls.temporary.name) / "attached-death-reattachment.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", chosen], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attached death reattachment", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def world(self, seed, *, owner="B"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        aura = self.add(game.engine, "Gift of Immortality", zone="hand")
        body = self.add(game.engine, "Grizzly Bears", seat=owner, ref="gift-original-creature")
        private = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="gift-private-fourth-seat-card")
        self.assertEqual("2c11c72f-5b04-47d8-bdf8-8d9d197ebc1b", aura.oracle_id)
        self.assert_closed(game, aura)
        return game, aura, body, private

    def begin(self, game, aura, body):
        if body is not None:
            self.cast_for(game, "A", aura, [body.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(body.object_id, game.state.cards[aura.object_id].attached_to)

    def init_scene(self, game, *, mana=None):
        self.prepare(game, mana=mana or {"C": 8, "W": 3, "B": 2})
        self.checkpoint(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def assert_hidden(self, game, private):
        import json

        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.assertIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))

    def rejected(self, game, seat, command):
        from quorune.projection import StateProjector
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        views = {player: StateProjector(self.db, game.state)._snapshot("pilot:" + player) for player in "ABCD"}
        rejected = scenario.rejected_action_without_message(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for player, view in views.items():
            self.assertEqual(view, StateProjector(self.db, game.state)._snapshot("pilot:" + player))

    def expect_death_trigger(self, game, aura, body, *, actor="A"):
        trigger, = [item for item in game.state.stack if item.source_object_id == aura.object_id]
        self.assertEqual((actor, "creature.dies", body.ref, []),
                         (trigger.controller, trigger.context["event"], trigger.context["card"], trigger.targets))
        self.assertEqual("graveyard", self.current(game, aura).zone)

    def test_actual_gift_returns_owner_creature_and_borrowed_aura_through_hexproof(self):
        game, aura, body, private = self.world(40076001, owner="C")
        removal = self.add(game.engine, "Murder", zone="hand")
        borrow = self.add(game.engine, "Steal Enchantment", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        for index in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"gift-borrow-island-{index}")
        skill = self.add(game.engine, "Blacksmith's Skill", seat="C", zone="hand")
        self.add(game.engine, "Plains", seat="C")
        self.init_scene(game)
        self.begin(game, aura, body)
        original = self.current(game, body).logical_object_id
        self.cast_for(game, "B", borrow, [aura.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", self.current(game, aura).controller)
        self.kill_carrier(game, body, removal)
        self.expect_death_trigger(game, aura, body, actor="B")
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = self.current(game, body)
        self.assertEqual(("battlefield", "C"), (returned.zone, returned.controller))
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual("graveyard", self.current(game, aura).zone)
        self.next_end_step(game)
        delayed, = [item for item in game.state.stack if item.source_object_id == aura.object_id]
        self.assertEqual(("B", []), (delayed.controller, delayed.targets))
        self.cast_for(game, "C", skill, [body.ref])
        self.resolve_top(game)
        self.assertIn("hexproof", game.engine._combat_keywords(self.current(game, body)))
        self.assertIsNone(self.resolve(game))
        current = self.current(game, aura)
        self.assertEqual(("battlefield", "A", "B", returned.object_id),
                         (current.zone, current.owner, current.controller, current.attached_to))
        self.assert_hidden(game, private)
        self.replay(game, load=True)

    def test_actual_gift_preserves_simultaneous_death_and_exact_source(self):
        game, aura, body, private = self.world(40076002)
        wipe = self.add(game.engine, "Planar Cleansing", zone="hand")
        extra = self.add(game.engine, "Grizzly Bears", seat="C", ref="gift-unenchanted-creature")
        self.init_scene(game, mana={"C": 5, "W": 4})
        self.begin(game, aura, body)
        self.cast(game, "A", wipe)
        self.resolve_top(game)
        self.expect_death_trigger(game, aura, body)
        self.assertEqual("graveyard", self.current(game, extra).zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.current(game, body).zone)
        self.next_end_step(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(body.object_id, self.current(game, aura).attached_to)
        self.assert_hidden(game, private)
        self.replay(game, load=True)

    def test_actual_gift_rejects_blinked_creature_or_graveyard_interference(self):
        for index, mode in enumerate(("blink in response", "protection in response", "exile aura", "exile creature")):
            with self.subTest(mode=mode):
                game, aura, body, private = self.world(40076005 + index)
                unrelated = self.add(game.engine, "Grizzly Bears", seat="C", ref="gift-unrelated-candidate")
                removal = self.add(game.engine, "Murder", zone="hand")
                if mode == "blink in response":
                    reply = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                    self.add(game.engine, "Plains", seat="B")
                elif mode == "protection in response":
                    reply = self.add(game.engine, "Alseid of Life's Bounty", seat="B")
                    self.assert_closed(game, reply)
                    self.add(game.engine, "Plains", seat="B")
                else:
                    reply = self.add(game.engine, "Cremate", seat="C", zone="hand")
                    self.add(game.engine, "Swamp", seat="C")
                self.init_scene(game)
                self.begin(game, aura, body)
                self.kill_carrier(game, body, removal)
                self.expect_death_trigger(game, aura, body)
                if mode.startswith("exile"):
                    target = aura if mode == "exile aura" else body
                    self.cast_for(game, "C", reply, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("exile", self.current(game, target).zone)
                self.assertIsNone(self.resolve(game))
                self.next_end_step(game)
                if mode == "blink in response":
                    returned = self.current(game, body).logical_object_id
                    self.cast_for(game, "B", reply, [body.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(returned, self.current(game, body).logical_object_id)
                elif mode == "protection in response":
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    ability, = (row for row in actions if row["id"].startswith("activate:" + reply.ref + ":"))
                    activation = game.act("pilot:B", {"action_id": ability["id"], "targets": [body.ref], "pay": "auto"})
                    self.assertTrue(activation.ok, activation.summary)
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    protected = game.act("pilot:B", {"action_id": "choose", "choice": "W"})
                    self.assertTrue(protected.ok, protected.summary)
                    self.assertEqual("graveyard", self.current(game, reply).zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if mode == "exile aura" else "graveyard", self.current(game, aura).zone)
                self.assertEqual("exile" if mode == "exile creature" else "battlefield", self.current(game, body).zone)
                self.assertFalse(self.current(game, unrelated).attachments)
                self.assert_hidden(game, private)
                self.replay(game, load=True)

    def test_actual_gift_token_death_keeps_aura_in_graveyard(self):
        game, aura, _, private = self.world(40076010)
        produce = self.add(game.engine, "Raise the Alarm", zone="hand")
        removal = self.add(game.engine, "Murder", zone="hand")
        self.init_scene(game)
        self.cast_for(game, "A", produce)
        self.assertIsNone(self.resolve(game))
        first, second = [card for card in game.state.cards.values() if card.is_token and card.owner == "A"]
        self.begin(game, aura, first)
        self.kill_carrier(game, first, removal)
        self.expect_death_trigger(game, aura, first)
        self.assertIsNone(self.resolve(game))
        self.next_end_step(game)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(card.object_id == first.object_id and card.zone == "battlefield"
                             for card in game.state.cards.values()))
        self.assertEqual("graveyard", self.current(game, aura).zone)
        self.assertFalse(self.current(game, second).attachments)
        self.assert_hidden(game, private)
        self.replay(game, load=True)

    def test_actual_gift_composition_return_offers_only_its_legal_survivors(self):
        from test_mutate_cast_native import MutateCastNativeTests

        game, aura, body, private = self.world(40076012, owner="A")
        mutate = self.add(game.engine, "Glowstone Recluse", zone="hand")
        removal = self.add(game.engine, "Murder", zone="hand")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="gift-excluded-creature")
        self.assert_closed(game, mutate)
        self.init_scene(game, mana={"C": 12, "W": 2, "B": 2, "G": 2})
        self.begin(game, aura, body)
        MutateCastNativeTests.mutate(self, game, mutate, body)
        MutateCastNativeTests.choose_merge(self, game, "bottom")
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", removal, [body.ref])
        MutateCastNativeTests._complete_public_departure_order(self, game, "A", (body, mutate))
        self.expect_death_trigger(game, aura, body)
        self.assertIsNone(self.resolve(game))
        for card in (body, mutate):
            self.assertEqual(("battlefield", "A"), (self.current(game, card).zone, self.current(game, card).controller))
        self.next_end_step(game)
        decision = self.resolve(game)
        self.assertEqual(("aura.entry", ["A"]), (decision.kind, decision.actors))
        self.assertEqual({body.ref, mutate.ref}, set(game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]))
        command = {"action_id": "choose", "aura_target": mutate.ref}
        self.rejected(game, "D", command)
        self.rejected(game, "A", {**command, "aura_target": foreign.ref})
        game = self.replay(game, load=True)
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(mutate.object_id, self.current(game, aura).attached_to)
        self.assert_hidden(game, private)
        self.replay(game, load=True)

    def test_gift_compiler_and_runtime_reject_unrelated_attachments_and_stages(self):
        from unittest.mock import patch

        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.attached_death_reattachment import CAPABILITY, attached_death_runtime_dependencies

        record = self.db.lookup("Gift of Immortality")
        def compile_record(original):
            return compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_record(record).status)
        for old, new in (("Enchant creature", "Enchant creature you control"),
                        ("under its owner's control", "under your control"),
                        ("attached to that creature", "attached to any creature"),
                        ("the next end step", "your next upkeep")):
            with self.subTest(phrase=new):
                ir = compile_record(replace(record, oracle_text=record.oracle_text.replace(old, new)))
                self.assertNotEqual("exact", ir.status)
        with patch("quorune.compiler.enchanted_departure_return_templates.attached_death_reattachment_template", return_value=None):
            self.assertNotEqual("exact", compile_record(record).status)
        game, aura, _, _ = self.world(40076015)
        program, = [p for p in game.engine.semantics.programs_for_oracle(aura.oracle_id) if CAPABILITY in p.capability_dependencies]
        self.assertIn(CAPABILITY, attached_death_runtime_dependencies(program))
        with self.assertRaises(ValueError):
            attached_death_runtime_dependencies(replace(program, event="permanent.leave"))
        with self.assertRaises(ValueError):
            attached_death_runtime_dependencies(replace(program, effects=({**program.to_dict()["effects"][0], "stage": "aura"},)))
