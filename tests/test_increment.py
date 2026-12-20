from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""CR 702.191/603.4: actual paid mana, current size, independent instances."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.increment_model import CAPABILITY,increment_condition_holds
from quorune.rules.capabilities import CapabilityRegistry,load_default_capability_registry
from quorune.rules.increment_condition import PAID_CAST_POWER_CAPABILITY, PAID_CAST_POWER_CONTEXT, PaidCastPowerSnapshot
from quorune.rules.spell_cast_events import SpellCastEvent,SpellCastEventError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record
import test_compound_damage_recipients as controls


def cast_base():
    return dict(card_ref='CARD',object_id='OBJECT',logical_object_id='LOGICAL',controller='A',origin='hand',stack_ref='STACK',
        types=('instant',),mana_value=1,owner='A',active_player='A',caster_spell_number=1,kicked=False,has_x_cost=False,
        has_adventure=False,keywords=(),phase='precombat_main',targets=(),creature_target_controllers=())


class IncrementCompilerTests(unittest.TestCase):
    def test_paid_cast_event_is_versioned_closed_and_does_not_reinterpret_legacy_events(self):
        base=cast_base();old=SpellCastEvent(schema_version=6,**base)
        self.assertNotIn('mana_spent_total',old.to_context());self.assertEqual(old,SpellCastEvent.from_context(old.to_context()))
        for amount in (0,1,7):
            event=SpellCastEvent(schema_version=7,mana_spent_total=amount,**base)
            self.assertEqual(event,SpellCastEvent.from_context(event.to_context()))
            self.assertEqual(amount,event.to_context()['mana_spent_total'])
        for value in (None,True,-1,1.5,'4'):
            with self.assertRaises(SpellCastEventError):SpellCastEvent(schema_version=7,mana_spent_total=value,**base)
        with self.assertRaises(SpellCastEventError):SpellCastEvent(schema_version=6,mana_spent_total=4,**base)
        event=SpellCastEvent(schema_version=7,mana_spent_total=4,**base).to_context()
        with self.assertRaises(SpellCastEventError):SpellCastEvent.from_context({**event,'paid':'forged'})

    def test_runtime_paid_fact_is_required_even_when_zero_would_exceed_negative_power(self):
        from types import SimpleNamespace
        from quorune.rules.increment_condition import current_increment_condition
        source=SimpleNamespace(zone='battlefield',phased_out=False,controller='A',logical_object_id='same',object_id='object')
        host=SimpleNamespace(_effective_card_data=lambda card:{'type_line':'Creature'},
            _type_parts=lambda line:({'creature'},set()),_numeric_stat=lambda oid,stat:-1 if stat=='power' else 2)
        self.assertTrue(current_increment_condition(host,source,{'controller':'A','mana_spent_total':0}))
        for malformed in ({'controller':'A'},{'controller':'A','mana_spent_total':True}):
            with self.assertRaises(ValueError):current_increment_condition(host,source,malformed)

    def test_increment_compares_greater_than_either_current_stat_and_requires_creature_and_paid_fact(self):
        for power,toughness,spent,expected in ((2,5,3,True),(5,2,3,True),(3,3,3,False),(4,4,3,False),(-1,2,0,True)):
            self.assertEqual(expected,increment_condition_holds(is_creature=True,power=power,toughness=toughness,mana_spent=spent))
        self.assertFalse(increment_condition_holds(is_creature=False,power=0,toughness=0,mana_spent=4))
        for value in (None,True,-1,1.5):
            with self.assertRaises(ValueError):increment_condition_holds(is_creature=True,power=1,toughness=1,mana_spent=value)

    def test_printed_instances_have_independent_nodes_and_withdrawal_keeps_them_residual(self):
        registry=load_default_capability_registry();source=replace(record('Increment, increment','Creature — Wizard'),keywords=('Increment',))
        ir=compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        nodes=ir.faces[0].nodes;self.assertEqual(2,len(nodes));self.assertNotEqual(nodes[0].node_id,nodes[1].node_id)
        for node in nodes:
            self.assertEqual('spell.cast',node.event);self.assertIn(CAPABILITY,node.capability_dependencies)
            self.assertIn('intervening_condition',node.runtime_coverage)
            self.assertIn('current_ability_fragment_required',node.runtime_coverage)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(row for row in raw['capabilities'] if row['id']==CAPABILITY).update(status='blocked',blockers=['withdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=CapabilityRegistry(raw),capability_profile='commander_review').status)

    def test_keyword_preflight_coverage_requires_current_trusted_same_line_owner(self):
        from types import SimpleNamespace
        from quorune.compiler.preflight_keyword_coverage import static_lines_without_keyword_owners
        source=replace(record('Increment\nUnowned mystery ability.','Creature — Wizard'),keywords=('Increment',))
        owner=SimpleNamespace(trust_level='trusted',event='spell.cast',coverage=('increment',),
            capability_dependencies=(CAPABILITY,),provenance={'source_span':{'line':1}})
        lines=['Increment','Unowned mystery ability.']
        self.assertEqual(lines[1:],static_lines_without_keyword_owners(lines,record=source,trusted_programs=[owner]))
        for changed in ({'trust_level':'provisional'},{'capability_dependencies':()},
                {'provenance':{'source_span':{'line':2}}},{'event':'permanent.enter'}):
            bad=SimpleNamespace(**{**vars(owner),**changed})
            self.assertEqual(lines,static_lines_without_keyword_owners(lines,record=source,trusted_programs=[bad]))


class PaidCastPowerNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "cast-paid-power.sqlite3"
        fixture = ROOT / "tests/fixtures/cast-mana-spent-power-threshold-cards.json"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Paid mana and source power", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed, *, zone="battlefield"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Liberator, Urza's Battlethopter", zone=zone)
        self.assert_closed(game, source)
        return game, source

    def paid(self, game, spell, amount):
        stack, = (item for item in game.state.stack if item.card_object_id == spell.object_id)
        self.assertEqual(amount, stack.context["mana_spent_total"])

    def trigger(self, game, source):
        ability, = (item for item in game.state.stack
                    if item.kind == "triggered_ability" and item.source_object_id == source.object_id)
        self.assertEqual("spell.cast", ability.context["event"])
        self.assertFalse(ability.targets)
        return ability

    def test_liberator_uses_actual_reduced_payment_and_preserves_offturn_casting(self):
        game, source = self.position(92060401, zone="hand")
        reducer = self.add(game.engine, "Foundry Inspector")
        equal = self.add(game.engine, "Mind Stone", zone="hand")
        greater = self.add(game.engine, "Worn Powerstone", zone="hand", ref="paid-source-artifact")
        opposing = self.add(game.engine, "Worn Powerstone", seat="B", zone="hand", ref="paid-opposing-artifact")
        for card in (reducer, equal, greater):
            self.assert_closed(game, card)
        hidden = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        game.state.players["A"].mana_pool["C"] = 5
        self.prepare(game, actor="B", active="B", mana={"C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.paid(game, source, 2)
        self.resolve_top(game)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast_for(game, "B", opposing)
        self.paid(game, opposing, 3)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.cast_for(game, "A", equal)
        self.paid(game, equal, 1)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.cast_for(game, "A", greater)
        self.paid(game, greater, 2)
        item = self.trigger(game, source)
        receipt = PaidCastPowerSnapshot.from_dict(item.context[PAID_CAST_POWER_CONTEXT])
        self.assertEqual((2, 1, "A"), (receipt.paid_mana, receipt.power, receipt.caster))
        with self.assertRaisesRegex(ValueError, "malformed source or cast facts"):
            PaidCastPowerSnapshot.from_dict({**receipt.to_dict(), "paid_mana": True})
        self.assertEqual("B", game.state.active_player)
        self.assertNotIn(hidden, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        actual = game.state.cards[source.object_id]
        self.assertEqual({"+1/+1": 1}, actual.counters)
        self.assertEqual(2, game.engine._numeric_stat(actual.object_id, "power"))
        self.replay(game, load=True)

    def test_liberator_checks_only_power_at_cast_and_rechecks_after_growth(self):
        for boundary in ("cast", "resolution"):
            with self.subTest(boundary=boundary):
                game, source = self.position(92060410 + (boundary == "resolution"))
                name = "Worn Powerstone" if boundary == "cast" else "Mind Stone"
                spell = self.add(game.engine, name, zone="hand")
                growth = None
                if boundary == "cast":
                    equipment = self.add(game.engine, "Bonesplitter")
                    self.assert_closed(game, equipment)
                    attach_objects(game.state.cards, equipment, source,
                                   source_timestamp=equipment.zone_timestamp, players=game.state.players)
                    self.assertEqual((3, 2), tuple(game.engine._numeric_stat(source.object_id, stat)
                                                  for stat in ("power", "toughness")))
                else:
                    growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
                    self.assert_closed(game, growth)
                    game.state.players["B"].mana_pool["G"] = 1
                self.prepare(game, mana={"C": 3})
                self.checkpoint(game)
                self.cast_for(game, "A", spell)
                self.paid(game, spell, 3 if boundary == "cast" else 2)
                if growth is None:
                    self.assertEqual(0, self.trigger_count(game, source))
                else:
                    self.assertEqual(1, self.trigger_count(game, source))
                    self.cast_for(game, "B", growth, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
                    game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual({}, game.state.cards[source.object_id].counters)
                self.replay(game, load=True)

    def test_liberator_retains_latest_known_power_without_countering_a_returned_source(self):
        game, source = self.position(92060420)
        spell = self.add(game.engine, "Mind Stone", zone="hand")
        growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
        for card in (growth, blink):
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool.update({"G": 1, "W": 1, "C": 1})
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        original = source.logical_object_id
        self.assertEqual(1, self.trigger(game, source).context[PAID_CAST_POWER_CONTEXT]["power"])
        self.cast_for(game, "B", growth, [source.ref], reserve={"W": 1, "C": 1})
        self.resolve_top(game)
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.cast_for(game, "B", blink, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertEqual(1, game.engine._numeric_stat(current.object_id, "power"))
        pending = self.trigger(game, source)
        saved = PaidCastPowerSnapshot.from_dict(pending.context[PAID_CAST_POWER_CONTEXT])
        self.assertEqual((original, 2, 4), (saved.source.logical_object_id, saved.paid_mana, saved.power))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        self.replay(game, load=True)

    def test_paid_cast_power_requires_an_exact_condition_scope_and_immutable_payment(self):
        game, source = self.position(92060430)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if PAID_CAST_POWER_CAPABILITY in program.capability_dependencies)
        other = tuple(cap for cap in program.capability_dependencies if cap != PAID_CAST_POWER_CAPABILITY)
        closure = self.registry.closure(other, profile="commander_review").to_dict()
        for changed in (
            replace(program, capability_dependencies=other, capability_closure=closure),
            replace(program, event_condition={**program.event_condition, "value": 1}),
            replace(program, coverage=tuple(tag for tag in program.coverage if tag != "intervening_condition")),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        fixture = self.db.lookup(source.printed_name)
        altered = replace(fixture, oracle_text=fixture.oracle_text.replace("power, put", "power or toughness, put"))
        residual, = compile_oracle_card(altered, capability_registry=self.registry).material_residuals
        self.assertIn("power or toughness", residual.text)
        with patch("quorune.compiler.increment_nodes.paid_cast_power_counter_node", return_value=None):
            self.assertTrue(compile_oracle_card(fixture, capability_registry=self.registry).material_residuals)


class IncrementRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=controls.CompoundDamageRuntimeTests.session
    add=controls.CompoundDamageRuntimeTests.add
    prepare=controls.CompoundDamageRuntimeTests.prepare
    checkpoint=controls.CompoundDamageRuntimeTests.checkpoint
    cast=controls.CompoundDamageRuntimeTests.cast
    resolve=controls.CompoundDamageRuntimeTests.resolve
    replay=controls.CompoundDamageRuntimeTests.replay
    binding=controls.CompoundDamageRuntimeTests.binding
    actions=controls.CompoundDamageRuntimeTests.actions
    action=controls.CompoundDamageRuntimeTests.action
    private_replay=controls.CompoundDamageRuntimeTests.private_replay

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'increment.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/increment-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Increment witnesses',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    def test_original_professor_receives_one_counter_then_one_private_sibling_draw(self):
        session=self.session(730301);source=self.add(session.engine,'Pensive Professor')
        spell=self.add(session.engine,'Inspiration',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'U':1,'C':3});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        before=len(session.state.players['A'].zones['hand'])
        snapshot=authoritative_state_hash(session.state)
        rejected=session.act('pilot:B',{'action_id':self.action(session,spell)['id'],'targets':['A'],'pay':'auto'})
        self.assertFalse(rejected.ok);self.assertEqual(snapshot,authoritative_state_hash(session.state))
        self.cast(session,'A',spell,['A'])
        self.assertTrue(any(item.kind=='triggered_ability' for item in session.state.stack))
        cast_item=next(item for item in session.state.stack if item.kind=='spell')
        self.assertEqual(4,cast_item.context['mana_spent_total'])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.assertEqual(before-1+2+1,len(session.state.players['A'].zones['hand']))
        for viewer in 'BCD':
            packet=json.dumps(session.packet('pilot:'+viewer,full=True))
            self.assertTrue(all(session.state.cards[oid].ref not in packet for oid in session.state.players['A'].zones['hand']))
        self.private_replay(session,private)

    def test_original_professor_rechecks_current_size_after_actual_growth_response(self):
        session=self.session(730302);source=self.add(session.engine,'Pensive Professor')
        spell=self.add(session.engine,'Inspiration',zone='hand');growth=self.add(session.engine,'Giant Growth',seat='B',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool.update({'G':1})
        self.prepare(session,mana={'U':1,'C':3});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.cast(session,'A',spell,['A']);self.cast(session,'B',growth,[source.ref])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        # Professor is0/2;Growth makes3/5.4still exceeds3, so Increment
        # applies. This contrasts with raising BOTH stats above the payment.
        self.assertEqual(1,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.private_replay(session,private)

    def test_fresh_original_professor_kills_increment_condition_omission(self):
        method='test_original_professor_receives_one_counter_then_one_private_sibling_draw'
        with patch('quorune.rules.trigger_condition_values.current_increment_condition',return_value=False):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

    def test_actual_two_growth_responses_make_intervening_condition_false_at_resolution(self):
        session=self.session(730303);source=self.add(session.engine,'Pensive Professor')
        spell=self.add(session.engine,'Inspiration',zone='hand')
        growths=[self.add(session.engine,'Giant Growth',seat='B',zone='hand',ref='increment-growth-'+str(i)) for i in range(2)]
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool.update({'G':2})
        self.prepare(session,mana={'U':1,'C':3});self.checkpoint(session)
        before=len(session.state.players['A'].zones['hand'])
        self.cast(session,'A',spell,['A'])
        self.assertTrue(any(item.kind=='triggered_ability' for item in session.state.stack))
        for growth in growths:self.cast(session,'B',growth,[source.ref])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(0,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.assertEqual(before-1+2,len(session.state.players['A'].zones['hand']))
        self.private_replay(session,private)

    def test_actual_reduction_uses_three_paid_mana_not_four_mana_value(self):
        session=self.session(730304);source=self.add(session.engine,'Hungry Graffalon')
        reducer=self.add(session.engine,'Goblin Electromancer')
        spell=self.add(session.engine,'Inspiration',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'U':1,'C':2});self.checkpoint(session)
        for card in (source,reducer,spell):self.assertTrue(self.binding(session,card)['strict_capability_ready'],card.printed_name)
        self.cast(session,'A',spell,['A']);item=next(item for item in session.state.stack if item.kind=='spell')
        self.assertEqual(3,item.context['mana_spent_total'])
        self.assertFalse(any(item.kind=='triggered_ability' for item in session.state.stack))
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(0,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.private_replay(session,private)

    def test_actual_kicker_payment_uses_six_paid_mana_instead_of_three_mana_value(self):
        session=self.session(730305);source=self.add(session.engine,'Hungry Graffalon')
        spell=self.add(session.engine,'Field Research',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'U':2,'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':self.action(session,spell)['id'],'cost_option':'kicked','pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        item=next(item for item in session.state.stack if item.kind=='spell')
        self.assertEqual(6,item.context['mana_spent_total'])
        self.assertTrue(any(item.kind=='triggered_ability' for item in session.state.stack))
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.private_replay(session,private)

    def test_actual_opponent_cast_and_actual_copy_do_not_become_controller_casts(self):
        session=self.session(730306);source=self.add(session.engine,'Pensive Professor')
        enemy=self.add(session.engine,'Pensive Professor',seat='B',ref='increment-opponent-professor')
        spell=self.add(session.engine,'Inspiration',zone='hand')
        copy=self.add(session.engine,'Reverberate',seat='B',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool.update({'R':2})
        self.prepare(session,mana={'U':1,'C':3});self.checkpoint(session)
        self.cast(session,'A',spell,['A'])
        original=next(item for item in session.state.stack if item.kind=='spell')
        self.cast(session,'B',copy,[original.ref]);pending=self.resolve(session)
        if pending is not None:
            self.assertEqual('semantic.choice',pending.kind)
            accepted=session.act('pilot:B',{'action_id':'choose','targets':['B']})
            self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.cards[source.object_id].counters.get('+1/+1',0))
        # B's own2mana Reverberate qualifies against0/2 once. Its copied
        # Inspiration is not another cast and must not add a second counter.
        self.assertEqual(1,session.state.cards[enemy.object_id].counters.get('+1/+1',0))
        self.assertEqual(2,len(session.engine._current_turn_history('spell_cast')))
        self.private_replay(session,private)

    def test_source_departure_in_response_does_not_transfer_increment_to_returned_card(self):
        session=self.session(730307);source=self.add(session.engine,'Pensive Professor')
        spell=self.add(session.engine,'Inspiration',zone='hand')
        bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool.update({'U':1})
        self.prepare(session,mana={'U':1,'C':3});self.checkpoint(session)
        before=len(session.state.players['A'].zones['hand']);identity=source.logical_object_id
        self.cast(session,'A',spell,['A']);self.cast(session,'B',bounce,[source.ref])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        current=session.state.cards[source.object_id]
        self.assertEqual('hand',current.zone);self.assertNotEqual(identity,current.logical_object_id)
        self.assertEqual(0,current.counters.get('+1/+1',0))
        self.assertEqual(before-1+1+2,len(session.state.players['A'].zones['hand']))
        self.private_replay(session,private)

    def test_all_five_originals_have_complete_preflight_and_runtime_increment_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.preflight import card_semantic_status
        session=self.session(730308)
        for name in ('Cuboid Colony','Pensive Professor','Topiary Lecturer','Hungry Graffalon','Textbook Tabulator'):
            source=self.add(session.engine,name,zone='hand')
            self.assertTrue(self.binding(session,source)['strict_capability_ready'],name)
            status=card_semantic_status(self.db.lookup(name),session.engine.semantics,db=self.db,
                capability_registry=self.registry,capability_profile='commander_review')
            self.assertEqual('fully_playable',status['status'],(name,status['unresolved']))
        source=self.db.lookup('Pensive Professor')
        program=next(p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if CAPABILITY in p.capability_dependencies)
        for cap in (CAPABILITY,'counter.producer.fixed_effect','trigger.event.normalized_spell_cast'):
            dependencies=tuple(value for value in program.capability_dependencies if value!=cap)
            missing=replace(program,capability_dependencies=dependencies,
                capability_closure=self.registry.closure(dependencies,profile='commander_review').to_dict())
            bound=bind_semantic_program_runtime(missing,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])
        from quorune.rules.increment_condition import increment_runtime_dependencies
        with self.assertRaises(ValueError):
            increment_runtime_dependencies(replace(program,coverage=tuple(x for x in program.coverage if x!='current_ability_fragment_required')))
        with self.assertRaises(ValueError):
            increment_runtime_dependencies(replace(program,event_condition={'field':'increment_paid_mana_exceeds_source_size','op':'falsy'}))

    def test_independent_printed_instances_recheck_after_the_first_counter(self):
        session=self.session(730309);source=self.add(session.engine,'Generic Double Increment')
        spell=self.add(session.engine,'Reverberate',zone='hand')
        target=self.add(session.engine,'Giant Growth',seat='B',zone='hand')
        body=self.add(session.engine,'Generic Bound Body',seat='B',ref='increment-double-body')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool.update({'G':1})
        self.prepare(session,mana={'R':2});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        # B supplies an actual stack spell; A's2mana Reverberate then queues
        # both1/1 Increment instances. The first counter makes the second false.
        self.cast(session,'B',target,[body.ref]);original=next(item for item in session.state.stack if item.kind=='spell')
        self.cast(session,'A',spell,[original.ref])
        self.assertEqual('trigger.order',session.state.pending_decision.kind)
        session=self.replay(session,load=True)
        refs=[item.ref for group in session.state.pending_trigger_batches[0].groups for item in group.items]
        accepted=session.act('pilot:A',{'action_id':'order','triggers':refs})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(2,sum(item.kind=='triggered_ability' for item in session.state.stack))
        pending=self.resolve(session)
        if pending is not None:
            session=self.replay(session,load=True)
            accepted=session.act('pilot:A',{'action_id':'choose','targets':[body.ref]})
            self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.private_replay(session,private)

    def test_original_topiary_mana_uses_current_power_after_increment(self):
        session=self.session(730310);source=self.add(session.engine,'Topiary Lecturer')
        source.acquired_control_turn_count=-1
        spell=self.add(session.engine,'Inspiration',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'U':1,'C':3});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.cast(session,'A',spell,['A']);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(2,session.engine._numeric_stat(source.object_id,'power'))
        for _ in range(16):
            if session.state.priority_player=='A':break
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        action=next(row for row in self.actions(session) if row['id'].startswith('activate:'+source.ref+':'))
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(2,session.state.players['A'].mana_pool['G'])
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.private_replay(session,private)

    def test_original_tabulator_surveil_entry_stays_private_before_later_increment(self):
        session=self.session(730311);source=self.add(session.engine,'Textbook Tabulator',zone='hand')
        spell=self.add(session.engine,'Inspiration',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'U':2,'C':5});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.cast(session,'A',source);pending=self.resolve(session)
        self.assertEqual('semantic.choice',pending.kind)
        packet=session.packet('pilot:A',full=True)
        self.assertIsNotNone(packet['decision'])
        for seat in 'BCD':self.assertIsNone(session.packet('pilot:'+seat,full=True)['decision'])
        # Surveil sees the current top2; choose the same top order and no grave.
        refs=[session.state.cards[oid].ref for oid in reversed(session.state.players['A'].zones['library'][-2:])]
        for seat in 'BCD':
            view=json.dumps(session.packet('pilot:'+seat,full=True))
            for ref in refs:self.assertNotIn(ref,view)
        session=self.replay(session,load=True)
        accepted=session.act('pilot:A',{'action_id':'choose','cards':{'top':refs,'graveyard':[]}})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(self.resolve(session))
        self.cast(session,'A',spell,['A']);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.private_replay(session,private)

    def test_typed_free_cast_permission_seam_emits_zero_paid_mana_and_no_increment(self):
        from quorune.impulse_access import grant_temporary_cast_permission
        from quorune.impulse_access_model import TemporaryCastPermissionGrant,ImpulseAccessDuration
        session=self.session(730312);source=self.add(session.engine,'Pensive Professor')
        spell=self.add(session.engine,'Inspiration',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        grant_temporary_cast_permission(session.engine,card=spell,
            grant=TemporaryCastPermissionGrant(player='A',duration=ImpulseAccessDuration.END_OF_TURN,
                not_before_turn_sequence=None,without_mana_cost=True,source='existing-typed-free-payment-seam'),
            reason='Independent actual-payment contrast, not a new producer-card claim')
        self.prepare(session);self.checkpoint(session)
        action=self.action(session,spell)
        option=next(row for row in action['cost_options'] if not any(row['requirements'].values()))
        accepted=session.act('pilot:A',{'action_id':action['id'],'cost_option':option['id'],'targets':['A'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        item=next(item for item in session.state.stack if item.kind=='spell')
        self.assertEqual(0,item.context['mana_spent_total'])
        self.assertFalse(any(item.kind=='triggered_ability' for item in session.state.stack))
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(0,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.private_replay(session,private)

    def test_actual_announced_x_and_counter_replacement_keep_paid_amount_and_counter_owner(self):
        session=self.session(730313);source=self.add(session.engine,'Hungry Graffalon')
        replacement=self.add(session.engine,'Hardened Scales')
        spell=self.add(session.engine,'Earthquake',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'R':1,'C':3});self.checkpoint(session)
        for card in (source,replacement,spell):self.assertTrue(self.binding(session,card)['strict_capability_ready'],card.printed_name)
        accepted=session.act('pilot:A',{'action_id':self.action(session,spell)['id'],'x':3,'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        item=next(item for item in session.state.stack if item.kind=='spell')
        self.assertEqual(4,item.context['mana_spent_total'])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(2,session.state.cards[source.object_id].counters.get('+1/+1',0))
        self.assertEqual(3,session.state.cards[source.object_id].marked_damage)
        self.assertEqual([37]*4,[session.state.players[s].life for s in 'ABCD'])
        self.private_replay(session,private)

    def test_actual_humble_removes_future_increment_without_erasing_pending_trigger(self):
        for pending in (False,True):
            session=self.session(730314+int(pending));source=self.add(session.engine,'Pensive Professor')
            humility=self.add(session.engine,'Humble',seat='B',zone='hand')
            spell=self.add(session.engine,'Inspiration',zone='hand')
            private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
            session.state.players['B'].mana_pool.update({'W':2,'C':2})
            self.prepare(session,mana={'W':2,'U':1,'C':5});self.checkpoint(session)
            self.assertTrue(self.binding(session,humility)['strict_capability_ready'])
            if pending:self.cast(session,'A',spell,['A'])
            self.cast(session,'B',humility,[source.ref])
            session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
            self.assertEqual([],session.engine._effective_card_data(session.state.cards[source.object_id])['ability_fragments'])
            if not pending:
                self.cast(session,'A',spell,['A'])
                self.assertFalse(any(item.kind=='triggered_ability' for item in session.state.stack))
                self.assertIsNone(self.resolve(session))
            self.assertEqual(int(pending),session.state.cards[source.object_id].counters.get('+1/+1',0))
            self.private_replay(session,private)

    def test_fresh_original_humble_kills_current_ability_omission(self):
        method='test_actual_humble_removes_future_increment_without_erasing_pending_trigger'
        with patch('quorune.trigger_discovery.program_has_current_ability_fragments',return_value=True):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
