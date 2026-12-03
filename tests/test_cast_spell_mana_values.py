"""Cast spell mana value includes X and survives payment changes and departure."""

from common import fixture_card_named

from copy import deepcopy
from dataclasses import replace
import json,math,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from test_qualified_zone_event_queries import query_record
import test_event_player_fixed_damage as native
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.scalar_effect_amount_model import ScalarEffectAmountSpec,ScalarAmountOrigin
from quorune.scalar_effect_amounts import resolve_scalar_effect_amount
from quorune.cast_event_amounts import CAST_MANA_VALUE_CAPABILITY as CAPABILITY,committed_cast_mana_value_facts
from quorune.query_effect_amount_model import PublicQueryAmountError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


def cast_amount(**changes):
    return ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_MANA_VALUE,characteristic='mana_value',schema_version=8,**changes)


def cast_item(**changes):
    context={'event':'spell.cast','schema_version':7,'logical_object_id':'original-spell@1','stack':'S1','player':'B','mana_value':4.0,'mana_spent_total':3}
    context.update(changes)
    return SimpleNamespace(controller='A',context=context)


class CastSpellManaValueCompilerTests(unittest.TestCase):
    def test_new_scalar_schema_round_trips_and_legacy_schema_is_unchanged(self):
        spec=cast_amount();self.assertEqual(spec,ScalarEffectAmountSpec.from_dict(spec.to_dict()))
        old=ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE,characteristic='power')
        self.assertEqual({'kind':'scalar_effect_amount','schema_version':1,'origin':'source_characteristic','characteristic':'power','history_fact':None,'coefficient':1,'binding_id':None},old.to_dict())
        for change in ({'schema_version':True},{'schema_version':1},{'characteristic':'power'},{'history_fact':'spells_cast'},{'extra':1}):
            with self.assertRaises(ValueError):ScalarEffectAmountSpec.from_dict({**spec.to_dict(),**change})

    def test_reader_uses_committed_spell_value_not_actual_spend_or_a_current_object(self):
        host=SimpleNamespace(state=SimpleNamespace(cards={}))
        self.assertEqual(4,resolve_scalar_effect_amount(host,cast_amount().to_dict(),cast_item()))
        self.assertEqual(8,resolve_scalar_effect_amount(host,cast_amount(coefficient=2).to_dict(),cast_item()))
        self.assertEqual(0,resolve_scalar_effect_amount(host,cast_amount().to_dict(),cast_item(mana_value=0.0)))
        item=cast_item();raw=dict(item.context);raw.pop('event');item.context={'event':'spell.cast','event_context':raw}
        self.assertEqual(4,resolve_scalar_effect_amount(host,cast_amount().to_dict(),item))

    def test_missing_bad_and_non_cast_facts_are_unavailable_without_creating_a_cache(self):
        for changes in ({'event':'spell.cast_or_copy'},{'schema_version':2},{'schema_version':True},
                {'logical_object_id':None},{'player':''},{'stack':None},{'mana_value':None},{'mana_value':True},
                {'mana_value':-1},{'mana_value':1.5},{'mana_value':math.nan},{'mana_value':math.inf}):
            item=cast_item(**changes);before=deepcopy(item.context)
            with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(None,cast_amount(binding_id='value').to_dict(),item)
            self.assertEqual(before,item.context)

    def test_declared_cast_scalar_cache_is_bound_to_the_cast_identity_and_value(self):
        item=cast_item();spec=cast_amount(binding_id='declared-x').to_dict()
        self.assertEqual(4,resolve_scalar_effect_amount(None,spec,item));self.assertEqual(4,resolve_scalar_effect_amount(None,spec,item))
        item.context['mana_value']=1
        with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(None,spec,item)
        item.context['mana_value']=4;item.context['logical_object_id']='returned-card@2'
        with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(None,spec,item)

    def test_using_actual_spend_or_current_graveyard_value_mutants_are_killed(self):
        import quorune.cast_event_amounts as owner
        item=cast_item()
        def witness():self.assertEqual(4,resolve_scalar_effect_amount(None,cast_amount().to_dict(),item))
        witness();original=owner.committed_cast_mana_value_facts
        for wrong in (3,1):
            with patch.object(owner,'committed_cast_mana_value_facts',return_value={**original(item),'mana_value':wrong}),self.assertRaises(AssertionError):witness()

    def test_cast_values_compose_with_independent_result_and_player_owners(self):
        registry=load_default_capability_registry()
        counter_body="put a number of +1/+1 counters equal to that spell's mana value on up to one target creature."
        bodies=("draw cards equal to that spell's mana value.","that player loses life equal to that spell's mana value.",
            "this enchantment deals damage equal to that spell's mana value to that player.",
            "this enchantment deals damage equal to that spell's mana value to target opponent.", counter_body)
        for body in bodies:
            record=replace(query_record('Whenever an opponent casts a spell, '+body),type_line='Enchantment')
            ir=compile_oracle_card(record,capability_registry=registry)
            self.assertEqual('exact',ir.status,(body,ir.material_residuals));self.assertIn(CAPABILITY,ir.faces[0].nodes[0].capability_dependencies)
        for text in ("Whenever you cast or copy an instant or sorcery spell, draw cards equal to that spell's mana value.",
                "Whenever you gain life, " + counter_body,
                "Counter target spell. Draw cards equal to that spell's mana value.",
                "Whenever you cast a spell, draw cards equal to that spell's power."):
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=registry).status)

    def test_verified_cast_value_withdrawal_preserves_existing_source_scalar(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index,discover_tests
        text="Whenever you cast a spell, draw cards equal to that spell's mana value."
        self.assertEqual('exact',compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry()).status)
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'));next(r for r in raw['capabilities'] if r['id']==CAPABILITY).update(status='blocked',blockers=['committed cast value withdrawn'])
        registry=CapabilityRegistry(raw);index=build_index(registry_value=raw,declaration_source=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json'),discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
        self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=registry).status)
        self.assertEqual('exact',compile_oracle_card(query_record('When this creature dies, draw cards equal to its power.'),capability_registry=registry).status)


class CastSpellManaValueNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=native.EventPlayerFixedDamageNativeTests.session
    add=native.EventPlayerFixedDamageNativeTests.add
    prepare=native.EventPlayerFixedDamageNativeTests.prepare
    cast=native.EventPlayerFixedDamageNativeTests.cast
    cast_for=native.EventPlayerFixedDamageNativeTests.cast_for
    action=native.EventPlayerFixedDamageNativeTests.action
    priority=native.EventPlayerFixedDamageNativeTests.priority
    checkpoint=native.EventPlayerFixedDamageNativeTests.checkpoint
    resolve=native.EventPlayerFixedDamageNativeTests.resolve
    replay=native.EventPlayerFixedDamageNativeTests.replay
    assert_closed=native.EventPlayerFixedDamageNativeTests.assert_closed
    until=native.EventPlayerFixedDamageNativeTests.until

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'cast-spell-values.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/cast-spell-mana-value-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Cast spell values',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Isamaru, Hound of Konda'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    def cast_x(self,session,seat,card,x,targets,*,reserve=None):
        self.priority(session,seat);offered=self.action(session,seat,session.state.cards[card.object_id])
        command={'action_id':offered['id'],'x':x,'targets':targets,'pay':'auto','reserve':reserve or {}}
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:'+seat,command);self.assertTrue(result.ok,result.summary)

    def test_runtime_cast_value_dependency_is_inferred_without_capability_or_marker(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(603636001);source=self.add(session.engine,'The Frightful Four');checked=0
        for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
            if CAPABILITY not in program.capability_dependencies:continue
            checked+=1;deps=tuple(c for c in program.capability_dependencies if c!=CAPABILITY)
            changed=replace(program,capability_dependencies=deps,coverage=tuple(c for c in program.coverage if c!='cast-spell-mana-value-amount'),
                capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY,result['blockers'])
        self.assertGreater(checked,0)

    def test_actual_frightful_counts_chosen_x_after_reduction_and_countering(self):
        session=self.session(603636010);source=self.add(session.engine,'The Frightful Four',zone='hand');spell=self.add(session.engine,'Blaze',seat='B',zone='hand')
        self.add(session.engine,'Ruby Medallion',seat='B');self.add(session.engine,'Vedalken Orrery',seat='B');counter=self.add(session.engine,'Counterspell',zone='hand')
        private=session.state.cards[session.state.players['D'].zones['hand'][0]].ref
        self.assert_closed(session,source);self.assert_closed(session,spell)
        self.prepare(session,mana={'C':3,'B':1,'U':2});session.state.players['B'].mana_pool.update({'C':2,'R':1});self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'U':2});self.assertIsNone(self.resolve(session));life={s:session.state.players[s].life for s in 'ABCD'}
        self.cast_x(session,'B',spell,3,['C'])
        original=next(i for i in session.state.stack if i.card_object_id==spell.object_id);self.assertEqual(3,original.context['mana_spent_total'])
        triggered=next(i for i in session.state.stack if i.source_object_id==source.object_id);self.assertEqual(4.0,triggered.context['mana_value'])
        self.cast(session,'A',counter,[original.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[spell.object_id].zone);self.assertEqual(1.0,session.engine._effective_card_data(session.state.cards[spell.object_id])['mana_value'])
        self.assertEqual(life['B']-4,session.state.players['B'].life)
        for seat in 'ACD':self.assertEqual(life[seat],session.state.players[seat].life)
        for seat in 'ABC':self.assertNotIn(private,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_zero_value_cast_is_known_zero_and_consumes_first_noncreature(self):
        session=self.session(603636020);source=self.add(session.engine,'The Frightful Four',zone='hand');zero=self.add(session.engine,'Darksteel Relic',seat='B',zone='hand')
        later=self.add(session.engine,'Short Sword',seat='B',zone='hand');self.add(session.engine,'Vedalken Orrery',seat='B')
        self.assert_closed(session,source);self.assert_closed(session,zero);self.prepare(session,mana={'C':3,'B':1});session.state.players['B'].mana_pool['C']=1;self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session));life=session.state.players['B'].life
        self.cast_for(session,'B',zero,reserve={'C':1});self.assertTrue(any(i.source_object_id==source.object_id for i in session.state.stack))
        self.assertIsNone(self.resolve(session));self.assertEqual(life,session.state.players['B'].life)
        self.cast(session,'B',later);self.assertFalse(any(i.source_object_id==source.object_id for i in session.state.stack));self.assertIsNone(self.resolve(session))
        self.assertEqual(life,session.state.players['B'].life);self.replay(session,load=True)

    def test_actual_cyclops_declared_amount_uses_countered_cast_value_for_source_buff(self):
        session=self.session(603636030);source=self.add(session.engine,'Erratic Cyclops',zone='hand');spell=self.add(session.engine,'Blaze',zone='hand')
        self.add(session.engine,'Ruby Medallion');counter=self.add(session.engine,'Counterspell',seat='B',zone='hand')
        self.assert_closed(session,source);self.prepare(session,mana={'C':4,'R':2});session.state.players['B'].mana_pool['U']=2;self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'C':2,'R':1});self.assertIsNone(self.resolve(session));self.assertEqual(0,session.engine._numeric_stat(source.object_id,'power'))
        self.cast_x(session,'A',spell,3,['C']);original=next(i for i in session.state.stack if i.card_object_id==spell.object_id)
        self.cast(session,'B',counter,[original.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(4,session.engine._numeric_stat(source.object_id,'power'));self.assertEqual('graveyard',session.state.cards[spell.object_id].zone);self.replay(session,load=True)

    def test_actual_keeper_uses_referenced_graveyard_cast_and_preserves_target_choice(self):
        session=self.session(603636040);source=self.add(session.engine,'Keeper of Secrets',zone='hand');spell=self.add(session.engine,'Squee, the Immortal',zone='graveyard')
        private=session.state.cards[session.state.players['D'].zones['hand'][0]].ref
        self.assert_closed(session,source);self.assert_closed(session,spell);self.prepare(session,mana={'C':6,'R':3});self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'C':1,'R':2});self.assertIsNone(self.resolve(session));life=session.state.players['B'].life
        self.cast(session,'A',spell);self.assertIsNotNone(session.state.pending_decision);self.assertNotEqual('priority',session.state.pending_decision.kind)
        before=authoritative_state_hash(session.state);self.assertFalse(session.act('pilot:A',{'action_id':'choose','targets':['A']}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',{'action_id':'choose','targets':['B']});self.assertTrue(result.ok,result.summary)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session));self.assertEqual(life-3,session.state.players['B'].life)
        self.assertEqual('battlefield',session.state.cards[spell.object_id].zone)
        for seat in 'ABC':self.assertNotIn(private,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_background_grant_reads_cast_value_and_keeps_commander_damage_source(self):
        session=self.session(603636050);background=self.add(session.engine,'Passionate Archaeologist',zone='hand')
        commander=next(session.state.cards[oid] for oid in session.state.players['A'].zones['command'])
        aura=self.add(session.engine,'Lifelink',zone='hand');spell=self.add(session.engine,'Squee, the Immortal',zone='exile')
        destroy=self.add(session.engine,'Disenchant',seat='B',zone='hand');private=session.state.cards[session.state.players['D'].zones['hand'][0]].ref
        for card in (background,aura,spell):self.assert_closed(session,card)
        self.prepare(session,mana={'C':2,'R':3,'W':2});session.state.players['B'].mana_pool.update({'C':1,'W':1});self.checkpoint(session)
        self.cast_for(session,'A',commander,reserve={'C':2,'R':3,'W':1});self.assertIsNone(self.resolve(session))
        self.cast_for(session,'A',background,reserve={'C':1,'R':2,'W':1});self.assertIsNone(self.resolve(session))
        self.cast_for(session,'A',aura,[commander.ref],reserve={'C':1,'R':2});self.assertIsNone(self.resolve(session))
        self.assertIn('lifelink',session.engine._combat_keywords(session.state.cards[commander.object_id]))
        life={seat:session.state.players[seat].life for seat in 'ABCD'}
        self.cast(session,'A',spell);self.assertIsNotNone(session.state.pending_decision);self.assertNotEqual('priority',session.state.pending_decision.kind)
        session=self.replay(session,load=True)
        result=session.act('pilot:A',{'action_id':'choose','targets':['B']});self.assertTrue(result.ok,result.summary)
        self.cast(session,'B',destroy,[background.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[background.object_id].zone)
        self.assertEqual(life['B']-3,session.state.players['B'].life);self.assertEqual(life['A']+3,session.state.players['A'].life)
        for seat in 'CD':self.assertEqual(life[seat],session.state.players[seat].life)
        for seat in 'ABC':self.assertNotIn(private,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)


_ORDINAL_HIT_PROFILE = "commander_review"
_ORDINAL_HIT_SEATS = ["A", "B", "C"]
_ORDINAL_HIT_SOURCE = "Copperwatch Orator"
_ORDINAL_HIT_POSITIVE = "Verdant Count"
_ORDINAL_HIT_LATER = "Tandem Drizzle"
_ORDINAL_HIT_ZERO = "Lake Shimmer"
_ORDINAL_HIT_BODY = (
    "Whenever a player casts their first spell each turn, choose a target player other than the caster. "
    "This creature deals damage equal to the mana value of that spell to the selected player."
)


def _ordinal_hit_database(folder):
    from quorune.carddb import CardDatabase
    from scripts.build_test_database import build_fixture_database

    specs = [
        (_ORDINAL_HIT_SOURCE, "Creature — Artificer", "{2}", 2, _ORDINAL_HIT_BODY, {"power":"2","toughness":"3"}),
        (_ORDINAL_HIT_POSITIVE, "Sorcery", "{2}{G}", 3, "You gain 1 life.", {}),
        (_ORDINAL_HIT_LATER, "Sorcery", "{1}", 1, "You gain 2 life.", {}),
        (_ORDINAL_HIT_ZERO, "Sorcery", "{0}", 0, "You gain 1 life.", {}),
    ]
    source = folder / "original-first-cast.json"
    source.write_text(json.dumps({"schema_version":1,"rulings":[],"cards":[
        {"oracle_id":f"67b4c52c-c604-4e16-a5fa-6ea933cfee{n:02}", "name":name, "type_line":types,
         "mana_cost":mana, "cmc":mv, "oracle_text":text, "layout":"normal",
         "legalities":{"commander":"legal"}, **extra}
        for n,(name,types,mana,mv,text,extra) in enumerate(specs,1)]
    }),encoding="utf-8")
    dbfile=folder/"original-first-cast.sqlite3"
    build_fixture_database(source,dbfile)
    return CardDatabase(dbfile)


def _ordinal_hit_session(db,registry,first,case):
    from quorune.card_programs.adapters import compile_card_program
    from quorune.card_programs.binding import bind_card_program_runtime
    from quorune.compiler.program_generation import register_generated_programs
    from quorune.engine import CommanderEngine
    from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
    from quorune.oracle_ir import compile_oracle_card
    from quorune.record import checkpoint_envelope
    from quorune.semantics import SemanticRegistry
    from quorune.session import CommanderSession, _state_projector

    record=fixture_card_named(db, _ORDINAL_HIT_SOURCE)
    ir=compile_oracle_card(record,capability_registry=registry,capability_profile=_ORDINAL_HIT_PROFILE)
    assert ir.status=="exact",[(r.kind,r.reason,r.blockers) for r in ir.material_residuals]
    program=compile_card_program(db,record,capability_registry=registry,capability_profile=_ORDINAL_HIT_PROFILE,trust_level="trusted")
    bound=bind_card_program_runtime(program,capability_registry=registry,profile=_ORDINAL_HIT_PROFILE)
    assert bound["strict_capability_ready"],bound["blockers"]
    semantics=SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(db,semantics,tuple(db.iter_cards()),trust_level="provisional",
        capability_registry=registry,capability_profile=_ORDINAL_HIT_PROFILE,promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
    state=GameState(game_id="copperwatch-"+case,config=GameConfig(auto_draw=False,auto_pass_empty_priority=False),
        players={seat:PlayerState(seat,seat) for seat in _ORDINAL_HIT_SEATS},cards={},deck_names={},commander_oracle_ids={},
        turn_order=_ORDINAL_HIT_SEATS,turn_sequence=4,last_normal_turn_player="B",active_player="B",
        current_turn=TurnEntry("copperwatch-four","B",False),started=True,phase="precombat_main",step="main")
    engine=CommanderEngine(db,state,semantics)

    fixture_cards = {record.name: record for record in db.iter_cards()}

    def seed(name,ref,owner,zone):
        row=fixture_cards[name]
        card=CardInstance(object_id=ref+":object",ref=ref,oracle_id=row.oracle_id,printed_name=row.name,
            owner=owner,controller=owner,zone=zone,zone_timestamp=engine._next_zone_timestamp(),
            acquired_control_turn_count=-1,known_to=_ORDINAL_HIT_SEATS if zone=="battlefield" else [owner],
            revealed_to=_ORDINAL_HIT_SEATS if zone=="battlefield" else [])
        state.cards[card.object_id]=card
        state.players[owner].zones[zone].append(card.object_id)
        return card

    watcher=seed(_ORDINAL_HIT_SOURCE,"copperwatch-origin","A","battlefield")
    first=seed(first,"copperwatch-first","B","hand")
    second=seed(_ORDINAL_HIT_LATER,"copperwatch-second","B","hand")
    state.players["B"].mana_pool.update({"C":2,"G":2})
    engine._grant_priority("B")
    engine.pump()
    return CommanderSession(db,engine,_state_projector(db,engine),initial_checkpoint=checkpoint_envelope(state)),watcher,first,second


def _ordinal_hit_act(session,actor,command):
    result=session.act("pilot:"+actor,command)
    assert result.ok,(actor,command,result.summary)


def _ordinal_hit_deny(session,actor,command):
    from quorune.record import authoritative_state_hash

    initial=authoritative_state_hash(session.state)
    assert not session.act("pilot:"+actor,command).ok
    assert initial==authoritative_state_hash(session.state)


def _ordinal_hit_cast(session,card):
    actions=session.packet("pilot:B",full=True)["decision"]["ctx"]["legal"]["actions"]
    action,=(row["id"] for row in actions if row.get("card")==card.ref)
    _ordinal_hit_act(session,"B",{"action_id":action,"pay":"auto"})


def _ordinal_hit_settle(session):
    for _ in range(20):
        if not session.state.stack:return
        pending=session.state.pending_decision
        assert pending.kind=="priority",pending.kind
        principal,=session.pending_principals()
        _ordinal_hit_act(session,principal.removeprefix("pilot:"),{"action_id":"pass"})
    raise AssertionError("Original stack did not resolve")


def _ordinal_hit_run(folder,db,registry,first,selected,case):
    from dataclasses import replace

    from quorune.record import authoritative_state_hash, replay_record
    from quorune.rules.first_cast_other_player_damage import bind_first_cast_damage

    session,source,spell,second=_ordinal_hit_session(db,registry,first,case)
    life={seat:session.state.players[seat].life for seat in _ORDINAL_HIT_SEATS}
    _ordinal_hit_cast(session,spell)
    offered=session.state.pending_decision
    assert offered.kind=="semantic.target" and offered.actors==["A"],(offered.kind,offered.actors)
    schema=session.packet("pilot:A",full=True)["decision"]["ctx"]["target_schema"]
    assert schema["exclude_player_seat"]=="B",schema
    assert session.packet("pilot:B",full=True)["decision"] is None
    assert session.packet("pilot:C",full=True)["decision"] is None
    _ordinal_hit_deny(session,"A",{"action_id":"choose","targets":["B"]})
    _ordinal_hit_deny(session,"B",{"action_id":"choose","targets":[selected]})
    _ordinal_hit_deny(session,"C",{"action_id":"choose","targets":[selected]})
    _ordinal_hit_act(session,"A",{"action_id":"choose","targets":[selected]})
    trigger,=(item for item in session.state.stack if item.kind=="triggered_ability")
    assert trigger.controller=="A" and trigger.source_object_id==source.object_id and trigger.targets==[selected]
    assert trigger.context["controller"]=="B" and trigger.context["caster_spell_number"]==1
    marked=session.engine.semantics.get(trigger.semantic_key).effects[0]
    for forged in (
        replace(trigger,targets=["B"]),
        replace(trigger,context={**trigger.context,"caster_spell_number":True}),
        replace(trigger,context={**trigger.context,"controller":"C"}),
    ):
        try:
            bind_first_cast_damage(session.engine,forged,marked)
        except ValueError:
            pass
        else:
            raise AssertionError("Forged caster or target survived the scoped binder")
    _ordinal_hit_settle(session)
    expected=0 if first==_ORDINAL_HIT_ZERO else 3
    assert session.state.players[selected].life==life[selected]-expected
    assert session.state.players["B"].life==life["B"]+1
    unselected, = {"A", "C"} - {selected}
    assert session.state.players[unselected].life == life[unselected]
    damage_events=[event for event in session.state.events if event.code in ("life.damage","damage","damage.deal")]
    if expected==0:
        assert not damage_events
    _ordinal_hit_cast(session,second)
    assert not any(item.kind=="triggered_ability" for item in session.state.stack)
    _ordinal_hit_settle(session)
    assert session.state.players["B"].life==life["B"]+3
    tape=folder/("record-"+case)
    session.save(tape,include_review=False)
    replay=replay_record(tape,db,verify=True)
    assert replay["ok"] and replay["final_state_hash"]==authoritative_state_hash(session.state),replay
    return {"case":case,"chosen":selected,"committed_caster":"B","damage":expected,"nonfirst_suppressed":True,"replay":replay}


class OriginalFirstCastOtherPlayerDamageTests(unittest.TestCase):
    def test_original_first_cast_excludes_caster_and_allows_trigger_controller_with_replay(self):
        from tempfile import TemporaryDirectory
        from quorune.rules.capabilities import load_default_capability_registry

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            with _ordinal_hit_database(folder) as db:
                result = _ordinal_hit_run(folder, db, load_default_capability_registry(),
                                          _ORDINAL_HIT_POSITIVE, "A", "source-controller-is-legal")
        self.assertEqual(3, result["damage"])
        self.assertTrue(result["replay"]["ok"])

    def test_original_zero_cast_nested_wrong_scope_and_nonfirst_cast_stay_closed(self):
        from tempfile import TemporaryDirectory

        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.first_cast_other_player_damage import (
            first_cast_damage_program_dependencies, target_schema,
        )
        from quorune.semantics import SemanticProgram

        conventional = {key: value for key, value in target_schema().items() if key != "exclude_player_seat"}
        effect = {"op": "damage", "source": "$source", "target": "$target.0", "amount": 2}
        independent = SemanticProgram(key="original-group-order-control", label="Original group control",
                                      target_schema={"groups": [conventional]}, effects=[effect])
        misplaced = SemanticProgram(key="original-group-order-denial", label="Original group denial",
                                     target_schema={"groups": [target_schema()]}, effects=[effect])
        self.assertEqual((), first_cast_damage_program_dependencies(independent))
        with self.assertRaises(ValueError):
            first_cast_damage_program_dependencies(misplaced)

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            with _ordinal_hit_database(folder) as db:
                result = _ordinal_hit_run(folder, db, load_default_capability_registry(),
                                          _ORDINAL_HIT_ZERO, "C", "zero-mana-first")
        self.assertEqual(0, result["damage"])
        self.assertTrue(result["nonfirst_suppressed"])
        self.assertTrue(result["replay"]["ok"])
