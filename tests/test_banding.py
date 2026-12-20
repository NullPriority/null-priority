from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from dataclasses import replace
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.banding_model import AttackBand, normalize_attack_bands, band_member_ids
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_receiver_query_unions as controls
from quorune.rules.evidence_storage import read_evidence_document


CAPABILITY = 'combat.banding'
NAMES = ('Benalish Hero', 'Benalish Infantry', 'Icatian Phalanx', 'Kjeldoran Escort',
    'Kjeldoran Knight', 'Kjeldoran Phalanx', 'Kjeldoran Skycaptain', 'Kjeldoran Skyknight',
    'Kjeldoran Warrior', 'Knights of Thorn', 'Mesa Pegasus', 'Noble Elephant', 'Pikemen',
    'Shield Bearer', 'Teremko Griffin', 'Timber Wolves', 'Volunteer Reserves', 'Wall of Shields', 'War Elephant')


class BandingModelTests(unittest.TestCase):
    def test_attack_bands_are_closed_disjoint_incarnations_and_old_wire_is_unchanged(self):
        band = AttackBand((('b', 'b@1'), ('a', 'a@0')))
        self.assertEqual(band, AttackBand.from_dict(band.to_dict()))
        self.assertNotIn('attack_bands', CombatState().to_dict())
        combat = CombatState(attackers={'a': 'B', 'b': 'B'}, attack_bands=(band,))
        self.assertEqual(combat, CombatState.from_dict(combat.to_dict()))
        cards = {k: SimpleNamespace(logical_object_id=k+'@'+str(i)) for i,k in enumerate('ab')}
        self.assertEqual(('a', 'b'), band_member_ids(combat, cards, 'a'))
        cards['b'].logical_object_id = 'b@2'
        self.assertEqual(('a',), band_member_ids(combat, cards, 'a'))
        for raw in ((), (('a', ''),), (('a', 'x'), ('a', 'y')), (1,)):
            with self.assertRaises(ValueError): AttackBand(raw)
        with self.assertRaises(ValueError): normalize_attack_bands((band, band))
        for raw in ({'members': [], 'extra': True}, {'members': [{'object_id': 'a'}]}, {'members': 'a'}):
            with self.assertRaises(ValueError): AttackBand.from_dict(raw)

    def test_relationship_owner_rejects_stale_band_before_any_attack_write(self):
        from quorune.combat_relationship_state import commit_attack_declaration, AttackDeclarationAssignment, CombatRelationshipStateError
        card = SimpleNamespace(object_id='a', logical_object_id='a@1', zone='battlefield', controller='A', phased_out=False, attacking=None)
        assignment = AttackDeclarationAssignment('a', 'B', 'player', 'B')
        combat = CombatState()
        with self.assertRaises(CombatRelationshipStateError):
            commit_attack_declaration(combat, {'a':card}, controller='A', assignments=(assignment,), bands=(AttackBand((('a','a@0'),)),))
        self.assertFalse(combat.attackers)
        self.assertIsNone(card.attacking)


class BandingRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.ReceiverQueryUnionRuntimeTests.session
    add = controls.ReceiverQueryUnionRuntimeTests.add
    prepare = controls.ReceiverQueryUnionRuntimeTests.prepare
    checkpoint = controls.ReceiverQueryUnionRuntimeTests.checkpoint
    resolve = controls.ReceiverQueryUnionRuntimeTests.resolve
    replay = controls.ReceiverQueryUnionRuntimeTests.replay
    binding = controls.ReceiverQueryUnionRuntimeTests.binding
    priority = controls.ReceiverQueryUnionRuntimeTests.priority
    private_replay = controls.ReceiverQueryUnionRuntimeTests.private_replay
    advance = controls.ReceiverQueryUnionRuntimeTests.advance
    block = controls.ReceiverQueryUnionRuntimeTests.block
    blockers = controls.ReceiverQueryUnionRuntimeTests.blockers
    cast = controls.ReceiverQueryUnionRuntimeTests.cast

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name)/'banding.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json', ROOT/'tests/fixtures/banding-cards.json'], path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Ordinary bands', [DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)], ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close(); cls.temp.cleanup()

    def reject(self, s, command, seat='A'):
        before = authoritative_state_hash(s.state)
        result = s.act('pilot:'+seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(s.state))

    def attack(self, s, attacks, bands=None):
        self.advance(s, lambda x: x.state.pending_decision is not None and x.state.pending_decision.kind=='combat.attackers')
        command = {'action_id':'attack', 'attacks':attacks}
        if bands is not None: command['bands']=bands
        self.reject(s, command, 'C')
        result = s.act('pilot:A', command); self.assertTrue(result.ok, result.summary)

    def damage(self, s):
        self.advance(s, lambda x: x.state.pending_decision is not None and x.state.pending_decision.kind=='combat.damage')
        principal = s.pending_principals()[0]
        return principal, s.packet(principal,full=True)['decision']['ctx']['combat']

    def assign(self, s, seat, assignments):
        command = {'action_id':'assign_damage', 'assignments':[
            {'source':source.ref,'target':target.ref if hasattr(target,'ref') else target,'amount':amount}
            for source,target,amount in assignments]}
        self.reject(s, command, 'D')
        result = s.act('pilot:'+seat, command); self.assertTrue(result.ok, result.summary)

    def finish(self, s):
        self.advance(s, lambda x: x.state.phase=='postcombat_main')

    def test_all_originals_admit_with_independent_banding_minimum_and_actual_paid_casts(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        for group_index, start in enumerate(range(0,len(NAMES),4)):
            group=NAMES[start:start+4]
            s=self.session(786000+group_index)
            sources=[self.add(s.engine,name,zone='hand') for name in group]
            for source in sources:
                self.assertTrue(self.binding(s,source)['strict_capability_ready'],source.printed_name)
                programs=s.engine.semantics.programs_for_oracle(source.oracle_id)
                program=next(p for p in programs if CAPABILITY in p.capability_dependencies)
                deps=tuple(c for c in program.capability_dependencies if c!=CAPABILITY)
                missing=replace(program,capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps,profile='commander_review').to_dict() if deps else None)
                bound=bind_semantic_program_runtime(missing,capability_registry=self.registry,profile='commander_review')
                self.assertFalse(bound['strict'],source.printed_name)
                self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY,bound['blockers'])
            self.prepare(s,mana={k:200 for k in 'CWUBRG'});self.checkpoint(s)
            for source in sources:
                self.cast(s,source);self.assertIsNone(self.resolve(s))
                self.assertEqual('battlefield',s.state.cards[source.object_id].zone,source.printed_name)
                self.assertIn('banding',s.engine._combat_keywords(s.state.cards[source.object_id]),source.printed_name)
            self.replay(s,load=True)

    def test_attack_offer_and_band_input_reject_overlap_extra_members_and_different_defenders(self):
        s=self.session(786030);hero=self.add(s.engine,'Benalish Hero');other=self.add(s.engine,'Grizzly Bears')
        third=self.add(s.engine,'Wind Drake');self.add(s.engine,'Generic Band Wall',seat='B')
        for c in (hero,other,third):c.acquired_control_turn_count=-1
        self.prepare(s);self.checkpoint(s)
        self.advance(s,lambda x:x.state.pending_decision is not None and x.state.pending_decision.kind=='combat.attackers')
        ctx=s.packet('pilot:A',full=True)['decision']['ctx']
        self.assertIn(hero.ref,ctx['banding']['banding_attackers'])
        from quorune.choice_forms import build_action_form
        form=build_action_form({'id':'attack','action':'attack'},decision_kind='combat.attackers',context=ctx)
        self.assertTrue(any(field['name']=='bands' and field['control']=='assignment_map' for field in form['fields']))
        for groups,attacks in (([[hero.ref,other.ref,third.ref]],{c.ref:'B' for c in (hero,other,third)}),
                ([[hero.ref,other.ref],[hero.ref]],{hero.ref:'B',other.ref:'B'}),
                ([[hero.ref,other.ref]],{hero.ref:'B',other.ref:'C'}),
                ([[other.ref]],{other.ref:'B'}), ([[hero.ref,third.ref]],{hero.ref:'B'})):
            self.reject(s,{'action_id':'attack','attacks':attacks,'bands':groups})
        self.attack(s,{hero.ref:'B',other.ref:'B'},{hero.ref:hero.ref,other.ref:hero.ref})
        self.assertEqual(1,len(s.state.combat.attack_bands));self.replay(s,load=True)

    def test_two_independent_bands_or_decline_at_the_same_attack_prompt(self):
        game = self.session(702225081)
        first = self.add(game.engine, "Benalish Hero", ref="first-hero")
        second = self.add(game.engine, "Benalish Hero", ref="second-hero")
        bear = self.add(game.engine, "Grizzly Bears")
        drake = self.add(game.engine, "Wind Drake")
        wall = self.add(game.engine, "Generic Band Wall", seat="B")
        for card in (first, second, bear, drake):
            card.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        self.advance(game, lambda g: g.state.pending_decision is not None
                     and g.state.pending_decision.kind == "combat.attackers")
        attacks = {first.ref: "B", bear.ref: "B", second.ref: "C", drake.ref: "C"}
        groups = [[first.ref, bear.ref], [second.ref, drake.ref]]
        self.reject(game, {"action_id": "attack", "attacks": attacks, "bands": groups}, "B")
        self.reject(game, {"action_id": "attack", "attacks": dict.fromkeys(attacks, "B"),
                           "bands": [groups[0], [second.ref, bear.ref]]})
        self.assertFalse(any(game.state.cards[c.object_id].tapped for c in (first, second, bear, drake)))
        declined = self.replay(game, load=True)
        self.attack(declined, attacks)
        self.assertFalse(declined.state.combat.attack_bands)
        self.replay(declined, load=True)

        self.attack(game, attacks, groups)
        self.assertEqual(2, len(game.state.combat.attack_bands))
        self.blockers(game)
        self.block(game, {wall.ref: first.ref})
        game = self.replay(game, load=True)
        for member in (first, bear):
            self.assertEqual([wall.object_id], game.state.combat.blockers[member.object_id])
        for member in (second, drake):
            self.assertNotIn(member.object_id, game.state.combat.blockers)

    def test_ninjutsu_preserves_the_unrelated_band_in_current_games_and_replays_both_modes(self):
        from quorune.record_state_provenance import format_state_versions, validate_state_versions

        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                session = self.session(702221 + legacy)
                engine = session.engine
                hero = self.add(engine, 'Benalish Hero')
                partner = self.add(engine, 'Generic Bound Body', ref='ninjutsu-band-partner')
                solo = self.add(engine, 'Generic Bound Body', ref='ninjutsu-solo-cost')
                ninja = self.add(engine, 'Ninja of the Deep Hours', zone='hand')
                self.add(engine, 'Generic Bound Body', seat='B', ref='ninjutsu-possible-blocker')
                self.add(engine, 'Island')
                self.add(engine, 'Plains')
                for card in (hero, partner, solo):
                    card.acquired_control_turn_count = -1
                if legacy:
                    session.state.ninjutsu_band_retention_version = None
                marker = 'ninjutsu_band_retention_version'
                self.assertEqual(not legacy, marker in session.state.to_dict())
                provenance = format_state_versions(session.state)
                validate_state_versions({'format': provenance}, session.state)
                with self.assertRaisesRegex(ValueError, 'Ninjutsu band retention provenance'):
                    validate_state_versions({'format': {**provenance, marker: 1 if legacy else 0}}, session.state)
                self.prepare(session)
                self.checkpoint(session)
                self.attack(session, {card.ref: 'B' for card in (hero, partner, solo)}, [[hero.ref, partner.ref]])
                band, = session.state.combat.attack_bands
                self.blockers(session)
                self.block(session, {})
                self.advance(session, lambda game: game.state.pending_decision.kind == 'priority'
                    and game.state.priority_player == 'A' and game.state.step == 'declare_blockers')
                actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                action = next(row for row in actions if row['id'].startswith(f'activate:{ninja.ref}:'))
                result = session.act('pilot:A', {'action_id': action['id'], 'cost_objects': [solo.ref], 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual('hand', session.state.cards[solo.object_id].zone)
                self.assertEqual((band,), session.state.combat.attack_bands)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(() if legacy else (band,), session.state.combat.attack_bands)
                self.assertEqual('B', session.state.combat.attackers[ninja.object_id])
                self.assertTrue(session.state.cards[ninja.object_id].tapped)
                self.assertEqual('B', session.state.combat.attackers[hero.object_id])
                self.assertEqual('B', session.state.combat.attackers[partner.object_id])
                self.replay(session, load=True)

    def band_combat(self, seed, *, partner='Generic Band Menace', blocker='Generic Bound Body'):
        s=self.session(seed);hero=self.add(s.engine,'Benalish Hero');other=self.add(s.engine,partner)
        defender=self.add(s.engine,blocker,seat='B',ref='band-defender');private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        for c in (hero,other):c.acquired_control_turn_count=-1
        self.prepare(s);self.checkpoint(s)
        self.attack(s,{hero.ref:'B',other.ref:'B'},[[hero.ref,other.ref]])
        self.blockers(s)
        return s,hero,other,defender,private

    def test_indirect_menace_and_flying_blocking_preserve_anchor_legality_and_assignment_actor(self):
        for i,partner in enumerate(('Generic Band Menace','Wind Drake')):
            s,hero,other,blocker,private=self.band_combat(786040+i,partner=partner)
            self.block(s,{blocker.ref:other.ref},valid=False)
            self.block(s,{blocker.ref:hero.ref})
            for c in (hero,other):self.assertEqual([blocker.object_id],s.state.combat.blockers.get(c.object_id,[]))
            actor,ctx=self.damage(s);self.assertEqual('pilot:A',actor)
            self.assertEqual('B',ctx['damage_sources'][blocker.ref]['source_controller'])
            self.assign(s,'A',[(hero,blocker,1),(other,blocker,3 if i==0 else 2),(blocker,other,2)])
            self.finish(s)
            self.assertEqual('battlefield',s.state.cards[hero.object_id].zone)
            self.assertEqual(40,s.state.players['B'].life)
            self.private_replay(s,private)

    def test_defensive_banding_changes_chooser_without_attack_band_or_source_control_change(self):
        s=self.session(786050);attacker=self.add(s.engine,'Generic Band Life');attacker.acquired_control_turn_count=-1
        hero=self.add(s.engine,'Benalish Hero',seat='B');wall=self.add(s.engine,'Generic Band Wall',seat='B')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s);self.checkpoint(s);self.attack(s,{attacker.ref:'B'});self.blockers(s)
        self.block(s,{hero.ref:attacker.ref,wall.ref:attacker.ref})
        actor,ctx=self.damage(s);self.assertEqual('pilot:B',actor)
        self.assertNotIn(attacker.ref,s.engine._combat_damage_source_options('A'))
        self.assertEqual('A',ctx['damage_sources'][attacker.ref]['source_controller'])
        s=self.replay(s,load=True)
        self.assign(s,'B',[(attacker,wall,4),(hero,attacker,1)])
        self.finish(s);self.assertEqual(44,s.state.players['A'].life)
        self.assertEqual('battlefield',s.state.cards[hero.object_id].zone)
        self.private_replay(s,private)

    def test_defending_choice_replays_privately_and_rejects_stale_split(self):
        game = self.session(702220625)
        attacker = self.add(game.engine, 'Generic Band Life')
        attacker.acquired_control_turn_count = -1
        hero = self.add(game.engine, 'Benalish Hero', seat='B')
        wall = self.add(game.engine, 'Generic Band Wall', seat='B')
        private = self.add(game.engine, 'Generic Bound Growth', seat='C', zone='hand')
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, {attacker.ref: 'B'})
        self.blockers(game)
        self.block(game, {hero.ref: attacker.ref, wall.ref: attacker.ref})
        self.assertEqual('pilot:B', self.damage(game)[0])

        def views(current):
            result = {}
            for seat in 'ABCD':
                packet = current.packet('pilot:' + seat, full=True)
                if seat != 'C':
                    self.assertNotIn(private.ref, json.dumps(packet))
                decision = packet.get('decision') or {}
                damage = (decision.get('ctx') or {}).get('combat') or {}
                result[seat] = damage.get('damage_sources', {})
                self.assertEqual(seat == 'B', attacker.ref in result[seat])
            return result

        before = views(game)
        self.reject(game, {'action_id': 'assign_damage', 'assignments': [
            {'source': attacker.ref, 'target': wall.ref + '@stale', 'amount': 4},
            {'source': hero.ref, 'target': attacker.ref, 'amount': 1},
        ]}, 'B')
        self.assertEqual(before, views(game))
        game = self.replay(game, load=True)
        self.assertEqual(before, views(game))
        self.assign(game, 'B', [(attacker, hero, 1), (attacker, wall, 3), (hero, attacker, 1)])
        self.finish(game)
        self.assertEqual(44, game.state.players['A'].life)
        self.assertEqual('graveyard', game.state.cards[hero.object_id].zone)
        self.private_replay(game, private)

    def test_trample_spill_still_requires_lethal_when_defender_assigns_damage(self):
        s=self.session(786053);attacker=self.add(s.engine,'Colossal Dreadmaw');attacker.acquired_control_turn_count=-1
        hero=self.add(s.engine,'Benalish Hero',seat='B');wall=self.add(s.engine,'Generic Band Wall',seat='B')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s);self.checkpoint(s);self.attack(s,{attacker.ref:'B'});self.blockers(s)
        self.block(s,{hero.ref:attacker.ref,wall.ref:attacker.ref})
        actor,_ctx=self.damage(s);self.assertEqual('pilot:B',actor)
        self.reject(s,{'action_id':'assign_damage','assignments':[
            {'source':attacker.ref,'target':'B','amount':1},
            {'source':attacker.ref,'target':wall.ref,'amount':5},
            {'source':hero.ref,'target':attacker.ref,'amount':1}]},'B')
        self.assign(s,'B',[(attacker,wall,6),(hero,attacker,1)])
        self.finish(s);self.assertEqual(40,s.state.players['B'].life)
        self.assertEqual('battlefield',s.state.cards[hero.object_id].zone);self.private_replay(s,private)

    def test_blinked_banding_member_leaves_group_and_returned_incarnation_does_not_rejoin(self):
        s=self.session(786054);hero=self.add(s.engine,'Benalish Hero');other=self.add(s.engine,'Grizzly Bears')
        blocker=self.add(s.engine,'Generic Bound Body',seat='B')
        blink=self.add(s.engine,'Cloudshift',zone='hand');self.add(s.engine,'Generic Bound Plains',ref='blink-land')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        for c in (hero,other):c.acquired_control_turn_count=-1
        self.prepare(s);self.checkpoint(s);self.attack(s,{hero.ref:'B',other.ref:'B'},[[hero.ref,other.ref]])
        old=hero.logical_object_id;self.cast(s,blink,[hero.ref]);self.assertIsNone(self.resolve(s))
        self.assertNotEqual(old,s.state.cards[hero.object_id].logical_object_id)
        self.assertNotIn(hero.object_id,s.state.combat.attackers)
        self.assertEqual(((other.object_id,other.logical_object_id),),s.state.combat.attack_bands[0].members)
        self.blockers(s);self.block(s,{blocker.ref:other.ref});self.finish(s)
        self.assertEqual('battlefield',s.state.cards[hero.object_id].zone);self.private_replay(s,private)

    def test_lifelink_uses_blocker_controller_when_attacker_chooses_damage(self):
        s,hero,other,blocker,private=self.band_combat(786051,partner='Generic Band Life',blocker='Generic Band Life')
        self.block(s,{blocker.ref:hero.ref});actor,_ctx=self.damage(s);self.assertEqual('pilot:A',actor)
        self.assign(s,'A',[(hero,blocker,1),(other,blocker,4),(blocker,other,4)])
        self.finish(s);self.assertEqual(44,s.state.players['A'].life);self.assertEqual(44,s.state.players['B'].life)
        self.assertEqual('battlefield',s.state.cards[hero.object_id].zone);self.private_replay(s,private)

    def test_current_ability_loss_keeps_group_but_ends_banding_assignment_right(self):
        s=self.session(786052);hero=self.add(s.engine,'Benalish Hero');other=self.add(s.engine,'Grizzly Bears')
        blocker=self.add(s.engine,'Generic Bound Body',seat='B')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        humble=self.add(s.engine,'Humble',zone='hand')
        self.add(s.engine,'Generic Bound Plains',ref='humble-land-one')
        self.add(s.engine,'Generic Bound Plains',ref='humble-land-two')
        for c in (hero,other):c.acquired_control_turn_count=-1
        self.prepare(s);self.checkpoint(s)
        self.attack(s,{hero.ref:'B',other.ref:'B'},[[hero.ref,other.ref]])
        self.cast(s,humble,[hero.ref]);self.assertIsNone(self.resolve(s))
        self.assertNotIn('banding',s.engine._combat_keywords(s.state.cards[hero.object_id]))
        self.blockers(s);self.block(s,{blocker.ref:hero.ref})
        self.assertEqual([blocker.object_id],s.state.combat.blockers[other.object_id])
        actor,_ctx=self.damage(s);self.assertEqual('pilot:B',actor)
        self.assign(s,'B',[(blocker,other,2)]);self.finish(s)
        self.private_replay(s,private)

    def test_banding_producer_and_assignment_actor_omission_mutants_are_killed(self):
        mutant=BandingRuntimeTests('test_indirect_menace_and_flying_blocking_preserve_anchor_legality_and_assignment_actor')
        with patch('quorune.rules.banding.expanded_block_pairs',side_effect=lambda host,chosen:tuple(chosen)):
            with self.assertRaises(AssertionError):mutant.test_indirect_menace_and_flying_blocking_preserve_anchor_legality_and_assignment_actor()
        mutant=BandingRuntimeTests('test_defensive_banding_changes_chooser_without_attack_band_or_source_control_change')
        with patch('quorune.combat_damage_assignment.combat_assignment_actor',side_effect=lambda snap,p,*rest:p.controller):
            with self.assertRaises(AssertionError):mutant.test_defensive_banding_changes_chooser_without_attack_band_or_source_control_change()
        mutant=BandingRuntimeTests('test_blocking_a_band_triggers_once_for_blocker_and_per_matching_creature')
        with patch('quorune.trigger_discovery.block_trigger_already_collected',return_value=False):
            with self.assertRaises(AssertionError):mutant.test_blocking_a_band_triggers_once_for_blocker_and_per_matching_creature()

    def test_verified_banding_withdrawal_is_residual_and_quality_bands_remain_unsupported(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from scripts.update_capability_evidence import build_index, discover_tests
        from quorune.oracle_ir import compile_oracle_card
        from test_bound_effect_programs import record
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        row=next(r for r in raw['capabilities'] if r['id']==CAPABILITY)
        row.update(status='blocked',blockers=['withdrawn ordinary Banding owner'],dependency_fail_closed_status='not_run')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        registry=CapabilityRegistry(raw)
        index=build_index(registry_value=raw,declaration_source=declarations,discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
        for name in NAMES:
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status,name)
            blockers=[b for r in ir.material_residuals for b in r.blockers]
            self.assertTrue(any('status:'+CAPABILITY+':blocked' in b for b in blockers),blockers)
            self.assertFalse(any('evidence_index:unverified' in b for b in blockers),blockers)
        for text in ('Bands with other Wolves','Banding with other green creatures','Banding {2}'):
            card=replace(record(text,'Creature — Wolf'),keywords=(text,),power='2',toughness='2')
            ir=compile_oracle_card(card,capability_registry=self.registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status,text)

    def test_current_granted_banding_is_offered_and_first_strike_band_uses_both_steps(self):
        s=self.session(786055);source=self.add(s.engine,'Generic Band Grant');source.acquired_control_turn_count=-1
        first=self.add(s.engine,'Pikemen');first.acquired_control_turn_count=-1
        wall=self.add(s.engine,'Generic Band Wall',seat='B')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s);self.checkpoint(s)
        row=next(r for r in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if r['id'].startswith('activate:'+source.ref+':'))
        result=s.act('pilot:A',{'action_id':row['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s));self.assertIn('banding',s.engine._combat_keywords(s.state.cards[source.object_id]))
        self.attack(s,{source.ref:'B',first.ref:'B'},[[source.ref,first.ref]])
        self.blockers(s);self.block(s,{wall.ref:first.ref})
        actor,ctx=self.damage(s);self.assertEqual('pilot:A',actor)
        self.assertEqual(2,ctx['damage_step'],ctx)
        self.assertEqual(1,s.state.cards[wall.object_id].marked_damage)
        self.assign(s,'A',[(source,wall,2)])
        self.finish(s);self.assertEqual(3,s.state.cards[wall.object_id].marked_damage)
        self.private_replay(s,private)

    def test_blocking_a_band_triggers_once_for_blocker_and_per_matching_creature(self):
        s,hero,other,blocker,private=self.band_combat(786056,partner='Wind Drake',blocker='Generic Band Block Life')
        self.block(s,{blocker.ref:hero.ref})
        decision=s.state.pending_decision
        count=len(s.packet('pilot:B',full=True)['decision']['ctx']['triggers']) if decision and decision.kind=='trigger.order' else len(s.state.stack)
        self.assertEqual(1,count,'CR509.3a counts blocking creatures, not their band relationships')
        self.assertIsNone(self.resolve(s));self.assertEqual(41,s.state.players['B'].life)
        self.private_replay(s,private)
        s=self.session(786057);first=self.add(s.engine,'Mesa Pegasus');second=self.add(s.engine,'Wind Drake')
        blocker=self.add(s.engine,'Generic Band Flying Block Life',seat='B')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        for c in (first,second):c.acquired_control_turn_count=-1
        self.prepare(s);self.checkpoint(s)
        self.attack(s,{first.ref:'B',second.ref:'B'},[[first.ref,second.ref]])
        self.blockers(s);self.block(s,{blocker.ref:first.ref})
        self.assertEqual('trigger.order',s.state.pending_decision.kind)
        rows=s.packet('pilot:B',full=True)['decision']['ctx']['triggers'];self.assertEqual(2,len(rows))
        result=s.act('pilot:B',{'action_id':'order','triggers':[r['id'] for r in rows]})
        self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(s))
        self.assertEqual(42,s.state.players['B'].life);self.private_replay(s,private)

    def test_static_banding_grant_keeps_group_after_source_bounce_and_cannot_strip_minimum(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s=self.session(786058);anthem=self.add(s.engine,'Generic Band Anthem',zone='hand')
        hero=self.add(s.engine,'Grizzly Bears');other=self.add(s.engine,'Wind Drake')
        blocker=self.add(s.engine,'Generic Bound Body',seat='B');bounce=self.add(s.engine,'Boomerang',zone='hand')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        for i in range(2):self.add(s.engine,'Island',ref='band-anthem-island-'+str(i))
        for c in (hero,other):c.acquired_control_turn_count=-1
        self.prepare(s,mana={'W':2});self.checkpoint(s)
        self.assertTrue(self.binding(s,anthem)['strict_capability_ready'])
        program=next(p for p in s.engine.semantics.programs_for_oracle(anthem.oracle_id) if CAPABILITY in p.capability_dependencies)
        deps=tuple(c for c in program.capability_dependencies if c!=CAPABILITY)
        stripped=replace(program,coverage=tuple(c for c in program.coverage if c!='banding'),
            capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict() if deps else None)
        bound=bind_semantic_program_runtime(stripped,capability_registry=self.registry,profile='commander_review')
        self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY,bound['blockers'])
        self.cast(s,anthem,payment={'W':2});self.assertIsNone(self.resolve(s))
        for c in (hero,other):self.assertIn('banding',s.engine._combat_keywords(s.state.cards[c.object_id]))
        self.attack(s,{hero.ref:'B',other.ref:'B'},[[hero.ref,other.ref]])
        self.cast(s,bounce,[anthem.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual(1,len(s.state.combat.attack_bands))
        for c in (hero,other):self.assertNotIn('banding',s.engine._combat_keywords(s.state.cards[c.object_id]))
        self.blockers(s);self.block(s,{blocker.ref:hero.ref})
        self.assertEqual([blocker.object_id],s.state.combat.blockers[other.object_id])
        actor,_ctx=self.damage(s);self.assertEqual('pilot:B',actor)
        self.assign(s,'B',[(blocker,other,2)]);self.finish(s);self.private_replay(s,private)



class LegendaryBandGrantTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = BandingRuntimeTests.session
    add = BandingRuntimeTests.add
    prepare = BandingRuntimeTests.prepare
    checkpoint = BandingRuntimeTests.checkpoint
    replay = BandingRuntimeTests.replay
    binding = BandingRuntimeTests.binding
    advance = BandingRuntimeTests.advance
    block = BandingRuntimeTests.block
    blockers = BandingRuntimeTests.blockers
    attack = BandingRuntimeTests.attack
    reject = BandingRuntimeTests.reject
    damage = BandingRuntimeTests.damage
    assign = BandingRuntimeTests.assign
    finish = BandingRuntimeTests.finish

    grant = "Synthetic Tidal Treaty"
    grant_text = 'Blue legendary creatures you control have "bands with other legendary creatures."'
    blue_legend = "Synthetic Azure Marshal"
    red_legend = "Synthetic Ember Captain"
    green_legend = "Synthetic Larch Envoy"
    ordinary = "Synthetic Lagoon Scout"
    wall = "Synthetic Tide Wall"

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        directory = Path(cls.temp.name)
        entries = (
            ("Synthetic Tidal Guardian", "Legendary Creature — Human", "", "{W}", ("W",), "2", "4"),
            ("Synthetic Tidal Country", "Basic Land — Plains", "", "", (), None, None),
            (cls.grant, "Enchantment", cls.grant_text, "{1}{U}", ("U",), None, None),
            (cls.blue_legend, "Legendary Creature — Human", "", "{U}", ("U",), "2", "4"),
            (cls.red_legend, "Legendary Creature — Human", "", "{R}", ("R",), "2", "4"),
            (cls.green_legend, "Legendary Creature — Human", "", "{G}", ("G",), "2", "4"),
            (cls.ordinary, "Creature — Bird", "", "{U}", ("U",), "4", "5"),
            (cls.wall, "Creature — Wall", "", "{W}", ("W",), "3", "8"),
        )
        cards = [{
            "oracle_id": f"527bf803-c63d-401d-9368-23f9194e{index:04d}",
            "name": name, "layout": "normal", "type_line": kind, "oracle_text": text,
            "mana_cost": mana, "cmc": 1 if mana else 0, "colors": colors, "color_identity": colors,
            "power": power, "toughness": toughness, "legalities": {"commander": "legal"},
            **({"produced_mana": ["W"]} if not mana else {}),
        } for index, (name, kind, text, mana, colors, power, toughness) in enumerate(entries, 1)]
        fixture = directory / "legendary-band-witnesses.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
        path = directory / "legendary-band.sqlite3"
        build_fixture_database(fixture, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original tidal band", [
            DeckEntry("Synthetic Tidal Guardian", 1, "commander"), DeckEntry("Synthetic Tidal Country", 30),
        ], ["Synthetic Tidal Guardian"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_fixed_legendary_banding_grant_and_keyword_loss_are_exact(self):
        from quorune.banding_model import LEGENDARY_BANDING_CAPABILITY, LEGENDARY_BANDING_KEYWORD
        from quorune.continuous_effects import keyword_is_removed
        from quorune.oracle_ir import compile_oracle_card

        source = self.db.lookup(self.grant, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(LEGENDARY_BANDING_CAPABILITY, node.capability_dependencies)
        self.assertTrue(keyword_is_removed(LEGENDARY_BANDING_KEYWORD, "Banding"))
        self.assertFalse(keyword_is_removed("Banding", LEGENDARY_BANDING_KEYWORD))
        for text in (
            self.grant_text.replace("you control", "your opponents control"),
            self.grant_text.replace("Blue legendary", "Blue"),
            self.grant_text.replace("other legendary", "other ordinary"),
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(replace(source, oracle_text=text), **options).status)

    def test_legendary_band_accepts_other_colors_rejects_nonlegendary_and_replays(self):
        from quorune.banding_model import LEGENDARY_BANDING

        game = self.session(702220601)
        grant = self.add(game.engine, self.grant)
        leader = self.add(game.engine, self.blue_legend)
        red = self.add(game.engine, self.red_legend)
        green = self.add(game.engine, self.green_legend)
        ordinary = self.add(game.engine, self.ordinary)
        blocker = self.add(game.engine, self.wall, seat="B")
        self.assertTrue(self.binding(game, grant)["strict_capability_ready"])
        for card in (leader, red, green, ordinary):
            card.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        self.advance(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]["banding"]
        self.assertEqual([leader.ref], ctx["legendary_band_leaders"])
        self.assertIn(LEGENDARY_BANDING, game.engine._combat_keywords(leader))
        self.assertFalse(any(LEGENDARY_BANDING in game.engine._combat_keywords(card)
                             for card in (red, green, ordinary)))
        self.reject(game, {"action_id": "attack", "attacks": {leader.ref: "B", ordinary.ref: "B"},
                           "bands": [[leader.ref, ordinary.ref]]})
        self.reject(game, {"action_id": "attack", "attacks": {leader.ref: "B", red.ref: "C"},
                           "bands": [[leader.ref, red.ref]]})
        members = (leader, red, green)
        self.attack(game, {card.ref: "B" for card in members}, {card.ref: leader.ref for card in members})
        band, = game.state.combat.attack_bands
        self.assertEqual({card.object_id for card in members}, {oid for oid, _logical in band.members})
        self.blockers(game)
        self.block(game, {blocker.ref: red.ref})
        for card in members:
            self.assertEqual([blocker.object_id], game.state.combat.blockers[card.object_id])
        principal, context = self.damage(game)
        self.assertEqual("pilot:A", principal, "the attacking pair controls the blocker's damage")
        self.assertEqual("B", context["damage_sources"][blocker.ref]["source_controller"])
        game = self.replay(game, load=True)
        self.assign(game, "A", [*((card, blocker, 2) for card in members), (blocker, green, 3)])
        self.finish(game)
        self.replay(game, load=True)

    def test_two_live_treaties_retain_defender_until_both_leave(self):
        from quorune.combat_damage_engine_adapter import current_combat_damage_proposal

        game = self.session(702220626)
        first, second = [
            self.add(game.engine, self.grant, seat="B", ref="treaty-" + suffix)
            for suffix in ("first", "second")
        ]
        leader = self.add(game.engine, self.blue_legend, seat="B")
        partner = self.add(game.engine, self.red_legend, seat="B")
        extra = self.add(game.engine, self.wall, seat="B")
        attacker = self.add(game.engine, self.ordinary)
        attacker.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, {attacker.ref: "B"})
        self.blockers(game)
        self.block(game, {card.ref: attacker.ref for card in (leader, partner, extra)})
        self.assertEqual("pilot:B", self.damage(game)[0])
        game = self.replay(game, load=True)
        double = current_combat_damage_proposal(game.engine, "B")
        option = double.projected_options()[attacker.ref]
        self.assertEqual("A", option["source_controller"])
        self.assertEqual({leader.ref, partner.ref, extra.ref}, set(option["targets"]))
        # Probe live views on a discarded branch. No stale command is submitted
        # after changing the state under a pending decision.
        probe = self.replay(game, load=True)
        probe.engine.move_card(first.object_id, "graveyard", reason="fixture", log=False)
        single = current_combat_damage_proposal(probe.engine, "B")
        self.assertEqual(double.proposal_id, single.proposal_id)
        self.assertEqual(double.projected_options(), single.projected_options())
        probe.engine.move_card(second.object_id, "graveyard", reason="fixture", log=False)
        self.assertNotIn(attacker.ref, probe.engine._combat_damage_source_options("B"))
        self.assertIn(attacker.ref, probe.engine._combat_damage_source_options("A"))

        self.assign(game, "B", [(attacker, extra, 4), (leader, attacker, 2),
                                (partner, attacker, 2), (extra, attacker, 3)])
        self.finish(game)
        self.assertEqual("graveyard", game.state.cards[attacker.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[extra.object_id].zone)
        self.replay(game, load=True)

    def test_attack_band_survives_treaty_loss_but_assignment_reverts(self):
        game = self.session(702220627)
        grant = self.add(game.engine, self.grant)
        leader = self.add(game.engine, self.blue_legend)
        partner = self.add(game.engine, self.red_legend)
        blocker = self.add(game.engine, self.wall, seat="B")
        private = self.add(game.engine, self.ordinary, seat="C", zone="hand")
        leader.acquired_control_turn_count = partner.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, {leader.ref: "B", partner.ref: "B"}, [[partner.ref, leader.ref]])
        self.blockers(game)
        self.block(game, {blocker.ref: partner.ref})
        actor, context = self.damage(game)
        self.assertEqual("pilot:A", actor)
        option = context["damage_sources"][blocker.ref]
        self.assertEqual("B", option["source_controller"])
        self.assertEqual({leader.ref, partner.ref}, set(option["targets"]))

        def views(current):
            visible = {}
            for seat in "ABCD":
                packet = current.packet("pilot:" + seat, full=True)
                if seat != "C":
                    self.assertNotIn(private.ref, json.dumps(packet))
                ctx = (packet.get("decision") or {}).get("ctx") or {}
                visible[seat] = (ctx.get("combat") or {}).get("damage_sources", {})
                self.assertEqual(seat == "A", blocker.ref in visible[seat])
            return visible

        before = views(game)
        self.reject(game, {"action_id": "assign_damage", "assignments": [
            {"source": leader.ref, "target": blocker.ref, "amount": 2},
            {"source": partner.ref, "target": blocker.ref, "amount": 2},
            {"source": blocker.ref, "target": leader.ref + "@old", "amount": 3},
        ]})

        # Discard the mutated probe. The pending command belongs to the original state.
        probe = self.replay(game, load=True)
        self.assertEqual(before, views(probe))
        probe.engine.move_card(grant.object_id, "graveyard", reason="fixture", log=False)
        self.assertEqual(game.state.combat.attack_bands, probe.state.combat.attack_bands)
        self.assertEqual(game.state.combat.blockers, probe.state.combat.blockers)
        self.assertNotIn(blocker.ref, probe.engine._combat_damage_source_options("A"))
        self.assertIn(blocker.ref, probe.engine._combat_damage_source_options("B"))
        self.assign(game, "A", [(leader, blocker, 2), (partner, blocker, 2),
                                (blocker, leader, 1), (blocker, partner, 2)])
        self.finish(game)
        self.replay(game, load=True)

    def test_legendary_blockers_require_a_second_legendary_for_assignment_choice(self):
        for partner_name, expected in ((self.red_legend, "B"), (self.ordinary, "A")):
            with self.subTest(partner=partner_name):
                game = self.session(702220610 + (expected == "B"))
                grant = self.add(game.engine, self.grant, seat="B")
                leader = self.add(game.engine, self.blue_legend, seat="B")
                partner = self.add(game.engine, partner_name, seat="B", ref=f"band-blocker-{expected}")
                attacker = self.add(game.engine, self.ordinary, ref="band-ordinary-attacker")
                attacker.acquired_control_turn_count = -1
                self.assertTrue(self.binding(game, grant)["strict_capability_ready"])
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, {attacker.ref: "B"})
                self.assertFalse(game.state.combat.attack_bands)
                self.blockers(game)
                self.block(game, {leader.ref: attacker.ref, partner.ref: attacker.ref})
                principal, ctx = self.damage(game)
                self.assertEqual(f"pilot:{expected}", principal)
                damage_source = ctx["damage_sources"][attacker.ref]
                if expected == "B":
                    self.assertEqual("A", damage_source["source_controller"])
                else:
                    self.assertNotIn("source_controller", damage_source)
                game = self.replay(game, load=True)
                assignments = [(attacker, partner, 4)]
                if expected == "B":
                    assignments.extend(((leader, attacker, 2), (partner, attacker, 2)))
                self.assign(game, expected, assignments)
                self.finish(game)
                self.replay(game, load=True)
