from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from tests.engine_card_fixture_support import bind_witness_methods

"""CR 611.2c/613.1f: resolved removal locks incarnations, not a live set."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.carddb import CardDatabase
from quorune.compiler.temporary_keyword_removal_templates import temporary_keyword_removal_template
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry,load_default_capability_registry
from quorune.rules.temporary_keyword_removal import CAPABILITY,temporary_keyword_removal_instruction
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record
import test_compound_damage_recipients as controls
from native_database_fixture import native_database_teardown, finish_bound_native_database


class TemporaryKeywordRemovalCompilerTests(unittest.TestCase):
    def test_closed_fixed_removal_modifier_and_grants_keep_selection_and_legacy_boundaries(self):
        for text in ('Target creature loses flying until end of turn.',
                'Until end of turn, this creature loses defender and gains flying.',
                'This creature gains flying and loses trample until end of turn.',
                'Attacking creatures get -2/-2 and lose flying until end of turn.'):
            result=temporary_keyword_removal_template(text,source_name='Generic Witness',source_is_permanent=True,source_card_types=('creature',))
            self.assertIsNotNone(result,text);self.assertEqual(11,result[1][0]['schema_version'])
            temporary_keyword_removal_instruction(result[1][0])
        for text in ('Target creature loses your choice of flying or trample until end of turn.',
                'Target creature loses flying until your next turn.',
                'Target creature loses flying and cannot gain flying until end of turn.',
                'Target creature loses prowess until end of turn.',
                'Target creature loses an unrepresented keyword until end of turn.'):
            self.assertIsNone(temporary_keyword_removal_template(text,source_name='Generic Witness',source_is_permanent=True,source_card_types=('creature',)),text)
        result=temporary_keyword_removal_template('Target creature loses flying until end of turn.',source_name='Generic Witness',source_is_permanent=False,source_card_types=())
        for changed in ({**result[1][0],'schema_version':True},{**result[1][0],'remove_keywords':[]},
                {**result[1][0],'remove_keywords':[{}]},
                {**result[1][0],'power':1.5},{**result[1][0],'extra':True}):
            with self.assertRaises(ValueError):temporary_keyword_removal_instruction(changed)

    def test_source_and_target_owner_withdrawals_keep_exact_removal_residual(self):
        text='Target creature loses flying until end of turn.'
        registry=load_default_capability_registry()
        self.assertEqual('exact',compile_oracle_card(record(text),capability_registry=registry,capability_profile='commander_review').status)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for cap in (CAPABILITY,'continuous.resolution.fixed_characteristics_until_end_of_turn','target.revalidate_resolution','combat.block.flying'):
            changed=deepcopy(raw);next(row for row in changed['capabilities'] if row['id']==cap).update(status='blocked',blockers=['withdrawn'])
            self.assertNotEqual('exact',compile_oracle_card(record(text),capability_registry=CapabilityRegistry(changed),capability_profile='commander_review').status,cap)


@bind_witness_methods(controls.CompoundDamageRuntimeTests, "session", "add", "prepare", "checkpoint", "cast", "resolve", "replay", "binding", "actions", "action", "private_replay")
class TemporaryKeywordRemovalRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    def advance(self,session,predicate):
        for _ in range(100):
            session.engine.pump()
            if predicate(session):return
            decision=session.state.pending_decision;self.assertIsNotNone(decision)
            principal=session.pending_principals()[0]
            if decision.kind=='priority':command={'action_id':'pass'}
            elif decision.kind=='combat.attackers':command={'action_id':'attack','attacks':{}}
            elif decision.kind=='combat.blockers':command={'action_id':'block','blocks':{}}
            elif decision.kind=='trigger.order':command={'action_id':'order','triggers':[item.ref for item in session.state.pending_trigger_batches[0].items]}
            elif decision.kind=='cleanup.discard':
                ctx=session.packet(principal,full=True)['decision']['ctx']
                command={'a':'discard','cards':[row['id'] for row in ctx['hand'][:ctx['count']]]}
            else:self.fail('Unexpected temporary-removal journey decision '+decision.kind)
            result=session.act(principal,command);self.assertTrue(result.ok,result.summary)
        self.fail('Temporary-removal journey did not reach its expected state')

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'temporary-removal.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/temporary-keyword-removal-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Temporary keyword removal')

    tearDownClass = native_database_teardown()

    def activation(self,session,source):
        for _ in range(16):
            if session.state.priority_player=='A':break
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        return next(row for row in self.actions(session) if row['id'].startswith('activate:'+source.ref+':') and not row.get('mana_ability'))

    def test_original_claws_cast_and_flashback_remove_flying_without_changing_stats(self):
        session=self.session(730201);source=self.add(session.engine,'Canopy Claws',zone='hand')
        target=self.add(session.engine,'Generic Bound Body',seat='B',ref='temporary-claws-target');target.counters['flying']=1
        jump=self.add(session.engine,'Jump',seat='C',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['C'].mana_pool.update({'U':1})
        self.prepare(session,mana={'G':2});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.cast(session,'A',source,[target.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertNotIn('flying',session.engine._combat_keywords(session.state.cards[target.object_id]))
        self.assertEqual((2,6),(session.engine._numeric_stat(target.object_id,'power'),session.engine._numeric_stat(target.object_id,'toughness')))
        self.cast(session,'C',jump,[target.ref]);self.assertIsNone(self.resolve(session))
        self.assertIn('flying',session.engine._combat_keywords(session.state.cards[target.object_id]))
        source=session.state.cards[source.object_id]
        for _ in range(16):
            if session.state.priority_player=='A':break
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        action=self.action(session,source)
        option=next(row for row in action['cost_options'] if row['id']=='flashback')
        accepted=session.act('pilot:A',{'action_id':action['id'],'cost_option':option['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertNotIn('flying',session.engine._combat_keywords(session.state.cards[target.object_id]))
        self.assertEqual('exile',session.state.cards[source.object_id].zone)
        self.private_replay(session,private)

    def test_original_sentinel_removes_defender_and_grants_flying_for_same_incarnation(self):
        session=self.session(730202);source=self.add(session.engine,'Gargoyle Sentinel')
        source.acquired_control_turn_count=-1
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'C':3});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.assertIn('defender',session.engine._combat_keywords(source))
        action=self.activation(session,source)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        keywords=session.engine._combat_keywords(session.state.cards[source.object_id])
        self.assertNotIn('defender',keywords);self.assertIn('flying',keywords)
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        self.private_replay(session,private)

    def test_fresh_original_claws_kills_temporary_removal_producer_omission(self):
        method='test_original_claws_cast_and_flashback_remove_flying_without_changing_stats'
        with patch('quorune.compiler.temporary_keyword_removal_templates.temporary_keyword_removal_template',return_value=None):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

    def test_original_whiteout_locks_existing_group_and_does_not_affect_later_drake(self):
        session=self.session(730203);source=self.add(session.engine,'Whiteout',zone='hand')
        first=self.add(session.engine,'Generic Bound Body',seat='B',ref='whiteout-first');first.counters['flying']=1
        later=self.add(session.engine,'Wind Drake',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'G':1,'U':1,'C':3});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.cast(session,'A',source);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertNotIn('flying',session.engine._combat_keywords(session.state.cards[first.object_id]))
        self.cast(session,'A',later);self.assertIsNone(self.resolve(session))
        self.assertIn('flying',session.engine._combat_keywords(session.state.cards[later.object_id]))
        self.assertEqual((2,6),(session.engine._numeric_stat(first.object_id,'power'),session.engine._numeric_stat(first.object_id,'toughness')))
        self.private_replay(session,private)

    def test_originals_activate_source_remove_and_grant_with_their_complete_fixed_costs(self):
        for name,mana,removed,added,power,toughness in (
            ('Tidewater Minion',{'C':4},('defender',),(),4,4),
            ('Canopy Dragon',{'G':1,'C':1},('trample',),('flying',),4,4),
            ('Xathrid Slyblade',{'B':1,'C':3},('hexproof',),('first strike','deathtouch'),2,1),
            ('Leering Gargoyle',{},('flying',),(),0,4)):
            session=self.session(730210+len(name));source=self.add(session.engine,name)
            source.acquired_control_turn_count=-1
            private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
            self.prepare(session,mana=mana);self.checkpoint(session)
            self.assertTrue(self.binding(session,source)['strict_capability_ready'],name)
            for keyword in removed:self.assertIn(keyword,session.engine._combat_keywords(source))
            action=self.activation(session,source);before=authoritative_state_hash(session.state)
            denied=session.act('pilot:D',{'action_id':action['id'],'pay':'auto'})
            self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(session.state))
            accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
            self.assertTrue(accepted.ok,(name,accepted.summary))
            session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
            current=session.state.cards[source.object_id];keywords=session.engine._combat_keywords(current)
            for keyword in removed:self.assertNotIn(keyword,keywords)
            for keyword in added:self.assertIn(keyword,keywords)
            self.assertEqual((power,toughness),(session.engine._numeric_stat(current.object_id,'power'),session.engine._numeric_stat(current.object_id,'toughness')),name)
            self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
            self.private_replay(session,private)

    def test_original_radjan_tap_cost_removes_only_selected_flying_and_survives_source_departure(self):
        session=self.session(730220);source=self.add(session.engine,'Radjan Spirit')
        source.acquired_control_turn_count=-1
        target=self.add(session.engine,'Generic Bound Body',seat='B',ref='radjan-target');target.counters['flying']=1
        other=self.add(session.engine,'Generic Bound Body',seat='D',ref='radjan-other');other.counters['flying']=1
        bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool.update({'U':1})
        self.prepare(session);self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.activation(session,source)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertTrue(session.state.cards[source.object_id].tapped)
        self.cast(session,'B',bounce,[source.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('hand',session.state.cards[source.object_id].zone)
        self.assertNotIn('flying',session.engine._combat_keywords(session.state.cards[target.object_id]))
        self.assertIn('flying',session.engine._combat_keywords(session.state.cards[other.object_id]))
        self.private_replay(session,private)

    def test_original_moloch_sacrifices_exactly_three_controlled_lands_before_removing_defender(self):
        session=self.session(730221);source=self.add(session.engine,'Torpid Moloch')
        lands=[self.add(session.engine,'Generic Bound Plains',ref='moloch-land-'+str(i)) for i in range(3)]
        foreign=self.add(session.engine,'Generic Bound Plains',seat='B',ref='moloch-foreign')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session);self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        action=self.activation(session,source);before=authoritative_state_hash(session.state)
        for refs in ([lands[0].ref],[lands[0].ref,lands[0].ref,lands[1].ref],
                [lands[0].ref,lands[1].ref,foreign.ref]):
            denied=session.act('pilot:A',{'action_id':action['id'],'cost_cards':refs,'pay':'auto'})
            self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'cost_cards':[c.ref for c in lands],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in lands))
        self.assertIn('defender',session.engine._combat_keywords(session.state.cards[source.object_id]))
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertNotIn('defender',session.engine._combat_keywords(session.state.cards[source.object_id]))
        self.assertEqual('battlefield',session.state.cards[foreign.object_id].zone)
        self.private_replay(session,private)

    def test_original_landfall_and_white_cast_triggers_remove_defender_and_cleanup_restores_it(self):
        for name in ('Shoal Serpent','Loyal Gyrfalcon'):
            session=self.session(730230+len(name));source=self.add(session.engine,name)
            private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
            land=self.add(session.engine,'Generic Bound Plains',zone='hand',ref='removal-trigger-land')
            white=self.add(session.engine,'Generic Bound Commander',zone='hand',ref='white-trigger-commander') if name=='Loyal Gyrfalcon' else None
            self.prepare(session,mana={'W':1,'C':1});self.checkpoint(session)
            self.assertTrue(self.binding(session,source)['strict_capability_ready'])
            self.assertIn('defender',session.engine._combat_keywords(session.state.cards[source.object_id]))
            if name=='Shoal Serpent':
                action=next(row for row in self.actions(session) if row['id']=='play-land:'+land.ref)
                result=session.act('pilot:A',{'action_id':action['id']});self.assertTrue(result.ok,result.summary)
            else:
                # A white creature spell gives a real cast event without
                # depending on an illegal Disenchant target.
                record=self.db.lookup('Generic Bound Commander')
                self.assertIn('W',record.colors)
                self.checkpoint(session);self.cast(session,'A',white)
            session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
            self.assertNotIn('defender',session.engine._combat_keywords(session.state.cards[source.object_id]))
            turn=session.state.turn_sequence
            self.advance(session,lambda s:s.state.turn_sequence>turn)
            self.assertIn('defender',session.engine._combat_keywords(session.state.cards[source.object_id]))
            self.private_replay(session,private)

    def test_shadowspear_complete_admission_requires_exact_opposing_permanent_domain(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.temporary_keyword_removal import (
            OPPONENT_PERMANENT_KEYWORD_REMOVAL_CAPABILITY as OWNER,
            opponent_permanent_keyword_removal_query,
        )
        from test_controller_creature_keyword_absence import register_card

        original = self.db.lookup("Shadowspear", fuzzy=False)
        status, semantics = register_card(self.db, self.registry, "Shadowspear")
        self.assertTrue(status["strict_capability_ready"], status["blockers"])
        program, = [p for p in semantics.programs_for_oracle(original.oracle_id)
                    if OWNER in p.capability_dependencies]
        self.assertEqual("activate", program.event)
        self.assertIsNone(program.target_schema)
        effect, = program.effects
        self.assertEqual(11, effect["schema_version"])
        self.assertEqual(opponent_permanent_keyword_removal_query().to_dict(), effect["predicate"])
        self.assertEqual(["Hexproof", "Indestructible"], effect["remove_keywords"])
        for changed in (
            {**effect, "predicate": {**effect["predicate"], "excluded_controllers": []}},
            {**effect, "predicate": {**effect["predicate"], "excluded_controllers": ["$target.0"]}},
            {**effect, "remove_keywords": ["Hexproof"]},
            {**effect, "power": 1},
            {**effect, "schema_version": True},
        ):
            with self.subTest(changed=changed):
                result = bind_semantic_program_runtime(replace(program, effects=[changed]),
                    capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)
        deps = [cap for cap in program.capability_dependencies if cap != OWNER]
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(result["strict"], result)
        self.assertIn("capability:undeclared_runtime_dependency:" + OWNER, result["blockers"])

    def test_actual_shadowspear_removes_opponent_keywords_at_resolution(self):
        game = self.session(613702110)
        source = self.add(game.engine, "Shadowspear")
        artifact = self.add(game.engine, "Darksteel Ingot", seat="B", ref="defended-ingot")
        own = self.add(game.engine, "Darksteel Ingot", ref="own-ingot")
        knight = self.add(game.engine, "Knight of Grace", seat="B")
        field = self.add(game.engine, "Privileged Position", seat="B")
        response = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="remove-spear")
        later = self.add(game.engine, "Disenchant", zone="hand", ref="remove-ingot")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        self.prepare(game, mana={"C": 2, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self.assertTrue(self.binding(game, source)["strict_capability_ready"])
        self.assertIsNone(source.attached_to)
        self.assertIn("indestructible", game.engine._combat_keywords(artifact))
        self.assertIn("hexproof", game.engine._combat_keywords(artifact))
        self.assertIn("hexproof from black", game.engine._combat_keywords(knight))
        self.assertNotIn(artifact.ref, self.action(game, later)["target_schema"]["legal_refs"])
        action = self.activation(game, source)
        self.assertIsNone(action.get("target_schema"))
        request = {"action_id": action["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", request).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", request)
        self.cast(game, "B", response, [source.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[field.object_id].zone)
        for card, missing in ((artifact, {"hexproof", "indestructible"}),
                              (knight, {"hexproof", "hexproof from black"})):
            self.assertFalse(missing.intersection(game.engine._combat_keywords(game.state.cards[card.object_id])))
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[own.object_id]))
        self.advance(game, lambda s: s.state.priority_player == "A")
        self.assertIn(artifact.ref, self.action(game, game.state.cards[later.object_id])["target_schema"]["legal_refs"])
        self.cast(game, "A", later, [artifact.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        self.private_replay(game, private)

    def test_actual_shadowspear_keeps_later_incarnations_grants_and_cleanup(self):
        game = self.session(613702111)
        source = self.add(game.engine, "Shadowspear")
        knight = self.add(game.engine, "Knight of Grace", seat="B")
        ingot = self.add(game.engine, "Darksteel Ingot", seat="B", ref="grant-ingot")
        expiring = self.add(game.engine, "Darksteel Ingot", seat="C", ref="cleanup-ingot")
        wounded = self.add(game.engine, "Darksteel Myr", seat="D")
        wounded.marked_damage = 1
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        grant = self.add(game.engine, "Heroic Intervention", seat="B", zone="hand")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        self.prepare(game, mana={"C": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1, "G": 1})
        self.checkpoint(game)
        self.assertTrue(self.binding(game, source)["strict_capability_ready"])
        action = self.activation(game, source)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[wounded.object_id].zone)
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[expiring.object_id]))
        original = game.state.cards[knight.object_id].logical_object_id
        self.assertNotIn("hexproof from black", game.engine._combat_keywords(game.state.cards[knight.object_id]))
        self.cast(game, "B", blink, [knight.ref])
        self.assertIsNone(self.resolve(game))
        reincarnated = game.state.cards[knight.object_id]
        self.assertNotEqual(original, reincarnated.logical_object_id)
        self.assertIn("hexproof from black", game.engine._combat_keywords(reincarnated))
        self.cast(game, "B", grant)
        self.assertIsNone(self.resolve(game))
        keywords = game.engine._combat_keywords(game.state.cards[ingot.object_id])
        self.assertTrue({"hexproof", "indestructible"} <= set(keywords))
        turn = game.state.turn_sequence
        self.advance(game, lambda s: s.state.turn_sequence > turn)
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[expiring.object_id]))
        self.assertNotIn("hexproof", game.engine._combat_keywords(game.state.cards[ingot.object_id]))
        self.private_replay(game, private)

    def test_actual_shadowspear_witness_kills_creature_only_scope_mutant(self):
        from quorune import continuous_effect_state

        read = continuous_effect_state.matching_battlefield_objects

        def only_creatures(host, predicate):
            matched = read(host, predicate)
            if not predicate.types_all and predicate.excluded_controllers:
                return tuple(card for card in matched
                             if "creature" in host._type_parts(str(host._effective_card_data(card)["type_line"]))[0])
            return matched

        with patch.object(continuous_effect_state, "matching_battlefield_objects", side_effect=only_creatures):
            with self.assertRaises(AssertionError):
                self.test_actual_shadowspear_removes_opponent_keywords_at_resolution()

    def test_shadowspear_verified_withdrawal_retains_creature_only_removal(self):
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.temporary_keyword_removal import OPPONENT_PERMANENT_KEYWORD_REMOVAL_CAPABILITY as OWNER
        from scripts.update_capability_evidence import build_index, discover_tests
        from test_controller_creature_keyword_absence import register_card

        source = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for missing, retained in ((OWNER, {"Bonds of Mortality", "Disenchant"}), (CAPABILITY, {"Disenchant"})):
            with self.subTest(missing=missing):
                raw = deepcopy(source)
                next(row for row in raw["capabilities"] if row["id"] == missing).update(
                    status="blocked", blockers=["Scoped temporary removal dependency withdrawn"])
                registry = CapabilityRegistry(raw)
                matched = build_index(registry_value=raw, declaration_source=declarations, discovered_test_ids=known)
                registry.mark_evidence_verified(validate_capability_evidence_index(matched, registry=registry))
                for name in ("Shadowspear", "Bonds of Mortality", "Disenchant"):
                    result, _ = register_card(self.db, registry, name)
                    self.assertEqual(name in retained, result["strict_capability_ready"], result["blockers"])

    def test_original_bonds_group_removal_locks_only_current_opponents(self):
        session=self.session(730241);source=self.add(session.engine,'Bonds of Mortality')
        own=self.add(session.engine,'Generic Bound Body',ref='bonds-own');own.counters.update({'hexproof':1,'indestructible':1})
        other=self.add(session.engine,'Generic Bound Body',seat='B',ref='bonds-other');other.counters.update({'hexproof':1,'indestructible':1})
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'G':1});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        accepted=session.act('pilot:A',{'action_id':self.activation(session,source)['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        for keyword in ('hexproof','indestructible'):
            self.assertIn(keyword,session.engine._combat_keywords(session.state.cards[own.object_id]))
            self.assertNotIn(keyword,session.engine._combat_keywords(session.state.cards[other.object_id]))
        self.private_replay(session,private)

    def test_original_snow_and_ordinary_target_activations_keep_tap_and_mana_obligations(self):
        for name,mana in (('Adarkar Windform',{'C':1}),('Downdraft',{'G':1})):
            session=self.session(730250+len(name));source=self.add(session.engine,name)
            source.acquired_control_turn_count=-1
            target=self.add(session.engine,'Generic Bound Body',seat='B',ref='activation-removal-target');target.counters['flying']=1
            if name=='Adarkar Windform':self.add(session.engine,'Snow-Covered Island',ref='removal-snow-island')
            private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
            self.prepare(session,mana=mana);self.checkpoint(session)
            self.assertTrue(self.binding(session,source)['strict_capability_ready'],name)
            actions=[row for row in self.actions(session) if row['id'].startswith('activate:'+source.ref+':')]
            action=next(row for row in actions if row.get('target_schema') is not None)
            accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
            self.assertTrue(accepted.ok,(name,accepted.summary));session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
            self.assertNotIn('flying',session.engine._combat_keywords(session.state.cards[target.object_id]))
            self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
            self.private_replay(session,private)

    def test_original_second_draw_trigger_removes_defender_and_grants_vigilance(self):
        session=self.session(730260);source=self.add(session.engine,'Jaded Analyst')
        draw=self.add(session.engine,'Inspiration',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(session,mana={'U':1,'C':3});self.checkpoint(session)
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.cast(session,'A',draw,['A']);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        keywords=session.engine._combat_keywords(session.state.cards[source.object_id])
        self.assertNotIn('defender',keywords);self.assertIn('vigilance',keywords)
        self.private_replay(session,private)

    def test_source_departure_while_sentinel_activation_pending_does_not_modify_new_incarnation(self):
        session=self.session(730270);source=self.add(session.engine,'Gargoyle Sentinel')
        bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        session.state.players['B'].mana_pool.update({'U':1})
        self.prepare(session,mana={'C':6});self.checkpoint(session)
        original=source.logical_object_id
        accepted=session.act('pilot:A',{'action_id':self.activation(session,source)['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.cast(session,'B',bounce,[source.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        source=session.state.cards[source.object_id];self.assertEqual('hand',source.zone)
        self.assertNotEqual(original,source.logical_object_id)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session))
        current=session.state.cards[source.object_id]
        self.assertIn('defender',session.engine._combat_keywords(current));self.assertNotIn('flying',session.engine._combat_keywords(current))
        self.private_replay(session,private)

    def test_countered_claws_and_departed_sole_target_have_no_removal_or_mana_refund(self):
        for countered in (False,True):
            session=self.session(730271+int(countered));source=self.add(session.engine,'Canopy Claws',zone='hand')
            target=self.add(session.engine,'Wind Drake',seat='B',ref='temporary-invalid-target')
            response=self.add(session.engine,'Counterspell' if countered else 'Unsummon',seat='B',zone='hand')
            private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
            session.state.players['B'].mana_pool.update({'U':2 if countered else 1})
            self.prepare(session,mana={'G':1});self.checkpoint(session)
            self.cast(session,'A',source,[target.ref])
            self.cast(session,'B',response,[session.state.stack[-1].ref] if countered else [target.ref])
            session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
            self.assertEqual('battlefield' if countered else 'hand',session.state.cards[target.object_id].zone)
            self.assertIn('flying',session.engine._combat_keywords(session.state.cards[target.object_id]))
            self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
            self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
            self.private_replay(session,private)

    def test_all_fifteen_original_candidates_have_complete_admission_and_runtime_variant_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.preflight import card_semantic_status
        names=('Canopy Claws','Torpid Moloch','Tidewater Minion','Gargoyle Sentinel','Shoal Serpent',
            'Xathrid Slyblade','Whiteout','Canopy Dragon','Downdraft','Radjan Spirit','Bonds of Mortality',
            'Adarkar Windform','Jaded Analyst','Loyal Gyrfalcon','Leering Gargoyle')
        session=self.session(730280)
        for name in names:
            source=self.add(session.engine,name,zone='hand')
            self.assertTrue(self.binding(session,source)['strict_capability_ready'],name)
            status=card_semantic_status(self.db.lookup(name),session.engine.semantics,db=self.db,
                capability_registry=self.registry,capability_profile='commander_review')
            self.assertEqual('fully_playable',status['status'],(name,status['unresolved']))
        source=self.db.lookup('Canopy Claws')
        program=next(p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if CAPABILITY in p.capability_dependencies)
        for cap in (CAPABILITY,'combat.block.flying'):
            dependencies=tuple(c for c in program.capability_dependencies if c!=cap)
            missing=replace(program,capability_dependencies=dependencies,
                capability_closure=self.registry.closure(dependencies,profile='commander_review').to_dict())
            bound=bind_semantic_program_runtime(missing,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])

    def test_preflight_keyword_and_cost_coverage_requires_exact_existing_owners(self):
        from quorune.preflight import card_semantic_status,_printed_activated_abilities
        from quorune.compiler.preflight_keyword_coverage import static_lines_without_keyword_owners
        session=self.session(730281);source=self.add(session.engine,'Tidewater Minion',zone='hand')
        printed=self.db.lookup(source.printed_name)
        owner=next(p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if p.provenance.get('template_id')=='printed-keyword-list-v1')
        self.assertEqual([],static_lines_without_keyword_owners(['Defender'],record=printed,trusted_programs=[owner]))
        self.assertEqual(['Defender'],static_lines_without_keyword_owners(['Defender'],record=printed,trusted_programs=[]))
        self.assertEqual(['Defender'],static_lines_without_keyword_owners(['Defender'],record=printed,trusted_programs=[replace(owner,trust_level='provisional')]))
        self.assertEqual(['Invent an unrepresented static rule.'],static_lines_without_keyword_owners(
            ['Defender','Invent an unrepresented static rule.'],record=printed,trusted_programs=[owner]))
        session.engine.semantics.put(replace(owner,provenance={**owner.provenance,'source_oracle_hash':'0'*64}))
        status=card_semantic_status(printed,session.engine.semantics,db=self.db,capability_registry=self.registry,capability_profile='commander_review')
        self.assertNotEqual('fully_playable',status['status']);self.assertIn('semantic_source_hash_drift',status['unresolved'])
        for name in ('Adarkar Windform','Whiteout'):
            abilities=_printed_activated_abilities(self.db.lookup(name))
            self.assertTrue(all(ability.compiled_cost for ability in abilities),name)
        unknown=replace(printed,oracle_text='{X}{S}: Scry 1.',keywords=())
        self.assertFalse(_printed_activated_abilities(unknown)[0].compiled_cost)


class TemporaryDefenderSubtypeTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Wishful Merfolk"

    def setUp(self):
        self.use_selected_catalog()

    def test_fixed_self_subtype_and_defender_loss_require_the_whole_instruction(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.fixed_target_effect_sequences import (
            FIXED_SOURCE_CHARACTERISTIC_CAPABILITY, FIXED_SOURCE_CHARACTERISTIC_MECHANIC,
        )
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.temporary_keyword_removal import temporary_keyword_removal_runtime_dependencies

        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("19ff1424-6505-4702-86ad-2d7518b584f6", card.oracle_id)
        self.assertEqual(("{1}{U}", "Creature — Merfolk", "3", "2"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        ruling, = self.db.rulings(card)
        self.assertEqual("While Wishful Merfolk is a Human, it's no longer a Merfolk.", ruling.comment)
        ability = "This creature loses defender and becomes a Human until end of turn."
        text = "Defender\n{1}{U}: " + ability
        self.assertEqual(text, card.oracle_text)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        defender, activation = ir.faces[0].nodes
        self.assertEqual(text.splitlines(), [text[n.span.start:n.span.end] for n in (defender, activation)])
        self.assertTrue(defender.lowerable and activation.lowerable)
        self.assertEqual("activated_ability", activation.kind)
        self.assertIn(CAPABILITY, activation.capability_dependencies)
        self.assertIsNone(activation.target_schema)
        effect, = activation.effects
        self.assertEqual("$source.zone_object", effect["card"])
        self.assertEqual(["human"], list(effect["set_creature_subtypes"]))
        self.assertEqual(["Defender"], list(effect["remove_keywords"]))
        for old, new in (("This", "Target"), ("defender", "flying"), ("a Human", "also a Human"),
                         ("end of turn", "your next turn")):
            with self.subTest(new=new):
                self.assertIsNone(temporary_keyword_removal_template(
                    ability.replace(old, new), source_name=self.name, source_is_permanent=True,
                    source_card_types=("creature",)))
        game = self.session(730310)
        source = self.add(game.engine, self.name)
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if CAPABILITY in p.capability_dependencies)
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        binding = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict"], binding["blockers"])
        required = temporary_keyword_removal_runtime_dependencies(program)
        for owner in (CAPABILITY, FIXED_SOURCE_CHARACTERISTIC_CAPABILITY):
            with self.subTest(owner=owner):
                self.assertIn(owner, activation.capability_dependencies)
                self.assertIn(owner, required)
                self.assertIn(owner, program.capability_dependencies)
                self.assert_shared_capability_required(card.oracle_id, owner)
        self.assertIn(FIXED_SOURCE_CHARACTERISTIC_MECHANIC, program.coverage)
        with self.assertRaises(ValueError):
            temporary_keyword_removal_runtime_dependencies(replace(
                program, coverage=tuple(m for m in program.coverage if m != FIXED_SOURCE_CHARACTERISTIC_MECHANIC),
            ))
        raw = thaw_value(program.effects[0])
        for changes in ({"card": "$target.0"}, {"power": 1}, {"keywords": ["Flying"]},
                        {"set_creature_subtypes": ["human", "merfolk"]}, {"until_controller_next_turn": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                temporary_keyword_removal_runtime_dependencies(replace(program, effects=({**raw, **changes},)))
        omitted = dict(raw)
        del omitted["set_creature_subtypes"]
        with self.assertRaises(ValueError):
            temporary_keyword_removal_runtime_dependencies(replace(program, effects=(omitted,)))

    def _assert_form(self, game, source, *, human):
        live = game.state.cards[source.object_id]
        self.assertEqual("battlefield", live.zone)
        values = game.engine._effective_card_data(live)
        types, subtypes = game.engine._type_parts(values["type_line"])[:2]
        self.assertIn("creature", types)
        self.assertEqual({"human"} if human else {"merfolk"}, set(subtypes))
        self.assertEqual(not human, "defender" in game.engine._combat_keywords(live))
        self.assertEqual({"U"}, set(values["colors"]))
        self.assertEqual((3, 2), tuple(game.engine._numeric_stat(live.object_id, stat) for stat in ("power", "toughness")))

    def _activate(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        live = game.state.cards[source.object_id]
        offer, = (a for a in actions if a["id"].startswith("activate:" + live.ref + ":"))
        command = {"action_id": offer["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        self._assert_form(game, source, human=False)

    def test_only_resolved_source_can_attack_and_cleanup_restores_both_layers(self):
        game = self.session(730311)
        source = self.add(game.engine, self.name, ref="active-merfolk")
        sibling = self.add(game.engine, self.name, ref="other-merfolk")
        source.acquired_control_turn_count = sibling.acquired_control_turn_count = -1
        hidden = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="hidden-response")
        scenario.prepare_checkpoint(self, game, source, sibling, mana={"U": 1, "C": 1})
        self._assert_form(game, source, human=False)
        self._activate(game, source)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._assert_form(game, source, human=True)
        self._assert_form(game, sibling, human=False)
        self.until(game, lambda g: getattr(g.state.pending_decision, "kind", None) == "combat.attackers")
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "attack", "attackers": {sibling.ref: "B"}},
        )
        self.attack(game, [(game.state.cards[source.object_id], "B")])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self._assert_form(game, source, human=True)
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.turn_sequence > turn)
        self.assertEqual(37, game.state.players["B"].life)
        self._assert_form(game, source, human=False)
        self._assert_form(game, sibling, human=False)
        game = self.replay(game, load=True)
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))

    def test_activation_requires_blue_and_a_second_mana(self):
        for index, mana in enumerate(({"C": 2}, {"U": 1})):
            with self.subTest(mana=mana):
                game = self.session(730315 + index)
                source = self.add(game.engine, self.name)
                scenario.prepare_checkpoint(self, game, source, mana=mana)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertFalse(any(a["id"].startswith("activate:" + source.ref + ":") for a in actions))
                self._assert_form(game, source, human=False)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_blink_in_response_or_after_resolution_restores_a_new_merfolk(self):
        for index, pending in enumerate((True, False)):
            with self.subTest(pending=pending):
                game = self.session(730312 + index)
                source = self.add(game.engine, self.name, zone="hand")
                blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
                scenario.prepare_checkpoint(self, game, source, blink, mana={"U": 2, "C": 2})
                self.cast(game, "A", source)
                self.resolve_top(game)
                original = game.state.cards[source.object_id].logical_object_id
                self._activate(game, source)
                if not pending:
                    self.resolve_top(game)
                    self._assert_form(game, source, human=True)
                self.cast(game, "B", blink, [game.state.cards[source.object_id].ref])
                self.resolve_top(game)
                self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                self.assertEqual(int(pending), len(game.state.stack))
                self._assert_form(game, source, human=False)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self._assert_form(game, source, human=False)
                self.replay(game, load=True)
