"""Pinned Discover eligibility and resumable procedure contracts."""
from quorune.carddb import CardDatabase
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import unittest
from inherited_composition_fixture import InheritedNativeFixture
from activated_oracle_fixture import ActivatedOracleFixture
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck
from tests.engine_card_fixture_support import bind_witness_methods


MOTHER_LODE_TEXT = ("Discover 10. If the discovered card's mana value is less than 10, "
    "create a number of tapped Treasure tokens equal to the difference.")


class DiscoverTreasureValueTests(unittest.TestCase):
    def test_discover_treasure_result_keeps_the_terminal_card_separate_from_the_cast_candidate(self):
        from quorune.discover_model import ExileCastProgress, RecordedDiscoverCard
        from quorune.discover_cleanup import _committed_treasure_difference
        from quorune.rules.library_selection import LibrarySelectionObjectIdentity

        final = LibrarySelectionObjectIdentity('CARDOID', 'CARDOID@2', 'CARDREF')
        legacy = ExileCastProgress(10, (final,), final.ref)
        self.assertEqual(1, legacy.to_dict()['schema_version'])
        self.assertNotIn('last_exile_mana_value', legacy.to_dict())
        self.assertEqual(legacy, ExileCastProgress.from_dict(legacy.to_dict()))
        for value, candidate, discovered, quantity in (
                (0, None, final, 10), (4, final.ref, final, 6), (10, final.ref, final, 0), (11, None, None, 0)):
            with self.subTest(value=value):
                progress = ExileCastProgress(10, (final,), candidate, recorded_card=RecordedDiscoverCard(value))
                self.assertEqual(progress, ExileCastProgress.from_dict(progress.to_dict()))
                self.assertEqual(discovered, progress.discovered_card)
                self.assertEqual(() if candidate else (final,), progress.cleanup_cards)
                followed = _committed_treasure_difference(value if discovered else None, 10).effects
                self.assertEqual(quantity, followed[0]['quantity'] if followed else 0)
                if followed:
                    self.assertIs(True, followed[0]['tapped'])
        empty = ExileCastProgress(10, (), None, recorded_card=RecordedDiscoverCard())
        self.assertIsNone(ExileCastProgress.from_dict(empty.to_dict()).discovered_card)
        good = ExileCastProgress(10, (final,), final.ref, recorded_card=RecordedDiscoverCard(4)).to_dict()
        for invalid in (None, True, -1, 4.5, 11):
            with self.assertRaises(ValueError):
                ExileCastProgress.from_dict({**good, 'last_exile_mana_value': invalid})
        with self.assertRaises(ValueError):
            ExileCastProgress.from_dict({**good, 'extra': 1})

    def test_discover_treasure_authority_comes_from_the_descriptor_and_bound_spell(self):
        from dataclasses import replace
        import json
        from types import SimpleNamespace
        from common import ROOT
        from test_qualified_zone_event_queries import query_record
        from quorune.compiler.discover_templates import discover_effect_template
        from quorune.discover_model import (
            DISCOVER_TREASURE_DIFFERENCE_CAPABILITY as capability, ExileCastProgress, RecordedDiscoverCard,
        )
        from quorune.discover_casting import _require_discover_treasure_source
        from quorune.errors import GameRuleError
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
        from quorune.rules.discover_capability_shapes import validate_discover_treasure_program

        _, effects, targets, _ = discover_effect_template(MOTHER_LODE_TEXT, source_is_permanent=False)
        self.assertIsNone(targets)
        self.assertIn(capability, typed_result_amount_runtime_dependencies(effects[0]))
        program = SimpleNamespace(ability_id='spell:front', event='resolve', active_zone='stack',
            effects=effects, target_schema=None, handlers=(), capability_dependencies=(capability,))
        self.assertEqual(10, validate_discover_treasure_program(program))
        host = SimpleNamespace(semantics={'trusted': program}, semantic_program_is_current_trusted=lambda value: value is program)
        item = SimpleNamespace(semantic_key='trusted', kind='spell')
        _require_discover_treasure_source(host, item, ExileCastProgress(10, (), None, recorded_card=RecordedDiscoverCard()))
        for invalid in (ExileCastProgress(10, (), None),
                ExileCastProgress(9, (), None, recorded_card=RecordedDiscoverCard())):
            with self.assertRaises(GameRuleError):
                _require_discover_treasure_source(host, item, invalid)
        for key, wrong in (('event', 'spell.cast'), ('target_schema', {'count': 1}),
                ('effects', (*effects, {'op': 'draw'})), ('ability_id', 'ability:activate')):
            with self.assertRaises(ValueError):
                validate_discover_treasure_program(SimpleNamespace(**{**vars(program), key: wrong}))
        for neighbor in (MOTHER_LODE_TEXT.replace('less than 10', 'less than 9'),
                MOTHER_LODE_TEXT.replace('tapped Treasure', 'Treasure'),
                MOTHER_LODE_TEXT.replace('discovered card', 'cast spell')):
            self.assertIsNone(discover_effect_template(neighbor, source_is_permanent=False))
        self.assertIsNone(discover_effect_template(MOTHER_LODE_TEXT, source_is_permanent=True))
        source = replace(query_record(MOTHER_LODE_TEXT), type_line='Sorcery', power=None, toughness=None)
        registry = load_default_capability_registry()
        self.assertEqual('exact', compile_oracle_card(source, capability_registry=registry,
            capability_profile='commander_review').status)
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        row = next(row for row in raw['capabilities'] if row['id'] == capability)
        row.update(status='blocked', blockers=['The discovered-card result was withdrawn'])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(registry.evidence_fingerprint)
        self.assertNotEqual('exact', compile_oracle_card(source, capability_registry=withdrawn,
            capability_profile='commander_review').status)
        self.assertEqual('exact', compile_oracle_card(replace(source, oracle_text='Discover 10.'),
            capability_registry=withdrawn, capability_profile='commander_review').status)


class DiscoverValueTests(unittest.TestCase):
    def test_qualified_exile_scan_compiler_keeps_supplier_and_mode_closed(self):
        import json
        import re
        from unittest.mock import patch
        from common import ROOT
        from test_bound_effect_programs import record
        from quorune.compiler import discover_templates
        from quorune.discover_model import ExileCastProgress, QUALIFIED_SCAN_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry

        text = ("Target opponent exiles cards from the top of their library until they exile an instant or sorcery card. "
                "You may cast that card without paying its mana cost. Then put the exiled cards that weren't cast "
                "this way on the bottom of that library in a random order.")
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record(text), capability_registry=registry)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertEqual('$target.0', ir.faces[0].nodes[0].effects[0]['supplier'])
        self.assertIn(QUALIFIED_SCAN_CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
        for changed in (text.replace('instant or sorcery', 'instant, sorcery, or creature'),
                        text.replace('without paying its mana cost.', 'this turn.'),
                        text.replace('Target opponent', 'Each opponent')):
            with self.subTest(text=changed):
                self.assertNotEqual('exact', compile_oracle_card(record(changed), capability_registry=registry).status)
        with patch.object(discover_templates, '_TARGETED_QUALIFIED_SCAN', re.compile(r'(?!)')):
            self.assertNotEqual('exact', compile_oracle_card(record(text), capability_registry=registry).status)
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        row = next(row for row in raw['capabilities'] if row['id'] == QUALIFIED_SCAN_CAPABILITY)
        row.update(status='blocked', blockers=['Withheld for supplier-boundary test'])
        self.assertNotEqual('exact', compile_oracle_card(record(text), capability_registry=CapabilityRegistry(raw)).status)
        progress = ExileCastProgress(None, (), None, 'B')
        self.assertEqual(progress, ExileCastProgress.from_dict(progress.to_dict()))
        for malformed in ({**progress.to_dict(), 'scan': 'first_nonland'},
                          {**progress.to_dict(), 'supplier': ''},
                          {**progress.to_dict(), 'amount': 3}):
            with self.assertRaises(ValueError):
                ExileCastProgress.from_dict(malformed)

    def test_nonland_scan_wire_and_compiler_exclude_other_cast_permissions(self):
        import json
        import re
        from dataclasses import replace
        from unittest.mock import patch
        from common import ROOT
        from test_bound_effect_programs import record
        from quorune.compiler import discover_templates
        from quorune.discover_model import ExileCastProgress, NONLAND_SCAN_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry

        empty = ExileCastProgress(None, (), None)
        self.assertEqual(empty, ExileCastProgress.from_dict(empty.to_dict()))
        for forged in ({**empty.to_dict(), 'scan': 'discover'},
                       {'schema_version': 1, 'amount': None, 'exiled': [], 'candidate_ref': None}):
            with self.assertRaises(ValueError):
                ExileCastProgress.from_dict(forged)

        text = ('Exile cards from the top of your library until you exile a nonland card. '
                'You may cast that card without paying its mana cost.')
        source = record(text)
        registry = load_default_capability_registry()
        ir = compile_oracle_card(source, capability_registry=registry)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertIn(NONLAND_SCAN_CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        owner = next(row for row in raw['capabilities'] if row['id'] == NONLAND_SCAN_CAPABILITY)
        owner.update(status='blocked', blockers=['Withdrawn for focused mutation'])
        disabled = compile_oracle_card(source, capability_registry=CapabilityRegistry(raw))
        self.assertNotEqual('exact', disabled.status)
        for changed in (text.replace('cast that card', 'play that card'), text[:-1] + ' this turn.',
                        text.replace('nonland card', 'creature card')):
            with self.subTest(text=changed):
                self.assertNotEqual('exact', compile_oracle_card(replace(source, oracle_text=changed),
                                                                capability_registry=registry).status)
        with patch.object(discover_templates, '_FIRST_NONLAND_CAST', re.compile(r'(?!)')):
            self.assertNotEqual('exact', compile_oracle_card(source, capability_registry=registry).status)

    def test_resolving_cast_identity_rejects_internal_payment_fields_and_preserves_choices(self):
        from quorune.discover_model import DiscoverProgress,DiscoverCastIntent
        from quorune.rules.library_selection import LibrarySelectionObjectIdentity as Identity
        from quorune.replacement.immutable import FrozenMap
        from quorune.semantic_choices.intent_replacement import (
            semantic_intent_identity,validate_semantic_intent_identity,with_replacement_selections)
        progress=DiscoverProgress(4,(Identity('one','one@1','P1'),),'P1')
        intent=DiscoverCastIntent('A','STACK',progress,'CURRENT_OPTIONS',FrozenMap({'targets':['TARGET']}))
        kind,identity=semantic_intent_identity(intent)
        self.assertEqual('discover_cast',kind)
        self.assertEqual(identity,validate_semantic_intent_identity(kind,identity))
        self.assertEqual(('RULE',),with_replacement_selections(intent,('RULE',)).replacement_selections)
        for key in ('_mana_payment_id','_mana_replacement_selections','_random_discard_cost_refs'):
            with self.assertRaises(ValueError):
                DiscoverCastIntent('A','STACK',progress,'CURRENT_OPTIONS',FrozenMap({key:'FORGED'}))
        with self.assertRaises(ValueError):validate_semantic_intent_identity(kind,{**identity,'extra':True})

    def test_activated_discover_uses_closed_capability_gating_without_trusting_the_mechanic_globally(self):
        from dataclasses import replace
        from unittest.mock import patch
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.compiler.activated_mana_nodes import _CAPABILITY_SHAPED_EFFECT_OPERATIONS
        source=replace(query_record('{2}, {T}, Sacrifice this creature: Discover 3. Activate only as a sorcery.'),
            power='2',toughness='2')
        registry=load_default_capability_registry()
        ir=compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,[(row.reason,row.blockers) for row in ir.material_residuals])
        with patch('quorune.compiler.activated_mana_nodes._CAPABILITY_SHAPED_EFFECT_OPERATIONS',
                _CAPABILITY_SHAPED_EFFECT_OPERATIONS-{'discover'}):
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=registry,
                capability_profile='commander_review').status)

    def test_cleanup_identity_is_closed_and_replacement_selection_preserves_the_progress(self):
        from quorune.discover_model import DiscoverProgress,DiscoverCleanupIntent
        from quorune.rules.library_selection import LibrarySelectionObjectIdentity as Identity
        from quorune.semantic_choices.intent_replacement import (
            semantic_intent_identity,validate_semantic_intent_identity,with_replacement_selections)
        progress=DiscoverProgress(0,(Identity('one','one@1','P1'),),None)
        intent=DiscoverCleanupIntent('A','STACK',progress)
        kind,identity=semantic_intent_identity(intent)
        self.assertEqual('discover_cleanup',kind)
        self.assertEqual(identity,validate_semantic_intent_identity(kind,identity))
        selected=with_replacement_selections(intent,('RULE',))
        self.assertEqual(('RULE',),selected.replacement_selections)
        self.assertEqual(progress,selected.progress)
        with self.assertRaises(ValueError):validate_semantic_intent_identity(kind,{**identity,'extra':True})

    def test_inclusive_card_and_resulting_spell_limits_are_independent(self):
        from quorune.discover_model import discover_card_qualifies,discover_spell_qualifies
        self.assertTrue(discover_card_qualifies(4,types=('creature',),mana_value=4))
        self.assertFalse(discover_card_qualifies(4,types=('creature',),mana_value=5))
        self.assertFalse(discover_card_qualifies(4,types=('land',),mana_value=0))
        self.assertTrue(discover_spell_qualifies(4,mana_value=4))
        self.assertFalse(discover_spell_qualifies(4,mana_value=7))
        self.assertTrue(discover_card_qualifies(0,types=('instant',),mana_value=0))
        for value in (True,-1,'4',float('nan')):
            with self.assertRaises(ValueError):discover_spell_qualifies(4,mana_value=value)

    def test_progress_pins_distinct_exile_incarnations_and_candidate_membership(self):
        from quorune.discover_model import DiscoverProgress
        from quorune.rules.library_selection import LibrarySelectionObjectIdentity as Identity
        first=Identity('one','one@1','P1');second=Identity('two','two@1','P2')
        progress=DiscoverProgress(4,(first,second),'P2')
        self.assertEqual((first,),progress.cleanup_cards)
        self.assertEqual(progress,DiscoverProgress.from_dict(progress.to_dict()))
        for exiled,candidate in (((first,first),None),((first,), 'P2')):
            with self.assertRaises(ValueError):DiscoverProgress(4,exiled,candidate)
        for amount in (True,-1,4.0,'4'):
            with self.assertRaises(ValueError):DiscoverProgress(amount,(),None)

    def test_progress_wire_shape_is_closed_and_does_not_alias_mutable_input(self):
        from quorune.discover_model import DiscoverProgress
        value={'schema_version':1,'amount':0,'exiled':[
            {'object_id':'one','logical_object_id':'one@1','ref':'P1'}],'candidate_ref':'P1'}
        progress=DiscoverProgress.from_dict(value)
        value['exiled'][0]['ref']='CHANGED'
        self.assertEqual('P1',progress.candidate_ref)
        self.assertEqual('P1',progress.exiled[0].ref)
        for changed in ({**progress.to_dict(),'extra':True},
                        {**progress.to_dict(),'schema_version':True}):
            with self.assertRaises(ValueError):DiscoverProgress.from_dict(changed)

    def test_compiler_and_capability_withdrawal_preserve_material_discover_boundaries(self):
        from copy import deepcopy
        from dataclasses import replace
        import json
        from unittest.mock import patch
        from common import ROOT
        from test_qualified_zone_event_queries import query_record
        from quorune.compiler.discover_templates import discover_effect_template
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry,load_default_capability_registry
        source=replace(query_record('Discover 3.'),type_line='Sorcery',power=None,toughness=None)
        registry=load_default_capability_registry()
        self.assertEqual('exact',compile_oracle_card(source,capability_registry=registry,
            capability_profile='commander_review').status)
        for text in ('Discover X.','Discover 3 twice.','Discover 3, then exile the discovered card.'):
            self.assertIsNone(discover_effect_template(text))
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for dependency in ('library.discover.controller','casting.permission.one_shot_exile_without_mana'):
            changed=deepcopy(raw);cap=next(row for row in changed['capabilities'] if row['id']==dependency)
            cap['status']='blocked';cap['blockers']=['Withdrawn for focused mutation']
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=CapabilityRegistry(changed),
                capability_profile='commander_review').status)
        with patch('quorune.compiler.discover_templates.discover_effect_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=registry,
                capability_profile='commander_review').status)
        conditional=replace(source,oracle_text='When this creature enters, if you cast it from exile, discover 3.',
            type_line='Creature — Human',power='3',toughness='2')
        self.assertNotEqual('exact',compile_oracle_card(conditional,capability_registry=registry,
            capability_profile='commander_review').status)


class VariableDiscoverValueTests(unittest.TestCase):
    def test_amount_capabilities_and_optional_source_binding_withdrawal_fail_closed(self):
        from copy import deepcopy
        from dataclasses import replace
        import json
        from unittest.mock import patch
        from common import ROOT
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry,load_default_capability_registry
        from quorune.query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
        from quorune.scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY
        source=replace(query_record('When this creature dies, you may discover X, where X is its toughness.'),power='0',toughness='3')
        registry=load_default_capability_registry()
        self.assertEqual('exact',compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review').status)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for dependency in (DECLARED_AMOUNT_CAPABILITY,SCALAR_AMOUNT_CAPABILITY):
            changed=deepcopy(raw);cap=next(row for row in changed['capabilities'] if row['id']==dependency)
            cap['status']='blocked';cap['blockers']=['Withdrawn for variable Discover mutation']
            ir=compile_oracle_card(source,capability_registry=CapabilityRegistry(changed),capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status)
            self.assertTrue(any(dependency in blocker for row in ir.material_residuals for blocker in row.blockers))
        with patch('quorune.compiler.scalar_effect_amounts.source_scalar_effect_amount_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=registry,
                capability_profile='commander_review').status)

    def test_declared_and_source_last_known_amounts_require_owned_producers(self):
        from dataclasses import replace
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        registry=load_default_capability_registry()
        cast=replace(query_record('Discover X.'),type_line='Sorcery',mana_cost='{X}{R}',power=None,toughness=None,
            colors=('R',),color_identity=('R',))
        death=replace(query_record('When this creature dies, you may discover X, where X is its toughness.'),power='0',toughness='3')
        for source in (cast,death):
            ir=compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review')
            self.assertEqual('exact',ir.status,[(row.reason,row.blockers) for row in ir.material_residuals])
        for source in (replace(cast,mana_cost='{R}'),replace(death,oracle_text=
                'When this creature dies, discover X, where X is an arbitrary private characteristic.')):
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=registry,
                capability_profile='commander_review').status)

    def test_unresolved_discover_amount_has_a_closed_type_and_cannot_reach_the_scan(self):
        from quorune.discover_model import validate_discover_effect
        from quorune.scalar_effect_amount_model import ScalarEffectAmountSpec,ScalarAmountOrigin
        amount=ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE,characteristic='toughness').to_dict()
        effect={'op':'discover','schema_version':1,'player':'$controller','amount':amount}
        validate_discover_effect(effect)
        with self.assertRaises(ValueError):validate_discover_effect({**effect,'player':'A'},resolved=True)
        for value in (True,-1,2.0,'3',{'kind':'unowned_amount'},{**amount,'coefficient':-1},{**amount,'extra':True}):
            with self.assertRaises(ValueError):validate_discover_effect({**effect,'amount':value})


class DiscoverStepTests(unittest.TestCase):
    def test_qualified_scan_skips_creatures_and_retains_supplier(self):
        from dataclasses import replace
        from quorune.discover_model import QUALIFIED_SCAN_OPERATION, QUALIFIED_SCAN_CAST_OPERATION
        from quorune.semantic_choices.discover import DiscoverScanHandler

        context, rows = self.context()
        for ref, row in tuple(rows.items()):
            rows[ref] = replace(row, owner='B', controller='B')
        effect = {'op': QUALIFIED_SCAN_OPERATION, 'schema_version': 1, 'player': 'A', 'supplier': 'B'}
        for ref in ('LAND', 'HIGH', 'EQUAL', 'UNSEEN'):
            preparation = DiscoverScanHandler(effect['op']).prepare(effect, context)
            intent, = preparation.preparation_intents
            self.assertEqual(('B', ref, 'exile'), (intent.actor, intent.object_ref, intent.destination))
            self.assertEqual(ref, context.query.library.pop(0))
            rows[ref] = replace(rows[ref], zone='exile', logical_object_id=ref+'@1')
            effect = dict(preparation.auto_continue.prepend_effects[0])
        preparation = DiscoverScanHandler(effect['op']).prepare(effect, context)
        choice, = preparation.auto_continue.prepend_effects
        self.assertEqual(QUALIFIED_SCAN_CAST_OPERATION, choice['op'])
        self.assertEqual(('B', 'UNSEEN'), (choice['progress']['supplier'], choice['progress']['candidate_ref']))
        self.assertEqual([], context.query.library)

    def test_supplied_scan_snapshot_contains_only_bound_library_top(self):
        from types import SimpleNamespace
        from quorune.discover_casting import qualified_scan_library_refs
        from quorune.discover_model import QUALIFIED_SCAN_OPERATION
        from quorune.errors import StateInvariantError
        from quorune.semantic_choices.discover import DiscoverScanHandler

        state = SimpleNamespace(
            players={'B': SimpleNamespace(zones={'library': ['HIDDEN', 'TOP']}), 'D': SimpleNamespace()},
            cards={'TOP': SimpleNamespace(ref='SUPPLIED_TOP')},
        )
        host = SimpleNamespace(state=state, active_seats=('A', 'B', 'C'))
        effect = {'op': QUALIFIED_SCAN_OPERATION, 'schema_version': 1, 'player': 'A', 'supplier': 'B'}
        self.assertEqual({'B': ['SUPPLIED_TOP']}, qualified_scan_library_refs(host, actor='A', effect=effect))
        self.assertEqual({}, qualified_scan_library_refs(host, actor='A', effect={'op': 'draw', 'player': 'A'}))
        self.assertEqual({}, qualified_scan_library_refs(host, actor='A', effect={**effect, 'supplier': 'D'}))
        with self.assertRaises(StateInvariantError):
            qualified_scan_library_refs(host, actor='C', effect=effect)
        with self.assertRaises(StateInvariantError):
            qualified_scan_library_refs(host, actor='A', effect={**effect, 'supplier': 'UNKNOWN'})
        context, _ = self.context()
        context.query.active_seats = ('A',)
        prepared = DiscoverScanHandler(QUALIFIED_SCAN_OPERATION).prepare(effect, context)
        self.assertIsNone(prepared.request)
        self.assertEqual((), prepared.preparation_intents)
        self.assertEqual((), prepared.auto_continue.prepend_effects)

    def context(self):
        from types import SimpleNamespace
        from quorune.object_query import ObjectQueryResult
        rows={}
        for ref,kind,mana in (('LAND','land',0),('HIGH','creature',4),('EQUAL','creature',3),('UNSEEN','instant',1)):
            rows[ref]=ObjectQueryResult(ref,ref,ref,'A','A','library',types=(kind,),mana_value=mana,
                logical_object_id=ref+'@0')
        class Query:
            library=['LAND','HIGH','EQUAL','UNSEEN']
            active_seats=('A','B')
            def object(self,ref,*,zones=None):
                row=rows.get(ref)
                return row if row is not None and (zones is None or row.zone in zones) else None
            def library_refs(self,actor,*,top_first):return tuple(self.library)
        return SimpleNamespace(actor='A',stack_controller='A',stack_ref='STACK',stack_label='Discover',query=Query()),rows

    def test_scan_exiles_one_card_per_existing_zone_intent_and_stops_at_equality(self):
        from dataclasses import replace
        from quorune.semantic_choices.discover import DiscoverScanHandler
        from quorune.semantic_runtime.zone_move_intent import ZoneMoveIntent
        context,rows=self.context()
        effect={'op':'discover','schema_version':1,'player':'A','amount':3}
        for ref in ('LAND','HIGH','EQUAL'):
            preparation=DiscoverScanHandler(effect['op']).prepare(effect,context)
            self.assertIsNone(preparation.request);self.assertEqual(1,len(preparation.preparation_intents))
            intent=preparation.preparation_intents[0]
            self.assertIsInstance(intent,ZoneMoveIntent)
            self.assertEqual((ref,'exile',('library',),0),
                (intent.object_ref,intent.destination,intent.expected_zones,intent.expected_zone_change_counter))
            self.assertEqual(ref,context.query.library.pop(0))
            rows[ref]=replace(rows[ref],zone='exile',logical_object_id=ref+'@1')
            effect=dict(preparation.auto_continue.prepend_effects[0])
        preparation=DiscoverScanHandler(effect['op']).prepare(effect,context)
        self.assertFalse(preparation.preparation_intents)
        choice=dict(preparation.auto_continue.prepend_effects[0])
        self.assertEqual('discover_cast_choice',choice['op'])
        self.assertEqual('EQUAL',choice['progress']['candidate_ref'])
        self.assertEqual(['LAND','HIGH','EQUAL'],[card['ref'] for card in choice['progress']['exiled']])
        self.assertEqual(['UNSEEN'],context.query.library)

    def test_changed_exile_incarnation_and_unknown_progress_fields_reject_before_next_move(self):
        from dataclasses import replace
        from quorune.semantic_choices.discover import DiscoverScanHandler
        context,rows=self.context()
        initial={'op':'discover','schema_version':1,'player':'A','amount':3}
        preparation=DiscoverScanHandler('discover').prepare(initial,context)
        effect=dict(preparation.auto_continue.prepend_effects[0])
        context.query.library.pop(0)
        rows['LAND']=replace(rows['LAND'],zone='exile',logical_object_id='LAND@3')
        with self.assertRaises(ValueError):DiscoverScanHandler('discover_step').prepare(effect,context)
        with self.assertRaises(ValueError):DiscoverScanHandler('discover').prepare({**initial,'extra':True},context)

    def test_nonland_scan_exhaustion_continues_and_rejects_discover_progress(self):
        from quorune.discover_model import ExileCastProgress, NONLAND_SCAN_OPERATION, NONLAND_SCAN_STEP_OPERATION
        from quorune.semantic_choices.discover import DiscoverScanHandler

        context, _ = self.context()
        context.query.library = []
        initial = {'op': NONLAND_SCAN_OPERATION, 'schema_version': 1, 'player': 'A'}
        preparation = DiscoverScanHandler(NONLAND_SCAN_OPERATION).prepare(initial, context)
        self.assertIsNone(preparation.request)
        self.assertEqual((), preparation.preparation_intents)
        self.assertEqual((), preparation.auto_continue.prepend_effects)
        step = {'op': NONLAND_SCAN_STEP_OPERATION, 'schema_version': 1, 'player': 'A',
                'progress': ExileCastProgress(3, (), None).to_dict(),
                'pending': {'object_id': 'LAND', 'logical_object_id': 'LAND@0', 'ref': 'LAND'}}
        with self.assertRaisesRegex(ValueError, 'printed search rule'):
            DiscoverScanHandler(NONLAND_SCAN_STEP_OPERATION).prepare(step, context)


class DiscoverNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'discover.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/discover-cards.json',ROOT/'tests/fixtures/cascade-cards.json',
            ROOT/'tests/fixtures/state-based-destination-cards.json',
            ROOT/'tests/fixtures/conditional-exile-cards.json',
            ROOT/'tests/fixtures/qualified-spell-ordinal-cards.json'],path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Discover', db=cls.db)

    tearDownClass = native_database_teardown()

    def closed(self,card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        program=compile_best_available_card_program(self.db,self.db.by_oracle_id(card.oracle_id),
            semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])

    def mother_lode(self, session, H):
        source = H.add(self, session.engine, 'Hit the Mother Lode', zone='hand')
        self.closed(source)
        action = H.ready(self, session, source, {'R': 3, 'C': 4})
        H.checkpoint(self, session)
        result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.assertEqual([], session.state.stack[-1].targets)
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        return source

    def lode_treasures(self, session, expected, *, completed=True):
        tokens = [card for card in session.state.cards.values() if card.zone == 'battlefield' and card.is_token
                  and card.printed_name == 'Treasure Token']
        self.assertEqual(expected, len(tokens))
        self.assertTrue(all(card.tapped and card.controller == 'A' for card in tokens))
        events = [row for row in session.state.events if row.code == 'library.discover']
        if not completed:
            self.assertEqual([], events)
            return None
        discovery, = events
        if tokens:
            born, = [row for row in session.state.events if row.code == 'token.create']
            self.assertGreater(born.event_id, discovery.event_id)
            self.assertEqual('A', born.actor)
            self.assertEqual(expected, born.details['base_quantity'])
            self.assertEqual({token.object_id for token in tokens}, set(born.changed_objects))
        return discovery.details

    def replay_lode(self, session, case, *, load=False):
        import json
        import os
        from pathlib import Path
        from quorune.record import authoritative_state_hash, replay_record
        from quorune.session import CommanderSession

        saved = os.environ.get('QUORUNE_MOTHER_LODE_RECORD_PARENT')
        directory = Path(saved or self.temporary.name)
        if saved:
            fixture = directory / 'fixture-cards.sqlite3'
            if not fixture.exists():
                fixture.write_bytes(self.db.path.read_bytes())
        path = directory / ('mother-lode-' + case)
        session.save(path)
        manifest = json.loads((path / 'manifest.json').read_bytes())
        self.assertEqual(3, manifest['schema_version'])
        result = replay_record(path, self.db, verify=True)
        digest = authoritative_state_hash(session.state)
        self.assertTrue(result['ok'], result)
        self.assertEqual('command_replay', result['mode'])
        self.assertEqual(digest, result['final_state_hash'])
        if saved:
            proof = directory / (path.name + '.verification.json')
            proof.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        if load:
            resumed = CommanderSession.load(self.db, path)
            self.assertEqual(digest, authoritative_state_hash(resumed.state))
            return resumed

    def test_mother_lode_uses_the_exiled_split_value_and_finishes_before_the_cast_resolves(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash

        session = H.session(self, 949794)
        engine = session.engine
        hidden = H.add(self, engine, 'Generic Bound Growth', zone='library', ref='lode-private-unscanned')
        candidate = H.add(self, engine, 'Dead // Gone', zone='library', ref='lode-two-faces')
        skip = H.add(self, engine, 'Forest', zone='library', ref='lode-faceup-skip')
        target = H.add(self, engine, 'Generic Bound Body', seat='B', ref='lode-gone-target')
        source = self.mother_lode(session, H)
        self.assertIsNotNone(H.resolve(self, session))
        self.lode_treasures(session, 0, completed=False)
        for seat in 'BCD':
            visibility = str(session.packet('pilot:' + seat, full=True))
            self.assertIn(candidate.ref, visibility)
            self.assertIn(skip.ref, visibility)
            self.assertNotIn(hidden.ref, visibility)
        session = self.replay_lode(session, 'split-offer', load=True)
        options = session.packet('pilot:A', full=True)['decision']['ctx']['cast_options']
        self.assertEqual({'Dead', 'Gone'}, {option['face'] for option in options})
        gone = next(option for option in options if option['face'] == 'Gone')
        cast = {'face': 'Gone', 'cost_option': gone['id'], 'targets': [target.ref]}
        command = {'action_id': 'choose', 'choice': 'cast', 'cast': cast}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', command).ok)
        forged = {'action_id': 'choose', 'choice': 'cast', 'cast': {**cast, 'face': 'Dead // Gone'}}
        self.assertFalse(session.act('pilot:A', forged).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, 'pilot:A', command)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual('stack', session.state.cards[candidate.object_id].zone)
        self.assertEqual('library', session.state.cards[skip.object_id].zone)
        self.assertEqual('battlefield', session.state.cards[target.object_id].zone)
        details = self.lode_treasures(session, 6)
        self.assertEqual((candidate.ref, 4, 1), tuple(details[k] for k in (
            'discovered_card', 'discovered_mana_value', 'bottom_count',
        )))
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.replay_lode(session, 'created-before-nested-resolution')
        self.assertIsNone(H.resolve(self, session))
        self.assertEqual('hand', session.state.cards[target.object_id].zone)
        self.lode_treasures(session, 6)

    def test_mother_lode_keeps_declined_or_unpayable_discovery_in_hand(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        for index, (name, choice, value) in enumerate((('Hill Giant', 'decline', 4), ('Cascade Trial', None, 2))):
            with self.subTest(name=name):
                session = H.session(self, 949795 + index)
                candidate = H.add(self, session.engine, name, zone='library', ref='lode-hand-candidate')
                self.closed(candidate)
                H.add(self, session.engine, 'Generic Bound Body', seat='B', ref='lode-sacrifice-target')
                self.mother_lode(session, H)
                decision = H.resolve(self, session)
                if choice:
                    self.assertIsNotNone(decision)
                    self.lode_treasures(session, 0, completed=False)
                    result = session.act('pilot:A', {'action_id': 'choose', 'choice': choice})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.assertIsNone(decision)
                self.assertEqual('hand', session.state.cards[candidate.object_id].zone)
                details = self.lode_treasures(session, 10 - value)
                self.assertEqual((candidate.ref, value), (details['discovered_card'], details['discovered_mana_value']))
                self.replay_lode(session, 'declined-to-hand' if choice else 'additional-cost-unavailable')

    def test_mother_lode_distinguishes_empty_exhausted_lands_and_equal_threshold(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        for index, (case, names, value, amount) in enumerate((
                ('empty-library', (), None, 0), ('last-exiled-land', ('Forest', 'Island'), 0, 10),
                ('exact-limit', ('Apex Devastator',), 10, 0))):
            with self.subTest(case=case):
                session = H.session(self, 949797 + index)
                engine = session.engine
                for oid in tuple(session.state.players['A'].zones['library']):
                    engine.move_card(oid, 'outside', log=False)
                cards = [H.add(self, engine, name, zone='library', ref=f'lode-tail-{i}') for i, name in enumerate(names)]
                self.mother_lode(session, H)
                decision = H.resolve(self, session)
                if case == 'exact-limit':
                    self.assertIsNotNone(decision)
                    result = session.act('pilot:A', {'action_id': 'choose', 'choice': 'decline'})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual('hand', session.state.cards[cards[0].object_id].zone)
                else:
                    self.assertIsNone(decision)
                    self.assertTrue(all(session.state.cards[card.object_id].zone == 'library' for card in cards))
                details = self.lode_treasures(session, amount)
                last = cards[0].ref if cards else None
                self.assertEqual((last, value), (details['discovered_card'], details['discovered_mana_value']))
                self.replay_lode(session, case)

    def test_chaos_wand_casts_from_other_library_and_returns_unused_cards(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash

        for index, choice in enumerate(('cast', 'decline', 'exhausted', 'unpayable')):
            with self.subTest(choice=choice):
                session = H.session(self, 766001 + index)
                engine = session.engine
                session.state.config.semantic_policy = 'trusted_only'
                source = H.add(self, engine, 'Chaos Wand', ref='SUPPLIER_WAND')
                names = ('Forest', 'Generic Bound Plains') if choice == 'exhausted' else (
                    'Forest', 'Tormenting Voice' if choice == 'unpayable' else 'Lightning Bolt', 'Generic Bound Growth')
                cards = [H.add(self, engine, name, seat='B', zone='library', ref=f'SUPPLIER_TOP{position}')
                         for position, name in enumerate(names)]
                library = engine.state.players['B'].zones['library']
                if choice == 'exhausted':
                    for oid in list(library):
                        if oid not in {card.object_id for card in cards}:
                            engine.move_card(oid, 'exile', log=False)
                for card in cards:
                    library.remove(card.object_id)
                library.extend(card.object_id for card in reversed(cards))
                original_library = list(library)
                own_library = list(engine.state.players['A'].zones['library'])
                self.closed(source)
                if choice == 'unpayable':
                    self.closed(cards[1])
                    for oid in list(engine.state.players['A'].zones['hand']):
                        engine.move_card(oid, 'exile', log=False)
                action = H.ready(self, session, source, {'C': 4})
                H.checkpoint(self, session)
                result = session.act('pilot:A', {'action_id': action['id'], 'targets': ['B'], 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                pending = H.resolve(self, session)
                if choice in {'exhausted', 'unpayable'}:
                    self.assertIsNone(pending)
                    if choice == 'exhausted':
                        self.assertCountEqual(original_library, engine.state.players['B'].zones['library'])
                    else:
                        self.assertCountEqual([c.object_id for c in cards[:2]],
                                              engine.state.players['B'].zones['library'][:2])
                else:
                    self.assertEqual('semantic.choice', pending.kind)
                    self.assertEqual(['pilot:A'], session.pending_principals())
                    self.assertEqual(['exile', 'exile', 'library'], [engine.state.cards[c.object_id].zone for c in cards])
                    self.assertNotIn(cards[2].ref, str(session.packet('pilot:C', full=True)))
                    session = H.replay(self, session, load=True)
                    engine = session.engine
                    library = engine.state.players['B'].zones['library']
                    option, = session.packet('pilot:A', full=True)['decision']['ctx']['cast_options']
                    command = {'action_id': 'choose', 'choice': choice}
                    if choice == 'cast':
                        command['cast'] = {'cost_option': option['id'], 'targets': ['C']}
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act('pilot:B', command).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    if choice == 'cast':
                        wrong = {**command, 'cast': {**command['cast'], 'targets': [source.ref]}}
                        self.assertFalse(session.act('pilot:A', wrong).ok)
                        self.assertEqual(before, authoritative_state_hash(session.state))
                    result = scenario.accepted_action(self, session.act, 'pilot:A', command)
                    if choice == 'cast':
                        spell, = session.state.stack
                        self.assertEqual('A', spell.controller)
                        self.assertEqual('B', engine.state.cards[cards[1].object_id].owner)
                    self.assertIsNone(H.resolve(self, session))
                    self.assertEqual(37 if choice == 'cast' else 40, session.state.players['C'].life)
                    returned = cards[:1] if choice == 'cast' else cards[:2]
                    self.assertCountEqual([c.object_id for c in returned],
                                          engine.state.players['B'].zones['library'][:len(returned)])
                    self.assertEqual('graveyard' if choice == 'cast' else 'library', engine.state.cards[cards[1].object_id].zone)
                self.assertEqual(own_library, engine.state.players['A'].zones['library'])
                H.replay(self, session, load=True)

    def test_combat_sources_use_damaged_library_and_return_declined_card(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.model import CombatState

        for index, (name, damage) in enumerate((('Dazzling Sphinx', 4), ("Gríma, Saruman's Footman", 1))):
            with self.subTest(source=name):
                session = H.session(self, 766201 + index)
                engine = session.engine
                session.state.config.semantic_policy = 'trusted_only'
                source = H.add(self, engine, name, ref='SUPPLIER_ATTACKER')
                source.acquired_control_turn_count = -1
                cards = [H.add(self, engine, card_name, seat='B', zone='library', ref=f'COMBAT_TOP{position}')
                         for position, card_name in enumerate(('Forest', 'Lightning Bolt', 'Generic Bound Growth'))]
                library = engine.state.players['B'].zones['library']
                for card in cards:
                    library.remove(card.object_id)
                library.extend(card.object_id for card in reversed(cards))
                self.closed(source)
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                engine.state.active_player = 'A'
                engine.state.started = True
                engine.state.phase = 'combat'
                engine.state.step = 'declare_attackers'
                engine.state.phase_index = 5
                engine.state.combat = CombatState()
                engine._issue_attackers()
                H.checkpoint(self, session)
                for _ in range(48):
                    kind = session.state.pending_decision.kind
                    if kind == 'semantic.choice':
                        break
                    if kind == 'combat.attackers':
                        command = {'action_id': 'attack', 'attackers': {source.ref: 'B'}}
                    elif kind == 'combat.blockers':
                        command = {'action_id': 'block', 'blocks': {}}
                    else:
                        self.assertEqual('priority', kind)
                        command = {'action_id': 'pass'}
                    accepted = scenario.accepted_action(self, session.act, session.pending_principals()[0], command)
                else:
                    self.fail('The actual combat damage did not reach its supplied-card choice')
                self.assertEqual(40 - damage, session.state.players['B'].life)
                self.assertEqual(['pilot:A'], session.pending_principals())
                self.assertNotIn(cards[2].ref, str(session.packet('pilot:D', full=True)))
                accepted = session.act('pilot:A', {'action_id': 'choose', 'choice': 'decline'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(H.resolve(self, session))
                self.assertCountEqual([c.object_id for c in cards[:2]],
                                      engine.state.players['B'].zones['library'][:2])
                self.assertFalse(any(event.code == 'library.discover' for event in session.state.events))
                H.replay(self, session, load=True)

    def test_supplied_cast_has_no_offer_when_target_concedes_before_resolution(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        session = H.session(self, 766501)
        engine = session.engine
        session.state.config.semantic_policy = 'trusted_only'
        source = H.add(self, engine, 'Chaos Wand', ref='DEPARTING_SUPPLIER_WAND')
        card = H.add(self, engine, 'Lightning Bolt', seat='B', zone='library', ref='DEPARTING_SUPPLIED_CARD')
        self.closed(source)
        action = H.ready(self, session, source, {'C': 4})
        surviving_libraries = {seat: list(engine.state.players[seat].zones['library']) for seat in 'ACD'}
        H.checkpoint(self, session)
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': ['B'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'pass'})
        self.assertEqual(['pilot:B'], session.pending_principals())
        result = session.act('pilot:B', {'action_id': 'concede', 'choices': {'confirm_concede': True}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(session.state.players['B'].in_game)
        self.assertEqual('outside', session.state.cards[card.object_id].zone)
        self.assertIsNone(H.resolve(self, session))
        self.assertFalse(session.state.stack)
        self.assertEqual(surviving_libraries, {seat: session.state.players[seat].zones['library'] for seat in 'ACD'})
        H.replay(self, session, load=True)

    def test_actual_nico_casts_first_nonland_or_leaves_every_unused_card_exiled(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash

        for index, choice in enumerate(('cast', 'decline')):
            with self.subTest(choice=choice):
                session = H.session(self, 6082701 + index)
                engine = session.engine
                session.state.config.semantic_policy = 'trusted_only'
                source = H.add(self, engine, 'Nico Minoru, Runaway', ref='NICO')
                source.acquired_control_turn_count = -1
                discard = H.add(self, engine, 'Generic Bound Plains', zone='hand', ref='NICO_DISCARD')
                names = ('Forest', 'Lightning Bolt', 'Generic Bound Growth')
                cards = [H.add(self, engine, name, zone='library', ref=f'NICO_TOP{position}')
                         for position, name in enumerate(names)]
                library = engine.state.players['A'].zones['library']
                for card in cards:
                    library.remove(card.object_id)
                library.extend(card.object_id for card in reversed(cards))
                self.closed(source)
                self.closed(cards[1])
                action = H.ready(self, session, source, {'C': 2, 'R': 1})
                H.checkpoint(self, session)

                accepted = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': [discard.ref], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual('graveyard', session.state.cards[discard.object_id].zone)
                self.assertTrue(session.state.cards[source.object_id].tapped)
                self.assertFalse(any(session.state.players['A'].mana_pool.values()))
                pending = H.resolve(self, session)
                self.assertIsNotNone(pending)
                self.assertEqual('semantic.choice', pending.kind)
                self.assertEqual(['exile', 'exile', 'library'], [session.state.cards[c.object_id].zone for c in cards])
                self.assertNotIn(cards[2].ref, str(session.packet('pilot:B', full=True)))
                session = H.replay(self, session, load=True)
                public = session.packet('pilot:A', full=True)['decision']['ctx']
                option, = public['cast_options']
                command = {'action_id': 'choose', 'choice': choice}
                if choice == 'cast':
                    command['cast'] = {'cost_option': option['id'], 'targets': ['B']}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act('pilot:B', command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                if choice == 'cast':
                    malformed = {**command, 'cast': {**command['cast'], 'targets': [discard.ref]}}
                    self.assertFalse(session.act('pilot:A', malformed).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = scenario.accepted_action(self, session.act, 'pilot:A', command)
                self.assertIsNone(H.resolve(self, session))
                self.assertEqual('exile', session.state.cards[cards[0].object_id].zone)
                self.assertEqual('library', session.state.cards[cards[2].object_id].zone)
                if choice == 'cast':
                    self.assertEqual('graveyard', session.state.cards[cards[1].object_id].zone)
                    self.assertEqual([35, 38, 38], [session.state.players[seat].life for seat in 'BCD'])
                else:
                    self.assertEqual('exile', session.state.cards[cards[1].object_id].zone)
                    self.assertEqual([40, 40, 40], [session.state.players[seat].life for seat in 'BCD'])
                self.assertFalse(any(event.code == 'library.discover' for event in session.state.events))
                H.replay(self, session, load=True)

    def test_actual_wandas_vision_casts_from_exile_only_on_the_second_spell(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        session = H.session(self, 6082703)
        engine = session.engine
        session.state.config.semantic_policy = 'trusted_only'
        source = H.add(self, engine, "Wanda's Vision", ref='WANDA')
        first = H.add(self, engine, 'Lightning Bolt', zone='hand', ref='FIRST_BOLT')
        second = H.add(self, engine, 'Lightning Bolt', zone='hand', ref='SECOND_BOLT')
        land = H.add(self, engine, 'Forest', zone='library', ref='WANDA_LAND')
        third = H.add(self, engine, 'Lightning Bolt', zone='library', ref='WANDA_BOLT')
        library = engine.state.players['A'].zones['library']
        for card in (land, third):
            library.remove(card.object_id)
        library.extend((third.object_id, land.object_id))
        self.closed(source)
        action = H.ready(self, session, first, {'R': 2})
        H.checkpoint(self, session)

        result = session.act('pilot:A', {'action_id': action['id'], 'targets': ['B'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(H.resolve(self, session))
        self.assertEqual(37, session.state.players['B'].life)
        self.assertEqual('library', session.state.cards[land.object_id].zone)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action = next(row for row in actions if row.get('card') == second.ref)
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': ['B'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        pending = H.resolve(self, session)
        self.assertEqual('semantic.choice', pending.kind)
        self.assertEqual(37, session.state.players['B'].life)
        self.assertEqual('exile', session.state.cards[land.object_id].zone)
        self.assertEqual('exile', session.state.cards[third.object_id].zone)
        option, = session.packet('pilot:A', full=True)['decision']['ctx']['cast_options']
        result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'choice': 'cast',
                                         'cast': {'cost_option': option['id'], 'targets': ['B']}})
        self.assertIsNone(H.resolve(self, session))
        self.assertEqual(31, session.state.players['B'].life)
        self.assertEqual('graveyard', session.state.cards[third.object_id].zone)
        self.assertEqual('exile', session.state.cards[land.object_id].zone)
        H.replay(self, session, load=True)

    def test_original_dinosaur_egg_uses_last_known_toughness_zero_and_optional_decline(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        for index,mode in enumerate(('modified','negative','decline')):
            with self.subTest(mode=mode):
                session=H.session(self,949100+index);engine=session.engine
                egg=H.add(self,engine,'Dinosaur Egg',ref='ORIGINAL_EGG');self.closed(egg)
                if mode!='negative':egg.counters['+1/+1']=2
                names=(('Hill Giant','Endless One','Generic Bound Growth') if mode=='negative' else
                    ('Trumpeting Carnosaur','Hill Giant','Generic Bound Growth'))
                cards=tuple(H.add(self,engine,name,zone='library',ref='EGG_TOP'+str(i)) for i,name in enumerate(names))
                library=engine.state.players['A'].zones['library']
                for card in cards:library.remove(card.object_id)
                library.extend(card.object_id for card in reversed(cards))
                original_library=list(library)
                killer=H.add(self,engine,'Grasp of Darkness' if mode=='negative' else 'Murder',zone='hand')
                self.closed(killer)
                action=H.ready(self,session,killer,{'B':2} if mode=='negative' else {'B':2,'C':1})
                H.checkpoint(self,session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[egg.ref],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
                self.assertEqual('graveyard',engine.state.cards[egg.object_id].zone)
                self.assertEqual({},engine.state.cards[egg.object_id].counters)
                accepted=session.act('pilot:A',{'action_id':'choose','choice':'decline' if mode=='decline' else 'apply'})
                self.assertTrue(accepted.ok,accepted.summary);decision=H.resolve(self,session)
                if mode=='decline':
                    self.assertIsNone(decision);self.assertEqual(original_library,engine.state.players['A'].zones['library'])
                    self.assertFalse(any(event.code=='library.discover' for event in engine.state.events))
                else:
                    self.assertIsNotNone(decision)
                    self.assertEqual(0 if mode=='negative' else 5,decision.continuation['effect']['progress']['amount'])
                    self.assertEqual(('exile','exile','library'),tuple(engine.state.cards[card.object_id].zone for card in cards))
                    self.assertNotIn('Generic Bound Growth',str(session.packet('pilot:B',full=True)))
                    session=H.replay(self,session,load=True);engine=session.engine
                    before=authoritative_state_hash(engine.state)
                    rejected=session.act('pilot:B',{'action_id':'choose','choice':'decline'})
                    self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
                    accepted=session.act('pilot:A',{'action_id':'choose','choice':'decline'})
                    self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
                    self.assertEqual('hand',engine.state.cards[cards[1].object_id].zone)
                    self.assertEqual('library',engine.state.cards[cards[0].object_id].zone)
                    discoveries=[event for event in engine.state.events if event.code=='library.discover']
                    self.assertEqual(1,len(discoveries));self.assertEqual(2,discoveries[0].details['exiled_count'])
                H.replay(self,session,load=True)

    def test_cast_x_and_public_amounts_keep_their_distinct_values_through_casting_and_costs(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        for index,mode in enumerate(('cast_x','public')):
            with self.subTest(mode=mode):
                session=H.session(self,949110+index);engine=session.engine
                artifacts=tuple(H.add(self,engine,'Generic Bound Mentor',ref='AMOUNT_ARTIFACT'+str(i)) for i in range(2))
                target=H.add(self,engine,'Generic Bound Body',seat='B',ref='AMOUNT_TARGET')
                names=(('Hill Giant','Generic Bound Body') if mode=='cast_x' else
                       ('Centaur Courser','Generic Discover Double Cost'))
                cards=tuple(H.add(self,engine,name,zone='library',ref='AMOUNT_TOP'+str(i)) for i,name in enumerate(names))
                library=engine.state.players['A'].zones['library']
                for card in cards:library.remove(card.object_id)
                library.extend(card.object_id for card in reversed(cards))
                source=H.add(self,engine,'Generic Discover Cast X' if mode=='cast_x' else
                    'Generic Discover Public Quantity',zone='hand');self.closed(source)
                action=H.ready(self,session,source,{'R':1,'C':3} if mode=='cast_x' else {'R':1});H.checkpoint(self,session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto',**({'x':3} if mode=='cast_x' else {})})
                self.assertTrue(accepted.ok,accepted.summary);decision=H.resolve(self,session)
                self.assertIsNotNone(decision)
                self.assertEqual(3 if mode=='cast_x' else 2,decision.continuation['effect']['progress']['amount'])
                self.assertTrue(all(engine.state.cards[card.object_id].zone=='exile' for card in cards))
                session=H.replay(self,session,load=True);engine=session.engine
                if mode=='cast_x':
                    accepted=session.act('pilot:A',{'action_id':'choose','choice':'decline'})
                    self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
                    self.assertEqual('hand',engine.state.cards[cards[1].object_id].zone)
                else:
                    options=session.packet('pilot:A',full=True)['decision']['ctx']['cast_options']
                    accepted=session.act('pilot:A',{'action_id':'choose','choice':'cast','cast':{
                        'cost_option':options[0]['id'],'targets':[target.ref],
                        'sacrifice_cards':[artifact.ref for artifact in artifacts]}})
                    self.assertTrue(accepted.ok,accepted.summary)
                    self.assertTrue(all(engine.state.cards[artifact.object_id].zone=='graveyard' for artifact in artifacts))
                    event=next(event for event in engine.state.events if event.code=='library.discover')
                    self.assertEqual(2,event.details['amount'])
                    H.resolve(self,session);self.assertEqual('graveyard',engine.state.cards[target.object_id].zone)
                H.replay(self,session,load=True)

    def test_original_hidden_nursery_pays_sacrifices_and_discovers_after_the_source_leaves(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session=H.session(self,949060);engine=session.engine
        candidate=H.add(self,engine,'Hill Giant',zone='library',ref='LAND_DISCOVERY')
        source=H.add(self,engine,'Hidden Nursery');self.closed(source)
        H.ready(self,session,source,{'G':1,'C':4})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions if row['id'].startswith('activate:'+source.ref+':')
            and 'Discover' in row.get('label',''))
        H.checkpoint(self,session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertEqual('graveyard',engine.state.cards[source.object_id].zone)
        self.assertEqual(0,sum(engine.state.players['A'].mana_pool.values()))
        self.assertIsNotNone(H.resolve(self,session))
        self.assertEqual('exile',engine.state.cards[candidate.object_id].zone)
        session=H.replay(self,session,load=True);engine=session.engine
        accepted=session.act('pilot:A',{'action_id':'choose','choice':'decline'})
        self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
        self.assertEqual('hand',engine.state.cards[candidate.object_id].zone)
        self.assertEqual('graveyard',engine.state.cards[source.object_id].zone)
        H.replay(self,session,load=True)

    def test_discovered_spell_additional_cost_replacement_preserves_parent_permission_and_pays_once(self):
        self.assert_discovered_cost_replacement('Cascade Trial',1,949070)

    def test_two_discovered_spell_cost_objects_wait_and_resume_their_distinct_replacements(self):
        self.assert_discovered_cost_replacement('Generic Discover Double Cost',2,949071)

    def test_paid_conditional_source_return_waits_for_owner_aura_choice_before_parent_followup(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.conditional_exile_model import ConditionalExileBinding,ExiledObjectIdentity
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.zone_transitions import ZoneTransitionOwner
        from quorune.record import authoritative_state_hash
        session=H.session(self,949080);engine=session.engine
        cost=H.add(self,engine,'Generic Bound Body',ref='RETURN_COST')
        held=H.add(self,engine,'Generic Conditional Aura',seat='C',zone='exile',ref='RETURN_AURA')
        attachment=H.add(self,engine,'Generic Bound Body',seat='B',ref='RETURN_SUBJECT')
        binding=ConditionalExileBinding('existing-discover-cost-hold',
            ContinuousObjectIdentity(cost.object_id,cost.logical_object_id),
            (ExiledObjectIdentity(held.object_id,held.ref,held.logical_object_id),))
        ZoneTransitionOwner(engine).remember_conditional_exile(binding)
        candidate=H.add(self,engine,'Generic Conditional Cast Sacrifice',zone='library',ref='RETURN_SPELL');self.closed(candidate)
        source=H.add(self,engine,'Generic Discover Followup',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'R':1});H.checkpoint(self,session)
        before_hand=len(session.state.players['A'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
        options=session.packet('pilot:A',full=True)['decision']['ctx']['cast_options']
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','choice':'cast',
            'cast':{'cost_option':options[0]['id'],'sacrifice_cards':[cost.ref]}})
        self.assertEqual('aura.entry',session.state.pending_decision.kind)
        self.assertEqual(['pilot:C'],list(session.pending_principals()))
        self.assertEqual(('graveyard','exile','stack','stack'),tuple(engine.state.cards[card.object_id].zone
            for card in (cost,held,candidate,source)))
        self.assertEqual(before_hand-1,len(engine.state.players['A'].zones['hand']))
        session=H.replay(self,session,load=True);engine=session.engine
        before=authoritative_state_hash(engine.state)
        rejected=session.act('pilot:A',{'action_id':'choose','aura_target':attachment.ref})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        rejected=session.act('pilot:C',{'action_id':'choose','aura_target':cost.ref})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        accepted=session.act('pilot:C',{'action_id':'choose','aura_target':attachment.ref})
        self.assertTrue(accepted.ok,accepted.summary)
        returned=engine.state.cards[held.object_id]
        self.assertEqual(('battlefield','C',attachment.object_id),(returned.zone,returned.controller,returned.attached_to))
        self.assertEqual('graveyard',engine.state.cards[source.object_id].zone)
        self.assertEqual('stack',engine.state.cards[candidate.object_id].zone)
        self.assertEqual(before_hand,len(engine.state.players['A'].zones['hand']))
        H.resolve(self,session)
        self.assertEqual(before_hand+1,len(engine.state.players['A'].zones['hand']))
        self.assertEqual(1,sum(event.code=='cost.sacrifice' and event.details.get('object')==cost.ref for event in engine.state.events))
        H.replay(self,session,load=True)

    def assert_discovered_cost_replacement(self,candidate_name,cost_count,seed):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        session=H.session(self,seed);engine=session.engine
        candidate=H.add(self,engine,candidate_name,zone='library',ref='COST_CANDIDATE');self.closed(candidate)
        artifacts=tuple(H.add(self,engine,'Generic Bound Mentor',ref='COST_ARTIFACT'+str(index)) for index in range(cost_count))
        target=H.add(self,engine,'Generic Bound Body',seat='B',ref='COST_TARGET')
        # Same reviewed replacement controls as the current SBA/casting tests;
        # Dauthi whole-card strict admission is not the claim under test.
        H.add(self,engine,'Dauthi Voidwalker',seat='B',ref='COST_REPLACE_ONE')
        H.add(self,engine,'Dauthi Voidwalker',seat='B',ref='COST_REPLACE_TWO')
        source=H.add(self,engine,'Generic Discover Followup',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'R':1});H.checkpoint(self,session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
        options=session.packet('pilot:A',full=True)['decision']['ctx']['cast_options']
        self.assertTrue(options)
        self.assertTrue(all(artifact.ref in options[0]['choice_schema']['sacrifice_cards']['legal_refs'] for artifact in artifacts))
        before_hand=list(engine.state.players['A'].zones['hand'])
        before_payment=authoritative_state_hash(engine.state)
        rejected=session.act('pilot:A',{'action_id':'choose','choice':'cast',
            'cast':{'_mana_payment_id':'FORGED','cost_option':options[0]['id'],
                'targets':[target.ref],'sacrifice_cards':[artifact.ref for artifact in artifacts]}})
        self.assertFalse(rejected.ok);self.assertEqual(before_payment,authoritative_state_hash(engine.state))
        accepted=session.act('pilot:A',{'action_id':'choose','choice':'cast',
            'cast':{'cost_option':options[0]['id'],'targets':[target.ref],'sacrifice_cards':[artifact.ref for artifact in artifacts]}})
        if not accepted.ok:self.assertEqual(before_payment,authoritative_state_hash(engine.state))
        self.assertTrue(accepted.ok,accepted.summary)
        for index in range(cost_count):
            self.assertEqual('replacement.order',session.state.pending_decision.kind)
            self.assertEqual('exile',engine.state.cards[candidate.object_id].zone)
            self.assertTrue(all(engine.state.cards[artifact.object_id].zone=='battlefield' for artifact in artifacts))
            self.assertFalse(any(item.card_object_id==candidate.object_id for item in session.state.stack))
            self.assertEqual(before_hand,engine.state.players['A'].zones['hand'])
            session=H.replay(self,session,load=True);engine=session.engine
            before=authoritative_state_hash(engine.state)
            selected=session.packet('pilot:A',full=True)['decision']['ctx']['options'][index%2]['id']
            self.assertEqual(before,authoritative_state_hash(engine.state),'Replacement projection changed authoritative state')
            rejected=session.act('pilot:B',{'action_id':'choose','replacement':selected})
            self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
            accepted=session.act('pilot:A',{'action_id':'choose','replacement':selected})
            self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(all(engine.state.cards[artifact.object_id].zone=='exile' for artifact in artifacts))
        self.assertEqual('stack',engine.state.cards[candidate.object_id].zone)
        self.assertEqual(len(before_hand)+1,len(engine.state.players['A'].zones['hand']))
        for artifact in artifacts:
            self.assertEqual(1,sum(event.code=='cost.sacrifice' and event.details.get('object')==artifact.ref for event in engine.state.events))
        # The same opponent replacements also apply to each A-owned spell's
        # eventual graveyard destination, independently of its paid cost.
        self.assertEqual('replacement.order',session.state.pending_decision.kind)
        self.assertEqual('stack',engine.state.cards[source.object_id].zone)
        selected=session.packet('pilot:A',full=True)['decision']['ctx']['options'][0]['id']
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','replacement':selected})
        self.assertEqual('exile',engine.state.cards[source.object_id].zone)
        self.assertIsNotNone(H.resolve(self,session))
        self.assertEqual('graveyard',engine.state.cards[target.object_id].zone)
        selected=session.packet('pilot:A',full=True)['decision']['ctx']['options'][0]['id']
        accepted=session.act('pilot:A',{'action_id':'choose','replacement':selected})
        self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
        self.assertEqual('exile',engine.state.cards[candidate.object_id].zone)
        H.replay(self,session,load=True)

    def test_original_daring_discovery_exiles_until_inclusive_limit_then_casts_or_puts_in_hand(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        for index,choice in enumerate(('cast','decline')):
            with self.subTest(choice=choice):
                session=H.session(self,949001+index);engine=session.engine
                names=('Forest','Trumpeting Carnosaur','Hill Giant','Generic Bound Growth')
                cards=tuple(H.add(self,engine,name,zone='library',ref='DISCOVER'+str(i)) for i,name in enumerate(names))
                library=engine.state.players['A'].zones['library']
                for card in cards:library.remove(card.object_id)
                library.extend(card.object_id for card in reversed(cards))
                target=H.add(self,engine,'Generic Bound Body',seat='B',ref='BLOCKER')
                source=H.add(self,engine,'Daring Discovery',zone='hand');self.closed(source)
                action=H.ready(self,session,source,{'R':2,'C':4});H.checkpoint(self,session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
                self.assertEqual(['exile','exile','exile','library'],
                    [engine.state.cards[card.object_id].zone for card in cards])
                self.assertIn('Hill Giant',str(session.packet('pilot:B',full=True)))
                self.assertNotIn('Generic Bound Growth',str(session.packet('pilot:B',full=True)))
                session=H.replay(self,session,load=True);engine=session.engine
                response={'action_id':'choose','choice':choice}
                before=authoritative_state_hash(engine.state)
                rejected=session.act('pilot:B',response)
                self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
                accepted = scenario.accepted_action(self, session.act, 'pilot:A',response)
                if choice=='cast':
                    self.assertTrue(any(item.card_object_id==cards[2].object_id and item.kind=='spell' for item in session.state.stack))
                H.resolve(self,session)
                self.assertEqual('battlefield' if choice=='cast' else 'hand',engine.state.cards[cards[2].object_id].zone)
                self.assertTrue(all(engine.state.cards[card.object_id].zone=='library' for card in (cards[0],cards[1],cards[3])))
                self.assertEqual(1,sum(event.code=='library.discover' for event in engine.state.events))
                self.assertNotIn('Generic Bound Growth',str(session.packet('pilot:B',full=True)))
                H.replay(self,session,load=True)

    def test_original_daring_discovery_empty_library_completes_without_a_choice(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session=H.session(self,949010);engine=session.engine
        for oid in tuple(engine.state.players['A'].zones['library']):engine.move_card(oid,'outside',log=False)
        target=H.add(self,engine,'Generic Bound Body',seat='B',ref='BLOCKER')
        source=H.add(self,engine,'Daring Discovery',zone='hand')
        self.closed(source)
        action=H.ready(self,session,source,{'R':2,'C':4});H.checkpoint(self,session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(H.resolve(self,session))
        self.assertEqual(1,sum(event.code=='library.discover' for event in engine.state.events))
        H.replay(self,session,load=True)

    def test_nested_cast_uses_front_card_types_and_finishes_followup_before_the_new_spell_resolves(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session=H.session(self,949020);engine=session.engine
        names=('Forest','Cascade Creature // Cascade Refuge','Generic Bound Growth')
        cards=tuple(H.add(self,engine,name,zone='library',ref='NESTED'+str(i)) for i,name in enumerate(names))
        library=engine.state.players['A'].zones['library']
        for card in cards:library.remove(card.object_id)
        library.extend(card.object_id for card in reversed(cards))
        source=H.add(self,engine,'Generic Discover Followup',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'R':1});H.checkpoint(self,session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
        self.assertEqual(('exile','exile','library'),tuple(engine.state.cards[card.object_id].zone for card in cards))
        session=H.replay(self,session,load=True);engine=session.engine
        options=session.packet('pilot:A',full=True)['decision']['ctx']['cast_options']
        self.assertEqual(['Cascade Creature'],[option.get('face') for option in options])
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','choice':'cast',
            'cast':{'face':'Cascade Creature','cost_option':options[0]['id']}})
        self.assertEqual('graveyard',engine.state.cards[source.object_id].zone)
        self.assertEqual('hand',engine.state.cards[cards[2].object_id].zone)
        self.assertTrue(any(item.kind=='spell' and item.card_object_id==cards[1].object_id for item in session.state.stack))
        H.resolve(self,session)
        self.assertEqual('battlefield',engine.state.cards[cards[1].object_id].zone)
        self.assertEqual('Cascade Creature',engine.state.cards[cards[1].object_id].active_face)
        H.replay(self,session,load=True)

    def test_original_discovery_uses_combined_split_value_then_offers_distinct_legal_faces(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        session=H.session(self,949030);engine=session.engine
        cards=tuple(H.add(self,engine,name,zone='library',ref='SPLIT'+str(i))
            for i,name in enumerate(('Boom // Bust','Dead // Gone','Generic Bound Growth')))
        library=engine.state.players['A'].zones['library']
        for card in cards:library.remove(card.object_id)
        library.extend(card.object_id for card in reversed(cards))
        target=H.add(self,engine,'Generic Bound Body',seat='B',ref='BLOCKER')
        source=H.add(self,engine,'Daring Discovery',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'R':2,'C':4});H.checkpoint(self,session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
        self.assertEqual(['exile','exile','library'],[engine.state.cards[card.object_id].zone for card in cards])
        session=H.replay(self,session,load=True);engine=session.engine
        options=session.packet('pilot:A',full=True)['decision']['ctx']['cast_options']
        self.assertEqual({'Dead','Gone'},{option.get('face') for option in options})
        self.assertEqual(len(options),len({option['id'] for option in options}))
        gone=next(option for option in options if option['face']=='Gone')
        before=authoritative_state_hash(engine.state)
        rejected=session.act('pilot:A',{'action_id':'choose','choice':'cast',
            'cast':{'face':'Dead // Gone','cost_option':gone['id'],'targets':[target.ref]}})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        accepted=session.act('pilot:A',{'action_id':'choose','choice':'cast',
            'cast':{'face':'Gone','cost_option':gone['id'],'targets':[target.ref]}})
        self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
        self.assertEqual('hand',engine.state.cards[target.object_id].zone)
        self.assertEqual('graveyard',engine.state.cards[cards[1].object_id].zone)
        self.assertEqual('library',engine.state.cards[cards[0].object_id].zone)
        H.replay(self,session,load=True)

    def test_original_discovery_moves_an_uncastable_card_to_hand_and_free_x_cast_announces_zero(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        for index,name in enumerate(('Generic Bound Growth','Endless One')):
            with self.subTest(candidate=name):
                session=H.session(self,949040+index);engine=session.engine
                card=H.add(self,engine,name,zone='library',ref='CANDIDATE')
                target=H.add(self,engine,'Generic Bound Body',seat='B',ref='BLOCKER')
                source=H.add(self,engine,'Daring Discovery',zone='hand');self.closed(source)
                action=H.ready(self,session,source,{'R':2,'C':4});H.checkpoint(self,session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);decision=H.resolve(self,session)
                if name=='Generic Bound Growth':
                    self.assertIsNone(decision)
                    self.assertEqual('hand',engine.state.cards[card.object_id].zone)
                else:
                    self.assertIsNotNone(decision);self.closed(card)
                    session=H.replay(self,session,load=True);engine=session.engine
                    before=authoritative_state_hash(engine.state)
                    rejected=session.act('pilot:A',{'action_id':'choose','choice':'cast','cast':{'x':1}})
                    self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
                    accepted=session.act('pilot:A',{'action_id':'choose','choice':'cast','cast':{'x':0}})
                    self.assertTrue(accepted.ok,accepted.summary)
                    spell=next(item for item in session.state.stack if item.card_object_id==card.object_id)
                    self.assertEqual(0,spell.x_value);H.resolve(self,session)
                    self.assertEqual('graveyard',engine.state.cards[card.object_id].zone)
                H.replay(self,session,load=True)

    def test_cleanup_commander_replacement_suspends_the_whole_bottom_batch_then_resumes_the_tail(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        session=H.session(self,949050);engine=session.engine
        commander=next(card for card in engine.state.cards.values() if card.owner=='A' and card.is_commander)
        engine.state.players['A'].zones[commander.zone].remove(commander.object_id)
        commander.zone='library';commander.zone_change_counter+=1
        commander.known_to=['A'];commander.revealed_to=['A']
        engine.state.players['A'].zones['library'].append(commander.object_id)
        other=H.add(self,engine,'Generic Bound Body',zone='library',ref='CLEANUP_OTHER')
        candidate=H.add(self,engine,'Endless One',zone='library',ref='CLEANUP_ZERO')
        tail=H.add(self,engine,'Generic Bound Growth',zone='library',ref='CLEANUP_TAIL')
        cards=(commander,other,candidate,tail);library=engine.state.players['A'].zones['library']
        for card in cards:library.remove(card.object_id)
        library.extend(card.object_id for card in reversed(cards))
        source=H.add(self,engine,'Generic Discover Zero',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'R':1});H.checkpoint(self,session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
        accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','choice':'decline'})
        self.assertEqual('replacement.order',session.state.pending_decision.kind)
        self.assertEqual(('exile','exile','library'),tuple(engine.state.cards[card.object_id].zone
            for card in (commander,other,tail)))
        session=H.replay(self,session,load=True);engine=session.engine
        options=session.packet('pilot:A',full=True)['decision']['ctx']['options']
        selected=next(option['id'] for option in options if not option['id'].startswith('decline:'))
        before=authoritative_state_hash(engine.state)
        rejected=session.act('pilot:B',{'action_id':'choose','replacement':selected})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        accepted=session.act('pilot:A',{'action_id':'choose','replacement':selected})
        self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
        self.assertEqual(('command','library','hand','hand'),tuple(engine.state.cards[card.object_id].zone for card in cards))
        self.assertEqual(1,sum(event.code=='library.discover' for event in engine.state.events))
        H.replay(self,session,load=True)


class FixedTopExileTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "fixed-top-exile.sqlite3"
        from fixture_db_support import write_fixture_card_subset

        officer = write_fixture_card_subset(ROOT / "tests/fixtures", path.parent,
            "pinned-ci-backfill-part-01-cards.json", {"Lieutenant Nyota Uhura"})
        files = [ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "discover-cards.json", "global-alternative-cost-cards.json",
            "morph-rules-cards.json", "prototype-cards.json", "chosen-impulse-access-cards.json",
            "declared-impulse-access-cards.json", "end-step-impulse-access-cards.json",
            "resolving-top-play-cards.json", "distinct-sacrifice-cards.json", "captured-draw-cast-cards.json",
            "draw-rules-cards.json", "fixed-top-order-cards.json", "paid-sacrifice-creature-stat-cards.json",
            "bargain-cards.json", "external-entry-tapped-cards.json", "revealed-entry-followup-cards.json",
            "counter-doubling-cards.json", "counter-placement-event-cards.json", "fixed-extra-turn-cards.json",
            "lazotep-plating-cards.json")]
        visibility = write_fixture_card_subset(ROOT / "tests/fixtures", path.parent,
            "public-library-action-permission-cards.json",
            {"Generic Library Look Permission", "Generic Library Reveal Permission"})
        build_fixture_database([*files, officer, visibility], path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Fixed top exile witness', db=cls.db)

    def options(self, session):
        self.assertEqual("semantic.choice", session.state.pending_decision.kind)
        return session.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]

    def cast_result(self, session, card, targets=()):
        option, = [row for row in self.options(session) if row["card"] == card.ref]
        cast = {"cost_option": option["id"]}
        if targets:
            cast["targets"] = list(targets)
        result = session.act("pilot:A", {"action_id": "choose", "choice": "cast", "cast": cast})
        self.assertTrue(result.ok, result.summary)

    def _prefix_game(self, seed, top, *, lands=("Forest",), supplier="B"):
        game = self.session(seed)
        source = self.add(game.engine, "Lieutenant Nyota Uhura")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        for index, name in enumerate(lands):
            self.add(game.engine, name, ref=f"counted-land-{index}")
        batch = [self.add(game.engine, name, seat=supplier, zone="library", ref=f"prefix-card-{index}")
                 for index, name in reversed(list(enumerate(top)))]
        return game, source, tuple(reversed(batch))

    def _prefix_action(self, game, source):
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in rows if row["id"].startswith(f"activate:{source.ref}:")]
        return {"action_id": action["id"], "targets": ["B"], "pay": "manual", "payment": {"C": 4}}

    def _activate_prefix(self, game, source, supplier="B", *, mana=None, active="A"):
        scenario.prepare_checkpoint(self, game, mana=mana or {"C": 4}, active=active)
        command = {**self._prefix_action(game, source), "targets": [supplier]}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        parent, = game.state.stack
        self.assertEqual(("activated_ability", "A", [supplier], None),
                         (parent.kind, parent.controller, parent.targets, parent.x_value))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        return parent

    def _reject_prefix(self, game, seat, command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_distinct_lands_opponent_exile_requires_the_original_tap_activation(self):
        from quorune.rules.variant_spec import Variant, VariantSpec

        game = self.session(1190401)
        source = self.add(game.engine, "Lieutenant Nyota Uhura", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"U": 1, "C": 6})
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual((2, 3), tuple(game.engine._numeric_stat(source.object_id, key)
                                       for key in ("power", "toughness")))
        self.priority(game, "A")
        self.assertFalse(any(row["id"].startswith(f"activate:{source.ref}:")
                             for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]))
        self.replay(game, load=True)

        game, source, (secret,) = self._prefix_game(1190402, ["Lightning Bolt"])
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, mana={"C": 5})
        command = self._prefix_action(game, source)
        before = list(game.state.players["A"].zones["hand"])
        self._reject_prefix(game, "C", command)
        for change in ({"targets": []}, {"targets": ["A"]}, {"targets": ["B", "C"]},
                       {"targets": ["E"]}, {"payment": {"C": 3}}, {"payment": {"C": 5}}, {"x": 2},
                       {"count": 2}, {"discard_cards": [game.state.cards[before[0]].ref]}):
            self._reject_prefix(game, "A", {**command, **change})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        parent, = game.state.stack
        self.assertEqual(["B"], parent.targets)
        self.assertIsNone(parent.x_value)
        self.assertEqual(before, game.state.players["A"].zones["hand"])
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertNotIn(secret.ref, str(game.packet("spectator", full=True)))
        self.assertEqual("library", game.state.cards[secret.object_id].zone)
        self.cast_for(game, "B", stifle, [parent.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[secret.object_id].zone)
        self.assertEqual(0, game.state.cards[secret.object_id].zone_change_counter)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(event.code == "library.bottom.random" for event in game.state.events))
        self.replay(game, load=True)

        for opponent in ("C", "D"):
            with self.subTest(opponent=opponent):
                game, source, _ = self._prefix_game(1190403, [])
                order = tuple(game.state.turn_order)
                self.assertEqual(("A", "B", "C", "D"), order)
                spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order, teams=("blue", "blue", "red", "red"))
                roster = spec.turn_start(order)
                self.assertEqual({"C", "D"}, set(roster.opponents("A")))
                game.state.config.multiplayer = spec
                game.state.influence_snapshot = roster.influence
                scenario.prepare_checkpoint(self, game, mana={"C": 4})
                command = self._prefix_action(game, source)
                self._reject_prefix(game, "A", {**command, "targets": ["B"]})
                scenario.accepted_action(self, game.act, "pilot:A", {**command, "targets": [opponent]})
                self.assertEqual([opponent], game.state.stack[-1].targets)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))

        for tapped, available in ((True, 4), (False, 3)):
            game, source, _ = self._prefix_game(1190404 + available, [], lands=())
            source.tapped = tapped
            scenario.prepare_checkpoint(self, game, mana={"C": available})
            self._reject_prefix(game, "A", command)
            self.assertEqual(tapped, game.state.cards[source.object_id].tapped)
            self.assertFalse(game.state.stack)

    def test_opponent_prefix_counts_distinct_lands_only_on_resolution(self):
        game, source, (bolt, other) = self._prefix_game(
            1190410, ["Lightning Bolt", "Divination"], lands=("Island", "Island", "Mountain"))
        self.add(game.engine, "Plains", seat="B", ref="supplier-plains")
        self.add(game.engine, "Forest", seat="B", ref="supplier-forest")
        self.add(game.engine, "Plains", ref="absent-plains").phased_out = True
        removal = self.add(game.engine, "Foundry Helix", zone="hand")
        mountain = game.state.cards["fixture:counted-land-2"]
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        self._activate_prefix(game, source, mana={"C": 5, "R": 1, "W": 1})
        self.priority(game, "A")
        action = self.action(game, "A", removal)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto",
            "sacrifice_cards": [mountain.ref], "targets": ["D"]})
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[mountain.object_id].zone)
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual([bolt.ref], [row["card"] for row in self.options(game)])
        self.assertEqual(("exile", "library"), tuple(game.state.cards[c.object_id].zone for c in (bolt, other)))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.replay(game, load=True)

        game, source, (secret,) = self._prefix_game(1190411, ["Lightning Bolt"])
        shield = self.add(game.engine, "Lazotep Plating", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        parent = self._activate_prefix(game, source)
        self.cast_for(game, "B", shield)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(e.code == "stack.counter" and e.details.get("stack") == parent.ref
                            for e in game.state.events))
        self.assertEqual(0, game.state.cards[secret.object_id].zone_change_counter)
        self.assertNotIn(secret.ref, str(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

        game, source, _ = self._prefix_game(1190413, ["Divination"])
        preserved = self.add(game.engine, "Lightning Bolt", seat="C", zone="library", ref="untouched-supplier")
        self._activate_prefix(game, source)
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(preserved.object_id, game.state.players["C"].zones["library"][-1])
        self.assertFalse(any(e.code == "library.bottom.random" for e in game.state.events))
        self.replay(game, load=True)

        game, source, _ = self._prefix_game(1190414, ["Divination"])
        shield = self.add(game.engine, "Lazotep Plating", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        scenario.prepare_checkpoint(self, game, mana={"C": 4})
        self.cast_for(game, "B", shield)
        self.assertIsNone(self.resolve(game))
        self._reject_prefix(game, "A", self._prefix_action(game, source))
        self.assertFalse(game.state.cards[source.object_id].tapped)

        game, source, (first, second, untouched) = self._prefix_game(
            1190412, ["Divination", "Mountain", "Lightning Bolt"], lands=("Forest", "Island"))
        # A controlled land counts even when another player owns it. The copy
        # shares its current name with Forest. A nameless land contributes zero.
        island = game.state.cards["fixture:counted-land-1"]
        island.owner = "D"
        forest = game.state.cards["fixture:counted-land-0"]
        copied = self.add(game.engine, "Vesuva", ref="renamed-land")
        copied.annotations["copy_overrides"] = game.engine._copyable_characteristics(forest)
        unnamed = self.add(game.engine, "Plains", ref="nameless-land")
        unnamed.annotations["copy_overrides"] = {**game.engine._copyable_characteristics(forest), "name": ""}
        self.assertEqual("Forest", game.engine._effective_card_data(copied)["name"])
        self.assertEqual("", game.engine._effective_card_data(unnamed)["name"])
        self._activate_prefix(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(("exile", "exile", "library"), tuple(
            game.state.cards[card.object_id].zone for card in (first, second, untouched)))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.replay(game, load=True)

    def test_opponent_top_batch_retains_actual_exile_arrivals_and_hidden_suffix(self):
        from unittest.mock import patch
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game, source, (first, land, redirected, last, secret) = self._prefix_game(
            1190420, ["Lightning Bolt", "Mountain", "Blaze", "Divination", "Forest"],
            lands=("Forest", "Island", "Mountain", "Plains"), supplier="C")
        other = self.add(game.engine, "Lightning Bolt", seat="B", zone="library", ref="private-other-top")
        suffix = list(game.state.players["C"].zones["library"][:-4])
        hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        self._activate_prefix(game, source, "C")
        original = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            effect_id="fixture:prefix-redirect", source_id="fixture:prefix-redirect",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                        "logical_object_id": {"eq": redirected.logical_object_id}},
            operations=(SetField("destination", "hand"),),
        )

        def redirect_one(host, **kwargs):
            return (*original(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", redirect_one):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(["A"], game.state.pending_decision.actors)
            self.assertEqual({first.ref, last.ref}, {row["card"] for row in self.options(game)})
            self.assertEqual(suffix, game.state.players["C"].zones["library"])
            self.assertEqual("hand", game.state.cards[redirected.object_id].zone)
            self.assertEqual("library", game.state.cards[other.object_id].zone)
            for seat in "ABCD":
                self.assertEqual(hands[seat] + (seat == "C"), len(game.state.players[seat].zones["hand"]))
            for card in (first, land, last):
                current = game.state.cards[card.object_id]
                self.assertEqual(("C", "exile", False, 1),
                                 (current.owner, current.zone, current.face_down, current.zone_change_counter))
            journal, = [event for event in game.state.events
                        if event.code == "replacement.apply" and event.details.get("object") == redirected.ref]
            self.assertEqual(("exile", "hand"), (journal.details["replaced_destination"], journal.details["destination"]))
            self.assertCountEqual(["C", "analyst"], journal.visibility)
            self.assertIn(redirected.ref, str(game.packet("pilot:C", full=True)))
            for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                public = str(game.packet(principal, full=True))
                for card in (first, land, last):
                    self.assertIn(card.ref, public)
                for card in (secret, redirected):
                    self.assertNotIn(card.ref, public)
                self.assertNotIn("Blaze", public)
                self.assertNotIn(redirected.object_id, public)
            self.assertNotIn(other.ref, str(game.packet("pilot:A", full=True)))
            game = self.replay(game, load=True)
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
            self.assertEqual("hand", game.state.cards[redirected.object_id].zone)
            self.assertEqual(suffix, game.state.players["C"].zones["library"][3:])
            self.assertCountEqual([first.object_id, land.object_id, last.object_id],
                                  game.state.players["C"].zones["library"][:3])
            game = self.replay(game, load=True)
            for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                packet = str(game.packet(principal, full=True))
                self.assertNotIn(redirected.ref, packet)
                self.assertNotIn(secret.ref, packet)
                self.assertNotIn("Blaze", packet)

    def _redirect_exile(self, game, top, destination, viewers):
        from unittest.mock import patch
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements
        from quorune.zone_transitions import ZoneTransitionOwner

        original = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            effect_id="fixture:redirect", source_id="fixture:redirect",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                        "logical_object_id": {"eq": top.logical_object_id}},
            operations=(SetField("destination", destination),),
        )

        def replace_destination(host, **kwargs):
            return (*original(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", replace_destination):
            ZoneTransitionOwner(game.engine).move_card(top.object_id, "exile", reveal_to=viewers,
                                                     reason="Replacement audience")

    def test_library_replacement_journal_follows_the_actual_arrival_audience(self):
        from quorune.permissions import is_public_visibility

        for destination, viewers in (("hand", ()), ("hand", ("A",)), ("hand", tuple("ABCD")), ("graveyard", ())):
            with self.subTest(destination=destination, revealed_to=viewers):
                game, _, (top, secret) = self._prefix_game(1190421, ["Blaze", "Forest"], supplier="C")
                for card in (top, secret):
                    card.known_to.clear()
                    card.revealed_to.clear()
                self._redirect_exile(game, top, destination, viewers)
                event, = [e for e in game.state.events
                          if e.code == "replacement.apply" and e.details.get("object") == top.ref]
                self.assertEqual(destination, game.state.cards[top.object_id].zone)
                self.assertEqual(("exile", destination), (event.details["replaced_destination"],
                                                            event.details["destination"]))
                self.assertEqual("library", game.state.cards[secret.object_id].zone)
                public = destination == "graveyard" or viewers == tuple("ABCD")
                self.assertEqual(public, is_public_visibility(event.visibility, game.engine.seats))
                if not public:
                    self.assertCountEqual(["C", "analyst", *viewers], event.visibility)
                for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = str(game.packet(principal, full=True))
                    visible = public or principal == "pilot:C" or principal in {"pilot:" + seat for seat in viewers}
                    self.assertEqual(visible, top.ref in packet, principal)
                    self.assertNotIn(secret.ref, packet)

    def test_redirected_library_top_keeps_prior_public_identity(self):
        for origin in ("public permission", "already revealed"):
            with self.subTest(origin=origin):
                self._assert_redirected_top_audience(origin, public=True)

    def test_redirected_library_top_does_not_publish_private_knowledge(self):
        for origin in ("controller look", "unknown"):
            with self.subTest(origin=origin):
                self._assert_redirected_top_audience(origin, public=False)

    def _assert_redirected_top_audience(self, origin, *, public):
        from quorune.permissions import is_public_visibility
        from quorune.semantic_runtime.action_permissions import LibraryTopVisibility, library_top_visibility

        game, _, (top, following) = self._prefix_game(1190422, ["Blaze", "Forest"], supplier="C")
        for card in (top, following):
            card.known_to.clear()
            card.revealed_to.clear()
        if origin == "already revealed":
            top.known_to = list(game.engine.seats)
            top.revealed_to = list(game.engine.seats)
        elif origin == "public permission":
            permission = self.add(game.engine, "Generic Library Reveal Permission", seat="C")
            self.assert_closed(game, permission)
            self.assertIs(LibraryTopVisibility.PUBLIC, library_top_visibility(game.engine, "C", ""))
        elif origin == "controller look":
            permission = self.add(game.engine, "Generic Library Look Permission", seat="C")
            self.assert_closed(game, permission)
            self.assertIs(LibraryTopVisibility.CONTROLLER, library_top_visibility(game.engine, "C", "C"))
            self.assertIsNone(library_top_visibility(game.engine, "C", ""))

        self.assertEqual(top.object_id, game.state.players["C"].zones["library"][-1])
        self._redirect_exile(game, top, "hand", ())
        arrived = game.state.cards[top.object_id]
        self.assertEqual("hand", arrived.zone)
        self.assertCountEqual(game.engine.seats if public else ("C",), arrived.known_to)
        self.assertFalse(arrived.revealed_to)
        self.assertEqual(following.object_id, game.state.players["C"].zones["library"][-1])
        event, = [row for row in game.state.events
                  if row.code == "replacement.apply" and row.details.get("object") == top.ref]
        self.assertEqual(("exile", "hand"), (event.details["replaced_destination"], event.details["destination"]))
        self.assertEqual(public, is_public_visibility(event.visibility, game.engine.seats))
        if not public:
            self.assertCountEqual(("C", "analyst"), event.visibility)
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            player = packet["state"]["players"]["C"]
            hand = player.get("hand", player.get("known_hand", ()))
            self.assertEqual(viewer == "pilot:C" or (public and viewer != "spectator"),
                             any(row["id"] == top.ref for row in hand), viewer)
            self.assertEqual(public or viewer == "pilot:C", top.ref in str(packet), viewer)
            # Continuing permission can show the next card. Old knowledge cannot.
            sees_next = origin == "public permission" or (origin == "controller look" and viewer == "pilot:C")
            self.assertEqual(sees_next, following.ref in str(packet), viewer)

    def test_opponent_exile_offers_a_single_legal_spell_face_during_resolution(self):
        game, source, (split, modal, permanent, land, spell) = self._prefix_game(
            1190430, ["Dead // Gone", "Bala Ged Recovery // Bala Ged Sanctuary", "Grizzly Bears",
                      "Forest", "Divination"], lands=("Island", "Plains", "Mountain", "Forest", "Darksteel Citadel"))
        target = self.add(game.engine, "Grizzly Bears", seat="D", ref="foreign-face-target")
        outside = self.add(game.engine, "Lightning Bolt", seat="B", zone="exile", ref="foreign-exile")
        own = self.add(game.engine, "Mountain", zone="graveyard", ref="recovery-target")
        self._activate_prefix(game, source, active="D")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        options = self.options(game)
        self.assertEqual({split.ref, modal.ref, spell.ref}, {option["card"] for option in options})
        self.assertEqual({"Dead", "Gone"}, {row["face"] for row in options if row["card"] == split.ref})
        recovery, = [row for row in options if row["card"] == modal.ref]
        self.assertEqual("Bala Ged Recovery", recovery["face"])
        command = {"action_id": "choose", "choice": "cast",
                   "cast": {"cost_option": recovery["id"], "targets": [own.ref]}}
        self._reject_prefix(game, "B", command)
        self._reject_prefix(game, "A", {**command, "choice": "play"})
        self._reject_prefix(game, "A", {**command, "cost_option": recovery["id"]})
        for edit in ({"card": outside.ref}, {"card": permanent.ref}, {"card": land.ref}, {"targets": []},
                     {"targets": [target.ref]}, {"face": "Bala Ged Sanctuary"}, {"cost_option": "unissued"}):
            self._reject_prefix(game, "A", {**command, "cast": {**command["cast"], **edit}})
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        cast, = game.state.stack
        self.assertEqual(("spell", modal.object_id, "A", [own.ref]),
                         (cast.kind, cast.card_object_id, cast.controller, cast.targets))
        self.assertEqual("B", game.state.cards[modal.object_id].owner)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual("exile", game.state.cards[outside.object_id].zone)
        for card in (permanent, land, spell, split):
            self.assertEqual("library", game.state.cards[card.object_id].zone)
            self.assertNotIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
        self._reject_prefix(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[own.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[modal.object_id].zone)
        self.replay(game, load=True)

        game, source, (blocked,) = self._prefix_game(1190431, ["Divination"])
        self.add(game.engine, "Archon of Emeria")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"R": 1, "C": 4})
        self.cast_for(game, "A", bolt, ["B"])
        self.assertIsNone(self.resolve(game))
        scenario.accepted_action(self, game.act, "pilot:A", self._prefix_action(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(blocked.object_id, game.state.players["B"].zones["library"][0])
        self.assertEqual(2, game.state.cards[blocked.object_id].zone_change_counter)
        self.replay(game, load=True)

    def test_opponent_exile_free_spell_preserves_additional_costs_and_zero_x(self):
        game, source, (blaze, unused) = self._prefix_game(1190440, ["Blaze", "Forest"], lands=("Island", "Mountain"))
        self.add(game.engine, "Fist of Suns")
        self._activate_prefix(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        option, = self.options(game)
        self.assertEqual(blaze.ref, option["card"])
        cast = {"cost_option": option["id"], "targets": ["C"], "x": 0}
        for edit in ({"x": 2}, {"x": True}, {"cast_method": "prototype"}, {"cost_option": "normal"},
                     {"cost_option": "global-alternative"}, {"face": "Forest"}, {"pay": "manual"},
                     {"payment": {"R": 1}}, {"from": "hand"}, {"supplier": "C"}):
            self._reject_prefix(game, "A", {"action_id": "choose", "choice": "cast", "cast": {**cast, **edit}})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "cast", "cast": cast})
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.assertEqual(unused.object_id, game.state.players["B"].zones["library"][0])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["C"].life)
        self.replay(game, load=True)

        for kick in (False, True):
            game, source, (burst,) = self._prefix_game(1190441 + kick, ["Burst Lightning"])
            self._activate_prefix(game, source, mana={"C": 8})
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            prices = self.options(game)
            self.assertEqual({burst.ref}, {row["card"] for row in prices})
            self.assertEqual({0, 4}, {sum(row["requirements"].values()) for row in prices})
            price, = [row for row in prices if sum(row["requirements"].values()) == 4 * kick]
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "cast",
                "cast": {"cost_option": price["id"], "targets": ["D"]}})
            self.assertEqual(0 if kick else 4, game.state.players["A"].mana_pool["C"])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(36 if kick else 38, game.state.players["D"].life)
            self.replay(game, load=True)

        game, source, (costly,) = self._prefix_game(1190443, ["Splitting the Powerstone"])
        self._activate_prefix(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(costly.object_id, game.state.players["B"].zones["library"][0])
        self.assertEqual(2, game.state.cards[costly.object_id].zone_change_counter)
        self.replay(game, load=True)

    def test_opponent_exile_returns_only_the_uncast_remainder_in_random_order(self):
        from unittest.mock import patch
        from quorune.zone_transitions import ZoneTransitionOwner

        for index, (names, lands, outcome) in enumerate((
            (["Grizzly Bears", "Forest", "Mountain"], ("Forest", "Plains", "Mountain"), "no spell"),
            (["Lightning Bolt", "Island", "Divination"], ("Forest", "Plains", "Mountain"), "decline"),
            (["Lightning Bolt", "Island", "Divination"], ("Forest", "Plains", "Mountain"), "cast"),
            (["Lightning Bolt"], (), "zero"),
            ([], ("Forest",), "empty"),
            (["Grizzly Bears"], ("Island", "Forest"), "short"),
        )):
            with self.subTest(outcome=outcome):
                game = self.session(1190450 + index)
                source = self.add(game.engine, "Lieutenant Nyota Uhura")
                source.acquired_control_turn_count = -1
                for name in lands:
                    self.add(game.engine, name)
                if outcome in ("empty", "short"):
                    for oid in tuple(game.state.players["B"].zones["library"]):
                        game.engine.move_card(oid, "exile", reason="Fixture clears library", semantic_events=False)
                before = list(game.state.players["B"].zones["library"])
                top = [self.add(game.engine, name, seat="B", zone="library", ref=f"bottom-{number}")
                       for number, name in enumerate(reversed(names))]
                if outcome == "zero":
                    before += [card.object_id for card in top]
                expected = list(reversed(top))[:len(lands)]
                shuffles = game.state.players["B"].stats.get("shuffle_count", 0)
                self._activate_prefix(game, source)
                original = ZoneTransitionOwner._shuffle_private_pile
                streams = []

                def observe(owner, ordered, stream):
                    streams.append((tuple(ordered), stream))
                    return original(owner, ordered, stream)

                with patch.object(ZoneTransitionOwner, "_shuffle_private_pile", observe):
                    pending = self.resolve(game)
                    if outcome in ("decline", "cast"):
                        self.assertEqual("semantic.choice", pending.kind)
                        if outcome == "cast":
                            self.cast_result(game, expected.pop(0), ["D"])
                            self.assertEqual("stack", game.state.cards[top[-1].object_id].zone)
                        else:
                            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
                    else:
                        self.assertIsNone(pending)
                current = game.state.players["B"]
                self.assertCountEqual([card.object_id for card in expected], current.zones["library"][:len(expected)])
                self.assertEqual(before, current.zones["library"][len(expected):])
                self.assertEqual(shuffles, current.stats.get("shuffle_count", 0))
                self.assertEqual(int(bool(expected)), len(streams))
                if expected:
                    self.assertEqual(tuple(card.object_id for card in expected), streams[0][0])
                    self.assertTrue(streams[0][1].startswith("B|library-bottom-random|"))
                self.assertEqual([len(expected)] if expected else [], [event.details["count"]
                    for event in game.state.events if event.code == "library.bottom.random"])
                for card in expected:
                    current_card = game.state.cards[card.object_id]
                    self.assertEqual(("library", 2), (current_card.zone, current_card.zone_change_counter))
                    self.assertNotIn("temporary_play_permission", current_card.annotations)
                self.replay(game, load=True)

        # Simulate an unchosen card leaving and re-entering in the choice window.
        game, source, (spell, old) = self._prefix_game(1190458, ["Lightning Bolt", "Mountain"],
                                                       lands=("Forest", "Plains"))
        self._activate_prefix(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        prior = game.state.cards[old.object_id].logical_object_id
        game.engine.move_card(old.object_id, "graveyard", reason="Incarnation control", semantic_events=False)
        game.engine.move_card(old.object_id, "exile", reason="Incarnation control", semantic_events=False)
        self.assertNotEqual(prior, game.state.cards[old.object_id].logical_object_id)
        self.cast_result(game, spell, ["B"])
        self.assertEqual("exile", game.state.cards[old.object_id].zone)
        self.assertFalse(any(event.code == "library.bottom.random" for event in game.state.events))

        game, source, (spell, other) = self._prefix_game(
            1190459, ["Divination", "Island"], lands=("Forest", "Mountain", "Plains"))
        commander = next(card for card in game.state.cards.values() if card.owner == "B" and card.is_commander)
        game.state.players["B"].zones[commander.zone].remove(commander.object_id)
        commander.zone = "library"
        commander.zone_change_counter += 1
        commander.known_to = ["B"]
        commander.revealed_to = ["B"]
        game.state.players["B"].zones["library"].append(commander.object_id)
        self._activate_prefix(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.cast_result(game, spell)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual(("stack", "exile", "exile"), tuple(
            game.state.cards[c.object_id].zone for c in (spell, commander, other)))
        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        replacement = next(row["id"] for row in options if not row["id"].startswith("decline:"))
        command = {"action_id": "choose", "replacement": replacement}
        self._reject_prefix(game, "A", command)
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.assertEqual(("stack", "command", "library"), tuple(
            game.state.cards[c.object_id].zone for c in (spell, commander, other)))
        self.assertEqual([spell.object_id], [row.card_object_id for row in game.state.stack])
        self.assertEqual(other.object_id, game.state.players["B"].zones["library"][0])
        self.replay(game, load=True)

    def test_opponent_fixed_exile_is_capability_bound_and_replays_pending_choices(self):
        from copy import deepcopy
        from dataclasses import replace
        from unittest.mock import patch
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.discover_model import ExileCastProgress
        from quorune.fixed_top_exile import (
            DISTINCT_LANDS_DEPENDENCIES, DISTINCT_LANDS_PREFIX, distinct_lands_prefix, validate_fixed_top_exile,
        )
        from quorune.oracle_ir import compile_oracle_card
        from quorune.preflight import semantic_preflight
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        original = self.db.lookup("Lieutenant Nyota Uhura", fuzzy=False)
        self.assertEqual("d55f0074-2772-48b1-8d60-ca2da52d4c9d", original.oracle_id)
        self.assertEqual(3, len(self.db.rulings(original)))
        report = semantic_preflight(self.db, DeckDefinition(original.name, [DeckEntry(original.name, 1)], []))
        row, = report["cards"]
        self.assertTrue(report["card_rules_ready"], report["strict_binding_blockers"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(original, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual("opponent-distinct-land-prefix-one-spell-v1", node.template_id)
        result, semantics = register_card(self.db, self.registry, original.name)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        program, = [row for row in semantics.programs_for_oracle(original.oracle_id) if row.effects]
        self.assertEqual(("activate", "battlefield"), (program.event, program.active_zone))
        effect, = program.effects
        self.assertEqual(DISTINCT_LANDS_PREFIX, validate_fixed_top_exile(effect))
        self.assertEqual(distinct_lands_prefix(), dict(effect))
        self.assertTrue(set(DISTINCT_LANDS_DEPENDENCIES) <= set(program.capability_dependencies))
        self.assertEqual("opponent", program.target_schema["player_relation"])
        self.assertTrue(program.cost_schema["tap_source"])
        self.assertEqual(4, program.cost_schema["mana"]["GENERIC"])
        self.assertFalse(program.cost_schema["choices"])
        binding = {"capability_registry": self.registry, "profile": "commander_review"}
        self.assertTrue(bind_semantic_program_runtime(program, **binding)["strict"])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for omitted in (DISTINCT_LANDS_DEPENDENCIES[0], "quantity_expression.distinct_public_names"):
            document = deepcopy(raw)
            next(row for row in document["capabilities"] if row["id"] == omitted).update(
                status="blocked", blockers=["Withdraw an opponent-prefix owner"])
            registry = build_verified_capability_registry(
                document, declaration_source=declarations, discovered_test_ids=known)
            denied = compile_oracle_card(original, capability_registry=registry, capability_profile="commander_review")
            self.assertNotEqual("exact", denied.status)
            control = compile_oracle_card(self.db.lookup("Lightning Bolt"), capability_registry=registry,
                                          capability_profile="commander_review")
            self.assertEqual("exact", control.status)
        for dependency in DISTINCT_LANDS_DEPENDENCIES:
            with self.subTest(dependency=dependency):
                deps = tuple(key for key in program.capability_dependencies if key != dependency)
                altered = replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(altered, **binding)["strict"])
        for changes in ({"count": "$x"}, {"count": 2}, {"supplier": "$controller"},
                        {"schema_version": True}, {"scope": "each_library"}, {"decline": {"op": "draw"}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_fixed_top_exile({**effect, **changes})
        for override in ({"target_schema": FrozenMap({**program.target_schema, "count": 2})},
                         {"cost_schema": FrozenMap({**program.cost_schema, "tap_source": False})},
                         {"effects": (effect, effect)}, {"active_zone": "graveyard"}):
            altered = replace(program, **override)
            self.assertFalse(bind_semantic_program_runtime(altered, **binding)["strict"])
        for left, right in (("{4}", "{3}"), ("Target opponent", "Target player"),
                            ("the top X", "the top two"), ("an instant or sorcery", "a nonland")):
            changed = replace(original, oracle_text=original.oracle_text.replace(left, right))
            self.assertNotEqual("exact", compile_oracle_card(changed, **args).status)
        with patch("quorune.compiler.discover_templates.distinct_land_prefix_activation", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(original, **args).status)
        progress = ExileCastProgress(None, (), None, "B", fixed_prefix_cleanup=True)
        self.assertEqual(progress, ExileCastProgress.from_dict(progress.to_dict()))
        with self.assertRaises(ValueError):
            ExileCastProgress.from_dict({**progress.to_dict(), "payment": "paid"})

        game, source, (spell, remaining) = self._prefix_game(
            1190460, ["Village Rites", "Island"], lands=("Forest", "Mountain"))
        price = self.add(game.engine, "Grizzly Bears", ref="prefix-price")
        for index in range(2):
            self.add(game.engine, "Dauthi Voidwalker", seat="C", ref=f"prefix-replacement-{index}")
        parent = self._activate_prefix(game, source)
        game = self.replay(game, load=True)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        option, = self.options(game)
        self.assertEqual(spell.ref, option["card"])
        command = {"action_id": "choose", "choice": "cast",
                   "cast": {"cost_option": option["id"], "sacrifice_cards": [price.ref]}}
        for forged in ({"sacrifice_cards": []}, {"sacrifice_cards": [remaining.ref]}, {"_mana_payment_id": "stale"}):
            self._reject_prefix(game, "A", {**command, "cast": {**command["cast"], **forged}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual(parent.ref, game.state.stack[-1].ref)
        self.assertEqual(("exile", "exile", "battlefield"), tuple(game.state.cards[c.object_id].zone
                                                                  for c in (spell, remaining, price)))
        game = self.replay(game, load=True)
        choice = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
        response = {"action_id": "choose", "replacement": choice}
        self._reject_prefix(game, "C", response)
        scenario.accepted_action(self, game.act, "pilot:A", response)
        self.assertEqual(("stack", "library", "exile"), tuple(game.state.cards[c.object_id].zone
                                                                for c in (spell, remaining, price)))
        self.assertEqual([spell.object_id], [row.card_object_id for row in game.state.stack])
        self.assertEqual(1, sum(e.code == "cost.sacrifice" and e.details.get("object") == price.ref
                                for e in game.state.events))
        self.assertEqual(1, sum(e.code == "library.bottom.random" for e in game.state.events))
        self.replay(game, load=True)

    def chosen_impulse_options(self, session):
        self.assertEqual("semantic.choice", session.state.pending_decision.kind)
        return {row["id"] for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]}

    def test_plargg_and_nassari_elects_and_casts_two_with_native_costs_and_stack_order(self):
        import json
        from quorune.record import authoritative_state_hash

        game = self.session(77191001)
        source = self.add(game.engine, "Plargg and Nassari")
        sacrifice = self.add(game.engine, "Grizzly Bears", ref="nonland-election-sacrifice")
        hidden = self.add(game.engine, "Forest", zone="library", ref="nonland-election-hidden")
        first = self.add(game.engine, "Village Rites", zone="library")
        land = self.add(game.engine, "Forest", zone="library")
        second = self.add(game.engine, "Twincast", seat="B", zone="library")
        excluded = self.add(game.engine, "Grizzly Bears", seat="C", zone="library", ref="nonland-election-excluded")
        unused = self.add(game.engine, "Grizzly Bears", seat="D", zone="library", ref="nonland-election-unused")
        for card in (source, first, second):
            self.assert_closed(game, card)
        previous = game.state.turn_order[game.state.turn_order.index("A") - 1]
        game.state.last_normal_turn_player = previous
        scenario.prepare_checkpoint(self, game, actor=previous, active=previous)
        self.until(game, lambda s: s.state.active_player == "A" and s.state.step == "upkeep")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["A"], game.state.pending_decision.actors)
        self.assertEqual({"B", "C", "D"}, set(game.packet("pilot:A", full=True)["decision"]["ctx"]["opponents"]))
        for viewer in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{viewer}", full=True)))
        response = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "B"})
        self.assertEqual(["B"], game.state.pending_decision.actors)
        choices = game.packet("pilot:B", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({first.ref, second.ref, excluded.ref, unused.ref}, {card["id"] for card in choices})
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        invalid = scenario.rejected_action(self, game.act, "pilot:B", {"action_id": "choose", "objects": [land.ref]})
        self.assertEqual(before, authoritative_state_hash(game.state))
        response = game.act("pilot:B", {"action_id": "choose", "objects": [excluded.ref]})
        self.assertTrue(response.ok, response.summary)

        option, = [item for item in self.options(game) if item["card"] == first.ref]
        cmd = {"action_id": "choose", "choice": "cast",
               "cast": {"cost_option": option["id"], "sacrifice_cards": [land.ref]}}
        before = authoritative_state_hash(game.state)
        invalid = scenario.rejected_action(self, game.act, "pilot:A", cmd)
        self.assertEqual(before, authoritative_state_hash(game.state))
        cmd["cast"]["sacrifice_cards"] = [sacrifice.ref]
        response = scenario.accepted_action(self, game.act, "pilot:A", cmd)
        self.assertEqual("graveyard", game.state.cards[sacrifice.object_id].zone)
        self.assertEqual("stack", game.state.cards[first.object_id].zone)
        first_spell, = (item for item in game.state.stack if item.card_object_id == first.object_id)
        self.assertTrue(any(item.kind == "triggered_ability" for item in game.state.stack))
        game = self.replay(game, load=True)
        self.cast_result(game, second, (first_spell.ref,))
        self.assertEqual([first.object_id, second.object_id], [item.card_object_id for item in game.state.stack])
        self.assertEqual([first_spell.ref], game.state.stack[-1].targets)
        for card in (land, excluded, unused):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        self.assertEqual("library", game.state.cards[hidden.object_id].zone)
        self.replay(game, load=True)

    def test_plargg_and_nassari_handles_empty_libraries_and_a_library_of_only_lands(self):
        game = self.session(77191002)
        for seat in game.engine.seats:
            for object_id in tuple(game.state.players[seat].zones["library"]):
                game.engine.move_card(object_id, "exile", reason="Fixture clears libraries", semantic_events=False)
        source = self.add(game.engine, "Plargg and Nassari")
        land = self.add(game.engine, "Forest", zone="library")
        only_spell = self.add(game.engine, "Grizzly Bears", seat="D", zone="library")
        self.assert_closed(game, source)
        previous = game.state.turn_order[game.state.turn_order.index("A") - 1]
        game.state.last_normal_turn_player = previous
        scenario.prepare_checkpoint(self, game, actor=previous, active=previous)
        self.until(game, lambda s: s.state.active_player == "A" and s.state.step == "upkeep")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        response = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "B"})
        self.assertEqual([only_spell.ref], [row["id"] for row in
            game.packet("pilot:B", full=True)["decision"]["ctx"]["objects"]])
        response = game.act("pilot:B", {"action_id": "choose", "objects": [only_spell.ref]})
        self.assertTrue(response.ok, response.summary)
        self.assertFalse(game.state.stack)
        self.assertEqual({"A", "B", "C", "D"}, set(game.engine.active_seats))
        self.assertEqual(("exile", "exile"), tuple(game.state.cards[card.object_id].zone for card in (land, only_spell)))
        self.replay(game, load=True)

    def test_plargg_and_nassari_requires_the_original_upkeep_and_exact_cast_limit(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Plargg and Nassari", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **options).status)
        changed = replace(card, oracle_text=card.oracle_text.replace("up to two", "up to three"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        result, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        ability, = semantics.programs_for_oracle(card.oracle_id)
        self.assertFalse(bind_semantic_program_runtime(replace(ability, event_condition=None),
            capability_registry=self.registry, profile="commander_review")["strict"])
        with patch("quorune.compiler.discover_templates._elected_nonland_exile_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def _cast_prisoners(self, session, spell, mode, target):
        offered = self.action(session, "A", spell)
        command = {"action_id": offered["id"], "modes": [mode], "targets": [target], "pay": "auto"}
        result = scenario.accepted_action(self, session.act, "pilot:A", command)

    def test_prisoners_artifact_mode_destroys_only_the_announced_artifact(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.record import authoritative_state_hash

        printed = self.db.lookup("You Find Some Prisoners")
        unsupported = replace(printed, oracle_text=printed.oracle_text.replace("mana of any color", "mana of any type"))
        ir = compile_oracle_card(unsupported, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)
        session = self.session(60828101)
        spell = self.add(session.engine, "You Find Some Prisoners", zone="hand")
        artifact = self.add(session.engine, "Generic Bound Mentor", seat="B")
        bear = self.add(session.engine, "Grizzly Bears", seat="B")
        library_top = self.add(session.engine, "Mountain", seat="B", zone="library", ref="prisoners-untouched")
        scenario.prepare_checkpoint(self, session, spell, mana={"C": 1, "R": 1})
        source = self.action(session, "A", spell)
        initial = authoritative_state_hash(session.state)
        for mode, target in (("mode_1", bear.ref), ("mode_2", "A")):
            rejected = session.act("pilot:A", {"action_id": source["id"], "modes": [mode],
                                                "targets": [target], "pay": "auto"})
            self.assertFalse(rejected.ok)
            self.assertEqual(initial, authoritative_state_hash(session.state))
        self._cast_prisoners(session, spell, "mode_1", artifact.ref)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[artifact.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[bear.object_id].zone)
        self.assertEqual("library", session.state.cards[library_top.object_id].zone)
        self.replay(session, load=True)

    def test_prisoners_chosen_opponent_exile_and_color_only_cast_replay(self):
        from quorune.mana_restrictions import exile_play_mana_mode
        from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy
        from quorune.opponent_library_exile import opponent_library_exile_spend_context
        from quorune.record import authoritative_state_hash

        session = self.session(60828102)
        spell = self.add(session.engine, "You Find Some Prisoners", zone="hand")
        self.add(session.engine, "Island", ref="prisoners-only-colored-source")
        unrelated = self.add(session.engine, "Mountain", seat="B", zone="exile", ref="prisoners-other-exile")
        untouched = self.add(session.engine, "Mountain", seat="C", zone="library", ref="prisoners-other-library")
        fourth = self.add(session.engine, "Mountain", seat="B", zone="library", ref="prisoners-fourth")
        bear = self.add(session.engine, "Grizzly Bears", seat="B", zone="library", ref="prisoners-bear")
        land = self.add(session.engine, "Mountain", seat="B", zone="library", ref="prisoners-land")
        bolt = self.add(session.engine, "Lightning Bolt", seat="B", zone="library", ref="prisoners-bolt")
        scenario.prepare_checkpoint(self, session, spell, mana={"C": 1, "R": 1})
        self._cast_prisoners(session, spell, "mode_2", "B")
        self.assertIsNotNone(self.resolve(session))
        self.assertEqual({bear.ref, land.ref, bolt.ref}, self.chosen_impulse_options(session))
        self.assertEqual("library", session.state.cards[fourth.object_id].zone)
        self.assertEqual("library", session.state.cards[untouched.object_id].zone)
        saved = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": "choose", "objects": [unrelated.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(saved, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        accepted = session.act("pilot:A", {"action_id": "choose", "objects": [bolt.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[bolt.object_id]
        grant = session.engine._temporary_play_permission("A", current)
        self.assertEqual("until_end_of_next_turn", grant["duration"])
        self.assertIsNone(session.engine._temporary_play_permission("B", current))
        for card in (land, bear):
            self.assertIsNone(session.engine._temporary_play_permission("A", session.state.cards[card.object_id]))
        context = session.engine._spell_mana_spend_context("Instant")
        spend = opponent_library_exile_spend_context(session.state, "A", current, context)
        self.assertEqual(ManaSpendingMode.ANY_COLOR, exile_play_mana_mode(spend, "A"))
        self.assertFalse(ManaSpendingPolicy(frozenset({ManaSpendingMode.ANY_COLOR})).permits("U", "C"))
        self.assertEqual(0, session.state.players["A"].mana_pool["R"])
        before = session.state.players["C"].life
        self.cast(session, "A", current, ["C"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before - 3, session.state.players["C"].life)
        self.assertEqual("graveyard", session.state.cards[bolt.object_id].zone)
        self.assertEqual("exile", session.state.cards[land.object_id].zone)
        self.replay(session, load=True)

    def test_prisoners_choice_excludes_a_redirected_library_card(self):
        from unittest.mock import patch
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        session = self.session(60828104)
        spell = self.add(session.engine, "You Find Some Prisoners", zone="hand")
        kept, selected, redirected = [
            self.add(session.engine, "Mountain", seat="B", zone="library", ref=f"prisoners-redirect-{n}")
            for n in range(3)
        ]
        scenario.prepare_checkpoint(self, session, mana={"C": 1, "R": 1})
        self._cast_prisoners(session, spell, "mode_2", "B")
        collector = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            effect_id="fixture:opponent-scan-redirect", source_id="fixture:opponent-scan-redirect",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                        "logical_object_id": {"eq": redirected.logical_object_id}},
            operations=(SetField("destination", "hand"),),
        )

        def with_redirect(host, **kwargs):
            return (*collector(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", with_redirect):
            self.assertIsNotNone(self.resolve(session))
            self.assertEqual({kept.ref, selected.ref}, self.chosen_impulse_options(session))
            self.assertEqual("hand", session.state.cards[redirected.object_id].zone)
            session = self.replay(session, load=True)
            choice = session.act("pilot:A", {"action_id": "choose", "objects": [selected.ref]})
            self.assertTrue(choice.ok, choice.summary)
            self.assertIsNone(self.resolve(session))
            self.assertIsNone(session.engine._temporary_play_permission("A", session.state.cards[kept.object_id]))
            self.assertIsNotNone(session.engine._temporary_play_permission("A", session.state.cards[selected.object_id]))
            self.replay(session, load=True)

    def _advance_prisoners_to(self, session, predicate):
        for _ in range(5):
            self.until(session, lambda state: predicate(state) or state.state.pending_decision.kind == "cleanup.discard")
            if predicate(session):
                return
            principal = session.pending_principals()[0]
            context = session.packet(principal, full=True)["decision"]["ctx"]
            cards = [row["id"] for row in context["hand"][:context["count"]]]
            discarded = session.act(principal, {"action_id": "discard", "cards": cards})
            self.assertTrue(discarded.ok, discarded.summary)
        self.fail("The native turn did not reach the expected priority window")

    def test_prisoners_land_play_permission_expires_after_the_next_turn(self):
        session = self.session(60828103)
        spell = self.add(session.engine, "You Find Some Prisoners", zone="hand")
        land = self.add(session.engine, "Mountain", seat="B", zone="library", ref="prisoners-expiring-land")
        scenario.prepare_checkpoint(self, session, mana={"C": 1, "R": 1})
        self._cast_prisoners(session, spell, "mode_2", "B")
        self.assertIsNotNone(self.resolve(session))
        choice = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "objects": [land.ref]})
        self.assertIsNone(self.resolve(session))
        start = session.state.players["A"].turns_begun
        self._advance_prisoners_to(session, lambda state:
            state.state.active_player == "A" and state.state.players["A"].turns_begun > start
            and state.state.phase == "precombat_main")
        self.priority(session, "A")
        offered = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(f"play-land:{land.ref}", {row["id"] for row in offered})
        session = self.replay(session, load=True)
        next_end = session.state.turn_sequence
        self._advance_prisoners_to(session, lambda state:
            state.state.active_player == "B" and state.state.turn_sequence > next_end)
        current = session.state.cards[land.object_id]
        self.assertEqual("exile", current.zone)
        self.assertIsNone(session.engine._temporary_play_permission("A", current))
        self.replay(session, load=True)

    def test_party_thrasher_private_discard_controls_the_actual_one_card_grant(self):
        from quorune.engine import TURN_STEPS
        from quorune.record import authoritative_state_hash

        for decline in (False, True):
            with self.subTest(decline=decline):
                game = self.session(60305041 + decline)
                source = self.add(game.engine, "Party Thrasher")
                hand = self.add(game.engine, "Mountain", zone="hand", ref="thrasher-private-hand")
                other = self.add(game.engine, "Mountain", seat="B", zone="hand", ref="thrasher-foreign-hand")
                first = self.add(game.engine, "Mountain", zone="library", ref="thrasher-top-one")
                second = self.add(game.engine, "Mountain", zone="library", ref="thrasher-top-two")
                self.assert_closed(game, source)
                self.prepare(game)
                game.engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.phase, game.state.step = "beginning", "draw"
                game.state.phase_index = TURN_STEPS.index(("beginning", "draw"))
                game.engine._grant_priority("A")
                game.engine.pump()
                library_before = tuple(game.state.players["A"].zones["library"])
                self.checkpoint(game)
                self.until(game, lambda current: current.state.pending_decision.kind == "semantic.choice")
                self.assertEqual("precombat_main", game.state.phase)
                own = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertIn(hand.ref, str(own))
                self.assertNotIn(other.ref, str(own))
                self.assertNotIn(first.ref, str(own))
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                before = authoritative_state_hash(game.state)
                denied = game.act("pilot:A", {"action_id": "choose", "cards": [other.ref]})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "pay": False, "cards": []} if decline else {
                    "action_id": "choose", "cards": [hand.ref],
                }
                accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
                if decline:
                    self.assertEqual("hand", game.state.cards[hand.object_id].zone)
                    self.assertEqual(library_before, tuple(game.state.players["A"].zones["library"]))
                else:
                    self.assertEqual("graveyard", game.state.cards[hand.object_id].zone)
                    self.assertEqual({first.ref, second.ref}, self.chosen_impulse_options(game))
                    game = self.replay(game, load=True)
                    outcome = game.act("pilot:A", {"action_id": "choose", "objects": [first.ref]})
                    self.assertTrue(outcome.ok, outcome.summary)
                    self.priority(game, "A")
                    actions = {row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}
                    self.assertIn(f"play-land:{first.ref}", actions)
                    self.assertNotIn(f"play-land:{second.ref}", actions)
                    played = game.act("pilot:A", {"action_id": f"play-land:{first.ref}"})
                    self.assertTrue(played.ok, played.summary)
                    self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
                    self.assertEqual("exile", game.state.cards[second.object_id].zone)
                self.replay(game, load=True)

    def test_chosen_impulse_scope_and_independent_binding_fail_closed(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.compiler.discover_templates import _chosen_impulse_template
        from quorune.fixed_top_exile import CHOSEN_IMPULSE_CAPABILITY, CHOSEN_IMPULSE_SCOPE, validate_fixed_top_exile
        from quorune.oracle_ir import compile_oracle_card
        from test_public_query_effect_amounts import query_amount_record

        text = ("Exile the top two cards of your library. Choose one of them. "
                "Until the end of your next turn, you may play that card.")
        _, (effect,), _, _ = _chosen_impulse_template(text)
        self.assertEqual(CHOSEN_IMPULSE_SCOPE, validate_fixed_top_exile(effect))
        for change in ({"count": True}, {"scope": "each_library"}, {"player": "B"}, {"duration": "until_used"}):
            with self.assertRaises(ValueError):
                validate_fixed_top_exile({**effect, **change})
        self.assertIsNone(_chosen_impulse_template(text.replace("Choose one of them. ", "").replace("that card", "one of those cards")))
        self.assertIsNone(_chosen_impulse_template(text.replace("your library", "an opponent's library")))
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(query_amount_record(text, suffix=608280020), **options).status)
        with patch("quorune.compiler.discover_templates._chosen_impulse_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(query_amount_record(text, suffix=608280021), **options).status)

        session = self.session(60828020)
        source = self.add(session.engine, "Riverwheel Sweep", zone="hand")
        self.assert_closed(session, source)
        program, = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if CHOSEN_IMPULSE_CAPABILITY in p.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != CHOSEN_IMPULSE_CAPABILITY)
        forged = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CHOSEN_IMPULSE_CAPABILITY, binding["blockers"])

    def cast_riverwheel(self, session, sweep, creature):
        self.priority(session, "A")
        offer = self.action(session, "A", sweep)
        option = next(row for row in offer["cost_options"]
                      if row["requirements"]["U"] == 1 and row["requirements"]["GENERIC"] == 4)
        result = session.act("pilot:A", {"action_id": offer["id"], "cost_option": option["id"],
                                         "targets": [creature.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def test_riverwheel_chooses_only_actual_exile_results_and_plays_a_land(self):
        from quorune.record import authoritative_state_hash

        session = self.session(60828021)
        engine = session.engine
        sweep = self.add(engine, "Riverwheel Sweep", zone="hand")
        hand_land = self.add(engine, "Mountain", zone="hand", ref="ordinary-land")
        creature = self.add(engine, "Grizzly Bears", seat="B")
        hidden = self.add(engine, "Generic Bound Plains", zone="library", ref="third-hidden-card")
        bolt = self.add(engine, "Lightning Bolt", zone="library", ref="unchosen-bolt")
        land = self.add(engine, "Mountain", zone="library", ref="chosen-land")
        unrelated = self.add(engine, "Mountain", zone="exile", ref="unrelated-exile")
        scenario.prepare_checkpoint(self, session, sweep, mana={"U": 3, "C": 8, "R": 1})
        self.cast_riverwheel(session, sweep, creature)
        self.assertIsNotNone(self.resolve(session))
        self.assertEqual({bolt.ref, land.ref}, self.chosen_impulse_options(session))
        self.assertTrue(engine.state.cards[creature.object_id].tapped)
        self.assertEqual(3, engine.state.cards[creature.object_id].counters["stun"])
        self.assertNotIn(hidden.ref, str(session.packet("pilot:B", full=True)))
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        for principal, selected in (("pilot:B", [land.ref]), ("pilot:A", []),
                                    ("pilot:A", [unrelated.ref]), ("pilot:A", [bolt.ref, land.ref])):
            self.assertFalse(session.act(principal, {"action_id": "choose", "objects": selected}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "objects": [land.ref]})
        self.assertIsNone(self.resolve(session))
        self.priority(session, "A")
        ids = {row["id"] for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}
        self.assertIn(f"play-land:{land.ref}", ids)
        self.assertNotIn(f"cast:{bolt.ref}", ids)
        self.assertNotIn(f"play-land:{unrelated.ref}", ids)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        self.assertEqual("battlefield", engine.state.cards[land.object_id].zone)
        self.assertEqual("exile", engine.state.cards[bolt.object_id].zone)
        self.priority(session, "A")
        ids = {row["id"] for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}
        self.assertNotIn(f"play-land:{hand_land.ref}", ids)
        self.replay(session, load=True)

    def test_research_desk_replays_its_pending_choice_after_sacrifice_and_pays_normal_cost(self):
        session = self.session(60828022)
        engine = session.engine
        desk = self.add(engine, "Mishra's Research Desk")
        mountain = self.add(engine, "Mountain", zone="hand")
        bear = self.add(engine, "Grizzly Bears", zone="library", ref="desk-unchosen-bear")
        bolt = self.add(engine, "Lightning Bolt", zone="library", ref="desk-chosen-bolt")
        scenario.prepare_checkpoint(self, session, desk, mana={"C": 1})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = [row for row in actions if row.get("source") == desk.ref and row["action"] == "activate"]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.assertEqual("graveyard", engine.state.cards[desk.object_id].zone)
        self.assertIsNotNone(self.resolve(session))
        session = self.replay(session, load=True)
        self.assertEqual({bear.ref, bolt.ref}, self.chosen_impulse_options(session))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "objects": [bolt.ref]})
        self.assertIsNone(self.resolve(session))
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"] == f"cast:{bolt.ref}" for row in actions))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{mountain.ref}"})
        self.cast_for(session, "A", bolt, ["D"])
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[mountain.object_id].tapped)
        self.assertEqual(37, session.state.players["D"].life)
        self.assertEqual("exile", session.state.cards[bear.object_id].zone)
        self.replay(session, load=True)

    def test_riverwheel_illegal_target_exiles_nothing(self):
        session = self.session(60828023)
        engine = session.engine
        sweep = self.add(engine, "Riverwheel Sweep", zone="hand")
        creature = self.add(engine, "Grizzly Bears", seat="B")
        unsummon = self.add(engine, "Unsummon", seat="B", zone="hand")
        top = self.add(engine, "Mountain", zone="library", ref="untouched-top")
        session.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, session, mana={"U": 3, "C": 8})
        self.cast_riverwheel(session, sweep, creature)
        self.cast_for(session, "B", unsummon, [creature.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[creature.object_id].zone)
        self.assertEqual("library", session.state.cards[top.object_id].zone)
        self.assertEqual([], session.state.players["A"].zones["exile"])
        self.replay(session)

    def test_fireglass_choice_follows_second_main_phase_and_opponent_life_loss(self):
        for seed, life_lost in ((60828024, False), (60828025, True)):
            with self.subTest(life_lost=life_lost):
                session = self.session(seed)
                engine = session.engine
                source = self.add(engine, "Fireglass Mentor")
                bolt = self.add(engine, "Lightning Bolt", zone="hand")
                bear = self.add(engine, "Grizzly Bears", zone="library", ref="mentor-bear")
                land = self.add(engine, "Mountain", zone="library", ref="mentor-land")
                scenario.prepare_checkpoint(self, session, source, mana={"R": 1})
                if life_lost:
                    self.cast_for(session, "A", bolt, ["C"])
                    self.assertIsNone(self.resolve(session))
                self.until(session, lambda game: game.state.phase == "postcombat_main"
                           and game.state.pending_decision is not None)
                if not life_lost:
                    self.assertEqual("library", engine.state.cards[land.object_id].zone)
                    self.assertFalse(session.state.stack)
                    continue
                self.assertIsNotNone(self.resolve(session))
                self.assertEqual({bear.ref, land.ref}, self.chosen_impulse_options(session))
                result = session.act("pilot:A", {"action_id": "choose", "objects": [land.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("until_end_of_turn",
                    engine.state.cards[land.object_id].annotations["temporary_play_permission"]["duration"])
                self.replay(session, load=True)

    def test_heroes_hangout_chooses_exile_mode_without_patrol_targets(self):
        from quorune.record import authoritative_state_hash

        session = self.session(60828026)
        engine = session.engine
        spell = self.add(engine, "Heroes' Hangout", zone="hand")
        bear = self.add(engine, "Grizzly Bears", zone="library", ref="hangout-bear")
        land = self.add(engine, "Mountain", zone="library", ref="hangout-land")
        scenario.prepare_checkpoint(self, session, spell, mana={"R": 1})
        offered = self.action(session, "A", spell)
        self.assertEqual(["mode_1"], offered["target_schema"]["legal_modes"])
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": offered["id"], "modes": ["mode_2"]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", {"action_id": offered["id"], "modes": ["mode_1"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNotNone(self.resolve(session))
        self.assertEqual({bear.ref, land.ref}, self.chosen_impulse_options(session))
        chosen = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "objects": [land.ref]})
        self.replay(session)

    def test_strongbox_raid_uses_the_actual_turn_attack(self):
        session = self.session(60828027)
        engine = session.engine
        raider = self.add(engine, "Strongbox Raider", zone="hand")
        attacker = self.add(engine, "Grizzly Bears", ref="raid-attacker")
        attacker.acquired_control_turn_count = -1
        for index in range(4):
            self.add(engine, "Mountain", ref=f"raid-mountain-{index}")
        bolt = self.add(engine, "Lightning Bolt", zone="library", ref="raid-bolt")
        land = self.add(engine, "Mountain", zone="library", ref="raid-land")
        scenario.prepare_checkpoint(self, session, raider)
        self.attack(session, [(attacker, "D")])
        self.until(session, lambda game: game.state.phase == "postcombat_main" and game.state.pending_decision is not None)
        self.cast_for(session, "A", raider)
        self.assertIsNotNone(self.resolve(session))
        self.assertEqual({bolt.ref, land.ref}, self.chosen_impulse_options(session))
        chosen = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "objects": [land.ref]})
        self.replay(session)

    def test_declared_impulse_count_requires_typed_x_and_its_runtime_capability(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.compiler.declared_effect_amounts import _RESULT_FIELDS
        from quorune.impulse_access_model import IMPULSE_ACCESS_DECLARED_COUNT_CAPABILITY, impulse_access_count_is_legal
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.impulse_access_capability_shapes import declared_impulse_access_dependencies

        session = self.session(60828030)
        source = self.add(session.engine, "Commune with Lava", zone="hand")
        self.assert_closed(session, source)
        program, = [row for row in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if IMPULSE_ACCESS_DECLARED_COUNT_CAPABILITY in row.capability_dependencies]
        effect, = program.effects
        self.assertIn(IMPULSE_ACCESS_DECLARED_COUNT_CAPABILITY, declared_impulse_access_dependencies(effect))
        for change in ({"schema_version": True}, {"count": 2}, {"count": {**effect["count"], "coefficient": -1}}):
            with self.assertRaises(ValueError):
                declared_impulse_access_dependencies({**effect, **change})
        with self.assertRaises(ValueError):
            declared_impulse_access_dependencies({key: value for key, value in effect.items() if key != "schema_version"})
        for count in (0, 12):
            self.assertTrue(impulse_access_count_is_legal(count, 2))
            self.assertFalse(impulse_access_count_is_legal(count, 1))
        self.assertFalse(impulse_access_count_is_legal(-1, 2))
        deps = tuple(cap for cap in program.capability_dependencies if cap != IMPULSE_ACCESS_DECLARED_COUNT_CAPABILITY)
        altered = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + IMPULSE_ACCESS_DECLARED_COUNT_CAPABILITY, binding["blockers"])
        record = replace(self.db.lookup("Commune with Lava"), oracle_id="declared-impulse-mutation-probe")
        with patch.dict(_RESULT_FIELDS, {"fixed_impulse_access": ()}):
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

    def cast_impulse_x(self, session, card, amount, *, reserve=None):
        self.priority(session, "A")
        offer = self.action(session, "A", card)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"], "x": amount,
                                           "pay": "auto", "reserve": reserve or {}})

    def test_commune_uses_announced_x_and_keeps_ordinary_play_costs_and_timing(self):
        session = self.session(60828031)
        engine = session.engine
        zero = self.add(engine, "Commune with Lava", zone="hand", ref="zero-commune")
        positive = self.add(engine, "Commune with Lava", zone="hand", ref="positive-commune")
        hidden = self.add(engine, "Generic Bound Plains", zone="library", ref="commune-unexiled")
        land = self.add(engine, "Mountain", zone="library", ref="commune-exiled-land")
        bolt = self.add(engine, "Lightning Bolt", zone="library", ref="commune-exiled-bolt")
        scenario.prepare_checkpoint(self, session, zero, active="B", mana={"R": 5, "C": 6})
        initial = tuple(session.state.players["A"].zones["library"])
        self.cast_impulse_x(session, zero, 0, reserve={"R": 3})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial, tuple(session.state.players["A"].zones["library"]))
        self.assertEqual([], session.state.players["A"].zones["exile"])
        self.cast_impulse_x(session, positive, 2, reserve={"R": 1})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial[:-2], tuple(session.state.players["A"].zones["library"]))
        self.assertEqual({land.object_id, bolt.object_id}, set(session.state.players["A"].zones["exile"]))
        self.assertNotIn(hidden.ref, str(session.packet("pilot:B", full=True)))
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"] == f"play-land:{land.ref}" for row in actions))
        red_before = session.state.players["A"].mana_pool["R"]
        self.cast_for(session, "A", bolt, ["D"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(red_before - 1, session.state.players["A"].mana_pool["R"])
        self.assertEqual(37, session.state.players["D"].life)
        self.replay(session, load=True)

    def test_hugs_uses_twelve_sealed_entry_cards_after_the_source_leaves(self):
        session = self.session(60828032)
        engine = session.engine
        hugs = self.add(engine, "Hugs, Grisly Guardian", zone="hand")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        top = self.add(engine, "Mountain", zone="library", ref="hugs-exiled-land")
        self.assert_closed(session, hugs)
        session.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, session, mana={"R": 2, "G": 2, "C": 14})
        initial = tuple(session.state.players["A"].zones["library"])
        self.assertGreater(len(initial), 12)
        self.cast_impulse_x(session, hugs, 12)
        self.until(session, lambda game: game.state.cards[hugs.object_id].zone == "battlefield"
                   and any(item.kind == "triggered_ability" for item in game.state.stack))
        self.cast_for(session, "B", bounce, [hugs.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", engine.state.cards[hugs.object_id].zone)
        self.assertEqual(initial[:-12], tuple(session.state.players["A"].zones["library"]))
        self.assertEqual(set(initial[-12:]), set(session.state.players["A"].zones["exile"]))
        for object_id in initial[-12:]:
            permission = engine.state.cards[object_id].annotations["temporary_play_permission"]
            self.assertEqual(("A", "until_end_of_next_turn"), (permission["player"], permission["duration"]))
        self.priority(session, "A")
        self.assertTrue(session.act("pilot:A", {"action_id": f"play-land:{top.ref}"}).ok)
        self.replay(session, load=True)

    def test_next_end_step_impulse_shape_and_independent_binding(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.impulse_access_model import IMPULSE_ACCESS_NEXT_END_STEP_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card

        session = self.session(60828035)
        yasmin = self.add(session.engine, "Yasmin Khan")
        self.assert_closed(session, yasmin)
        program, = [row for row in session.engine.semantics.programs_for_oracle(yasmin.oracle_id)
                    if IMPULSE_ACCESS_NEXT_END_STEP_CAPABILITY in row.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != IMPULSE_ACCESS_NEXT_END_STEP_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + IMPULSE_ACCESS_NEXT_END_STEP_CAPABILITY, binding["blockers"])
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertNotEqual("exact", compile_oracle_card(self.db.lookup("Unlucky Witness"), **options).status)
        record = replace(self.db.lookup("Yasmin Khan"), oracle_id="end-step-impulse-mutation-probe")
        with patch("_quorune_rules_native.parse_impulse_access_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def activate_yasmin_impulse(self, session, yasmin):
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = [row for row in actions if row.get("source") == yasmin.ref and row["action"] == "activate"]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))

    def has_exiled_instant_offer(self, session, card):
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return any(row["id"] == f"cast:{card.ref}" for row in actions)

    def test_yasmin_impulse_expires_before_priority_in_the_next_end_step(self):
        session = self.session(60828036)
        engine = session.engine
        yasmin = self.add(engine, "Yasmin Khan")
        yasmin.acquired_control_turn_count = -1
        mountain = self.add(engine, "Mountain")
        bolt = self.add(engine, "Lightning Bolt", zone="library", ref="yasmin-expiring-bolt")
        scenario.prepare_checkpoint(self, session, yasmin)
        self.activate_yasmin_impulse(session, yasmin)
        self.assertTrue(self.has_exiled_instant_offer(session, bolt))
        self.until(session, lambda game: game.state.step == "end_step" and game.state.pending_decision is not None)
        self.assertFalse(engine.state.cards[mountain.object_id].tapped)
        self.assertNotIn("temporary_play_permission", engine.state.cards[bolt.object_id].annotations)
        self.assertFalse(self.has_exiled_instant_offer(session, bolt))
        self.replay(session, load=True)

    def test_yasmin_grant_during_end_step_reaches_the_extra_turn_end_step(self):
        session = self.session(60828037)
        engine = session.engine
        yasmin = self.add(engine, "Yasmin Khan")
        yasmin.acquired_control_turn_count = -1
        self.add(engine, "Mountain")
        warp = self.add(engine, "Time Warp", zone="hand")
        bolt = self.add(engine, "Lightning Bolt", zone="library", ref="yasmin-extra-turn-bolt")
        scenario.prepare_checkpoint(self, session, mana={"U": 2, "C": 3})
        self.cast_for(session, "A", warp, ["A"])
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.step == "end_step" and game.state.pending_decision is not None)
        self.activate_yasmin_impulse(session, yasmin)
        turn = session.state.turn_sequence
        self.assertTrue(self.has_exiled_instant_offer(session, bolt))
        self.until(session, lambda game: game.state.turn_sequence > turn and game.state.phase == "precombat_main"
                   and game.state.pending_decision is not None)
        self.assertEqual("A", session.state.active_player)
        self.assertTrue(self.has_exiled_instant_offer(session, bolt))
        self.until(session, lambda game: game.state.step == "end_step" and game.state.pending_decision is not None)
        self.assertEqual("A", session.state.active_player)
        self.assertFalse(self.has_exiled_instant_offer(session, bolt))
        self.assertNotIn("temporary_play_permission", engine.state.cards[bolt.object_id].annotations)
        self.replay(session, load=True)

    def test_wiccan_cast_trigger_keeps_normal_cast_and_end_step_timing(self):
        session = self.session(60828038)
        engine = session.engine
        wiccan = self.add(engine, "Wiccan, Young Avenger")
        self.add(engine, "Mountain")
        first = self.add(engine, "Lightning Bolt", zone="hand", ref="wiccan-triggering-bolt")
        exiled = self.add(engine, "Lightning Bolt", zone="library", ref="wiccan-exiled-bolt")
        scenario.prepare_checkpoint(self, session, wiccan, mana={"R": 1})
        self.cast_for(session, "A", first, ["D"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", engine.state.cards[exiled.object_id].zone)
        self.assertTrue(self.has_exiled_instant_offer(session, exiled))
        self.until(session, lambda game: game.state.step == "end_step" and game.state.pending_decision is not None)
        self.assertFalse(self.has_exiled_instant_offer(session, exiled))
        self.replay(session)

    def test_runestone_room_body_requires_independent_resolving_play_authority(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.fixed_top_exile import RESOLVING_TOP_PLAY_CAPABILITY, RESOLVING_TOP_PLAY_SCOPE, validate_fixed_top_exile
        from quorune.oracle_ir import compile_oracle_card

        dungeon = self.db.lookup("Dungeon of the Mad Mage")
        source = self.db.lookup("Generic Resolving Exile Play Fixture")
        room = next(line for line in dungeon.oracle_text.splitlines() if line.startswith("Runestone Caverns — "))
        self.assertEqual(room.split(" — ", 1)[1].split(" (Leads to:", 1)[0], source.oracle_text)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effect, = ir.faces[0].nodes[0].effects
        self.assertEqual(RESOLVING_TOP_PLAY_SCOPE, validate_fixed_top_exile(effect))
        for mutation in ({"count": True}, {"count": 1}, {"player": "B"}, {"schema_version": 2},
                         {"duration": "until_end_of_turn"}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_fixed_top_exile({**effect, **mutation})
        later = replace(source, oracle_id="generic-deferred-top-play-witness",
                        oracle_text=source.oracle_text.rstrip(".") + " this turn.")
        deferred = compile_oracle_card(later, **options)
        self.assertEqual("exact", deferred.status, deferred.material_residuals)
        self.assertNotIn(RESOLVING_TOP_PLAY_CAPABILITY, deferred.faces[0].nodes[0].capability_dependencies)
        probe = replace(source, oracle_id="runestone-play-producer-mutation")
        with patch("quorune.compiler.discover_templates._fixed_top_exile_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(probe, **options).status)
        session = self.session(60828042)
        card = self.add(session.engine, source.name, zone="hand")
        self.assert_closed(session, card)
        program, = [p for p in session.engine.semantics.programs_for_oracle(card.oracle_id)
                    if RESOLVING_TOP_PLAY_CAPABILITY in p.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != RESOLVING_TOP_PLAY_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(result["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + RESOLVING_TOP_PLAY_CAPABILITY, result["blockers"])

    def resolve_runestone_fixture(self, session, source):
        self.assert_closed(session, source)
        self.checkpoint(session)
        self.cast_for(session, "A", source)
        pending = self.resolve(session)
        self.assertIsNotNone(pending)
        self.assertEqual("semantic.choice", pending.kind)
        packet = session.packet("pilot:A", full=True)["decision"]
        action, = [action for action in packet["legal_actions"] if action["id"] == "choose"]
        self.assertEqual(["play", "decline"], action["choice_schema"]["legal_values"])
        self.assertEqual({"field": "choice", "value": "play"}, action["choice_schema"]["cast_options_when"])

    @staticmethod
    def resolving_play_command(option, **fields):
        return {"action_id": "choose", "choice": "play", "cast": {"cost_option": option["id"], **fields}}

    def test_runestone_land_enables_paid_cast_and_holds_landfall_until_resolution_ends(self):
        from quorune.record import authoritative_state_hash

        session = self.session(60828043)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Exile Play Fixture", zone="hand")
        lagac = self.add(engine, "Spitfire Lagac")
        hidden = self.add(engine, "Grizzly Bears", zone="library", ref="runestone-private-third")
        spell = self.add(engine, "Lightning Bolt", zone="library", ref="runestone-bolt")
        land = self.add(engine, "Mountain", zone="library", ref="runestone-mountain")
        self.assert_closed(session, lagac)
        self.prepare(session)
        self.resolve_runestone_fixture(session, source)
        land_option, = self.options(session)
        self.assertEqual(("land", land.ref), (land_option["kind"], land_option["card"]))
        self.assertNotIn(hidden.ref, str(session.packet("pilot:B", full=True)))
        before = authoritative_state_hash(session.state)
        for principal, command in (("pilot:B", self.resolving_play_command(land_option)),
                                   ("pilot:A", self.resolving_play_command(land_option, targets=["B"]))):
            self.assertFalse(session.act(principal, command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "choice": "play", "cost_option": land_option["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("battlefield", session.state.cards[land.object_id].zone)
        self.assertEqual(0, session.state.players["A"].land_plays_remaining)
        self.assertEqual([source.object_id], [item.card_object_id for item in session.state.stack])
        self.assertEqual(40, session.state.players["D"].life)
        cast_option, = self.options(session)
        self.assertEqual(spell.ref, cast_option["card"])
        before = authoritative_state_hash(session.state)
        for stale in (self.resolving_play_command(land_option), self.resolving_play_command(cast_option, targets=["invalid"])):
            self.assertFalse(session.act("pilot:A", stale).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", self.resolving_play_command(cast_option, targets=["D"]))
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("stack", session.state.cards[spell.object_id].zone)
        self.assertTrue(session.state.cards[land.object_id].tapped)
        self.assertEqual(40, session.state.players["D"].life)
        self.assertIsNone(self.resolve(session))
        self.assertEqual((39, 39, 36), tuple(session.state.players[seat].life for seat in "BCD"))
        self.replay(session, load=True)

    def test_runestone_off_turn_allows_paid_sorcery_and_excludes_land(self):
        session = self.session(60828044)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Exile Play Fixture", zone="hand")
        spell = self.add(engine, "Divination", zone="library", ref="runestone-off-turn-sorcery")
        land = self.add(engine, "Mountain", zone="library", ref="runestone-off-turn-land")
        self.prepare(session, active="B", mana={"U": 1, "C": 2})
        self.resolve_runestone_fixture(session, source)
        option, = self.options(session)
        self.assertEqual(spell.ref, option["card"])
        self.assertEqual(1, option["requirements"]["U"])
        result = scenario.accepted_action(self, session.act, "pilot:A", self.resolving_play_command(option))
        self.assertEqual("stack", engine.state.cards[spell.object_id].zone)
        self.assertEqual("exile", engine.state.cards[land.object_id].zone)
        self.assertNotIn("temporary_play_permission", engine.state.cards[land.object_id].annotations)
        self.assertIsNone(self.resolve(session))
        self.replay(session)

    def test_runestone_uses_current_land_quota_and_the_selected_life_payment(self):
        for extra in (False, True):
            with self.subTest(extra=extra):
                session = self.session(60828045 + int(extra))
                engine = session.engine
                source = self.add(engine, "Generic Resolving Exile Play Fixture", zone="hand")
                if extra:
                    exploration = self.add(engine, "Exploration")
                    self.assert_closed(session, exploration)
                land = self.add(engine, "Blood Crypt", zone="library", ref="runestone-shockland")
                later = self.add(engine, "Mountain", zone="library", ref="runestone-second-land")
                self.prepare(session)
                self.resolve_runestone_fixture(session, source)
                choices = [option for option in self.options(session) if option["card"] == land.ref]
                self.assertEqual({False, True}, {option["pay_life"] for option in choices})
                paid, = [option for option in choices if option["pay_life"]]
                result = scenario.accepted_action(self, session.act, "pilot:A", self.resolving_play_command(paid))
                self.assertEqual("battlefield", engine.state.cards[land.object_id].zone)
                self.assertFalse(engine.state.cards[land.object_id].tapped)
                self.assertEqual(38, session.state.players["A"].life)
                if extra:
                    final_option, = self.options(session)
                    self.assertEqual(later.ref, final_option["card"])
                    result = session.act("pilot:A", self.resolving_play_command(final_option))
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("battlefield", engine.state.cards[later.object_id].zone)
                else:
                    self.assertEqual("exile", engine.state.cards[later.object_id].zone)
                    self.assertNotIn("temporary_play_permission", engine.state.cards[later.object_id].annotations)
                self.assertEqual("graveyard", engine.state.cards[source.object_id].zone)
                self.replay(session)

    def test_runestone_offers_both_modal_faces_and_keeps_declined_cards_exiled(self):
        session = self.session(60828047)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Exile Play Fixture", zone="hand")
        self.add(engine, "Exploration")
        self.add(engine, "Grizzly Bears", zone="graveyard")
        modal = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="library")
        later = self.add(engine, "Mountain", zone="library", ref="runestone-declined-land")
        self.assert_closed(session, modal)
        self.prepare(session, mana={"G": 1, "C": 2})
        self.resolve_runestone_fixture(session, source)
        options = [option for option in self.options(session) if option["card"] == modal.ref]
        self.assertEqual({"Bala Ged Recovery", "Bala Ged Sanctuary"}, {option["face"] for option in options})
        land, = [option for option in options if option["kind"] == "land"]
        result = session.act("pilot:A", {"action_id": "choose", "choice": "play", "cost_option": land["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("Bala Ged Sanctuary", engine.state.cards[modal.object_id].active_face)
        remaining, = self.options(session)
        self.assertEqual(later.ref, remaining["card"])
        declined = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual("exile", engine.state.cards[later.object_id].zone)
        self.assertNotIn("temporary_play_permission", engine.state.cards[later.object_id].annotations)
        self.replay(session, load=True)

    def test_runestone_land_entry_replacement_replays_and_resumes_the_parent(self):
        session = self.session(60828056)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Exile Play Fixture", zone="hand")
        orb = self.add(engine, "Orb of Dreams", ref="runestone-orb-entry-order")
        untap = self.add(engine, "Generic Controlled Untapped Entry", ref="runestone-untap-entry-order")
        land = self.add(engine, "Mountain", zone="library", ref="runestone-replaced-land-entry")
        for card in (orb, untap):
            self.assert_closed(session, card)
        self.prepare(session)
        self.resolve_runestone_fixture(session, source)
        option, = [row for row in self.options(session) if row["card"] == land.ref]
        result = scenario.accepted_action(self, session.act, "pilot:A", self.resolving_play_command(option))
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual("exile", session.state.cards[land.object_id].zone)
        session = self.replay(session, load=True)
        choices = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected = next(row["id"] for row in choices if orb.ref in row["id"])
        result = session.act("pilot:A", {"action_id": "choose", "replacement": selected})
        self.assertTrue(result.ok, result.summary)
        current = session.state.cards[land.object_id]
        self.assertEqual(("battlefield", False), (current.zone, current.tapped))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual(0, session.state.players["A"].land_plays_remaining)
        self.replay(session, load=True)

    def test_throne_replaces_entry_counters_and_expires_hexproof_on_the_actual_next_turn(self):
        from dataclasses import replace
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.library_battlefield_model import LIBRARY_REVEALED_ENTRY_FOLLOWUP_CAPABILITY
        from quorune.record import authoritative_state_hash

        session = self.session(60828057)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Revealed Entry Fixture", zone="hand")
        scales = self.add(engine, "Hardened Scales", ref="throne-entry-scales")
        doubler = self.add(engine, "Branching Evolution", ref="throne-entry-doubler")
        warp = self.add(engine, "Time Warp", zone="hand", ref="throne-extra-turn")
        deeper = self.add(engine, "Grizzly Bears", zone="library", ref="throne-unrevealed-creature")
        for index in range(8):
            self.add(engine, "Generic Bound Plains", zone="library", ref=f"throne-revealed-land-{index}")
        spare = self.add(engine, "Wall of Omens", zone="library", ref="throne-other-creature")
        selected = self.add(engine, "Grizzly Bears", zone="library", ref="throne-chosen-creature")
        for card in (source, scales, doubler, warp):
            self.assert_closed(session, card)
        program, = session.engine.semantics.programs_for_oracle(source.oracle_id)
        deps = tuple(cap for cap in program.capability_dependencies if cap != LIBRARY_REVEALED_ENTRY_FOLLOWUP_CAPABILITY)
        forged = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + LIBRARY_REVEALED_ENTRY_FOLLOWUP_CAPABILITY,
                      binding["blockers"])
        scenario.prepare_checkpoint(self, session, mana={"C": 3, "U": 2})
        initial_shuffles = session.state.players["A"].stats.get("shuffle_count", 0)
        start_turn = session.state.turn_sequence
        self.cast_for(session, "A", source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        menu = session.packet("pilot:A", full=True)["decision"]
        action, = [action for action in menu["legal_actions"] if action["id"] == "choose"]
        schema = action["choice_schema"]
        self.assertEqual({selected.ref, spare.ref}, set(schema["legal_refs"]))
        self.assertNotIn(deeper.ref, str(session.packet("spectator", full=True)))
        original = session.state.cards[selected.object_id].logical_object_id
        before = authoritative_state_hash(session.state)
        for seat, cards in (("B", [selected.ref]), ("A", []), ("A", [deeper.ref]), ("A", [selected.ref, spare.ref])):
            result = session.act("pilot:" + seat, {"action_id": "choose", "cards": cards})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": "choose", "cards": [selected.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual("library", session.state.cards[selected.object_id].zone)
        self.assertEqual(initial_shuffles, session.state.players["A"].stats.get("shuffle_count", 0))
        session = self.replay(session, load=True)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice = next(option["id"] for option in options if scales.ref in option["id"])
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "replacement": choice})
        current = session.state.cards[selected.object_id]
        self.assertEqual(("battlefield", {"+1/+1": 8}), (current.zone, current.counters))
        self.assertNotEqual(original, current.logical_object_id)
        effect, = session.state.continuous_effects
        self.assertEqual("until_next_turn", effect.duration.value)
        self.assertEqual("A", effect.expires_on_next_turn_of)
        self.assertEqual(current.logical_object_id, effect.locked_objects[0].logical_object_id)
        self.assertEqual("Hexproof", effect.operations[0].value)
        self.assertEqual(initial_shuffles + 1, session.state.players["A"].stats["shuffle_count"])
        self.assertEqual("library", session.state.cards[spare.object_id].zone)
        self.assertNotIn(spare.ref, str(session.packet("pilot:B", full=True)["state"]["players"]["A"]))
        self.cast_for(session, "A", warp, ["A"])
        self.assertIsNone(self.resolve(session))
        self.assertIn(effect, session.state.continuous_effects)
        self.until(session, lambda game: game.state.turn_sequence > start_turn)
        self.assertEqual("A", session.state.active_player)
        self.assertTrue(session.state.current_turn.extra)
        self.assertEqual([], session.state.continuous_effects)
        self.replay(session, load=True)

    def test_throne_shuffles_when_the_public_prefix_has_no_creature(self):
        session = self.session(60828058)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Revealed Entry Fixture", zone="hand")
        deeper = self.add(engine, "Grizzly Bears", zone="library", ref="throne-creature-after-the-prefix")
        for index in range(10):
            self.add(engine, "Generic Bound Plains", zone="library", ref=f"throne-public-plains-{index}")
        scenario.prepare_checkpoint(self, session, source)
        initial_shuffles = session.state.players["A"].stats.get("shuffle_count", 0)
        self.cast_for(session, "A", source)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial_shuffles + 1, session.state.players["A"].stats["shuffle_count"])
        self.assertEqual("library", session.state.cards[deeper.object_id].zone)
        self.assertEqual([], session.state.continuous_effects)
        self.assertNotIn(deeper.ref, str(session.packet("spectator", full=True)))
        self.replay(session)

    def test_mad_wizard_offer_requires_independent_runtime_authority(self):
        from dataclasses import replace
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.drawing.captured_hand import CAPTURED_DRAW_CAST_CAPABILITY

        session = self.session(60828051)
        card = self.add(session.engine, "Generic Resolving Draw Cast Fixture", zone="hand")
        self.assert_closed(session, card)
        program, = session.engine.semantics.programs_for_oracle(card.oracle_id)
        deps = tuple(cap for cap in program.capability_dependencies if cap != CAPTURED_DRAW_CAST_CAPABILITY)
        self.assertNotEqual(program.capability_dependencies, deps)
        forged = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPTURED_DRAW_CAST_CAPABILITY, binding["blockers"])

    def test_mad_wizard_casts_an_original_draw_after_a_private_dredge_choice(self):
        from quorune.record import authoritative_state_hash

        session = self.session(60828052)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Draw Cast Fixture", zone="hand")
        old_card = self.add(engine, "Lightning Bolt", zone="hand", ref="lair-old-hand")
        dredger = self.add(engine, "Dakmor Salvage", zone="graveyard", ref="lair-dredge")
        sacrifice = self.add(engine, "Grizzly Bears", ref="lair-available-price")
        foreign = self.add(engine, "Grizzly Bears", seat="C", ref="lair-foreign-price")
        deeper = self.add(engine, "Lightning Bolt", zone="library", ref="lair-deeper-library")
        land = self.add(engine, "Mountain", zone="library", ref="lair-last-original-draw")
        for index in range(2):
            self.add(engine, "Generic Bound Plains", zone="library", ref=f"lair-dredge-mill-{index}")
        fling = self.add(engine, "Fling", zone="library", ref="lair-first-original-draw")
        for card in (source, dredger, fling):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, active="B")
        self.cast_for(session, "A", source)
        self.assertEqual("draw.replacement", self.resolve(session).kind)
        ordinary = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "draw"})
        self.assertEqual("draw.replacement", session.state.pending_decision.kind)
        self.assertNotIn(fling.ref, str(session.packet("pilot:C", full=True)))
        session = self.replay(session, load=True)
        replaced = session.act("pilot:A", {"action_id": "choose", "choice": dredger.ref})
        self.assertTrue(replaced.ok, replaced.summary)

        option, = self.options(session)
        self.assertEqual(fling.ref, option["card"])
        self.assertFalse(any(option.get("requirements", {}).values()))
        self.assertEqual("hand", session.state.cards[dredger.object_id].zone)
        reveal, = [event for event in session.state.events if event.code == "hand.reveal.captured_draws"]
        self.assertEqual({fling.ref, land.ref}, set(reveal.details["objects"]))
        for principal in ("pilot:C", "spectator"):
            packet = session.packet(principal, full=True)
            hand = packet["state"]["players"]["A"]["known_hand"]
            self.assertIn(fling.ref, str(hand))
            self.assertIn(land.ref, str(hand))
            self.assertNotIn(old_card.ref, str(packet))
            self.assertNotIn(deeper.ref, str(packet))
        before = authoritative_state_hash(session.state)
        command = {"action_id": "choose", "choice": "cast", "cost_option": option["id"], "targets": ["D"]}
        for principal, invalid in (
            ("pilot:B", {**command, "sacrifice_cards": [sacrifice.ref]}),
            ("pilot:A", {**command, "sacrifice_cards": [foreign.ref]}),
            ("pilot:A", {**command, "card": old_card.ref, "sacrifice_cards": [sacrifice.ref]}),
            ("pilot:A", command),
        ):
            self.assertFalse(session.act(principal, invalid).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        accepted = session.act("pilot:A", {**command, "sacrifice_cards": [sacrifice.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[sacrifice.object_id].zone)
        self.assertEqual("stack", session.state.cards[fling.object_id].zone)
        self.assertEqual(40, session.state.players["D"].life)
        self.assertNotIn("known_hand", session.packet("spectator", full=True)["state"]["players"]["A"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(38, session.state.players["D"].life)
        self.replay(session, load=True)

    def test_mad_wizard_keeps_generated_replacement_draws_private(self):
        session = self.session(60828053)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Draw Cast Fixture", zone="hand")
        reflection = self.add(engine, "Thought Reflection")
        candidate = self.add(engine, "Lightning Bolt", zone="library", ref="lair-replacement-result")
        scenario.prepare_checkpoint(self, session, source, reflection)
        before = len(session.state.events)
        self.cast_for(session, "A", source)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[candidate.object_id].zone)
        self.assertEqual(6, sum(event.code == "card.draw" and event.actor == "A" for event in session.state.events[before:]))
        self.assertFalse(any(event.code == "hand.reveal.captured_draws" for event in session.state.events))
        self.assertNotIn(candidate.ref, str(session.packet("pilot:C", full=True)))
        self.replay(session)

    def test_mad_wizard_cast_price_replacement_resumes_the_original_resolution(self):
        from quorune.drawing.captured_hand import CAPTURED_HAND_CONTEXT

        session = self.session(60828054)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Draw Cast Fixture", zone="hand")
        price = self.add(engine, "Grizzly Bears", ref="lair-replaced-price")
        fling = self.add(engine, "Fling", zone="library", ref="lair-drawn-fling")
        for index in range(2):
            self.add(engine, "Dauthi Voidwalker", seat="B", ref=f"lair-replacement-{index}")
        scenario.prepare_checkpoint(self, session)
        self.cast_for(session, "A", source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        option, = self.options(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "cast",
            "cast": {"cost_option": option["id"], "targets": ["D"], "sacrifice_cards": [price.ref]}})
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual("hand", session.state.cards[fling.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[price.object_id].zone)
        session = self.replay(session, load=True)
        payment = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
        result = session.act("pilot:A", {"action_id": "choose", "replacement": payment})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", session.state.cards[price.object_id].zone)
        self.assertEqual("stack", session.state.cards[fling.object_id].zone)
        parent, = [item for item in session.state.stack if item.card_object_id == source.object_id]
        self.assertNotIn(CAPTURED_HAND_CONTEXT, parent.context)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        entry = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "replacement": entry})
        self.assertEqual("exile", session.state.cards[source.object_id].zone)
        self.assertEqual(1, sum(event.code == "cost.sacrifice" and event.details.get("object") == price.ref
                                for event in session.state.events))
        self.replay(session, load=True)

    def test_mad_wizard_may_decline_and_finishes_the_reveal(self):
        session = self.session(60828055)
        engine = session.engine
        source = self.add(engine, "Generic Resolving Draw Cast Fixture", zone="hand")
        spell = self.add(engine, "Divination", zone="library", ref="lair-declined-draw")
        scenario.prepare_checkpoint(self, session, active="B")
        self.cast_for(session, "A", source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        option, = self.options(session)
        self.assertEqual(spell.ref, option["card"])
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual("hand", session.state.cards[spell.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertNotIn("known_hand", session.packet("spectator", full=True)["state"]["players"]["A"])
        self.assertIn(spell.ref, str(session.packet("pilot:B", full=True)["state"]["players"]["A"]["known_hand"]))
        self.replay(session)

    def test_oubliette_body_and_matching_require_distinct_roles(self):
        from dataclasses import replace
        from itertools import product
        from unittest.mock import patch
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.distinct_sacrifices import DISTINCT_SACRIFICE_CAPABILITY, distinct_sacrifice_options

        room = next(line for line in self.db.lookup("Tomb of Annihilation").oracle_text.splitlines()
                    if line.startswith("Oubliette — "))
        record = self.db.lookup("Generic Distinct Sacrifice Fixture")
        self.assertEqual(room.split(" — ", 1)[1].split(" (Leads to:", 1)[0], record.oracle_text)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        with patch("quorune.compiler.resolution_effect_templates._distinct_sacrifice_template", return_value=None):
            mutant = replace(record, oracle_id="distinct-sacrifice-producer-mutation")
            self.assertNotEqual("exact", compile_oracle_card(mutant, **options).status)

        session = self.session(60828050)
        source = self.add(session.engine, record.name, zone="hand")
        self.assert_closed(session, source)
        program, = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if DISTINCT_SACRIFICE_CAPABILITY in p.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != DISTINCT_SACRIFICE_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(result["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + DISTINCT_SACRIFICE_CAPABILITY, result["blockers"])

        assignments = tuple(product((None, 0, 1, 2), repeat=3))
        for masks in product(range(1, 8), repeat=3):
            legal = []
            for assignment in assignments:
                used = [card for card in assignment if card is not None]
                if len(used) == len(set(used)) and all(
                    card is None or masks[card] & (1 << role) for role, card in enumerate(assignment)
                ):
                    legal.append((len(used), assignment[0]))
            maximum = max(count for count, _ in legal)
            first = {card for count, card in legal if count == maximum}
            refs, may_skip, actual = distinct_sacrifice_options({str(i): mask for i, mask in enumerate(masks)}, 3)
            self.assertEqual((maximum, None in first, {str(i) for i in first if i is not None}),
                             (actual, may_skip, set(refs)), masks)

    def sacrifice_role_offer(self, session):
        self.assertEqual("semantic.choice", session.state.pending_decision.kind)
        return next(action["choice_schema"] for action in session.packet("pilot:A", full=True)["decision"]["legal_actions"]
                    if action["id"] == "choose")

    def test_oubliette_discards_privately_then_sacrifices_a_complete_feasible_set(self):
        from quorune.record import authoritative_state_hash

        session = self.session(60828051)
        engine = session.engine
        source = self.add(engine, "Generic Distinct Sacrifice Fixture", zone="hand")
        discard = self.add(engine, "Lightning Bolt", zone="hand", ref="oubliette-private-discard")
        artifact = self.add(engine, "Ornithopter", seat="B", ref="oubliette-only-artifact")
        engine.change_control(artifact.object_id, "A", reason="Fixture control change")
        creature = self.add(engine, "Grizzly Bears", ref="oubliette-creature")
        land = self.add(engine, "Mountain", ref="oubliette-land")
        scenario.prepare_checkpoint(self, session)
        self.cast_for(session, "A", source)
        self.assertEqual("choice.apnap", self.resolve(session).kind)
        self.assertNotIn(discard.ref, str(session.packet("pilot:B", full=True)))
        accepted = session.act("pilot:A", {"action_id": "choose", "cards": [discard.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", engine.state.cards[discard.object_id].zone)
        self.assertEqual([creature.ref], self.sacrifice_role_offer(session)["legal_refs"])
        before = authoritative_state_hash(session.state)
        for principal, ref in (("pilot:A", artifact.ref), ("pilot:B", creature.ref)):
            self.assertFalse(session.act(principal, {"action_id": "choose", "objects": [ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", {"action_id": "choose", "objects": [creature.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([artifact.ref], self.sacrifice_role_offer(session)["legal_refs"])
        session = self.replay(session, load=True)
        accepted = session.act("pilot:A", {"action_id": "choose", "objects": [artifact.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([land.ref], self.sacrifice_role_offer(session)["legal_refs"])
        cards = (artifact, creature, land)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "battlefield" for card in cards))
        accepted = session.act("pilot:A", {"action_id": "choose", "objects": [land.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "graveyard" for card in cards))
        self.assertIn(artifact.object_id, session.state.players["B"].zones["graveyard"])
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_oubliette_empty_hand_can_leave_one_role_vacant_to_sacrifice_two(self):
        session = self.session(60828052)
        engine = session.engine
        for object_id in tuple(session.state.players["A"].zones["hand"]):
            engine.move_card(object_id, "library", reason="Fixture empty hand", log=False, semantic_events=False)
        source = self.add(engine, "Generic Distinct Sacrifice Fixture", zone="hand")
        ornithopter = self.add(engine, "Ornithopter")
        citadel = self.add(engine, "Darksteel Citadel")
        scenario.prepare_checkpoint(self, session)
        self.cast_for(session, "A", source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual([ornithopter.ref], self.sacrifice_role_offer(session)["legal_refs"])
        chosen = session.act("pilot:A", {"action_id": "choose", "objects": [ornithopter.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        offer = self.sacrifice_role_offer(session)
        self.assertEqual([citadel.ref], offer["legal_refs"])
        self.assertEqual(0, offer["minimum"])
        skipped = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "objects": []})
        offer = self.sacrifice_role_offer(session)
        self.assertEqual([citadel.ref], offer["legal_refs"])
        self.assertEqual(1, offer.get("minimum", 1))
        self.assertFalse(offer.get("optional", False))
        last = session.act("pilot:A", {"action_id": "choose", "objects": [citadel.ref]})
        self.assertTrue(last.ok, last.summary)
        self.assertEqual({ornithopter.object_id, citadel.object_id, source.object_id},
                         set(session.state.players["A"].zones["graveyard"]))
        self.replay(session)

    def test_fixed_top_exile_requires_its_scope_and_runtime_capability(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.fixed_top_exile import FIXED_TOP_EXILE_CAPABILITY, validate_fixed_top_exile
        from quorune.oracle_ir import compile_oracle_card

        original = self.db.lookup("Mind's Dilation", fuzzy=False)
        ir = compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effect, = ir.faces[0].nodes[0].effects
        self.assertEqual("cast_event_library", validate_fixed_top_exile(effect))
        for changed in ({"supplier": "$controller"}, {"scope": "each_library"}, {"schema_version": True},
                        {"decline": {"op": "draw"}}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                validate_fixed_top_exile({**effect, **changed})
        with patch("quorune.compiler.discover_templates.cast_event_fixed_top_exile", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(original, capability_registry=self.registry).status)

        session = self.session(6082801)
        source = self.add(session.engine, "Mind's Dilation")
        program, = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if p.effects]
        dependencies = tuple(cap for cap in program.capability_dependencies if cap != FIXED_TOP_EXILE_CAPABILITY)
        altered = replace(program, capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + FIXED_TOP_EXILE_CAPABILITY, binding["blockers"])

    def test_etali_casts_any_order_with_fresh_targets_and_leaves_unused_cards_exiled(self):
        from quorune.record import authoritative_state_hash

        session = self.session(6082802)
        engine = session.engine
        etali = self.add(engine, "Etali, Primal Storm")
        etali.acquired_control_turn_count = -1
        bolt = self.add(engine, "Lightning Bolt", zone="library", ref="top-exile-bolt")
        twincast = self.add(engine, "Twincast", seat="B", zone="library", ref="top-exile-twincast")
        hidden = self.add(engine, "Generic Bound Growth", seat="C", zone="library", ref="top-exile-private-next-card")
        bear = self.add(engine, "Grizzly Bears", seat="C", zone="library", ref="top-exile-unused-spell")
        land = self.add(engine, "Generic Bound Plains", seat="D", zone="library", ref="top-exile-land")
        scenario.prepare_checkpoint(self, session, etali)
        self.attack(session, [(etali, "D")])
        self.assertIsNotNone(self.resolve(session))
        self.assertEqual(["exile"] * 4, [session.state.cards[c.object_id].zone for c in (bolt, twincast, bear, land)])
        self.assertEqual({bolt.ref, bear.ref}, {row["card"] for row in self.options(session)})
        self.assertNotIn(hidden.ref, str(session.packet("pilot:D", full=True)))
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "choice": "cast",
            "cast": {"cost_option": "unoffered"}}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)

        self.cast_result(session, bolt, ["D"])
        bolt_item = session.state.stack[-1]
        self.assertEqual(bolt.object_id, bolt_item.card_object_id)
        self.assertEqual({twincast.ref, bear.ref}, {row["card"] for row in self.options(session)})
        self.cast_result(session, twincast, [bolt_item.ref])
        self.assertEqual([bear.ref], [row["card"] for row in self.options(session)])
        self.assertEqual(["triggered_ability", "spell", "spell"], [item.kind for item in session.state.stack])
        declined = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual(["spell", "spell"], [item.kind for item in session.state.stack])
        self.assertEqual("exile", session.state.cards[bear.object_id].zone)
        self.assertEqual("exile", session.state.cards[land.object_id].zone)
        self.assertEqual("library", session.state.cards[hidden.object_id].zone)
        self.replay(session, load=True)

    def test_minds_dilation_uses_each_opponents_first_cast_and_only_their_top(self):
        session = self.session(6082803)
        engine = session.engine
        dilation = self.add(engine, "Mind's Dilation")
        first = self.add(engine, "Lightning Bolt", seat="B", zone="hand", ref="dilation-first-bolt")
        second = self.add(engine, "Lightning Bolt", seat="B", zone="hand", ref="dilation-second-bolt")
        third = self.add(engine, "Lightning Bolt", seat="C", zone="hand", ref="dilation-other-bolt")
        for seat, ref in (("B", "dilation-b-mana-one"), ("B", "dilation-b-mana-two"), ("C", "dilation-c-mana")):
            self.add(engine, "Mountain", seat=seat, ref=ref)
        lower = self.add(engine, "Generic Bound Growth", seat="B", zone="library", ref="dilation-untouched")
        supplied = self.add(engine, "Grizzly Bears", seat="B", zone="library", ref="dilation-supplied")
        land = self.add(engine, "Generic Bound Plains", seat="C", zone="library", ref="dilation-nonspell")
        scenario.prepare_checkpoint(self, session, dilation)
        self.cast(session, "B", first, ["D"])
        self.assertIsNotNone(self.resolve(session))
        self.assertEqual([supplied.ref], [row["card"] for row in self.options(session)])
        self.cast_result(session, supplied)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(("B", "A", "battlefield"), (supplied.owner, supplied.controller, supplied.zone))
        self.cast(session, "B", second, ["D"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("library", session.state.cards[lower.object_id].zone)
        self.cast(session, "C", third, ["D"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[land.object_id].zone)
        self.replay(session, load=True)

    def test_chandra_pays_printed_cast_cost_and_damage_runs_only_on_decline(self):
        session = self.session(6082804)
        engine = session.engine
        chandra = self.add(engine, "Chandra, Torch of Defiance")
        chandra.counters["loyalty"] = 4
        bear = self.add(engine, "Grizzly Bears", zone="library", ref="chandra-paid-top")
        self.assert_closed(session, chandra)
        self.prepare(session, mana={"C": 1, "G": 1})
        self.activate_chandra_exile(session, chandra)
        self.assertIsNotNone(self.resolve(session))
        option, = self.options(session)
        self.assertEqual((1, 1), (option["requirements"]["GENERIC"], option["requirements"]["G"]))
        declined = self.replay(session, load=True)
        self.cast_result(session, bear)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[bear.object_id].zone)
        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
        self.assertEqual([40, 40, 40], [session.state.players[seat].life for seat in "BCD"])
        self.replay(session, load=True)
        result = scenario.accepted_action(self, declined.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(declined))
        self.assertEqual([38, 38, 38], [declined.state.players[seat].life for seat in "BCD"])
        self.assertEqual("exile", declined.state.cards[bear.object_id].zone)
        self.replay(declined, load=True)

    def activate_chandra_exile(self, session, chandra):
        self.checkpoint(session)
        actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
        action, = [row for row in actions if row["id"] == f"activate:{chandra.ref}:ab1"]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})

    def test_chandra_offers_face_down_cast_and_excludes_absent_printed_price(self):
        for seed, name in ((6082805, "Zoetic Cavern"), (6082806, "Ancestral Vision")):
            with self.subTest(name=name):
                session = self.session(seed)
                chandra = self.add(session.engine, "Chandra, Torch of Defiance")
                chandra.counters["loyalty"] = 4
                card = self.add(session.engine, name, zone="library", ref="chandra-price-witness")
                self.assert_closed(session, card)
                self.prepare(session, mana={"C": 3})
                self.activate_chandra_exile(session, chandra)
                decision = self.resolve(session)
                if name == "Ancestral Vision":
                    self.assertIsNone(decision)
                    self.assertEqual("exile", session.state.cards[card.object_id].zone)
                    self.assertEqual([38, 38, 38], [session.state.players[seat].life for seat in "BCD"])
                else:
                    self.assertIsNotNone(decision)
                    option, = self.options(session)
                    self.assertEqual(("morph", 3), (option["cast_method"], option["requirements"]["GENERIC"]))
                    self.cast_result(session, card)
                    self.assertIsNone(self.resolve(session))
                    current = session.state.cards[card.object_id]
                    self.assertEqual(("battlefield", True), (current.zone, current.face_down))
                    self.assertFalse(any(session.state.players["A"].mana_pool.values()))
                    self.assertEqual([40, 40, 40], [session.state.players[seat].life for seat in "BCD"])
                self.replay(session, load=True)

    def test_etali_offers_free_prototype_and_rejects_alternate_face_down_cost(self):
        from quorune.record import authoritative_state_hash

        session = self.session(6082807)
        etali = self.add(session.engine, "Etali, Primal Storm")
        etali.acquired_control_turn_count = -1
        prototype = self.add(session.engine, "Blitz Automaton", zone="library", ref="etali-prototype")
        morph = self.add(session.engine, "Zoetic Cavern", seat="B", zone="library", ref="etali-morph")
        for seat in "CD":
            self.add(session.engine, "Generic Bound Plains", seat=seat, zone="library", ref=f"etali-method-{seat}")
        scenario.prepare_checkpoint(self, session, prototype, mana={"C": 3})
        self.attack(session, [(etali, "D")])
        self.assertIsNotNone(self.resolve(session))
        options = self.options(session)
        self.assertEqual({(prototype.ref, None), (prototype.ref, "prototype")},
                         {(row["card"], row["cast_method"]) for row in options})
        chosen, = [row for row in options if row["cast_method"] == "prototype"]
        self.assertFalse(any(chosen["requirements"].values()))
        before = authoritative_state_hash(session.state)
        wrong = session.act("pilot:A", {"action_id": "choose", "choice": "cast",
            "cast": {"cost_option": chosen["id"], "cast_method": "morph"}})
        self.assertFalse(wrong.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        cast = session.act("pilot:A", {"action_id": "choose", "choice": "cast", "cast": {"cost_option": chosen["id"]}})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("prototype", session.state.stack[-1].context["cast_method"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[prototype.object_id].zone)
        self.assertEqual("exile", session.state.cards[morph.object_id].zone)
        self.replay(session, load=True)


ETALI = "Etali, Primal Conqueror"


@bind_witness_methods(FixedTopExileTests, "options", "cast_result")
class EtaliNonlandExileAndPoisonTests(InheritedNativeFixture, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        selections = {
            "discover-cards.json": {"Etali, Primal Conqueror // Etali, Primal Sickness", "Forest", "Grizzly Bears", "Lightning Bolt", "Twincast"},
            "combat-defending-player-cards.json": {"Cloudshift", "Isamaru, Hound of Konda", "Plains", "Sol Ring"},
            "activated-self-transform-cards.json": {"Bala Ged Recovery // Bala Ged Sanctuary"},
            "activation-public-state-cards.json": {"Disfigure"},
            "additional-conditional-modifier-cards.json": {"Swords to Plowshares"},
        }
        paths = []
        for filename, names in selections.items():
            payload = json.loads((fixtures / filename).read_bytes())
            payload["cards"] = [card for card in payload["cards"] if card["name"] in names]
            assert {card["name"] for card in payload["cards"]} == names
            ids = {card["oracle_id"] for card in payload["cards"]}
            payload["rulings"] = [row for row in payload.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / filename
            path.write_text(json.dumps(payload), encoding="utf-8")
            paths.append(path)
        database = folder / "etali-typed-witness.sqlite3"
        build_fixture_database(paths, database)
        cls.db = CardDatabase(database)
        attach_fixture_db_deck(
            cls,
            database,
            'Etali linked resolution',
            commander='Isamaru, Hound of Konda',
            land='Plains',
            db=cls.db,
        )

    def test_etali_binds_all_front_and_back_clauses_and_requires_both_capabilities(self):
        import json
        from dataclasses import replace
        from unittest.mock import patch
        from common import ROOT
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.elected_nonland_exile import EACH_NONLAND_EXILE_CAST_CAPABILITY
        from quorune.rules.event_player_result_shapes import COMBAT_DAMAGE_POISON_CAPABILITY
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup(ETALI, fuzzy=False)
        profile = "commander_review"
        inputs = {"capability_registry": self.registry, "capability_profile": profile}
        ir = compile_oracle_card(record, **inputs)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        front, back = ir.faces
        self.assertEqual((ETALI, "Etali, Primal Sickness"), (front.face_name, back.face_name))
        self.assertTrue(any(EACH_NONLAND_EXILE_CAST_CAPABILITY in node.capability_dependencies for node in front.nodes))
        self.assertTrue(any(COMBAT_DAMAGE_POISON_CAPABILITY in node.capability_dependencies for node in back.nodes))
        self.assertTrue(any(node.event == "activate" for node in front.nodes))
        for builtins in (True, False):
            program = compile_best_available_card_program(
                self.db, record, semantic_registry=SemanticRegistry(include_builtin_packs=builtins), **inputs,
            )
            bound = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
            self.assertTrue(bound["strict_capability_ready"], bound["blockers"])

        for capability, face in ((EACH_NONLAND_EXILE_CAST_CAPABILITY, front), (COMBAT_DAMAGE_POISON_CAPABILITY, back)):
            raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(row for row in raw["capabilities"] if row["id"] == capability)
            row.update(status="blocked", blockers=["Scoped Etali capability withdrawal"])
            withdrawn = CapabilityRegistry(raw)
            withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
            ir = compile_oracle_card(record, capability_registry=withdrawn, capability_profile=profile)
            with self.subTest(capability=capability):
                residual, = ir.material_residuals
                self.assertIn(residual.text, [node.text for node in face.nodes])
        for index, original, altered in ((0, "any number", "up to one"), (1, "deals combat damage", "deals damage")):
            faces = list(record.faces)
            faces[index] = {**faces[index], "oracle_text": faces[index]["oracle_text"].replace(original, altered)}
            changed = replace(record, faces=tuple(faces), oracle_text=record.oracle_text.replace(original, altered))
            self.assertTrue(compile_oracle_card(changed, **inputs).material_residuals)
        mutations = (
            ("quorune.compiler.discover_templates.each_nonland_exile_cast_entry_template", None, front),
            ("quorune.rules.event_player_result_shapes.uses_combat_damage_poison", False, back),
        )
        for component, substitute, face in mutations:
            with patch(component, return_value=substitute), self.subTest(component=component):
                ir = compile_oracle_card(record, **inputs)
                residual, = ir.material_residuals
                self.assertIn(residual.text, [node.text for node in face.nodes])

    def libraries(self, game, windows):
        for seat in "ABCD":
            for object_id in tuple(game.state.players[seat].zones["library"]):
                game.engine.move_card(object_id, "outside", log=False)
        return {seat: tuple(reversed([
            self.add(game.engine, names[index], seat=seat, zone="library", ref=f"exile-window-{seat}-{index}")
            for index in reversed(range(len(names)))
        ])) for seat, names in windows.items()}

    def return_front(self, game):
        etali = self.add(game.engine, ETALI)
        etali.active_face = ETALI
        flicker = self.add(game.engine, "Cloudshift", zone="hand")
        self.assert_closed(game, etali)
        self.assert_closed(game, flicker)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, actor="A", active="B", mana={"W": 1})
        self.cast(game, "A", flicker, [etali.ref])
        self.resolve_top(game)
        current = game.state.cards[etali.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertIn(current.active_face, (None, ETALI))
        self.assertEqual("triggered_ability", game.state.stack[-1].kind)

    def reject(self, game, seat, command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        count = len(game.commands)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual((before, count), (authoritative_state_hash(game.state), len(game.commands)))

    def test_etali_projected_cast_form_submits_selected_spell_and_targets(self):
        import json

        from quorune.protocol import PROTOCOL_VERSION
        from quorune.record import authoritative_state_hash
        from quorune.service import CommandEnvelope, GameService
        from server.codex_seat_runner import _read_decision, _validate_response

        game = self.session(577_020_003)
        windows = self.libraries(game, {
            "A": ("Lightning Bolt",), "B": ("Grizzly Bears",), "C": ("Sol Ring",),
        })
        bolt, = windows["A"]
        self.return_front(game)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        service = GameService(game)
        decision = _read_decision(service.observe("pilot:A", full=True), "A")
        offered = next(row for row in self.options(game) if row["card"] == bolt.ref)

        def submit(command_id, option, principal="pilot:A"):
            action, choices = _validate_response({
                "action_index": 0, "choices_json": json.dumps({
                    "choice": "cast", "cost_option": offered["id"], "targets": ["B"],
                }),
            }, decision)
            return service.command(CommandEnvelope(
                PROTOCOL_VERSION, game.state.game_id, command_id, decision.decision_id,
                action, decision.capability, decision.revision, {**choices, "cost_option": option},
            ), principal=principal)

        before = authoritative_state_hash(game.state)
        self.assertEqual("unauthorized_capability", submit("wrong-seat", offered["id"], "pilot:B").code)
        self.assertEqual("action_rejected", submit("invalid-price", "stale-price").code)
        self.assertEqual(before, authoritative_state_hash(game.state))
        receipt = submit("projected-etali-cast", offered["id"])
        self.assertTrue(receipt.state_changed, receipt.summary)
        spell, = [item for item in game.state.stack if item.card_object_id == bolt.object_id]
        self.assertEqual(["B"], spell.targets)
        self.assertEqual(offered["id"], game.commands[-1]["payload"]["cast"]["cost_option"])
        self.replay(game, load=True)

    def test_etali_casts_three_linked_spells_in_order_and_leaves_uncast_cards(self):
        import json

        game = self.session(577_020_001)
        windows = self.libraries(game, {
            "A": ("Forest", "Lightning Bolt", "Grizzly Bears"),
            "B": ("Twincast",), "C": ("Bala Ged Recovery",), "D": ("Sol Ring",),
        })
        land, bolt, unseen = windows["A"]
        copy, = windows["B"]
        recovery, = windows["C"]
        leftover, = windows["D"]
        recipient = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="recovery-result-target")
        self.return_front(game)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        options = self.options(game)
        self.assertEqual([recovery.ref, leftover.ref, bolt.ref], list(dict.fromkeys(row["card"] for row in options)))
        self.assertNotIn(unseen.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertEqual("exile", game.state.cards[land.object_id].zone)
        self.assertEqual("library", game.state.cards[unseen.object_id].zone)
        offered = next(row for row in options if row["card"] == recovery.ref)
        self.assertEqual("Bala Ged Recovery", offered["face"])
        cmd = {"action_id": "choose", "choice": "cast",
               "cast": {"cost_option": offered["id"], "face": "Bala Ged Sanctuary"}}
        self.reject(game, "A", cmd)
        self.reject(game, "B", {"action_id": "choose", "choice": "decline"})

        self.cast_result(game, bolt, ("D",))
        first, = [item for item in game.state.stack if item.card_object_id == bolt.object_id]
        self.assertTrue(any(item.kind == "triggered_ability" for item in game.state.stack))
        game = self.replay(game, load=True)
        option, = [row for row in self.options(game) if row["card"] == copy.ref]
        self.reject(game, "A", {"action_id": "choose", "choice": "cast",
                               "cast": {"cost_option": option["id"], "targets": ["D"]}})
        self.cast_result(game, copy, (first.ref,))
        self.cast_result(game, recovery, (recipient.ref,))
        self.assertEqual([leftover.ref], [row["card"] for row in self.options(game)])
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual([bolt.object_id, copy.object_id, recovery.object_id], [item.card_object_id for item in game.state.stack])
        self.assertEqual([first.ref], game.state.stack[1].targets)
        self.assertEqual([recipient.ref], game.state.stack[2].targets)
        self.assertEqual(40, game.state.players["D"].life)
        self.assertEqual("exile", game.state.cards[leftover.object_id].zone)
        self.assertEqual("C", game.state.cards[recovery.object_id].owner)
        self.replay(game, load=True)

    def test_etali_accepts_empty_and_all_land_libraries_without_a_spell_offer(self):
        game = self.session(577_020_002)
        windows = self.libraries(game, {"B": ("Plains", "Forest"), "D": ("Plains",)})
        self.return_front(game)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        for cards in windows.values():
            self.assertTrue(all(game.state.cards[card.object_id].zone == "exile" for card in cards))
        self.assertTrue(all(not game.state.players[seat].zones["library"] for seat in "ABCD"))
        self.replay(game, load=True)

    def test_etali_transforms_and_uses_committed_combat_damage_after_the_source_leaves(self):
        game = self.session(577_020_003)
        etali = self.add(game.engine, ETALI)
        etali.active_face = ETALI
        etali.acquired_control_turn_count = -1
        shrink = self.add(game.engine, "Disfigure", zone="hand")
        exile = self.add(game.engine, "Swords to Plowshares", zone="hand")
        self.add(game.engine, "Plains")
        self.assert_closed(game, etali)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"C": 9, "G": 1, "B": 1})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row for row in actions if row["id"].startswith("activate:" + etali.ref + ":")]
        green, = [option for option in ability["cost_options"] if option["requirements"]["G"] == 1]
        transformed = game.act("pilot:A", {"action_id": ability["id"], "cost_option": green["id"],
                                           "pay": "auto", "reserve": {"B": 1}})
        self.assertTrue(transformed.ok, transformed.summary)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[etali.object_id]
        self.assertEqual("Etali, Primal Sickness", current.active_face)
        self.assertTrue({"trample", "indestructible"} <= set(game.engine._combat_keywords(current)))
        self.cast(game, "A", shrink, [etali.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(9, game.engine._numeric_stat(etali.object_id, "power"))

        self.attack(game, [(etali, "B")])
        self.until(game, lambda current: any(item.context.get("event") == "damage.dealt" for item in current.state.stack))
        trigger, = [item for item in game.state.stack if item.context.get("event") == "damage.dealt"]
        self.assertEqual(("B", 9), (trigger.context["target"], trigger.context["amount"]))
        self.assertEqual(31, game.state.players["B"].life)
        self.assertEqual(0, game.state.players["B"].poison)
        self.cast(game, "A", exile, [etali.ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[etali.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(9, game.state.players["B"].poison)
        self.assertEqual(31, game.state.players["B"].life)
        self.replay(game, load=True)


@bind_witness_methods(FixedTopExileTests, "options", "cast_result")
class OpponentSpellRollTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "pinned-ci-backfill-part-02-cards.json"
    name = "Wand of Wonder"

    def test_paid_roll_preflight(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        report = semantic_preflight(self.db, DeckDefinition(self.name, [DeckEntry(self.name, 1)], []))
        row, = report["cards"]
        self.assertTrue(report["card_rules_ready"], report["strict_binding_blockers"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertEqual("exact", row["oracle_ir"]["status"])
        self.assertEqual(0, row["oracle_ir"]["material_residual_count"])

    def activate_roll(self, seed):
        from quorune.record import authoritative_state_hash

        game = self.session(seed)
        source = self.add(game.engine, self.name)
        self.assert_closed(game, source)
        hits = []
        for seat in "BCD":
            self.add(game.engine, "Generic Bound Body", seat=seat, zone="library", ref=f"private-{seat}")
            hits.append(self.add(game.engine, "Generic Bound Draw Loss", seat=seat, zone="library", ref=f"hit-{seat}"))
            self.add(game.engine, "Generic Bound Plains", seat=seat, zone="library", ref=f"return-{seat}")
        scenario.prepare_checkpoint(self, game, mana={"C": 4})
        shuffled = {seat: game.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in legal if row["id"].startswith(f"activate:{source.ref}:")]
        command = {"action_id": action["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        roll, = [event for event in game.state.events if event.code == "die.roll"]
        for seat in "ABCD":
            self.assertEqual(shuffled[seat] + (seat != "A"), game.state.players[seat].stats.get("shuffle_count", 0))
        for principal in ("pilot:A", "spectator"):
            packet = str(game.packet(principal, full=True))
            for card in hits:
                self.assertNotIn(f"private-{card.owner}", packet)
                self.assertIn(card.ref, packet)
                self.assertEqual("exile", game.state.cards[card.object_id].zone)
                returned, = [c for c in game.state.cards.values() if c.ref == f"return-{card.owner}"]
                self.assertEqual("library", returned.zone)
                self.assertFalse(returned.known_to)
        return game, hits, roll

    def test_roll_limits_free_cast_order_and_decline(self):
        from quorune.record import authoritative_state_hash

        for seed, limit in ((710021, 1), (710027, 2), (710002, 3)):
            with self.subTest(seed=seed):
                game, hits, roll = self.activate_roll(seed)
                game = self.replay(game, load=True)
                for index, hit in enumerate(hits[:limit]):
                    options = self.options(game)
                    self.assertEqual({c.ref for c in hits[index:]}, {o["card"] for o in options}, str(roll))
                    rejected = {"action_id": "choose", "choice": "cast",
                                "cast": {"cost_option": "not-an-offer", "targets": ["A"]}}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", rejected).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.cast_result(game, hit, ["A"])
                self.assertEqual([c.object_id for c in hits[:limit]],
                                 [s.card_object_id for s in game.state.stack if s.kind == "spell"], str(roll))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 - 2 * limit, game.state.players["A"].life)
                for index, hit in enumerate(hits):
                    self.assertEqual("graveyard" if index < limit else "exile", game.state.cards[hit.object_id].zone)
                self.replay(game, load=True)

    def test_decline_leaves_all_hits_exiled(self):
        game, hits, _ = self.activate_roll(710002)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in hits))
        self.replay(game, load=True)
