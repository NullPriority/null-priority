from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""CR 107.14/602.2: exact fixed energy costs use the activation payer."""

import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.abilities import ActivatedAbility
from quorune.carddb import CardDatabase
from quorune.compiler.activated_ability_catalog import compile_activated_ability_catalog
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record
import test_bound_effect_programs as actions
import test_fixed_tap_payments as tap_actions
import test_self_public_zone_casting as zone_actions


class EnergyActivationCompilerTests(unittest.TestCase):
    def test_withdrawn_energy_activation_capability_prevents_exact_promotion(self):
        from quorune.rules.capabilities import CapabilityRegistry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(cap for cap in raw['capabilities'] if cap['id']=='activation.energy.fixed_payment').update(
            status='blocked',blockers=['withdrawn'])
        ir=compile_oracle_card(record('Pay {E}: Draw a card.','Artifact'),
            capability_registry=CapabilityRegistry(raw),capability_profile='commander_review')
        self.assertNotEqual('exact',ir.status)

    def test_complete_energy_clauses_keep_exact_symbol_or_word_amount_and_cost_ownership(self):
        registry=load_default_capability_registry()
        for cost,amount,tap in (
                ('{T}, Pay {E}',1,True),('Pay {E}{E}',2,False),
                ('{2}{U}, {T}, Pay {E}{E}{E}',3,True),
                ('Pay {E} {E} {E} {E} {E}',5,False),
                ('Pay {E}, Pay {E}{E}',3,False),
                ('{T}, Pay eight {E}',8,True),('Pay ten {E}',10,False)):
            with self.subTest(cost=cost):
                card=record(cost+': Draw a card.','Artifact')
                ir=compile_oracle_card(card,capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                node=ir.faces[0].nodes[0]
                self.assertEqual((amount,tap),(node.cost['energy_payment'],node.cost['tap_source']))
                self.assertEqual([],node.cost['complex_symbols']);self.assertEqual([],node.cost['uncompiled_costs'])
                self.assertIn('activation.energy.fixed_payment',node.capability_dependencies)
                ability=compile_activated_ability_catalog(card)['front'][0]
                self.assertEqual(amount,ability.energy_payment)
                self.assertEqual(ability,ActivatedAbility.from_dict(json.loads(json.dumps(ability.to_dict()))))

    def test_open_mixed_or_stray_energy_symbols_cannot_be_erased_by_a_valid_clause(self):
        registry=load_default_capability_registry()
        for cost in ('Pay {E}{R}','Pay two {E}{E}','Pay X {E}','Pay {E/P}',
                'Pay {E}, {E}','{E}, Pay one {E}','Pay {E} for each creature you control',
                'Pay {E} or {E}{E}','Pay {E}, Pay two {E}{E}'):
            with self.subTest(cost=cost):
                ir=compile_oracle_card(record(cost+': Draw a card.','Artifact'),
                    capability_registry=registry,capability_profile='commander_review')
                self.assertNotEqual('exact',ir.status)
                ability=compile_activated_ability_catalog(record(cost+': Draw a card.','Artifact'))['front'][0]
                self.assertFalse(ability.compiled_cost)

    def test_existing_counted_word_energy_payload_and_ordinary_mana_cost_round_trip(self):
        for text,amount in (('Pay eight {E}: Draw a card.',8),('{2}{U}, {T}: Draw a card.',0)):
            ability=compile_activated_ability_catalog(record(text,'Artifact'))['front'][0]
            self.assertEqual(amount,ability.energy_payment)
            self.assertTrue(ability.compiled_cost)
            payload=json.loads(json.dumps(ability.to_dict()))
            self.assertEqual(payload,ActivatedAbility.from_dict(payload).to_dict())

    def test_energy_x_reanimation_descriptor_rejects_combined_modes_and_open_targets(self):
        from dataclasses import replace

        from quorune.semantics import SemanticProgram

        from quorune.rules.announced_energy_reanimation import CAPABILITY, COST_TEXT, EFFECT_TEXT
        from quorune.card_programs.binding import _semantic_program_requirements
        from quorune.compiler.activated_costs import activated_ability_cost

        material = record(COST_TEXT + ": " + EFFECT_TEXT + " Activate only as a sorcery.", "Enchantment")
        ir = compile_oracle_card(material, capability_registry=load_default_capability_registry(),
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(CAPABILITY, node.capability_dependencies)
        ability, = compile_activated_ability_catalog(material)["front"]
        encoded = ability.to_dict()
        self.assertTrue(ability.choices[0].another)
        self.assertEqual(1, ability.choices[0].count)
        self.assertEqual(ability, ActivatedAbility.from_dict(json.loads(json.dumps(encoded))))
        raw_target = dict(encoded["target_schema"])
        for changes in (
            {"announced_x_symbols": 1}, {"loyalty_x": True}, {"energy_payment": 1},
            {"sorcery_speed": False}, {"choices": [{**encoded["choices"][0], "count_parameter": "x"}]},
            {"target_schema": {**raw_target, "owner_relation": "any"}},
            {"announced_energy_reanimation": 1},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ActivatedAbility.from_dict({**encoded, **changes})
        program = SemanticProgram(
            key=f"{material.oracle_id}:{ability.ability_id}",
            label=material.name,
            oracle_id=material.oracle_id,
            ability_id=ability.ability_id,
            active_zone="battlefield",
            event="activate",
            cost_schema=activated_ability_cost(ability),
            target_schema=encoded["target_schema"],
        )
        required, blockers = _semantic_program_requirements(replace(program, target_schema=None))
        self.assertIn(CAPABILITY, required)
        self.assertTrue(any(value.startswith("runtime_announced_energy_reanimation:invalid:") for value in blockers))


class EnergyActivationRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=actions.BoundEffectProgramRuntimeTests.session
    add=actions.BoundEffectProgramRuntimeTests.add
    checkpoint=actions.BoundEffectProgramRuntimeTests.checkpoint
    resolve=actions.BoundEffectProgramRuntimeTests.resolve
    replay=actions.BoundEffectProgramRuntimeTests.replay
    prepare=zone_actions.SelfPublicZoneRuntimeTests.prepare
    cast=zone_actions.SelfPublicZoneRuntimeTests.cast
    assert_closed=zone_actions.SelfPublicZoneRuntimeTests.assert_closed
    advance_to=tap_actions.FixedTapPaymentRuntimeTests.advance_to

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name).resolve()/'energy-activation-costs.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/fixed-tap-payment-cards.json',
            ROOT/'tests/fixtures/event-player-subject-cards.json',
            ROOT/'tests/fixtures/energy-activation-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Energy activation witness',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    def energy_action(self,session,source,amount,*,actor='A',required=True):
        rows=session.packet('pilot:'+actor,full=True)['decision']['ctx']['legal']['actions']
        action=next((r for r in rows if r['id'].startswith('activate:'+source.ref+':')
            and r['cost_summary'].get('energy',0)==amount),None)
        if required:self.assertIsNotNone(action,f'Missing supported energy-{amount} activation for {source.printed_name}')
        return action

    def activate(self,session,action,targets=(),*,actor='A'):
        result=session.act('pilot:'+actor,{'action_id':action['id'],'targets':list(targets),'pay':'auto'})
        self.assertTrue(result.ok,result.summary)

    def reject_activation(self,session,action_id,targets=(),*,actor='A'):
        before=authoritative_state_hash(session.state)
        result=session.act('pilot:'+actor,{'action_id':action_id,'targets':list(targets),'pay':'auto'})
        self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(session.state))

    def test_original_emissary_resolves_declared_keyword_counter_activation(self):
        from dataclasses import replace
        from quorune.compiler.program_generation import _is_closed_fixed_counter_placement_program

        session = self.session(406030)
        source = self.add(session.engine, 'Emissary of Soulfire', zone='hand')
        target = self.add(session.engine, 'Generic Bound Body', ref='emissary-target')
        foreign = self.add(session.engine, 'Generic Bound Body', seat='B', ref='emissary-foreign')
        self.assert_closed(session, source)
        activation = next(program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
                          if program.event == 'activate')
        self.assertEqual('trusted', activation.trust_level)
        missing = replace(activation, coverage=[value for value in activation.coverage if value != 'exalted'])
        self.assertFalse(_is_closed_fixed_counter_placement_program(missing))

        self.prepare(session, mana={'C': 1, 'W': 1, 'U': 1})
        self.checkpoint(session)
        self.cast(session, 'A', source)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(3, session.state.players['A'].energy)

        action = self.energy_action(session, session.state.cards[source.object_id], 2)
        self.reject_activation(session, action['id'], [foreign.ref])
        self.reject_activation(session, action['id'], [target.ref], actor='B')
        self.assertEqual(3, session.state.players['A'].energy)
        self.activate(session, action, [target.ref])
        self.assertEqual(1, session.state.players['A'].energy)
        self.assertEqual(0, session.state.cards[target.object_id].counters.get('exalted', 0))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, session.state.cards[target.object_id].counters['exalted'])
        self.replay(session)

    def test_actual_artist_uses_own_energy_without_tap_and_control_change_changes_payer(self):
        session=self.session(406000);engine=session.engine
        source=self.add(engine,'Spontaneous Artist',ref='actual-energy-artist')
        target=self.add(engine,'Generic Bound Body',ref='energy-haste-target')
        control=self.add(engine,'Generic Event Subject Control',seat='D',zone='hand',ref='energy-artist-real-control')
        self.add(engine,'Generic Bound Plains',seat='D',ref='energy-artist-control-mana')
        private=self.add(engine,'Generic Bound Growth',seat='D',zone='hand',ref='energy-artist-private')
        engine.state.players['A'].energy=1;engine.state.players['D'].energy=1;engine.state.players['B'].energy=9
        engine.state.players['A'].poison=2
        self.prepare(session,mana={'C':7});self.checkpoint(session)
        action=self.energy_action(session,source,1)
        self.assert_closed(session,source)
        self.reject_activation(session,action['id'],[target.ref],actor='B')
        mana=dict(session.state.players['A'].mana_pool)
        self.activate(session,action,[target.ref])
        self.assertEqual((0,1,9,2),(session.state.players['A'].energy,session.state.players['D'].energy,
            session.state.players['B'].energy,session.state.players['A'].poison))
        self.assertEqual(mana,dict(session.state.players['A'].mana_pool))
        self.assertFalse(session.state.cards[source.object_id].tapped)
        session=self.replay(session,load=True);self.resolve(session)
        self.assertIn('haste',[k.casefold() for k in session.engine._effective_card_data(session.state.cards[target.object_id])['keywords']])
        self.assertIsNone(self.energy_action(session,source,1,required=False))
        self.reject_activation(session,action['id'],[target.ref])
        self.cast(session,'D',control,[source.ref]);self.resolve(session)
        self.assertEqual('D',session.state.cards[source.object_id].controller)
        for _ in range(12):
            if session.state.priority_player=='D':break
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        else:self.fail('New controller did not receive priority')
        action=self.energy_action(session,source,1,actor='D')
        self.reject_activation(session,action['id'],[target.ref],actor='A')
        self.activate(session,action,[target.ref],actor='D');self.resolve(session)
        self.assertEqual((0,0),(session.state.players['A'].energy,session.state.players['D'].energy))
        for viewer in 'ABC':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+viewer,full=True)))
        self.replay(session,load=True)

    def test_actual_zealot_tap_cost_needs_haste_and_rejects_illegal_target_without_paying(self):
        session=self.session(406010);engine=session.engine
        source=self.add(engine,'Solstice Zealot',zone='hand',ref='actual-energy-zealot')
        haste=self.add(engine,'Generic Tap Payment Vigilance',zone='hand',ref='energy-zealot-haste')
        target=self.add(engine,'Generic Bound Body',seat='B',ref='energy-zealot-target')
        self.assert_closed(session,source);self.prepare(session,mana={'C':2,'W':1});self.checkpoint(session)
        self.cast(session,'A',source);self.resolve(session)
        self.assertEqual(2,session.state.players['A'].energy)
        self.assertIsNone(self.energy_action(session,source,1,required=False))
        ability=next(a for a in session.engine._activated_abilities(session.state.cards[source.object_id]) if a.energy_payment==1)
        action_id='activate:'+source.ref+':'+ability.ability_id
        self.reject_activation(session,action_id,[target.ref])
        self.cast(session,'A',haste,[source.ref]);self.resolve(session)
        action=self.energy_action(session,source,1)
        self.reject_activation(session,action['id'],['D'])
        self.assertEqual((2,False),(session.state.players['A'].energy,session.state.cards[source.object_id].tapped))
        self.activate(session,action,[target.ref])
        self.assertEqual((1,True,False),(session.state.players['A'].energy,
            session.state.cards[source.object_id].tapped,session.state.cards[target.object_id].tapped))
        session=self.replay(session,load=True);self.resolve(session)
        self.assertTrue(session.state.cards[target.object_id].tapped)
        self.replay(session,load=True)

    def test_actual_turret_energy_persists_phases_and_countering_never_refunds_the_cost(self):
        for counter in (False,True):
            with self.subTest(counter=counter):
                session=self.session(406020+counter);engine=session.engine
                source=self.add(engine,'Consulate Turret',zone='hand',ref='actual-energy-turret')
                untaps=[self.add(engine,'Generic Energy Activation Untap',zone='hand',ref='energy-turret-untap-'+str(i)) for i in range(3)]
                attacker=self.add(engine,'Generic Bound Body',ref='energy-phase-attacker');attacker.acquired_control_turn_count=-1
                stifle=self.add(engine,'Stifle',seat='B',zone='hand',ref='energy-turret-counter')
                self.add(engine,'Island',seat='B',ref='energy-turret-counter-mana')
                self.assert_closed(session,source);self.assert_closed(session,stifle)
                self.prepare(session,mana={'C':4});self.checkpoint(session)
                self.cast(session,'A',source);self.resolve(session)
                for count,untap in enumerate(untaps,1):
                    self.activate(session,self.energy_action(session,source,0));self.resolve(session)
                    self.assertEqual(count,session.state.players['A'].energy)
                    self.cast(session,'A',untap,[source.ref]);self.resolve(session)
                self.assertEqual(1,session.state.players['A'].mana_pool['C'])
                self.advance_to(session,'combat.attackers')
                self.assertEqual((3,0),(session.state.players['A'].energy,sum(session.state.players['A'].mana_pool.values())))
                self.assertTrue(session.act('pilot:A',{'action_id':'attack','attackers':{}}).ok)
                action=self.energy_action(session,source,3);self.activate(session,action,['C'])
                self.assertEqual((0,True),(session.state.players['A'].energy,session.state.cards[source.object_id].tapped))
                activated=session.state.stack[-1]
                session=self.replay(session,load=True)
                if counter:self.cast(session,'B',stifle,[activated.ref])
                self.resolve(session)
                self.assertEqual(40 if counter else 38,session.state.players['C'].life)
                self.assertEqual((0,True),(session.state.players['A'].energy,session.state.cards[source.object_id].tapped))
                self.replay(session,load=True)

    def test_actual_nightmare_announces_energy_x_and_rolls_back_late_payment_failure(self):
        from unittest.mock import patch

        from quorune.errors import GameRuleError

        session = self.session(406060)
        engine = session.engine
        source = self.add(engine, "Chthonian Nightmare", zone="hand")
        creature = self.add(engine, "Generic Bound Body", ref="nightmare-sacrifice")
        opponent_creature = self.add(engine, "Generic Bound Body", seat="B", ref="nightmare-foreign-cost")
        other = self.add(engine, "Generic Bound Body", seat="B", ref="nightmare-bounce")
        target = self.add(engine, "Grizzly Bears", zone="graveyard", ref="nightmare-two")
        free_target = self.add(engine, "Ornithopter", zone="graveyard", ref="nightmare-zero")
        unaffordable = self.add(engine, "Hill Giant", zone="graveyard", ref="nightmare-four")
        foreign_target = self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="nightmare-foreign-target")
        pending = self.add(engine, "Unsummon", zone="hand")
        self.assert_closed(session, source)
        self.prepare(session, mana={"B": 4, "U": 3, "C": 4})
        session.state.players["B"].energy = 9
        self.checkpoint(session)

        self.cast(session, "A", source)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(3, session.state.players["A"].energy)
        source = session.state.cards[source.object_id]
        offered = self.energy_action(session, source, 0)
        from quorune.rules.activation_zone_change_costs import (
            activation_zone_change_cost_reference, counted_activation_replacement_selections,
            energy_reanimation_replacement_entries,
        )

        cost_summary = offered["cost_summary"]
        self.assertTrue(cost_summary["announced_energy_reanimation"])
        receipts = {
            f"zone.change:fixture:{source.ref}": ["return-replacement-receipt"],
            f"zone.change:fixture:{creature.ref}": ["sacrifice-replacement-receipt"],
        }
        continuation = {"source": source.ref, "from": "battlefield", "x": 2,
                        "cost_cards": [creature.ref], "cost_summary": cost_summary,
                        "_mana_replacement_selections": receipts}
        self.assertEqual(source.ref, activation_zone_change_cost_reference(
            continuation, origin="battlefield", destination="hand", object_ref=source.ref,
        ))
        self.assertIn(creature.ref, cost_summary["choose_cost"][0]["legal_refs"])
        self.assertIsNone(activation_zone_change_cost_reference(
            continuation, origin="battlefield", destination="hand", object_ref=creature.ref,
        ))
        self.assertIsNone(activation_zone_change_cost_reference(
            {**continuation, "x": True}, origin="battlefield", destination="hand", object_ref=source.ref,
        ))
        self.assertEqual(("sacrifice-replacement-receipt",), counted_activation_replacement_selections(
            continuation, (creature.ref,),
        ))
        refs, scoped = energy_reanimation_replacement_entries(continuation, receipts.items())
        self.assertEqual((source.ref, creature.ref), refs)
        self.assertEqual(["return-replacement-receipt"], scoped[source.ref][1])
        bounds = offered["target_schema"]["x_bounds_by_ref"]
        self.assertEqual({target.ref: {"minimum": 2, "maximum": 2},
                          free_target.ref: {"minimum": 0, "maximum": 0}}, bounds)
        valid = {"action_id": offered["id"], "targets": [target.ref], "cost_cards": [creature.ref],
                 "pay": "auto", "x": 2}

        self.cast(session, "A", pending, [other.ref])
        self.assertEqual(["pilot:A"], session.pending_principals())
        self.assertIsNone(self.energy_action(session, source, 0, required=False))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", valid).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertIsNone(self.resolve(session))

        for changes in (
            {"targets": []}, {"targets": [free_target.ref]}, {"targets": [foreign_target.ref]},
            {"targets": [unaffordable.ref], "x": 4}, {"cost_cards": [opponent_creature.ref]},
            {"cost_cards": []}, {"x": True},
        ):
            with self.subTest(changes=changes):
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", {**valid, **changes}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))

        committed_move = engine.move_card
        attempted_return = []

        def reject_source_return(object_id, destination, **kwargs):
            if object_id == source.object_id and destination == "hand":
                self.assertEqual(1, engine.state.players["A"].energy)
                self.assertEqual("graveyard", engine.state.cards[creature.object_id].zone)
                attempted_return.append(True)
                raise GameRuleError("Fixture rejects the source return after selected cost commits")
            return committed_move(object_id, destination, **kwargs)

        before = authoritative_state_hash(session.state)
        with patch.object(engine, "move_card", side_effect=reject_source_return):
            self.assertFalse(session.act("pilot:A", valid).ok)
        self.assertEqual([True], attempted_return)
        self.assertEqual(before, authoritative_state_hash(session.state))

        result = session.act("pilot:A", valid)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual((1, 9), tuple(session.state.players[seat].energy for seat in "AB"))
        self.assertIn(source.object_id, session.state.players["A"].zones["hand"])
        self.assertIn(creature.object_id, session.state.players["A"].zones["graveyard"])
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
        self.assertEqual("A", session.state.cards[target.object_id].controller)
        self.replay(session)

    def test_actual_nightmare_x_zero_returns_stolen_source_to_its_owner(self):
        session = self.session(406061)
        engine = session.engine
        source = self.add(engine, "Chthonian Nightmare", seat="B", ref="nightmare-stolen")
        creature = self.add(engine, "Generic Bound Body", seat="B", ref="nightmare-controlled-cost")
        target = self.add(engine, "Ornithopter", zone="graveyard", ref="nightmare-actual-zero")
        for card in (source, creature):
            engine.change_control(card.object_id, "A", reason="Fixture separates owner and controller")
        self.assert_closed(session, source)
        self.prepare(session, mana={})
        self.assertEqual(0, session.state.players["A"].energy)
        self.checkpoint(session)
        offered = self.energy_action(session, source, 0)
        self.assertEqual({target.ref: {"minimum": 0, "maximum": 0}},
                         offered["target_schema"]["x_bounds_by_ref"])
        result = session.act("pilot:A", {"action_id": offered["id"], "targets": [target.ref],
                                        "cost_cards": [creature.ref], "x": 0, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, session.state.players["A"].energy)
        self.assertIn(source.object_id, session.state.players["B"].zones["hand"])
        self.assertIn(creature.object_id, session.state.players["B"].zones["graveyard"])
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
        self.replay(session)


if __name__=='__main__':unittest.main()
