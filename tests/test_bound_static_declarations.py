"""CR611.1/611.3: rules supplied by a giver are not granted receiver abilities."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json, unittest
from unittest.mock import patch

from common import ROOT
from tests.engine_card_fixture_support import bind_witness_methods
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from test_qualified_zone_event_queries import query_record
import test_enchanted_player_statics as native
from quorune.ability_fragments import ability_fragment_from_dict,ability_fragment_to_dict
from quorune.bound_declaration_model import BoundStaticDeclarationRulesSpec,BOUND_DECLARATION_CAPABILITY as CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.bound_static_declarations import current_bound_declaration_rules
from native_database_fixture import native_database_teardown

HERALD="Creatures you control with +1/+1 counters on them can't be blocked."
MIXED='All creatures have double strike and attack each combat if able.'
CONDITIONAL="As long as you have the city's blessing, Detectives you control can't be blocked."
CLOAK_ORACLE_ID = "9ad4f730-a18e-4a7c-a468-a926c718c741"


class BoundStaticDeclarationCompilerTests(unittest.TestCase):
    def test_equipped_no_block_and_shroud_lower_to_independent_current_attachment_owners(self):
        registry = load_default_capability_registry()
        text = "Equipped creature can't be blocked and has shroud."
        source = replace(query_record(text), type_line="Artifact — Equipment")
        ir = compile_oracle_card(source, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, source.oracle_text[node.span.start:node.span.end])
        self.assertLessEqual(
            {
                "combat.declaration.typed_components",
                "continuous.attached.fixed_characteristics",
                "target.protection.shroud_permanent",
            },
            set(node.capability_dependencies),
        )
        declaration, = (ability_fragment_from_dict(handler["fragment"]) for handler in node.handlers if "fragment" in handler)
        self.assertEqual("attached_option", declaration.scope)
        characteristic, = (handler for handler in node.handlers if "modifier" in handler)
        self.assertIn("shroud", [keyword.casefold() for keyword in characteristic["modifier"]["add_abilities"]])
        for unsupported in (
            text.replace("and has shroud", "and has an undefined ability"),
            text.replace("and has shroud", "and has shroud while attacking"),
            text.replace("Equipped creature", "Fortified land"),
        ):
            with self.subTest(text=unsupported):
                result = compile_oracle_card(
                    replace(source, oracle_text=unsupported),
                    capability_registry=registry, capability_profile="commander_review",
                )
                self.assertNotEqual("exact", result.status)
                self.assertTrue(result.material_residuals)

    def test_direct_mixed_conditional_and_attached_rules_have_giver_owned_fragments(self):
        from quorune.bound_declaration_model import BOUND_DECLARATION_HANDLER
        registry=load_default_capability_registry()
        for text in (HERALD,MIXED,CONDITIONAL,'Enchanted creature attacks each combat if able.',
                "As long as enchanted creature is blue, it gets +1/+1 and can't be blocked."):
            ir=compile_oracle_card(query_record(text),capability_registry=registry,capability_profile='commander_review')
            self.assertEqual('exact',ir.status,(text,ir.material_residuals));node,=ir.faces[0].nodes
            self.assertEqual((text,0,len(text)),(node.text,node.span.start,node.span.end));self.assertIn(CAPABILITY,node.capability_dependencies)
            owned=[h for h in node.handlers if h['handler_id']==BOUND_DECLARATION_HANDLER];self.assertEqual(1,len(owned))
            self.assertIsInstance(ability_fragment_from_dict(owned[0]['fragment']),BoundStaticDeclarationRulesSpec)
            self.assertFalse(any(v.get('kind') in {'declaration_requirement','declaration_restriction'}
                for h in node.handlers for v in h.get('modifier',{}).get('add_ability_fragments',())))
        for text in (HERALD+' Draw a card.',HERALD.replace('+1/+1 counters','chosen counters'),
                MIXED.replace('each combat if able','during the chosen phase')):
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=registry).status,text)

    def test_closed_codec_reserves_authority_and_relative_receiver_rule_scopes(self):
        ir=compile_oracle_card(query_record(HERALD),capability_registry=load_default_capability_registry())
        value=ir.faces[0].nodes[0].handlers[0]['fragment'];spec=ability_fragment_from_dict(value)
        self.assertEqual(spec,ability_fragment_from_dict(ability_fragment_to_dict(spec)))
        for mutate in (lambda v:v.update(schema_version=True),lambda v:v.update(giver='A'),
                lambda v:v.update(controller='B'),lambda v:v.update(rules=[]),
                lambda v:v['query'].update(controller='B'),lambda v:v['query'].update(known_to_actor=True),
                lambda v:v['rules'][0]['value'].update(scope='global')):
            raw=deepcopy(value['value']);mutate(raw)
            with self.assertRaises(ValueError):BoundStaticDeclarationRulesSpec.from_dict(raw)

    def test_verified_rule_query_and_condition_owners_withdraw_without_hiding_unrelated_support(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for owner,text in ((CAPABILITY,HERALD),('combat.declaration.typed_components',HERALD),
                ('state_query.permanent.public_state_predicate',HERALD),
                ('continuous.characteristics.fixed_public_state',CONDITIONAL),('player.designation.citys_blessing',CONDITIONAL),
                ('variant.monarch.designate',HERALD)):
            value=deepcopy(raw);next(r for r in value['capabilities'] if r['id']==owner).update(status='blocked',blockers=['Bound rule owner withdrawn'])
            registry = build_verified_capability_registry(value, declaration_source=declarations, discovered_test_ids=known)
            result=compile_oracle_card(query_record(text),capability_registry=registry,capability_profile='commander_review')
            self.assertEqual(owner=='variant.monarch.designate',result.status=='exact',owner)


class BoundStaticDeclarationNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=native.EnchantedPlayerStaticNativeTests.session
    add=native.EnchantedPlayerStaticNativeTests.add
    prepare=native.EnchantedPlayerStaticNativeTests.prepare
    cast=native.EnchantedPlayerStaticNativeTests.cast
    cast_for=native.EnchantedPlayerStaticNativeTests.cast_for
    action=native.EnchantedPlayerStaticNativeTests.action
    priority=native.EnchantedPlayerStaticNativeTests.priority
    checkpoint=native.EnchantedPlayerStaticNativeTests.checkpoint
    resolve=native.EnchantedPlayerStaticNativeTests.resolve
    replay=native.EnchantedPlayerStaticNativeTests.replay
    assert_closed=native.EnchantedPlayerStaticNativeTests.assert_closed
    until=native.EnchantedPlayerStaticNativeTests.until
    stats=native.EnchantedPlayerStaticNativeTests.stats

    setUpClass = native_fixture.native_database_setup(
        filename='bound-rules.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'bound-static-declaration-cards.json',
            'whispersilk-cloak-cards.json',
        ),
        deck_name='Bound rules',
        land='Generic Bound Plains',
    )

    tearDownClass = native_database_teardown()

    def scene(self,seed,*,counter=True):
        session=self.session(seed);giver=self.add(session.engine,'Herald of Secret Streams',seat='B');giver.acquired_control_turn_count=-1
        body=self.add(session.engine,'Grizzly Bears',seat='B');body.acquired_control_turn_count=-1
        if counter:body.counters['+1/+1']=1
        blocker=self.add(session.engine,'Wind Drake',seat='C');blocker.acquired_control_turn_count=-1
        self.add(session.engine,'Levitation',seat='B');self.add(session.engine,'Vedalken Orrery')
        aura=self.add(session.engine,"Kasmina's Transmutation",zone='hand');private=self.add(session.engine,'Twiddle',seat='D',zone='hand')
        self.assert_closed(session,giver);self.assert_closed(session,aura)
        return session,giver,body,blocker,aura,private

    def attack(self,session,attacks,*,seat='B'):
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
        result=session.act('pilot:'+seat,{'action_id':'attack','attackers':attacks});self.assertTrue(result.ok,result.summary)

    def blockers(self,session):
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.blockers')

    def cloak_scene(self, seed):
        session = self.session(seed)
        source = self.add(session.engine, "Whispersilk Cloak", zone="hand")
        self.assertEqual(CLOAK_ORACLE_ID, source.oracle_id)
        self.assert_closed(session, source)
        first = self.add(session.engine, "Grizzly Bears", ref="cloak-first")
        second = self.add(session.engine, "Grizzly Bears", ref="cloak-second")
        blocker = self.add(session.engine, "Grizzly Bears", seat="B", ref="cloak-blocker")
        for creature in (first, second):
            creature.acquired_control_turn_count = -1
        return session, source, first, second, blocker

    def equip_cloak(self, session, source, target, excluded):
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        self.assertEqual({"GENERIC": 2}, offer["cost_summary"]["m"])
        refs = offer["target_schema"]["legal_refs"]
        self.assertIn(target.ref, refs)
        self.assertNotIn(excluded.ref, refs)
        command = {"action_id": offer["id"], "pay": "manual", "payment": {"C": 2}}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {**command, "targets": [excluded.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", {**command, "targets": [target.ref]})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(target.object_id, session.state.cards[source.object_id].attached_to)

    def assert_cloak_targeting(self, session, seat, spell, *, protected, exposed):
        self.priority(session, seat)
        offer = self.action(session, seat, spell)
        refs = offer["target_schema"]["legal_refs"]
        self.assertIn(exposed.ref, refs)
        if protected is not None:
            self.assertNotIn(protected.ref, refs)
            before = authoritative_state_hash(session.state)
            result = session.act(f"pilot:{seat}", {"action_id": offer["id"], "targets": [protected.ref], "pay": "auto"})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))

    def test_actual_whispersilk_cloak_reequip_moves_shroud_and_the_blocking_restriction(self):
        session, source, first, second, blocker = self.cloak_scene(336_611_249)
        friendly = self.add(session.engine, "Unsummon", zone="hand", ref="cloak-friendly-probe")
        scenario.prepare_checkpoint(self, session, mana={"C": 7, "U": 1})
        self.cast_for(session, "A", source, reserve={"C": 4, "U": 1})
        self.assertIsNone(self.resolve(session))
        self.assert_cloak_targeting(session, "A", friendly, protected=None, exposed=first)
        self.equip_cloak(session, source, first, blocker)
        self.assert_cloak_targeting(session, "A", friendly, protected=first, exposed=second)
        self.equip_cloak(session, source, second, first)
        self.assert_cloak_targeting(session, "A", friendly, protected=second, exposed=first)
        self.attack(session, {first.ref: "B", second.ref: "B"}, seat="A")
        self.blockers(session)
        session = self.replay(session, load=True)
        legal = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"][blocker.ref]
        self.assertIn(first.ref, legal)
        self.assertNotIn(second.ref, legal)
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: second.ref}})
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: first.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([blocker.object_id], session.state.combat.blockers[first.object_id])
        self.assertNotIn(second.object_id, session.state.combat.blockers)
        self.replay(session, load=True)

    def test_actual_whispersilk_cloak_removal_restores_blocking_and_targeting_during_combat(self):
        session, source, first, second, blocker = self.cloak_scene(336_611_250)
        destroy = self.add(session.engine, "Disenchant", seat="B", zone="hand")
        hostile = self.add(session.engine, "Unsummon", seat="B", zone="hand")
        self.add(session.engine, "Plains", seat="B", ref="cloak-removal-plains")
        self.add(session.engine, "Plains", seat="B", ref="cloak-removal-generic")
        self.add(session.engine, "Island", seat="B", ref="cloak-removal-island")
        self.add(session.engine, "Island", seat="B", ref="cloak-targeting-island")
        scenario.prepare_checkpoint(self, session, mana={"C": 5})
        self.cast_for(session, "A", source)
        self.assertIsNone(self.resolve(session))
        self.equip_cloak(session, source, first, blocker)
        self.attack(session, {first.ref: "B", second.ref: "B"}, seat="A")
        self.assert_cloak_targeting(session, "B", hostile, protected=first, exposed=second)
        self.cast_for(session, "B", destroy, [source.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertNotIn(source.object_id, session.state.cards[first.object_id].attachments)
        self.assert_cloak_targeting(session, "B", hostile, protected=None, exposed=first)
        self.blockers(session)
        accepted = session.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: first.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([blocker.object_id], session.state.combat.blockers[first.object_id])
        self.cast_for(session, "B", hostile, [first.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[first.object_id].zone)
        self.replay(session, load=True)

    def test_actual_herald_rejects_block_after_receiver_blanking_while_true_flying_grant_is_removed(self):
        session,giver,body,blocker,aura,private=self.scene(611624010)
        removal=self.add(session.engine,'Unsummon',zone='hand')
        self.add(session.engine,'Island',ref='later-removal-island')
        self.assertIn('flying',session.engine._combat_keywords(body))
        self.prepare(session,active='B',mana={'C':1,'U':2});self.checkpoint(session)
        self.cast_for(session,'A',aura,[body.ref],reserve={'U':1});self.assertIsNone(self.resolve(session))
        self.assertEqual((2,2),self.stats(session,body));self.assertNotIn('flying',session.engine._combat_keywords(session.state.cards[body.object_id]))
        self.attack(session,{body.ref:'C',giver.ref:'C'});self.blockers(session)
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:body.ref}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertFalse(session.act('pilot:A',{'action_id':'block','blocks':{blocker.ref:giver.ref}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:giver.ref}});self.assertTrue(result.ok,result.summary)
        self.cast(session,'A',removal,[giver.ref]);self.assertIsNone(self.resolve(session))
        self.assertTrue(session.engine._can_block(session.state.cards[body.object_id],session.state.cards[blocker.object_id])[0])
        for seat in 'ABC':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_counter_membership_changes_and_later_unblockability_does_not_erase_declared_blockers(self):
        session,giver,body,blocker,aura,_private=self.scene(611624020)
        hexmage=self.add(session.engine,'Vampire Hexmage',seat='B');growth=self.add(session.engine,'Battlegrowth',seat='B',zone='hand')
        self.add(session.engine,'Forest',seat='B',ref='later-growth-forest')
        self.prepare(session,active='B',mana={'C':1,'U':1});session.state.players['B'].mana_pool['G']=1;self.checkpoint(session)
        self.cast(session,'A',aura,[body.ref]);self.assertIsNone(self.resolve(session));self.attack(session,{body.ref:'C',giver.ref:'C'})
        self.priority(session,'B');offered=next(a for a in session.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+hexmage.ref+':'))
        result=session.act('pilot:B',{'action_id':offered['id'],'targets':[body.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[body.object_id].counters);self.blockers(session)
        result=session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:body.ref}});self.assertTrue(result.ok,result.summary)
        declared=deepcopy(session.state.combat.blockers);self.assertEqual([blocker.object_id],declared[body.object_id])
        self.cast(session,'B',growth,[body.ref]);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.state.cards[body.object_id].counters['+1/+1']);self.assertEqual(declared,session.state.combat.blockers)
        self.replay(session,load=True)

    def test_actual_steel_retains_conditional_rule_and_stat_bonuses_but_receiver_loses_lifelink(self):
        session=self.session(611624030);body=self.add(session.engine,'Deputy of Acquittals',seat='B');body.acquired_control_turn_count=-1
        giver=self.add(session.engine,'Steel of the Godhead',seat='B');giver.attached_to=body.object_id;body.attachments.append(giver.object_id)
        blocker=self.add(session.engine,'Grizzly Bears',seat='C');other=self.add(session.engine,'Grizzly Bears',seat='B',ref='other-attacker');other.acquired_control_turn_count=-1
        self.add(session.engine,'Vedalken Orrery');aura=self.add(session.engine,"Kasmina's Transmutation",zone='hand')
        self.assert_closed(session,giver);self.assertIn('lifelink',session.engine._combat_keywords(body))
        self.prepare(session,active='B',mana={'C':1,'U':1});self.checkpoint(session)
        self.cast(session,'A',aura,[body.ref]);self.assertIsNone(self.resolve(session));self.assertEqual((3,3),self.stats(session,body))
        self.assertNotIn('lifelink',session.engine._combat_keywords(session.state.cards[body.object_id]))
        self.attack(session,{body.ref:'C',other.ref:'C'});self.blockers(session);before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:body.ref}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:other.ref}});self.assertTrue(result.ok,result.summary);self.replay(session,load=True)

    def test_actual_avatar_keeps_attack_requirement_after_receiver_loses_granted_double_strike(self):
        session=self.session(611624040);giver=self.add(session.engine,'Avatar of Slaughter',seat='B');giver.acquired_control_turn_count=-1
        body=self.add(session.engine,'Grizzly Bears',seat='B');body.acquired_control_turn_count=-1
        self.add(session.engine,'Vedalken Orrery');aura=self.add(session.engine,"Kasmina's Transmutation",zone='hand')
        self.assert_closed(session,giver);self.prepare(session,active='B',mana={'C':1,'U':1});self.checkpoint(session)
        self.cast(session,'A',aura,[body.ref]);self.assertIsNone(self.resolve(session));self.assertNotIn('double strike',session.engine._combat_keywords(session.state.cards[body.object_id]))
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B',{'action_id':'attack','attackers':{giver.ref:'C'}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:B',{'action_id':'attack','attackers':{giver.ref:'C',body.ref:'D'}});self.assertTrue(result.ok,result.summary);self.replay(session,load=True)

    def test_actual_grand_melee_requires_able_attack_and_block_after_blocker_ability_loss(self):
        session=self.session(611624045);giver=self.add(session.engine,'Grand Melee')
        body=self.add(session.engine,'Grizzly Bears',seat='B',ref='melee-attacker');body.acquired_control_turn_count=-1
        blocker=self.add(session.engine,'Grizzly Bears',seat='C',ref='melee-blocker');blocker.acquired_control_turn_count=-1
        self.add(session.engine,'Vedalken Orrery');aura=self.add(session.engine,"Kasmina's Transmutation",zone='hand')
        self.assert_closed(session,giver);self.prepare(session,active='B',mana={'C':1,'U':1});self.checkpoint(session)
        self.cast(session,'A',aura,[blocker.ref]);self.assertIsNone(self.resolve(session))
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B',{'action_id':'attack','attackers':{}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:B',{'action_id':'attack','attackers':{body.ref:'C'}});self.assertTrue(result.ok,result.summary);self.blockers(session)
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',{'action_id':'block','blocks':{}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:body.ref}});self.assertTrue(result.ok,result.summary);self.replay(session,load=True)

    def test_actual_detective_uses_current_giver_city_blessing_after_ascend_and_receiver_blanking(self):
        from quorune.city_blessing_model import player_has_citys_blessing
        session=self.session(611624050);giver=self.add(session.engine,'Detective of the Month',seat='B')
        body=self.add(session.engine,'Novice Inspector',seat='B');body.acquired_control_turn_count=-1
        other=self.add(session.engine,'Grizzly Bears',seat='B',ref='detective-other-attacker');other.acquired_control_turn_count=-1
        blocker=self.add(session.engine,'Grizzly Bears',seat='C',ref='detective-blocker')
        for index in range(6):self.add(session.engine,'Plains',seat='B',ref='ascend-land-'+str(index))
        land=self.add(session.engine,'Plains',seat='B',zone='hand',ref='tenth-ascend-permanent')
        self.add(session.engine,'Vedalken Orrery');aura=self.add(session.engine,"Kasmina's Transmutation",zone='hand')
        self.assert_closed(session,giver);self.prepare(session,actor='B',active='B');session.state.players['A'].mana_pool.update({'C':1,'U':1})
        self.assertFalse(player_has_citys_blessing(session.state.players['B']));self.checkpoint(session)
        result=session.act('pilot:B',{'action_id':'play-land:'+land.ref});self.assertTrue(result.ok,result.summary)
        self.assertTrue(player_has_citys_blessing(session.state.players['B']))
        self.cast(session,'A',aura,[body.ref]);self.assertIsNone(self.resolve(session))
        self.attack(session,{body.ref:'C',other.ref:'C'});self.blockers(session);before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:body.ref}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:C',{'action_id':'block','blocks':{blocker.ref:other.ref}});self.assertTrue(result.ok,result.summary);self.replay(session,load=True)

    def test_runtime_bound_rule_and_dynamic_query_owners_cannot_be_omitted(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(611624060);source=self.add(session.engine,'Herald of Secret Streams');checked=0
        for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
            if CAPABILITY not in program.capability_dependencies:continue
            checked+=1;deps=tuple(c for c in program.capability_dependencies if c!=CAPABILITY)
            changed=replace(program,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            bound=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY,bound['blockers'])
        self.assertGreater(checked,0)

    def test_current_binding_reacts_to_control_phasing_giver_presence_and_fails_omission_mutant(self):
        from quorune.declaration_fragments import DeclarationRequirementTemplate,DeclarationRestrictionTemplate
        session,giver,body,_blocker,_aura,_private=self.scene(611624070)
        self.assertTrue(any(isinstance(f,BoundStaticDeclarationRulesSpec) for f in session.engine._effective_ability_fragments(giver)))
        self.assertFalse(any(isinstance(f,(BoundStaticDeclarationRulesSpec,DeclarationRequirementTemplate,DeclarationRestrictionTemplate))
            for f in session.engine._effective_ability_fragments(body)))
        def witness():self.assertTrue(current_bound_declaration_rules(session.engine,body,error_type=ValueError))
        witness()
        reader=session.engine._effective_ability_fragments
        with patch.object(session.engine,'_effective_ability_fragments',side_effect=lambda card,**kwargs:() if card.object_id==giver.object_id else reader(card,**kwargs)),self.assertRaises(AssertionError):witness()
        session.engine.change_control(body.object_id,'C',reason='Bound rule current controller fixture');self.assertFalse(current_bound_declaration_rules(session.engine,body,error_type=ValueError))
        session.engine.change_control(giver.object_id,'C',reason='Bound rule giver controller fixture');witness()
        giver=session.state.cards[giver.object_id];giver.phased_out=True;self.assertFalse(current_bound_declaration_rules(session.engine,body,error_type=ValueError));giver.phased_out=False;witness()


@bind_witness_methods(
    BoundStaticDeclarationNativeTests, "session", "add", "prepare", "cast_for", "action", "priority",
    "checkpoint", "resolve", "replay", "assert_closed", "until", "stats",
)
class AttachedCreatureRestrictionTests(unittest.TestCase):
    """The Aura supplies the declaration rule, even when the creature loses its abilities."""

    register_fixture_cards_on_add = True
    tearDownClass = native_database_teardown()

    originals = (
        ("66bee79a-7e47-4fc4-ba07-323cd2de6261", "Fog on the Barrow-Downs", "{2}{W}", 3.0,
         "2026-08-14", "W", ["Enchant"],
         "Enchant creature\nEnchanted creature is a Spirit and can't attack or block. (It loses all "
         "other creature types.)",
         {"alchemy", "future", "oldschool", "penny", "pioneer", "predh", "premodern",
          "standard", "standardbrawl"}),
        ("d8b5de6d-8654-4550-bccb-79de6cbef4d5", "Retro-Mutation", "{2}{U}", 3.0,
         "2026-03-06", "U", ["Enchant", "Flash"],
         "Flash\nEnchant creature\nEnchanted creature is a Turtle with base power and toughness 0/1. It "
         "can't attack and loses all abilities. (It also loses all other creature types.)",
         {"oldschool", "predh", "premodern"}),
        ("ba11db54-149d-427e-b9ff-d1e29bbcbb11", "Stasis Cocoon", "{1}{W}", 2.0,
         "2004-06-04", "W", ["Enchant"],
         "Enchant artifact\nEnchanted artifact can't attack or block, and its activated abilities can't "
         "be activated.",
         {"alchemy", "brawl", "competitivebrawl", "future", "gladiator", "historic",
          "oldschool", "pioneer", "premodern", "standard", "standardbrawl", "timeless"}),
        ("663e120a-a74f-47fb-aa0a-9d1a75db626e", "De-evolve", "{1}{B}", 2.0,
         "2026-11-13", "B", ["Enchant", "Threshold"],
         "Enchant creature\nEnchanted creature gets -4/-0, can't block, and is a Salamander. (It loses "
         "all other creature types.)\nThreshold — At the beginning of each upkeep, if there are seven or "
         "more cards in your graveyard, exile enchanted creature.",
         {"alchemy", "oldschool", "pauper", "paupercommander", "predh",
          "premodern"}),
    )
    # Land, creature subtype, final stats and prohibited declarations on a Rabbit Battery.
    results = {
        "Fog on the Barrow-Downs": ("Plains", "spirit", (1, 1), ("attack", "block")),
        "Retro-Mutation": ("Island", "turtle", (0, 1), ("attack",)),
        "Stasis Cocoon": ("Plains", "rabbit", (1, 1), ("attack", "block")),
        "De-evolve": ("Swamp", "salamander", (-3, 1), ("block",)),
    }

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        formats = ("alchemy brawl commander competitivebrawl duel future gladiator historic legacy modern "
                   "oathbreaker oldschool pauper paupercommander penny pioneer predh premodern standard "
                   "standardbrawl timeless tlr vintage").split()
        cards = [
            {"oracle_id": oid, "name": name, "mana_cost": mana, "cmc": cmc, "type_line": "Enchantment — Aura",
             "oracle_text": text, "colors": [color], "color_identity": [color], "keywords": keywords,
             "power": None, "toughness": None, "loyalty": None, "defense": None,
             "layout": "normal", "released_at": date, "produced_mana": [], "faces": [],
             "legalities": {fmt: "not_legal" if fmt in excluded else "legal" for fmt in formats}}
            for oid, name, mana, cmc, date, color, keywords, text, excluded in cls.originals
        ]
        rulings = [
            {"oracle_id": "d8b5de6d-8654-4550-bccb-79de6cbef4d5", "published_at": "2026-01-27", "source": "wotc",
             "comment": "Effects that modify the creature's power and/or toughness, such as the effect of "
                        "Karai's Technique, will apply to the creature no matter when they started to take "
                        "effect. The same is true for counters that change its power and/or toughness and "
                        "effects that switch its power and toughness."},
            {"oracle_id": "d8b5de6d-8654-4550-bccb-79de6cbef4d5", "published_at": "2026-01-27", "source": "wotc",
             "comment": "Retro-Mutation overwrites all previous effects that set the creature's base power "
                        "and toughness to specific values. Any power- or toughness-setting effects that start "
                        "to apply afterward will overwrite this effect."},
            {"oracle_id": "ba11db54-149d-427e-b9ff-d1e29bbcbb11", "published_at": "2016-06-08", "source": "wotc",
             "comment": "Activated abilities contain a colon. They’re generally written “[Cost]: [Effect].” "
                        "Some keywords are activated abilities and will have colons in their reminder text."},
            {"oracle_id": "663e120a-a74f-47fb-aa0a-9d1a75db626e", "published_at": "2026-10-07", "source": "wotc",
             "comment": "De-evolve's threshold ability checks your graveyard at the moment it would trigger "
                        "to see if there are seven or more cards in your graveyard. If there aren't, the "
                        "ability won't trigger at all. If it does trigger, the ability will check again as it "
                        "resolves. If there aren't seven or more cards in your graveyard at that time, the "
                        "ability won't resolve and its effect won't happen."},
        ]
        source = folder / "attached-restrictions.json"
        source.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, filename + "-cards.json", names)
            for filename, names in (
                ("bound-static-declaration", {"Island", "Plains", "Kasmina's Transmutation"}),
                ("reconfigure", {"Rabbit Battery"}), ("madcap-jester", {"Giant Growth", "Swamp"}),
                ("power-toughness-switch", {"Twisted Image"}), ("seeds-of-innocence", {"Gold Myr"}),
                ("sepulchral-primordial", {"Tormod's Crypt"}),
                ("controlled-attachment-batch", {"Ardenn, Intrepid Archaeologist"}),
            )
        ]
        path = folder / "attached-restrictions.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Attached restrictions")

    def _land(self, game, name, count, *, seat="A"):
        for index in range(count):
            self.add(game.engine, name, seat=seat, ref=f"mana-{seat}-{name}-{index}")

    def _scene(self, name, seed, *, seat="B", extra=0):
        game = self.session(seed)
        aura = self.add(game.engine, name, zone="hand")
        host = self.add(game.engine, "Rabbit Battery", seat=seat, ref="recipient")
        host.acquired_control_turn_count = -1
        land, *_ = self.results[name]
        self._land(game, land, int(self.db.lookup(name).mana_value) + extra)
        return game, aura, host

    def _cast(self, game, spell, target, *, seat="A"):
        self.cast_for(game, seat, spell, [target.ref])
        self.assertIsNone(self.resolve(game))

    def _reload(self, game):
        resumed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        return resumed

    def _check_recipient(self, game, aura, host):
        current = game.state.cards[host.object_id]
        self.assertEqual(host.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertIn(aura.object_id, current.attachments)
        _, subtype, stats, _ = self.results[aura.printed_name]
        kinds, subtypes, _ = game.engine._effective_type_parts(current)
        self.assertEqual({"artifact", "creature"}, kinds)
        self.assertEqual({"equipment", subtype}, subtypes)
        self.assertEqual(stats, self.stats(game, current))
        self.assertEqual(aura.printed_name != "Retro-Mutation", "haste" in game.engine._combat_keywords(current))

    def test_printed_auras_keep_each_declaration_and_characteristic_owner(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.semantic_runtime.ability_fragments import DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID
        from test_controller_creature_keyword_absence import register_card

        neighbors = {
            "Fog on the Barrow-Downs": ("attack or block.", "attack or block unless you pay {2}."),
            "Retro-Mutation": ("loses all abilities.", "loses all abilities except flying."),
            "Stasis Cocoon": ("be activated.", "be activated unless they're mana abilities."),
            "De-evolve": ("can't block,", "can't block creatures with flying,"),
        }
        for oid, name, *_ in self.originals:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oid, record.oracle_id)
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = (row for row in ir.faces[0].nodes
                         if "combat.declaration.typed_components" in row.capability_dependencies)
                original = next(line for line in record.oracle_text.splitlines() if line.startswith("Enchanted "))
                self.assertEqual(original, record.oracle_text[node.span.start:node.span.end])
                bound, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                programs = semantics.programs_for_oracle(oid)
                self.assertTrue(any("attachment.aura.simple_object" in p.capability_dependencies for p in programs))
                program, = (p for p in programs if "combat.declaration.typed_components" in p.capability_dependencies)
                self.assertEqual("characteristics.evaluate", program.event)
                restriction, = [h for h in program.handlers if h["handler_id"] == DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID]
                rule = ability_fragment_from_dict(restriction["fragment"])
                self.assertEqual(("attached", self.results[name][3]), (rule.scope, rule.declarations))
                sibling, = [h for h in program.handlers if h["handler_id"] != DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID]
                if name == "Stasis Cocoon":
                    owner = "activation.restriction.attached_static_rule"
                    activation = ability_fragment_from_dict(sibling["fragment"])
                    self.assertEqual(("attached", "all"), (activation.relation, activation.scope))
                else:
                    owner = "continuous.characteristics.fixed_public_setting"
                    self.assertEqual("attached", sibling["target"]["kind"])
                    remove, add = sibling["modifier"]["type_operations"]
                    self.assertEqual(("remove_types", "subtypes"), (remove["op"], remove["field"]))
                    self.assertEqual(("add_types", "subtypes", [self.results[name][1].title()]),
                                     (add["op"], add["field"], add["values"]))
                for dependency in ("combat.declaration.typed_components", owner):
                    self.assertIn(dependency, program.capability_dependencies)
                    remaining = [d for d in program.capability_dependencies if d != dependency]
                    missing = replace(program, capability_dependencies=remaining,
                                      capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
                    denied = bind_semantic_program_runtime(missing, capability_registry=self.registry,
                                                           profile="commander_review")
                    self.assertFalse(denied["strict"], denied)
                    self.assertIn("capability:undeclared_runtime_dependency:" + dependency, denied["blockers"])
                before, after = neighbors[name]
                unknown = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(unknown, capability_registry=self.registry,
                                                   capability_profile="commander_review").material_residuals)

    def test_restrictions_follow_the_enchanted_attacker_on_each_printed_aura(self):
        for index, (name, (_, _, _, prohibited)) in enumerate(self.results.items()):
            with self.subTest(name=name):
                active = "B" if name == "Retro-Mutation" else "A"
                defender = "A" if active == "B" else "B"
                game, aura, host = self._scene(name, 611626000 + index, seat=active)
                other = self.add(game.engine, "Grizzly Bears", seat=active, ref="independent")
                other.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game, aura, host, active=active, actor=active)
                self._cast(game, aura, host)
                game = self._reload(game)
                self._check_recipient(game, aura, host)
                self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
                pilot = "pilot:" + active
                ctx = game.packet(pilot, full=True)["decision"]["ctx"]
                domains = ctx["declaration_constraints"]["domains"]
                self.assertIn(defender, domains[other.ref])
                self.assertEqual("attack" not in prohibited, defender in domains.get(host.ref, ()))
                command = {"action_id": "attack", "attackers": {host.ref: defender}}
                if "attack" in prohibited:
                    assert_rejected_action_preserves_state_hash(self, game, pilot, command)
                    command["attackers"] = {other.ref: defender}
                scenario.accepted_action(self, game.act, pilot, command)
                chosen = other if "attack" in prohibited else host
                self.assertEqual(defender, game.state.combat.attackers[chosen.object_id])
                self._reload(game)

    def test_no_block_is_independent_of_no_attack_and_losing_abilities(self):
        from inherited_composition_fixture import InheritedNativeFixture

        for index, (name, (_, _, _, prohibited)) in enumerate(self.results.items()):
            with self.subTest(name=name):
                game, aura, host = self._scene(name, 611626010 + index)
                attacker = self.add(game.engine, "Grizzly Bears", ref="attacker")
                attacker.acquired_control_turn_count = -1
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-blocker")
                scenario.prepare_checkpoint(self, game, aura, host)
                self._cast(game, aura, host)
                self._check_recipient(game, aura, host)
                InheritedNativeFixture.attack(self, game, [(attacker, "B")])
                self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
                legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                self.assertIn(attacker.ref, legal[other.ref])
                self.assertEqual("block" not in prohibited, attacker.ref in legal.get(host.ref, ()))
                command = {"action_id": "block", "blocks": {host.ref: attacker.ref}}
                if "block" in prohibited:
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                    command["blocks"] = {other.ref: attacker.ref}
                scenario.accepted_action(self, game.act, "pilot:B", command)
                chosen = other if "block" in prohibited else host
                self.assertEqual([chosen.object_id], game.state.combat.blockers[attacker.object_id])
                self._reload(game)

    def test_illegal_announcement_and_departed_target_cannot_install_a_rule(self):
        from inherited_composition_fixture import InheritedNativeFixture

        for index, name in enumerate(self.results):
            with self.subTest(name=name):
                game, aura, host = self._scene(name, 611626020 + index)
                other = self.add(game.engine, "Grizzly Bears", ref="untouched")
                bounce = self.add(game.engine, "Unsummon", zone="hand", seat="C", ref="private-response")
                self._land(game, "Island", 1, seat="C")
                scenario.prepare_checkpoint(self, game, aura, host, bounce)
                action = self.action(game, "A", aura)
                wrong = other.ref if name == "Stasis Cocoon" else "mana-C-Island-0"
                self.assertNotIn(wrong, action["target_schema"]["legal_refs"])
                self.assertNotIn(bounce.ref, json.dumps(game.packet("pilot:A", full=True)))
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                    "action_id": action["id"], "targets": [wrong], "pay": "auto",
                })
                self.cast_for(game, "A", aura, [host.ref])
                self.cast_for(game, "C", bounce, [host.ref])
                InheritedNativeFixture.resolve_top(self, game)
                game = self._reload(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[host.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                self.assertIsNone(game.state.cards[aura.object_id].attached_to)
                self.assertEqual((2, 2), self.stats(game, other))
                self._reload(game)

    def test_fog_follows_aura_reattachment_and_leaves_the_first_creature_free(self):
        game, aura, original = self._scene("Fog on the Barrow-Downs", 611626030, seat="A")
        ardenn = self.add(game.engine, "Ardenn, Intrepid Archaeologist")
        new = self.add(game.engine, "Grizzly Bears", ref="second-host")
        new.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, aura, original, ardenn)
        self._cast(game, aura, original)
        self._check_recipient(game, aura, original)
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [new.ref]})
        self.resolve(game)
        game = self._reload(game)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [aura.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(new.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual({"rabbit", "equipment"}, game.engine._effective_type_parts(game.state.cards[original.object_id])[1])
        self.assertEqual({"spirit"}, game.engine._effective_type_parts(game.state.cards[new.object_id])[1])
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "attack", "attackers": {new.ref: "B"},
        })
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "attack", "attackers": {original.ref: "B"}})
        self._reload(game)

    def test_retro_mutation_sets_base_by_timestamp_before_bonuses_counters_and_switching(self):
        game, aura, host = self._scene("Retro-Mutation", 611626031, extra=4)
        earlier = self.add(game.engine, "Kasmina's Transmutation", zone="hand", ref="earlier-base")
        later = self.add(game.engine, "Kasmina's Transmutation", zone="hand", ref="later-base")
        growth = self.add(game.engine, "Giant Growth", seat="C", zone="hand")
        switch = self.add(game.engine, "Twisted Image", seat="B", zone="hand")
        self._land(game, "Island", 1, seat="B")
        self._land(game, "Forest", 1, seat="C")
        host.counters["+1/+1"] = 1
        scenario.prepare_checkpoint(self, game, aura, host, earlier, later, growth, switch)
        self._cast(game, earlier, host)
        self._cast(game, growth, host, seat="C")
        self.assertEqual((5, 5), self.stats(game, host))
        self._cast(game, aura, host)
        self.assertEqual((4, 5), self.stats(game, host))
        game = self._reload(game)
        self._cast(game, switch, host, seat="B")
        self.assertEqual((5, 4), self.stats(game, host))
        self._cast(game, later, host)
        self.assertEqual((5, 5), self.stats(game, host))
        self._reload(game)

    def test_stasis_blocks_mana_and_nonmana_activations_until_the_aura_leaves(self):
        from test_attached_stat_activation_prohibition import AttachedStatActivationProhibitionTests as actions

        for index, name in enumerate(("Gold Myr", "Tormod's Crypt")):
            with self.subTest(name=name):
                game = self.session(611626040 + index)
                aura = self.add(game.engine, "Stasis Cocoon", zone="hand")
                remove = self.add(game.engine, "Disenchant", zone="hand")
                host = self.add(game.engine, name, seat="B", ref="bound-artifact")
                other = self.add(game.engine, name, seat="B", ref="free-artifact")
                for card in (host, other):
                    card.acquired_control_turn_count = -1
                self._land(game, "Plains", 4)
                scenario.prepare_checkpoint(self, game, aura, remove, host, actor="B", active="A")
                original = actions.activation_offer(self, game, "B", host)
                self.assertIsNotNone(original)
                command = {"action_id": original["id"], "pay": "auto"}
                if name == "Gold Myr":
                    command["mana_output"] = {"W": 1}
                else:
                    command["targets"] = ["A"]
                self._cast(game, aura, host)
                self.assertEqual(host.object_id, game.state.cards[aura.object_id].attached_to)
                self.assertIsNone(actions.activation_offer(self, game, "B", host))
                self.assertIsNotNone(actions.activation_offer(self, game, "B", other))
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                self.assertFalse(game.state.cards[host.object_id].tapped)
                game = self._reload(game)
                self._cast(game, remove, aura)
                self.assertEqual(original["id"], actions.activation_offer(self, game, "B", host)["id"])
                scenario.accepted_action(self, game.act, "pilot:B", command)
                if name == "Gold Myr":
                    self.assertEqual(1, game.state.players["B"].mana_pool["W"])
                    self.assertTrue(game.state.cards[host.object_id].tapped)
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[host.object_id].zone)
                    self.assertEqual("exile", game.state.cards[aura.object_id].zone)
                self._reload(game)

    def test_de_evolve_checks_threshold_at_the_opponents_upkeep_and_again_on_resolution(self):
        from test_attached_stat_activation_prohibition import AttachedStatActivationProhibitionTests as actions

        for index, (count, respond) in enumerate(((6, False), (7, False), (7, True))):
            with self.subTest(graveyard=count, respond=respond):
                game, aura, host = self._scene("De-evolve", 611626050 + index)
                crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
                for i in range(count):
                    self.add(game.engine, "Plains", zone="graveyard", ref=f"threshold-{i}")
                scenario.prepare_checkpoint(self, game, aura, host, crypt)
                self._cast(game, aura, host)
                self._check_recipient(game, aura, host)
                self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "upkeep")
                self.assertEqual(int(count >= 7), actions.trigger_count(self, game, aura))
                if respond:
                    action = actions.activation_offer(self, game, "B", crypt)
                    scenario.accepted_action(self, game.act, "pilot:B", {
                        "action_id": action["id"], "targets": ["A"], "pay": "auto",
                    })
                    actions.resolve_top(self, game)
                    self.assertFalse(game.state.players["A"].zones["graveyard"])
                    self.assertEqual(1, actions.trigger_count(self, game, aura))
                game = self._reload(game)
                self.assertIsNone(self.resolve(game))
                if count == 7 and not respond:
                    self.assertEqual("exile", game.state.cards[host.object_id].zone)
                    self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                else:
                    self._check_recipient(game, aura, host)
                self._reload(game)


_ANTHEM_COMMON = {
    "power": None, "toughness": None, "loyalty": None, "defense": None,
    "layout": "normal", "produced_mana": [], "faces": [],
}
_ANTHEM_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            **_ANTHEM_COMMON, "oracle_id": "4a09536e-dfc1-4b15-adc1-07ef866ebda0", "name": "Wall Crawl",
            "mana_cost": "{3}{G}", "cmc": 4.0, "type_line": "Enchantment", "released_at": "2025-09-26",
            "colors": ["G"], "color_identity": ["G"], "keywords": [],
            "oracle_text": "When this enchantment enters, create a 2/1 green Spider creature token with reach, "
                           "then you gain 1 life for each Spider you control.\n"
                           "Spiders you control get +1/+1 and can't be blocked by creatures with defender.",
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
                "timeless": "legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            **_ANTHEM_COMMON, "oracle_id": "df82b67f-f685-4278-a108-f3689a3a121b",
            "name": "Infiltrator's Magemark", "mana_cost": "{2}{U}", "cmc": 3.0,
            "type_line": "Enchantment — Aura", "released_at": "2005-08-22",
            "colors": ["U"], "color_identity": ["U"], "keywords": ["Enchant"],
            "oracle_text": "Enchant creature\nCreatures you control that are enchanted get +1/+1 "
                           "and can't be blocked except by creatures with defender.",
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
                "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "not_legal",
                "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [],
}


@bind_witness_methods(BoundStaticDeclarationNativeTests, "attack", "blockers")
@bind_witness_methods(
    AttachedCreatureRestrictionTests, "session", "add", "prepare", "cast_for", "action", "priority",
    "checkpoint", "resolve", "replay", "assert_closed", "until", "stats", "_land", "_cast", "_reload",
)
class QueryAnthemDeclarationTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    tearDownClass = native_database_teardown()

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "query-anthems.json"
        source.write_text(json.dumps(_ANTHEM_FIXTURE), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, filename + "-cards.json", names)
            for filename, names in (
                ("attacking-player-quantity", {"Giant Spider", "Island", "Plains"}),
                ("additional-continuous-carriers", {"Wall of Wood"}),
                ("fixed-public-state-characteristics", {"Turn to Frog"}),
                ("benevolent-blessing", {"Holy Strength"}), ("recipient-control", {"Donate"}),
            )
        ]
        path = folder / "query-anthems.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Query anthems")

    def test_both_characteristic_and_bound_block_owners_require_the_same_public_query(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        for row in _ANTHEM_FIXTURE["cards"]:
            with self.subTest(name=row["name"]):
                record = self.db.by_oracle_id(row["oracle_id"])
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = (n for n in ir.faces[0].nodes if CAPABILITY in n.capability_dependencies)
                self.assertEqual(row["oracle_text"].splitlines()[1], record.oracle_text[node.span.start:node.span.end])
                bound, semantics = register_card(self.db, self.registry, row["name"])
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                programs = semantics.programs_for_oracle(record.oracle_id)
                program, = (p for p in programs if CAPABILITY in p.capability_dependencies)
                self.assertEqual(2, len(program.handlers))
                anthem, = (h for h in program.handlers if "modifier" in h)
                declaration, = (h for h in program.handlers if "fragment" in h)
                self.assertEqual("continuous.anthem.fixed-query.v2", anthem["handler_id"])
                self.assertEqual({"power": 1, "toughness": 1}, anthem["modifier"])
                spec = ability_fragment_from_dict(declaration["fragment"])
                self.assertIsInstance(spec, BoundStaticDeclarationRulesSpec)
                self.assertEqual(("fixed_query", "source_controller", False),
                                 (spec.scope, spec.controller, spec.exclude_source))
                self.assertEqual({"target_controller": spec.controller, "predicate": spec.query.to_dict(),
                                  "exclude_source": spec.exclude_source}, anthem["condition"])
                rule, = spec.rules
                self.assertEqual(("source_option", ("block",), "prohibit"), (rule.scope, rule.declarations, rule.mode))
                if "Enchant" in row["keywords"]:
                    self.assertTrue(any("attachment.aura.simple_object" in p.capability_dependencies for p in programs))
                    self.assertEqual(("creature",), spec.query.types_all)
                    self.assertIs(True, spec.query.state_predicate.enchanted)
                    self.assertEqual(((), ("Defender",)), (rule.subject.keywords_any, rule.subject.keywords_none))
                else:
                    self.assertEqual(("spider",), spec.query.subtypes_all)
                    self.assertEqual((("Defender",), ()), (rule.subject.keywords_any, rule.subject.keywords_none))
                for dependency in (CAPABILITY, "continuous.power_toughness.fixed_anthem"):
                    self.assertIn(dependency, program.capability_dependencies)
                    deps = tuple(d for d in program.capability_dependencies if d != dependency)
                    closure = self.registry.closure(deps, profile="commander_review").to_dict()
                    missing = replace(program, capability_dependencies=deps, capability_closure=closure)
                    denied = bind_semantic_program_runtime(
                        missing, capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertFalse(denied["strict"], denied)
                    self.assertIn("capability:undeclared_runtime_dependency:" + dependency, denied["blockers"])
                for old, new in (("defender.", "defender unless you pay {1}."),
                                 ("+1/+1 and", "+1/+1 while tapped and")):
                    unknown = replace(record, oracle_text=record.oracle_text.replace(old, new))
                    self.assertTrue(compile_oracle_card(unknown, capability_registry=self.registry,
                                                       capability_profile="commander_review").material_residuals)

    def _recipient(self, game, source, card, stats, receives):
        current = game.state.cards[card.object_id]
        self.assertEqual(stats, self.stats(game, current))
        rules = current_bound_declaration_rules(game.engine, current, error_type=ValueError)
        self.assertEqual(int(receives), sum(giver.object_id == source.object_id for _, giver, _, _ in rules))

    def test_spider_is_counted_after_creation_and_both_effects_follow_the_giver(self):
        from inherited_composition_fixture import InheritedNativeFixture

        game = self.session(611627001)
        source = self.add(game.engine, "Wall Crawl", zone="hand")
        ours = self.add(game.engine, "Giant Spider", ref="ours")
        theirs = self.add(game.engine, "Giant Spider", seat="B", ref="theirs")
        donate = self.add(game.engine, "Donate", zone="hand")
        self._land(game, "Forest", 4)
        self._land(game, "Island", 5)
        scenario.prepare_checkpoint(self, game, source, donate)
        life = game.state.players["A"].life
        self.cast_for(game, "A", source)
        InheritedNativeFixture.resolve_top(self, game)
        self.assertEqual(1, InheritedNativeFixture.trigger_count(self, game, source))
        self.assertEqual(life, game.state.players["A"].life)
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        game = self._reload(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life + 2, game.state.players["A"].life)
        token, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
        self.assertEqual("A", token.controller)
        self.assertEqual(({"creature"}, {"spider"}), game.engine._effective_type_parts(token)[:2])
        self.assertEqual({"G"}, set(game.engine._public_object_query_result(token).colors))
        self.assertIn("reach", game.engine._combat_keywords(token))
        self._recipient(game, source, token, (3, 2), True)
        self._recipient(game, source, ours, (3, 5), True)
        self._recipient(game, source, theirs, (2, 4), False)
        self.cast_for(game, "A", donate, ["B", game.state.cards[source.object_id].ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self._recipient(game, source, token, (2, 1), False)
        self._recipient(game, source, ours, (2, 4), False)
        self._recipient(game, source, theirs, (3, 5), True)
        self.assertEqual(life + 2, game.state.players["A"].life)

    def test_magemark_checks_all_enchanted_creatures_even_when_attached_to_an_opponent(self):
        game = self.session(611627002)
        source = self.add(game.engine, "Infiltrator's Magemark", zone="hand")
        ours = self.add(game.engine, "Grizzly Bears", ref="ours")
        theirs = self.add(game.engine, "Grizzly Bears", seat="B", ref="theirs")
        aura = self.add(game.engine, "Holy Strength", zone="hand")
        destroy = self.add(game.engine, "Disenchant", zone="hand", seat="C")
        self._land(game, "Island", 3)
        self._land(game, "Plains", 4)
        self._land(game, "Plains", 2, seat="C")
        scenario.prepare_checkpoint(self, game, source, aura, destroy)
        action = self.action(game, "A", source)
        self.assertIn(theirs.ref, action["target_schema"]["legal_refs"])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": action["id"], "targets": ["mana-A-Island-0"], "pay": "auto",
        })
        self._cast(game, source, theirs)
        self.assertEqual(theirs.object_id, game.state.cards[source.object_id].attached_to)
        self._recipient(game, source, theirs, (2, 2), False)
        self._recipient(game, source, ours, (2, 2), False)
        self._cast(game, aura, ours)
        game = self._reload(game)
        self._recipient(game, source, ours, (4, 5), True)
        self._recipient(game, source, theirs, (2, 2), False)
        self._cast(game, destroy, game.state.cards[aura.object_id], seat="C")
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual(theirs.object_id, game.state.cards[source.object_id].attached_to)
        self._recipient(game, source, ours, (2, 2), False)
        self._reload(game)

    def test_defender_polarity_uses_current_blocker_abilities_at_declaration(self):
        for index, (name, attacker, land, count, allows_defender) in enumerate((
            ("Wall Crawl", "Giant Spider", "Forest", 4, False),
            ("Infiltrator's Magemark", "Grizzly Bears", "Island", 3, True),
        )):
            with self.subTest(name=name):
                game = self.session(611627010 + index)
                source = self.add(game.engine, name, zone="hand")
                body = self.add(game.engine, attacker, ref="recipient")
                other = self.add(game.engine, "Grizzly Bears", ref="unaffected")
                body.acquired_control_turn_count = other.acquired_control_turn_count = -1
                wall = self.add(game.engine, "Wall of Wood", seat="B", ref="wall")
                changed = self.add(game.engine, "Wall of Wood", seat="B", ref="changed")
                bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="ordinary")
                frog = self.add(game.engine, "Turn to Frog", seat="C", zone="hand")
                private = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="private-growth")
                self._land(game, land, count)
                self._land(game, "Island", 2, seat="C")
                scenario.prepare_checkpoint(self, game, source, frog)
                self.cast_for(game, "A", source, [body.ref] if allows_defender else [])
                self.assertIsNone(self.resolve(game))
                self._recipient(game, source, body, (3, 3) if allows_defender else (3, 5), True)
                self._recipient(game, source, other, (2, 2), False)
                self.attack(game, {body.ref: "B", other.ref: "B"}, seat="A")
                self.assertIn("defender", game.engine._combat_keywords(game.state.cards[changed.object_id]))
                self._cast(game, frog, changed, seat="C")
                self.assertNotIn("defender", game.engine._combat_keywords(game.state.cards[changed.object_id]))
                self.blockers(game)
                game = self._reload(game)
                legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                for blocker, allowed in (
                    (wall, allows_defender), (changed, not allows_defender), (bear, not allows_defender),
                ):
                    self.assertIn(other.ref, legal[blocker.ref])
                    self.assertEqual(allowed, body.ref in legal[blocker.ref])
                    if not allowed:
                        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {
                            "action_id": "block", "blocks": {blocker.ref: body.ref},
                        })
                chosen = wall if allows_defender else changed
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "block", "blocks": {chosen.ref: body.ref, bear.ref: other.ref},
                })
                self.assertEqual([chosen.object_id], game.state.combat.blockers[body.object_id])
                game = self._reload(game)
                self.assertIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))
                for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
                    self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
