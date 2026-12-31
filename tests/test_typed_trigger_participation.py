"""Independent source/event predicates, prohibitions and event-time participation."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from types import SimpleNamespace
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

import test_bound_effect_programs as witnesses
import test_counter_placement_events as counter_witnesses
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture

from quorune.ability_fragments import ability_fragment_to_dict,ability_fragment_from_dict
from quorune.compiler.trigger_participation_templates import static_trigger_multiplier_handler
from quorune.model import CardInstance
from quorune.trigger_participation import TriggerMultiplierSpec,TriggerMultiplierPredicate
from quorune.rules.trigger_participation_queries import participation_rule_matches
from quorune.rules.trigger_participation_runtime import typed_trigger_participations
from native_database_fixture import native_database_teardown
from tests.engine_card_fixture_support import bind_witness_methods


def card(ref='SOURCE',controller='A',zone='battlefield'):
    return CardInstance(object_id='fixture:'+ref,ref=ref,oracle_id='fixture:participation',printed_name='Generic Source',
        owner='A',controller=controller,zone=zone)


def data(type_line='Creature — Wizard',**values):
    return {'type_line':type_line,'colors':[],'keywords':[],**values}


def spec(rule,subtype=None):
    return TriggerMultiplierSpec(TriggerMultiplierPredicate.TYPED_SOURCE_EVENT,schema_version=2,rule=rule,subtype=subtype)


class TypedTriggerParticipationOwnerTests(unittest.TestCase):
    def matches(self,rule,*,subtype=None,source_data=None,event='permanent.enter',context=None,source=None,modifier=None,modifier_data=None,active_zone=None):
        source=source or card();modifier=modifier or card('MODIFIER')
        return participation_rule_matches(spec(rule,subtype),modifier,modifier_data or data(),source,
            source_data or data(),event,context or {'types':['creature'],'controller':'A'},active_zone or source.zone)

    def test_old_schema_and_handler_bytes_are_unchanged_and_new_scope_is_closed(self):
        old=TriggerMultiplierSpec(TriggerMultiplierPredicate.ARTIFACT_OR_CREATURE_ENTERS)
        expected={'schema_version':1,'predicate':'artifact_or_creature_enters','additional_count':1,'exclude_self':False}
        self.assertEqual(expected,old.to_dict());self.assertEqual(expected,TriggerMultiplierSpec.from_dict(expected).to_dict())
        new=spec('source_subtype','wizard');wire=ability_fragment_to_dict(new)
        self.assertEqual(wire,ability_fragment_to_dict(ability_fragment_from_dict(wire)))
        for change in ({'schema_version':True},{'rule':'unrepresented'},{'subtype':'madeup'},
                {'additional_count':True},{'additional_count':2},{'exclude_self':True}):
            with self.subTest(change=change),self.assertRaises(ValueError):TriggerMultiplierSpec.from_dict({**new.to_dict(),**change})
        with self.assertRaises(ValueError):TriggerMultiplierSpec.from_dict({**expected,'rule':None})
        with self.assertRaises(ValueError):TriggerMultiplierSpec.from_dict({**new.to_dict(),'extra':0})

    def test_source_predicates_do_not_match_causal_event_characteristics(self):
        self.assertTrue(self.matches('source_subtype',subtype='wizard',source_data=data(),context={'types':['land']}))
        self.assertFalse(self.matches('source_subtype',subtype='wizard',source_data=data('Creature — Human'),context={'types':['creature'],'subtypes':['wizard']}))
        same=card('MODIFIER')
        self.assertFalse(self.matches('another_source_subtype',subtype='elemental',source=same,source_data=data('Creature — Elemental')))
        self.assertTrue(self.matches('shaman_or_another_wizard',source=same,source_data=data('Creature — Shaman Wizard')))
        self.assertFalse(self.matches('shaman_or_another_wizard',source=same,source_data=data('Creature — Wizard')))
        self.assertTrue(self.matches('legendary_creature_source',source_data=data('Legendary Creature — Human')))
        self.assertFalse(self.matches('legendary_creature_source',source_data=data('Legendary Artifact')))

    def test_power_gate_uses_current_or_sealed_source_power_and_exact_creature_scope(self):
        from quorune.permanent_event_state_model import ZONE_EVENT_NUMERICS_KEY

        rule = "power_at_most_two_creature_source"
        source = card()
        source.counters["+1/+1"] = 1
        self.assertTrue(self.matches(rule, source=source, source_data=data(power="1")))
        source.counters["+1/+1"] = 2
        self.assertFalse(self.matches(rule, source=source, source_data=data(power="1")))
        self.assertTrue(self.matches(rule, source=source, source_data=data(power="1", **{
            ZONE_EVENT_NUMERICS_KEY: {"power": 2, "toughness": 2},
        })))
        self.assertFalse(self.matches(rule, source_data=data("Artifact", power="1")))
        self.assertFalse(self.matches(rule, source_data=data(power="*")))
        self.assertFalse(self.matches(rule, source=card(controller="B"), source_data=data(power="2")))

    def test_event_predicates_keep_controller_type_and_timing_distinctions(self):
        self.assertTrue(self.matches('land_enters',context={'types':['land'],'controller':'B'}))
        self.assertFalse(self.matches('land_enters',context={'types':['creature'],'controller':'A'}))
        self.assertTrue(self.matches('entering_subtype',subtype='wizard',context={'types':['creature'],'subtypes':['wizard'],'controller':'A'}))
        self.assertFalse(self.matches('entering_subtype',subtype='wizard',context={'types':['creature'],'subtypes':['wizard'],'controller':'B'}))
        self.assertFalse(self.matches('permanent_enters',source=card(zone='graveyard')))
        self.assertTrue(self.matches('creature_dies',event='creature.dies',context={'types':['creature']}))
        self.assertFalse(self.matches('creature_dies',event='permanent.leave',context={'types':['creature']}))
        self.assertTrue(self.matches('creature_dies',event='permanent.leave',context={'types':['artifact','creature'],'to':'graveyard'}))
        self.assertFalse(self.matches('creature_dies',event='permanent.leave',context={'types':['creature'],'to':'exile'}))
        self.assertTrue(self.matches('legendary_or_artifact_enters_leaves',event='permanent.leave',context={'types':['enchantment'],'supertypes':['legendary']}))
        self.assertFalse(self.matches('legendary_or_artifact_enters_leaves',event='permanent.leave',context={'types':['enchantment']}))

    def test_attack_damage_cast_and_copy_are_distinct_causal_events(self):
        self.assertTrue(self.matches('controlled_creature_attacks',event='creature.attacks',context={'types':['creature'],'controller':'A'}))
        self.assertFalse(self.matches('controlled_creature_attacks',event='creature.attacks',context={'types':['creature'],'controller':'B'}))
        damage={'combat':True,'amount':2,'target_kind':'player','source_types':['creature'],'source_controller':'A'}
        self.assertTrue(self.matches('controlled_combat_damage_player',event='damage.dealt',context=damage))
        for change in ({'combat':False},{'amount':0},{'target_kind':'permanent'},{'source_controller':'B'}):
            with self.subTest(change=change):self.assertFalse(self.matches('controlled_combat_damage_player',event='damage.dealt',context={**damage,**change}))
        for event in ('spell.cast','spell.cast_or_copy'):
            self.assertTrue(self.matches('cast_or_copy_instant_sorcery',event=event,context={'types':['instant'],'controller':'A'}))
            self.assertFalse(self.matches('cast_or_copy_instant_sorcery',event=event,context={'types':['creature'],'controller':'A'}))

    def test_compiler_uses_generic_subtype_and_source_references_and_rejects_siblings(self):
        for text,rule,subtype in (
            ('If a triggered ability of an Ally you control triggers, that ability triggers an additional time.','source_subtype','ally'),
            ('If a Wizard you control entering causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.','entering_subtype','wizard'),
            ("Creatures entering or dying don't cause abilities to trigger.",'prevent_creature_enters_dies',None),
            ('As long as Generic Source is equipped, if a triggered ability of Generic Source or an Equipment attached to it triggers, that ability triggers an additional time.','equipped_source_or_attached_equipment',None),
            ('Room abilities of dungeons you own trigger an additional time.','owned_dungeon_room',None),
        ):
            value=static_trigger_multiplier_handler(text,source_name='Generic Source')
            self.assertIsNotNone(value)
            fragment=ability_fragment_from_dict(value[1]['fragment']);self.assertEqual((rule,subtype),(fragment.rule,fragment.subtype))
        base='If a triggered ability of an Ally you control triggers, that ability triggers an additional time.'
        for text in (base+' Draw a card.',base.replace('an Ally','a Madeup'),base.replace('an additional time','two additional times'),
                'Room abilities of dungeons your opponents own trigger an additional time.'):
            self.assertIsNone(static_trigger_multiplier_handler(text,source_name='Generic Source'))

    def test_event_time_sources_and_ability_removal_drive_participation_without_mutating_lki(self):
        modifier=card('OLD_MODIFIER');observer=card('OBSERVER')
        fragment=ability_fragment_to_dict(spec('creature_dies'))
        captured={modifier.object_id:data('Creature',ability_fragments=[fragment]),observer.object_id:data()}
        host=SimpleNamespace(_semantic_event_sources=lambda **kwargs:[],_effective_card_data=lambda source:data(),
            _type_parts=lambda text:(set(),set(),set()))
        before=deepcopy(captured)
        extra,prevented=typed_trigger_participations(host,source=observer,controller='A',event='creature.dies',
            context={'types':['creature'],'controller':'A'},sources=[modifier,observer],source_characteristics=captured,
            ability_characteristics=captured[observer.object_id])
        self.assertEqual(1,len(extra));self.assertFalse(prevented);self.assertEqual(before,captured)
        current,_=typed_trigger_participations(host,source=observer,controller='A',event='creature.dies',
            context={'types':['creature']},sources=[modifier],ability_characteristics=data())
        self.assertEqual((),current)

    def test_current_participation_read_scope_reuses_values_and_refreshes_after_ability_removal(self):
        from quorune.characteristic_read_frames import memoized_characteristic_read
        modifier=card('READ_SCOPE_MODIFIER')
        fragment=ability_fragment_to_dict(spec('creature_dies'))
        enabled=[True];reads=[]
        host=SimpleNamespace(_semantic_event_sources=lambda **kwargs:[modifier],
            _type_parts=lambda text:(set(),set(),set()))
        def effective(source):
            def read():
                reads.append(source.object_id)
                return data(ability_fragments=[fragment] if enabled[0] else [])
            return memoized_characteristic_read(host,('participation-input',source.object_id),read,identity=source)
        host._effective_card_data=effective
        def collect(**kwargs):
            return typed_trigger_participations(host,source=modifier,controller='A',event='creature.dies',
                context={'types':['creature'],'controller':'A'},**kwargs)
        extra,prevented=collect()
        self.assertEqual((1,False),(len(extra),prevented))
        self.assertEqual([modifier.object_id],reads)
        enabled[0]=False
        self.assertEqual(((),False),collect())
        self.assertEqual([modifier.object_id]*2,reads)
        captured=data(ability_fragments=[fragment]);before=deepcopy(captured)
        extra,prevented=collect(source_characteristics={modifier.object_id:captured},ability_characteristics=captured)
        self.assertEqual((1,False),(len(extra),prevented))
        self.assertEqual(before,captured)
        self.assertEqual([modifier.object_id]*2,reads)

    def test_observer_gate_reads_the_complete_registered_event_set(self):
        from quorune.rules.event_subscriptions import (
            EVENT_SUBSCRIPTIONS_FIELD, LAND_PLAY_EVENT, physical_card_play_event_condition,
        )
        from quorune.trigger_discovery import _source_may_observe_event

        source = card()
        entry = SimpleNamespace(
            trust_level="trusted", event="permanent.enter.self",
            event_condition={"field": "controller", "op": "eq", "value": "A"},
        )
        played = SimpleNamespace(
            trust_level="trusted", event="spell.cast",
            event_condition=physical_card_play_event_condition(),
        )
        self.assertTrue(_source_may_observe_event(source, "permanent.enter", [(entry, None)]))
        self.assertFalse(_source_may_observe_event(source, "life.gained", [(entry, None)]))
        self.assertTrue(_source_may_observe_event(source, LAND_PLAY_EVENT, [(played, None)]))
        self.assertFalse(_source_may_observe_event(source, "life.gained", [(played, None)]))
        played.event_condition = {EVENT_SUBSCRIPTIONS_FIELD: []}
        self.assertTrue(_source_may_observe_event(source, "life.gained", [(played, None)]))

    def test_observer_scan_shares_skipped_reads_and_resets_before_the_next_observer(self):
        from quorune.characteristic_read_frames import memoized_characteristic_read
        from quorune.trigger_discovery import _iter_event_observers

        host = SimpleNamespace()
        skipped, first, second = (card(ref) for ref in ("SKIPPED", "FIRST", "SECOND"))
        subscription = SimpleNamespace(trust_level="trusted", event_condition=None, event="permanent.enter")
        board = {"type_line": "Creature"}
        reads = []

        def read_board():
            reads.append(board["type_line"])
            return dict(board)

        def inspect(source):
            current = memoized_characteristic_read(host, "board", read_board)
            programs = [] if source is skipped else [(subscription, None)]
            return source.zone, current, programs

        observers = _iter_event_observers(host, (skipped, first, second), "permanent.enter", inspect)
        source, (_, characteristics, _) = next(observers)
        self.assertIs(first, source)
        self.assertEqual("Creature", characteristics["type_line"])
        self.assertEqual(["Creature"], reads)
        board["type_line"] = "Artifact"
        source, (_, characteristics, _) = next(observers)
        self.assertIs(second, source)
        self.assertEqual("Artifact", characteristics["type_line"])
        self.assertEqual(["Creature", "Artifact"], reads)
        self.assertEqual([], list(observers))

    def test_observer_prevention_reuses_current_reads_and_refreshes_after_yield(self):
        from functools import partial

        from quorune.characteristic_read_frames import memoized_characteristic_read
        from quorune.rules.trigger_participation_runtime import trigger_observer_is_prevented
        from quorune.trigger_discovery import _iter_event_observers

        host = SimpleNamespace()
        first, stopped, last = (card(ref, controller) for ref, controller in (
            ("FIRST", "A"), ("STOPPED", "B"), ("LAST", "A"),
        ))
        modifier = card("MODIFIER")
        fragment = ability_fragment_to_dict(spec("prevent_opponent_permanent_enters"))
        subscription = SimpleNamespace(trust_level="trusted", event_condition=None, event="permanent.enter")
        reads = []
        prohibition_active = False

        def read_board():
            reads.append(prohibition_active)
            return prohibition_active

        def effective(source):
            active = memoized_characteristic_read(host, "prohibition-board", read_board)
            fragments = (fragment,) if source is modifier and active else ()
            return data(ability_fragments=fragments)

        host._effective_card_data = effective

        def inspect(source):
            return source.zone, effective(source), [(subscription, None)]

        prevents = partial(
            trigger_observer_is_prevented, host, event="permanent.enter",
            context={"types": ["creature"], "controller": "B"},
            sources=(modifier, first, stopped, last), source_characteristics=None,
        )
        observers = _iter_event_observers(
            host, (first, stopped, last), "permanent.enter", inspect, prevents=prevents,
        )
        self.assertIs(first, next(observers)[0])
        self.assertEqual([False], reads)
        prohibition_active = True
        self.assertIs(last, next(observers)[0])
        self.assertEqual([False, True, True], reads)
        self.assertEqual([], list(observers))

    def test_multiplier_read_frame_ends_before_targeted_copies_are_allocated(self):
        from quorune.characteristic_read_frames import memoized_characteristic_read
        from quorune.model import StackItem
        from quorune.trigger_discovery import applicable_trigger_multipliers, trigger_multiplier_copies

        source, legacy, sealed_modifier = (card(ref) for ref in ("SOURCE", "LEGACY", "SEALED"))
        legacy.annotations["chosen_creature_type"] = "elf"
        legacy_fragment = ability_fragment_to_dict(TriggerMultiplierSpec(
            TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE, exclude_self=True,
        ))
        sealed_fragment = ability_fragment_to_dict(spec("source_subtype", "wizard"))
        current = (source, legacy)
        board = {value.object_id: value for value in current}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=board, players={"A": SimpleNamespace(zones={"battlefield": list(board)})}),
            _type_parts=lambda value: ({"creature"}, {value.split()[-1].casefold()}, set()),
            _stable_runtime_id=lambda kind, ref: f"{kind}:{ref}",
        )
        legacy_active = True
        reads = []
        allocations = []

        def read_board():
            reads.append(legacy_active)
            return legacy_active

        def effective(value):
            active = memoized_characteristic_read(host, "multiplier-board", read_board)
            return data("Creature — Elf", ability_fragments=(legacy_fragment,) if value is legacy and active else ())

        def next_ref(prefix):
            nonlocal legacy_active
            if not allocations:
                self.assertEqual([True], reads)
                legacy_active = False
                self.assertEqual((), effective(legacy)["ability_fragments"])
            ref = f"{prefix}{len(allocations) + 1}"
            allocations.append(ref)
            return ref

        host._effective_card_data = effective
        host._next_ref = next_ref
        item = StackItem(
            stack_id="stack:S0", ref="S0", kind="triggered_ability", controller="A", label="Choose a target",
            source_object_id=source.object_id, context={"trigger_target_selection_pending": True},
        )
        arguments = {
            "source": source, "event": "life.gained", "context": {"player": "A", "amount": 1},
            "participation_sources": (source, sealed_modifier),
            "participation_characteristics": {
                sealed_modifier.object_id: data(ability_fragments=(sealed_fragment,)),
            },
            # Legacy keeps its live Elf read. Typed participation uses the sealed Wizard result.
            "ability_characteristics": data(),
        }
        copies = trigger_multiplier_copies(host, item=item, **arguments)
        self.assertEqual(["S1", "S2"], [copy.ref for copy in copies])
        self.assertEqual([legacy.object_id, sealed_modifier.object_id], [
            copy.context["additional_trigger_source"]["source_object_id"] for copy in copies
        ])
        self.assertTrue(all(copy.context["trigger_target_selection_pending"] for copy in copies))
        self.assertEqual([True, False], reads)
        (remaining,) = applicable_trigger_multipliers(host, controller="A", **arguments)
        self.assertEqual(sealed_modifier.object_id, remaining.source_object_id)
        self.assertEqual([True, False, False], reads)

    def test_life_gain_skips_only_prohibitions_and_retains_matching_additions(self):
        source, modifier = card(), card("MODIFIER")
        characteristics = data(ability_fragments=(
            ability_fragment_to_dict(spec("source_subtype", "wizard")),
            ability_fragment_to_dict(spec("prevent_creature_enters")),
        ))
        host = SimpleNamespace(_effective_card_data=lambda _: characteristics)
        arguments = {
            "source": source, "controller": "A", "event": "life.gained", "context": {},
            "sources": (modifier,), "ability_characteristics": data(),
        }
        with patch.object(host, "_effective_card_data", side_effect=AssertionError("No applicable prohibition")):
            self.assertEqual(((), False), typed_trigger_participations(host, **arguments, prevention_only=True))
        additions, prevented = typed_trigger_participations(host, **arguments)
        self.assertFalse(prevented)
        self.assertEqual([modifier.object_id], [item.source_object_id for item in additions])
        self.assertEqual(((), True), typed_trigger_participations(
            host, **{**arguments, "event": "creature.enter.self", "context": {"types": ["creature"]}},
            prevention_only=True,
        ))

    def test_prohibition_scope_beats_additions_and_preserves_opponent_relations(self):
        observer=card('OBSERVER');modifier=card('MODIFIER');orb=card('ORB','B')
        rows={modifier.object_id:data(ability_fragments=[ability_fragment_to_dict(spec('permanent_enters'))]),
            orb.object_id:data('Artifact',ability_fragments=[ability_fragment_to_dict(spec('prevent_creature_enters'))])}
        host=SimpleNamespace(_semantic_event_sources=lambda **kwargs:[modifier,orb],_effective_card_data=lambda c:rows[c.object_id],
            _type_parts=lambda text:(set(),set(),set()))
        extra,prevented=typed_trigger_participations(host,source=observer,controller='A',event='permanent.enter',
            context={'types':['creature']},ability_characteristics=data())
        self.assertTrue(prevented);self.assertEqual(1,len(extra))
        self.assertFalse(self.matches('prevent_opponent_permanent_enters',source=card(controller='A'),modifier=modifier))
        self.assertTrue(self.matches('prevent_opponent_permanent_enters',source=card(controller='B'),modifier=modifier))

    def test_equipped_condition_reads_event_time_equipment_and_excludes_phased_attachments(self):
        modifier=card('EQUIPPED_MODIFIER');equipment=card('GEAR');equipment.attached_to=modifier.ref
        captured={modifier.object_id:data(ability_fragments=[ability_fragment_to_dict(spec('equipped_source_or_attached_equipment'))]),
            equipment.object_id:data('Artifact — Equipment')}
        host=SimpleNamespace(_semantic_event_sources=lambda **kwargs:[modifier,equipment],
            _effective_card_data=lambda c:data('Artifact'),
            _type_parts=lambda text:({'artifact'},{'equipment'} if 'Equipment' in text else set(),set()))
        def count():
            extra,_=typed_trigger_participations(host,source=modifier,controller='A',event='permanent.enter',
                context={'types':['creature']},sources=[modifier,equipment],source_characteristics=captured,
                ability_characteristics=data())
            return len(extra)
        self.assertEqual(1,count())
        equipment.phased_out=True
        self.assertEqual(0,count())

    def test_canonical_authority_withdrawal_and_descriptor_inference_preserve_unrelated_draw(self):
        import json
        from dataclasses import replace,fields
        from common import ROOT
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.semantics import SemanticProgram
        registry=load_default_capability_registry();raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');discovered=set(discover_tests(ROOT).values())
        control=replace(query_record('Draw a card.'),type_line='Sorcery',power=None,toughness=None)
        for text,capability in (
            ('If a permanent entering causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.','trigger.participation.typed_source_event'),
            ("Creatures entering don't cause abilities to trigger.",'trigger.participation.prohibition')):
            source=query_record(text)
            self.assertEqual('exact',compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review').status)
            changed=deepcopy(raw);next(r for r in changed['capabilities'] if r['id']==capability).update(status='blocked',blockers=['Participation authority withdrawn'])
            blocked = build_verified_capability_registry(changed, declaration_source=declarations, discovered_test_ids=discovered)
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=blocked,capability_profile='commander_review').status)
            self.assertEqual('exact',compile_oracle_card(control,capability_registry=blocked,capability_profile='commander_review').status)
            descriptor=static_trigger_multiplier_handler(text)[1]
            base=SemanticProgram('fixture:inference','Inference')
            forged=SimpleNamespace(**{f.name:getattr(base,f.name) for f in fields(base)})
            forged.handlers=[descriptor];forged.event='continuous';forged.active_zone='battlefield'
            binding=bind_semantic_program_runtime(forged,capability_registry=registry,profile='commander_review')
            self.assertFalse(binding['strict'])
            self.assertTrue(any(capability in blocker for blocker in binding['blockers']))


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "checkpoint", "replay")
class TypedTriggerParticipationNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    order_triggers=counter_witnesses.CounterPlacementEventRuntimeTests.order_triggers

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'participation.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/public-state-trigger-cards.json',ROOT/'tests/fixtures/typed-trigger-participation-cards.json',
            ROOT/'tests/fixtures/typed-trigger-participation-controls.json',ROOT/'tests/fixtures/conditional-copy-value-cards.json',
            ROOT/'tests/fixtures/typed-trigger-participation-entry-controls.json',ROOT/'tests/fixtures/public-negative-keyword-cards.json',
            ROOT/'tests/fixtures/kicked-damage-replacement-cards.json',ROOT/'tests/fixtures/face-up-effect-cards.json',
            ROOT/'tests/fixtures/departure-trigger-limit-cards.json',ROOT/'tests/fixtures/source-self-optional-cards.json',
            ROOT/'tests/fixtures/counted-library-search-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Typed participation',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    tearDownClass = native_database_teardown()

    def closed(self,s,c):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        p=compile_best_available_card_program(self.db,self.db.by_oracle_id(c.oracle_id),semantic_registry=s.engine.semantics,
            capability_registry=self.registry,capability_profile='commander_review')
        result=bind_card_program_runtime(p,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(result['strict_capability_ready'],result['blockers']);self.assertEqual('capability_closed',result['trust_basis'])

    def start(self,s):
        from quorune.turn_step_owner import TURN_STEPS
        e=s.engine;e.permissions.invalidate_current();e.state.pending_decision=None
        e.state.active_player='A';e.state.started=True;e.state.phase='precombat_main';e.state.step='main'
        e.state.phase_index=TURN_STEPS.index(('precombat_main','main'))
        for seat in 'ABCD':e.state.players[seat].mana_pool.update(W=10,U=10,B=10,R=10,G=10,C=20)
        e._grant_priority('A');e.pump();self.checkpoint(s)

    def cast(self,s,c,*,seat='A',targets=()):
        from quorune.record import authoritative_state_hash
        self.closed(s,c)
        for _ in range(12):
            if s.state.pending_decision.kind=='trigger.order':self.order_triggers(s);continue
            self.assertEqual('priority',s.state.pending_decision.kind)
            if s.pending_principals()[0]=='pilot:'+seat:break
            result=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        actions=s.packet('pilot:'+seat,full=True)['decision']['ctx']['legal']['actions']
        offer=next(row for row in actions if row.get('card')==c.ref)
        before=authoritative_state_hash(s.state);payload={'action_id':offer['id'],'pay':'auto','targets':list(targets)}
        self.assertFalse(s.act('pilot:D',payload).ok);self.assertEqual(before,authoritative_state_hash(s.state))
        result=s.act('pilot:'+seat,payload);self.assertTrue(result.ok,result.summary)

    def resolve(self,s):
        for _ in range(128):
            decision=s.state.pending_decision
            if decision.kind=='trigger.order':self.order_triggers(s);continue
            if decision.kind!='priority':return decision
            if not s.state.stack:return None
            result=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.fail('Participation stack did not finish')

    def test_original_entry_modifiers_add_independently_and_orb_prevents_trigger_and_quota(self):
        s=self.session(650001);e=s.engine
        for name,ref in [('Yarok, the Desecrated','ENTRY_YAROK'),('Naban, Dean of Iteration','ENTRY_NABAN')]:
            c=self.add(e,name,ref=ref);self.closed(s,c)
        second_yarok=self.add(e,'Yarok, the Desecrated',seat='B',ref='OPPONENT_YAROK');self.closed(s,second_yarok)
        # An opponent's modifier is a real negative controller scope.
        visionary=self.add(e,'Cloudkin Seer',zone='hand',ref='ENTRY_WIZARD')
        vampire=self.add(e,'Welcoming Vampire',ref='CAPPED_ENTRY_SOURCE');self.closed(s,vampire)
        orb=self.add(e,'Torpor Orb',zone='hand',ref='ENTRY_ORB')
        second=self.add(e,'Elvish Visionary',zone='hand',ref='SUPPRESSED_VISIONARY')
        remove=self.add(e,'Naturalize',zone='hand',ref='REMOVE_TRIGGER_PROHIBITION')
        self.start(s)
        self.cast(s,orb);self.assertIsNone(self.resolve(s))
        before=len(s.state.players['A'].zones['hand'])
        self.cast(s,second);self.assertIsNone(self.resolve(s))
        self.assertEqual(before-1,len(s.state.players['A'].zones['hand']))
        self.assertNotIn('once_per_turn_triggers',s.state.cards[vampire.object_id].annotations)
        self.cast(s,remove,targets=[orb.ref]);self.assertIsNone(self.resolve(s))
        hand=len(s.state.players['A'].zones['hand'])
        self.cast(s,visionary);self.assertIsNone(self.resolve(s))
        # Three independent Wizard ETB draws plus the capped Vampire's one draw.
        self.assertEqual(hand+3,len(s.state.players['A'].zones['hand']))
        self.replay(s,load=True)

    def test_borrowed_permanent_triggers_preserve_lki_owner_and_separate_targets(self):
        session = self.session(650032)
        engine = session.engine
        modifier = self.add(engine, "Jabs, Mistress of Mockery")
        self.closed(session, modifier)
        self.add(engine, "Goblin Arsonist", ref="owned-arsonist")
        borrowed = self.add(engine, "Goblin Arsonist", seat="B", zone="hand", ref="borrowed-arsonist")
        engine.move_card(borrowed.object_id, "battlefield", controller="A")
        self.assertEqual(("B","A"), (engine.state.cards[borrowed.object_id].owner,
                                         engine.state.cards[borrowed.object_id].controller))
        wipe = self.add(engine, "Day of Judgment", zone="hand", ref="borrowed-permanent-wipe")
        self.start(session)
        self.cast(session, wipe)
        picked = []
        for _ in range(80):
            choice = self.resolve(session)
            if choice is None:
                break
            principal = session.pending_principals()[0]
            if choice.kind == "semantic.target":
                target = ("B","C","D")[len(picked)]
                result = session.act(principal, {"action_id":"choose","targets":[target]})
                picked.append(target)
            else:
                self.assertEqual("semantic.choice", choice.kind)
                result = session.act(principal, {"action_id":"choose","choice":"apply"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(["B","C","D"], picked)
        self.assertEqual([39,39,39], [session.state.players[seat].life for seat in "BCD"])
        self.replay(session, load=True)

    def test_original_death_modifiers_and_hushbringer_use_simultaneous_lookback_sources(self):
        for prohibited in (False,True):
            with self.subTest(prohibited=prohibited):
                s=self.session(650002+int(prohibited));e=s.engine
                teysa=self.add(e,'Teysa Karlov',ref='DEPARTING_TEYSA');self.closed(s,teysa)
                arsonist=self.add(e,'Goblin Arsonist',ref='DEPARTING_ARSONIST')
                if prohibited:
                    hush=self.add(e,'Hushbringer',ref='DEPARTING_HUSH');self.closed(s,hush)
                wipe=self.add(e,'Day of Judgment',zone='hand',ref='PARTICIPATION_WIPE')
                self.start(s);self.cast(s,wipe)
                for _ in range(24):
                    if s.state.pending_decision.kind!='priority' or not any(i.kind=='spell' for i in s.state.stack):break
                    result=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
                self.assertEqual('graveyard',s.state.cards[teysa.object_id].zone)
                triggers=list(s.state.pending_trigger_batches)
                count=sum(len(batch.items) for batch in triggers)+sum(i.kind=='triggered_ability' for i in s.state.stack)
                self.assertEqual(0 if prohibited else 2,count)
                if not prohibited:
                    # Each independently triggered Arsonist ability chooses a target.
                    chosen=[]
                    for _ in range(40):
                        d=s.state.pending_decision
                        if d.kind=='trigger.order':self.order_triggers(s);continue
                        if d.kind=='semantic.target':
                            result=s.act(s.pending_principals()[0],{'action_id':'choose','targets':['B' if not chosen else 'C']})
                            self.assertTrue(result.ok,result.summary);chosen.append(True);continue
                        if d.kind=='semantic.choice':
                            projected=s.packet(s.pending_principals()[0],full=True)['decision']['ctx']
                            self.assertEqual('offer_optional_effect',projected['operation'])
                            result=s.act(s.pending_principals()[0],{'action_id':'choose','choice':'apply'})
                            self.assertTrue(result.ok,result.summary);continue
                        if d.kind=='priority' and not s.state.stack:break
                        result=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
                    self.assertEqual((39,39),(s.state.players['B'].life,s.state.players['C'].life))
                self.replay(s,load=True)

    def test_original_harmonic_and_veyran_match_ability_source_and_cast_copy_event_separately(self):
        s=self.session(650004);e=s.engine
        harmonic=self.add(e,'Harmonic Prodigy',ref='PRODIGY_SOURCE');self.closed(s,harmonic)
        veyran=self.add(e,'Veyran, Voice of Duality',ref='MAGECRAFT_SOURCE');self.closed(s,veyran)
        spell=self.add(e,'Divination',zone='hand',ref='CAST_CAUSAL_SORCERY')
        copy=self.add(e,'Reverberate',zone='hand',ref='COPY_CAUSAL_SORCERY')
        self.start(s);self.cast(s,spell)
        self.cast(s,copy,targets=[next(i.ref for i in s.state.stack if i.card_object_id==spell.object_id)])
        self.assertIsNone(self.resolve(s))
        self.assertEqual(5,int(s.engine._effective_card_data(harmonic).get('power',1)))
        self.assertEqual(11,int(s.engine._effective_card_data(veyran).get('power',2)))
        self.replay(s,load=True)

    def test_actual_battlesphere_counts_live_myr_and_uses_its_departed_damage_source(self):
        from quorune.model import CombatState
        from quorune.record import authoritative_state_hash

        for source_leaves in (False, True):
            with self.subTest(source_leaves=source_leaves):
                s = self.session(650071 + int(source_leaves))
                e = s.engine
                sphere = self.add(e, "Myr Battlesphere")
                sphere.acquired_control_turn_count = -1
                self.closed(s, sphere)
                outsider = self.add(e, "Goblin Arsonist")
                source_bounce = self.add(e, "Unsummon", seat="B", zone="hand")
                traits = {"type_line":"Token Artifact Creature — Myr","power":"1","toughness":"1","colors":[]}
                refs = e.create_token("A", name="Myr Token", quantity=2, characteristics=traits)
                (enemy_ref,) = e.create_token("B", name="Myr Token", characteristics=traits)
                self.start(s)
                e.permissions.invalidate_current()
                e.state.pending_decision = None
                e.state.phase = "combat"
                e.state.step = "declare_attackers"
                e.state.phase_index = 5
                e.state.combat = CombatState()
                e._issue_attackers()
                self.checkpoint(s)
                attack = s.act("pilot:A", {"action_id":"attack","attackers":{sphere.ref:"B"}})
                self.assertTrue(attack.ok, attack.summary)
                if source_leaves:
                    self.cast(s, source_bounce, seat="B", targets=[sphere.ref])
                choice = self.resolve(s)
                self.assertEqual("semantic.choice", choice.kind)
                self.assertEqual(["pilot:A"], s.pending_principals())
                ctx = s.packet("pilot:A", full=True)["decision"]["ctx"]
                offered = {row["id"] for row in ctx["objects"]}
                self.assertEqual(set(refs), offered)
                before = authoritative_state_hash(s.state)
                for invalid in ([outsider.ref], [enemy_ref], [refs[0],refs[0]]):
                    self.assertFalse(s.act("pilot:A", {"action_id":"choose","objects":invalid}).ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
                s = self.replay(s, load=True)
                selected = s.act("pilot:A", {"action_id":"choose","objects":list(refs)})
                self.assertTrue(selected.ok, selected.summary)
                self.assertEqual(38, s.state.players["B"].life)
                self.assertTrue(all(any(card.ref==ref and card.tapped for card in s.state.cards.values()) for ref in refs))
                current = s.state.cards[sphere.object_id]
                if source_leaves:
                    self.assertEqual("hand", current.zone)
                else:
                    self.assertEqual(6, s.engine._numeric_stat(current.object_id,"power"))
                self.replay(s, load=True)

    def test_battlesphere_attack_payment_requires_complete_declared_self_attack(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.tap_attack_result import CAPABILITY
        from unittest.mock import patch

        card = self.db.lookup("Myr Battlesphere", fuzzy=False)
        build = lambda: compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        ir = build()
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertTrue(any(CAPABILITY in node.capability_dependencies for face in ir.faces for node in face.nodes))
        with patch("quorune.compiler.tap_attack_result_templates.tap_attack_result_template", return_value=None):
            self.assertTrue(build().material_residuals)

    def test_original_isshin_doubles_actual_attack_trigger_with_principal_rollback_and_replay(self):
        from quorune.model import CombatState
        from quorune.record import authoritative_state_hash
        s=self.session(650005);e=s.engine
        isshin=self.add(e,'Isshin, Two Heavens as One',ref='ATTACK_ISSHIN');self.closed(s,isshin)
        observer=self.add(e,'Generic Participation Attack Observer',ref='ATTACK_OBSERVER');self.closed(s,observer)
        observer.acquired_control_turn_count=-1
        self.start(s);e.permissions.invalidate_current();e.state.pending_decision=None
        e.state.phase='combat';e.state.step='declare_attackers';e.state.phase_index=5;e.state.combat=CombatState()
        e._issue_attackers();self.checkpoint(s);hand=len(s.state.players['A'].zones['hand'])
        payload={'action_id':'attack','attackers':{observer.ref:'B'}};before=authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:C',payload).ok);self.assertEqual(before,authoritative_state_hash(s.state))
        self.assertTrue(s.act('pilot:A',payload).ok)
        self.assertIsNone(self.resolve(s));self.assertEqual(hand+2,len(s.state.players['A'].zones['hand']))
        self.replay(s,load=True)


class ArtifactOrCreatureEntryProhibitionTests(SelectedCatalogFixture, unittest.TestCase):
    source_name = "Karn, Argent Defender"
    capability = "trigger.participation.prohibition"

    def setUp(self):
        self.use_selected_catalog()

    def test_full_entry_wording_preserves_typed_prohibition_and_near_misses(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card

        record = self.db.lookup(self.source_name, fuzzy=False)
        self.assertEqual("aecc621f-67da-41a7-9d47-05ded302ae35", record.oracle_id)
        self.assertEqual(("{2}", "Legendary Artifact Creature — Golem", "1", "3"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertEqual(["2026-08-21"] * 5, [r.published_at for r in self.db.rulings(record)])
        text = "Artifacts and creatures entering the battlefield don't cause abilities to trigger."
        self.assertEqual(text, record.oracle_text)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual(text, text[node.span.start:node.span.end])
        self.assertIn(self.capability, node.capability_dependencies)
        handler, = node.handlers
        self.assertEqual("ability.static.trigger-prohibition.v2", handler["handler_id"])
        self.assertEqual("prevent_artifact_creature_enters", ability_fragment_from_dict(handler["fragment"]).rule)
        self.assertEqual(static_trigger_multiplier_handler(text.replace(" the battlefield", ""))[1], handler)
        for old, new in (("and creatures", "and lands"), ("entering", "leaving"),
                         ("abilities", "activated abilities"), ("creatures", "creatures you control")):
            with self.subTest(new=new):
                altered = replace(record, oracle_text=text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
        self.assert_shared_capability_required(record.oracle_id, self.capability)
        game = self.session(6032600)
        source = self.add(game.engine, self.source_name)
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if self.capability in p.capability_dependencies)
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict"], bound["blockers"])

    def test_cast_prevents_own_and_foreign_observers_until_removed(self):
        import json
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(6032601)
        source = self.add(game.engine, self.source_name, zone="hand")
        warden = self.add(game.engine, "Soul Warden", seat="B")
        before = self.add(game.engine, "Elvish Visionary", zone="hand")
        removal = self.add(game.engine, "Naturalize", zone="hand")
        after = self.add(game.engine, "Cloudkin Seer", zone="hand")
        hidden = self.add(game.engine, "Sol Ring", zone="hand", seat="C", ref="private-ring")
        scenario.prepare_checkpoint(self, game, source, warden, before, removal, after,
                                    mana={"C": 6, "G": 2, "U": 1})
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "cast:" + source.ref, "pay": "auto"},
        )
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.stack)
        count = len(game.state.players["A"].zones["hand"])
        self.cast(game, "A", before)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual(count - 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(40, game.state.players["B"].life)
        game = self.replay(game, load=True)
        self.cast(game, "A", removal, [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        count = len(game.state.players["A"].zones["hand"])
        self.cast(game, "A", after)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, after))
        self.assertEqual(1, self.trigger_count(game, warden))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(count, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(41, game.state.players["B"].life)
        game = self.replay(game, load=True)
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))

    def test_artifact_entry_prohibition_preserves_exit_and_existing_stack_items(self):
        for early in (False, True):
            with self.subTest(prohibition_present_at_entry=early):
                game = self.session(6032602 + early)
                source = self.add(game.engine, self.source_name, seat="B", zone="battlefield" if early else "hand")
                self.add(game.engine, "Vedalken Orrery", seat="B")
                artifact = self.add(game.engine, "Ichor Wellspring", zone="hand")
                removal = self.add(game.engine, "Naturalize", zone="hand")
                game.state.players["B"].mana_pool["C"] = 2
                scenario.prepare_checkpoint(self, game, source, artifact, removal, mana={"C": 3, "G": 1})
                count = len(game.state.players["A"].zones["hand"])
                self.cast(game, "A", artifact)
                self.resolve_top(game)
                self.assertEqual(int(not early), self.trigger_count(game, artifact))
                if not early:
                    self.cast(game, "B", source)
                    self.resolve_top(game)
                    self.assertEqual(1, self.trigger_count(game, artifact))
                    self.resolve_top(game)
                self.assertEqual(count - int(early), len(game.state.players["A"].zones["hand"]))
                self.cast(game, "A", removal, [game.state.cards[artifact.object_id].ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
                self.assertEqual(1, self.trigger_count(game, artifact))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(count - int(early), len(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)

    def test_landfall_uses_actual_entering_types_including_land_animation(self):
        for index, (land, animated, expected) in enumerate((
                ("Forest", False, 1), ("Darksteel Citadel", False, 0), ("Forest", True, 0))):
            with self.subTest(land=land, animated=animated):
                game = self.session(6032610 + index)
                source = self.add(game.engine, self.source_name, seat="B")
                observer = self.add(game.engine, "Rampaging Baloths")
                entering = self.add(game.engine, land, zone="hand")
                if animated:
                    self.assert_closed(game, self.add(game.engine, "Nature's Revolt"))
                scenario.prepare_checkpoint(self, game, source, observer)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + entering.ref})
                live = game.state.cards[entering.object_id]
                types = game.engine._type_parts(game.engine._effective_card_data(live)["type_line"])[0]
                self.assertIn("land", types)
                self.assertEqual(animated, "creature" in types)
                self.assertEqual(land == "Darksteel Citadel", "artifact" in types)
                self.assertEqual(expected, self.trigger_count(game, observer))
                self.assertIsNone(self.resolve(game))
                tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                self.assertEqual(expected, len(tokens))
                self.replay(game, load=True)

    def test_simultaneous_entry_prevents_both_events_but_preserves_replacements(self):
        game = self.session(6032614)
        warden = self.add(game.engine, "Soul Warden", seat="C")
        artifact = self.add(game.engine, "Ichor Wellspring", zone="graveyard")
        source = self.add(game.engine, self.source_name, seat="B", zone="graveyard")
        stone = self.add(game.engine, "Worn Powerstone", zone="graveyard")
        spell = self.add(game.engine, "Open the Vaults", zone="hand")
        creature = self.add(game.engine, "Fertilid", zone="hand")
        scenario.prepare_checkpoint(self, game, source, warden, artifact, stone, spell, creature,
                                    mana={"W": 2, "G": 1, "C": 6})
        count = len(game.state.players["A"].zones["hand"])
        self.cast(game, "A", spell)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        for permanent in (source, artifact, stone):
            self.assertEqual("battlefield", game.state.cards[permanent.object_id].zone)
        self.assertTrue(game.state.cards[stone.object_id].tapped)
        self.assertEqual(40, game.state.players["C"].life)
        self.assertEqual(count - 1, len(game.state.players["A"].zones["hand"]))
        game = self.replay(game, load=True)
        self.cast(game, "A", creature)
        self.resolve_top(game)
        self.assertEqual(2, game.state.cards[creature.object_id].counters["+1/+1"])
        self.assertFalse(game.state.stack)
        self.assertEqual(40, game.state.players["C"].life)
        self.replay(game, load=True)


class PowerGatedDelneyNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "activation-public-state-cards.json": {"Giant Growth"},
            "announced-x-player-rounds-cards.json": {"Myr Sire"},
            "bound-effect-program-cards.json": {
                "Generic Bound Commander", "Generic Bound Plains", "Generic Bound Growth",
                "Forest", "Frost Lynx", "Grizzly Bears", "Murder",
            },
            "power-gated-trigger-and-blocker-cards.json": {"Delney, Streetwise Lookout"},
        }
        pieces = []
        for filename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / filename).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names, filename
            ids = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            piece = folder / filename
            piece.write_text(json.dumps(data), encoding="utf-8")
            pieces.append(piece)
        database = folder / "power-gated-delney.sqlite3"
        build_fixture_database(pieces, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Stat-bounded declarations and triggers", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_delney_compiles_independent_blocker_and_trigger_power_thresholds(self):
        from quorune.oracle_ir import compile_oracle_card
        from test_bound_effect_programs import record

        first = "Creatures you control with power 2 or less can't be blocked by creatures with power 3 or greater."
        second = "If a triggered ability of a creature you control with power 2 or less triggers, that ability triggers an additional time."
        ir = compile_oracle_card(record(first + "\n" + second, "Creature — Human Scout"),
                                 capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        block, trigger = ir.faces[0].nodes
        self.assertEqual((first, second), (block.text, trigger.text))
        self.assertIn("combat.declaration.typed_components", block.capability_dependencies)
        self.assertIn("trigger.participation.typed_source_event", trigger.capability_dependencies)
        for line in (first.replace("power 3", "mana value 3"),
                     second.replace("a creature you control", "a creature card in your graveyard")):
            outcome = compile_oracle_card(record(line, "Creature — Human Scout"), capability_registry=self.registry)
            self.assertNotEqual("exact", outcome.status)

    def test_actual_delney_uses_both_current_blocking_powers_without_unblocking(self):
        from quorune.record import authoritative_state_hash

        game = self.session(5092001)
        delney = self.add(game.engine, "Delney, Streetwise Lookout", zone="hand")
        low = self.add(game.engine, "Grizzly Bears", ref="delney-low-attacker")
        high = self.add(game.engine, "Grizzly Bears", ref="delney-high-attacker")
        big = self.add(game.engine, "Grizzly Bears", seat="B", ref="delney-big-blocker")
        small = self.add(game.engine, "Grizzly Bears", seat="B", ref="delney-small-blocker")
        growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        high.counters["+1/+1"] = 1
        big.counters["+1/+1"] = 1
        for card in (low, high):
            card.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, delney, mana={"W": 1, "C": 2})
        self.cast(game, "A", delney)
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(low, "B"), (high, "B")])
        self.until(game, lambda state: state.state.pending_decision.kind == "combat.blockers")
        self.assertFalse(game.engine._can_block(low, big)[0])
        self.assertTrue(game.engine._can_block(high, big)[0])
        self.assertTrue(game.engine._can_block(low, small)[0])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "block", "blocks": {big.ref: [low.ref]}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {
            big.ref: [high.ref], small.ref: [low.ref],
        }})
        self.cast(game, "B", growth, [small.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn(small.object_id, game.state.combat.blockers[low.object_id])
        self.until(game, lambda state: any(row.code == "combat.damage" for row in state.state.events))
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_actual_delney_uses_departure_power_at_the_trigger_occurrence(self):
        for counters, count, order_version in ((1, 2, 1), (1, 2, None), (2, 1, 1)):
            with self.subTest(counters=counters, order_version=order_version):
                game = self.session(6032000 + counters)
                game.state.config.identical_trigger_order_version = order_version
                delney = self.add(game.engine, "Delney, Streetwise Lookout")
                sire = self.add(game.engine, "Myr Sire")
                murder = self.add(game.engine, "Murder", seat="B", zone="hand")
                sire.counters["+1/+1"] = counters
                for card in (delney, sire):
                    self.assert_closed(game, card)
                self.prepare(game)
                game.state.players["B"].mana_pool.update({"B": 2, "C": 1})
                self.checkpoint(game)
                self.cast(game, "B", murder, [sire.ref])
                decision = self.resolve(game)
                if count == 2 and order_version is None:
                    self.assertEqual("trigger.order", decision.kind)
                    refs = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
                    self.assertEqual(2, len(refs))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                    decision = self.resolve(game)
                self.assertIsNone(decision)
                self.assertEqual("graveyard", game.state.cards[sire.object_id].zone)
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(count, len(tokens))
                self.assertTrue(all(card.controller == "A" for card in tokens))
                self.replay(game, load=True)

    def test_actual_delney_creates_two_ordinary_entries_with_independent_targets(self):
        game = self.session(6032010)
        delney = self.add(game.engine, "Delney, Streetwise Lookout")
        lynx = self.add(game.engine, "Frost Lynx", zone="hand")
        bears = [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"delney-target-{seat}") for seat in "BC"]
        for card in (delney, lynx):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1})
        self.cast(game, "A", lynx)
        self.resolve_top(game)
        self.until(game, lambda state: state.state.pending_decision.kind == "semantic.target")
        game = self.replay(game, load=True)
        for target in bears:
            self.target(game, "A", [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[card.object_id].tapped for card in bears))
        self.replay(game, load=True)
