from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json,tempfile,unittest
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card,_reviewed_effect_template
from quorune.rules.capabilities import load_default_capability_registry
from quorune.kicked_target_replacement_model import (KICKED_TARGET_REPLACEMENT_CAPABILITY as CAP,
    bound_kicked_replacement_schema,validate_kicked_target_replacement_binding,validate_kicked_target_replacement_instruction)
from quorune.compiler.kicked_target_replacements import kicked_target_replacement_template
from scripts.build_test_database import build_fixture_database
import test_kicked_target_groups as controls
from quorune.rules.evidence_storage import read_evidence_document

NAMES=('Tear Asunder',"Bloodchief's Thirst",'Blood Beckoning')


class KickedTargetReplacementTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=controls.KickedTargetGroupTests.session
    start=controls.KickedTargetGroupTests.start
    add=controls.KickedTargetGroupTests.add
    ready=controls.KickedTargetGroupTests.ready
    prepare=controls.KickedTargetGroupTests.prepare
    checkpoint=controls.KickedTargetGroupTests.checkpoint
    resolve=controls.KickedTargetGroupTests.resolve
    replay=controls.KickedTargetGroupTests.replay
    binding=controls.KickedTargetGroupTests.binding
    priority=controls.KickedTargetGroupTests.priority
    private_replay=controls.KickedTargetGroupTests.private_replay
    private=controls.KickedTargetGroupTests.private
    reject=controls.KickedTargetGroupTests.reject
    cast=controls.KickedTargetGroupTests.cast
    stats=controls.KickedTargetGroupTests.stats

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'kicked-target-replacements.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/kicked-target-replacement-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Paid replacement targets',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temp.cleanup()

    def test_two_branch_codecs_keep_complete_domains_and_refuse_conflicting_counts_unknown_or_unbound_results(self):
        text='Exile target artifact or enchantment. If this spell was kicked, exile target nonland permanent instead.'
        result=kicked_target_replacement_template(text,compile_component=lambda t:_reviewed_effect_template(t,card_name='Witness'))
        self.assertIsNotNone(result);wrapper=result[1][0];binding=wrapper['target_binding']
        self.assertEqual(['artifact','enchantment'],bound_kicked_replacement_schema(binding,False)['types_any'])
        self.assertEqual(['land'],bound_kicked_replacement_schema(binding,True)['types_none'])
        for value in (None,1,'kicked'):
            with self.assertRaises(ValueError):bound_kicked_replacement_schema(binding,value)
        for update in ({'schema_version':True},{'normal':{}},{'unknown':0},{'kicked':binding['normal']}):
            with self.assertRaises(ValueError):validate_kicked_target_replacement_binding({**binding,**update})
        drift=deepcopy(binding);drift['kicked']['up_to']=2
        with self.assertRaises(ValueError):validate_kicked_target_replacement_binding(drift)
        for update in ({'schema_version':True},{'cast_fact':1},{'unknown':1},{'effects':[{'op':'draw','player':'$controller','count':1}]}):
            with self.assertRaises(ValueError):validate_kicked_target_replacement_instruction({**wrapper,**update})
        for text in ['Exile target artifact. If this spell was kicked, exile target artifact instead.',
                'Draw a card. If this spell was kicked, destroy target creature instead.',
                'Destroy target creature. If this spell was kicked, destroy any number of target creatures instead.']:
            self.assertIsNone(kicked_target_replacement_template(text,compile_component=lambda t:_reviewed_effect_template(t,card_name='Witness')))

    def test_three_originals_have_complete_normal_registration_and_independent_both_branch_minima(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s=self.start(793000)
        for name in NAMES:
            c=self.add(s.engine,name,zone='hand');bound=self.binding(s,c);self.assertTrue(bound['strict_capability_ready'],(name,bound['blockers']))
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=self.registry,capability_profile='commander_review')
            self.assertEqual('exact',ir.status,(name,ir.material_residuals))
            p=next(p for p in s.engine.semantics.programs_for_oracle(c.oracle_id) if CAP in p.capability_dependencies)
            for cap in p.capability_dependencies:
                deps=tuple(d for d in p.capability_dependencies if d!=cap)
                changed=replace(p,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
                result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
                self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,result['blockers'])

    def test_tear_asunder_paid_domain_is_nonland_and_unpaid_retains_artifact_enchantment(self):
        for kicked in (False,True):
            s=self.start(793010+kicked);source=self.add(s.engine,'Tear Asunder',zone='hand')
            artifact=self.add(s.engine,'Sol Ring',seat='B');creature=self.add(s.engine,'Generic Bound Body',seat='B');land=self.add(s.engine,'Forest',seat='B')
            private=self.private(s);self.ready(s)
            self.reject(s,{'action_id':'cast:'+source.ref,'targets':[land.ref],'pay':'auto',**({'cost_option':'kicked'} if kicked else {})},'A')
            if not kicked:self.reject(s,{'action_id':'cast:'+source.ref,'targets':[creature.ref],'pay':'auto'},'A')
            target=creature if kicked else artifact;self.cast(s,source,[target.ref],kicked=kicked)
            s=self.replay(s,load=True);self.assertIsNone(self.resolve(s));self.assertEqual('exile',s.state.cards[target.object_id].zone)
            self.assertEqual('battlefield',s.state.cards[artifact.object_id if kicked else creature.object_id].zone);self.private_replay(s,private)

    def test_bloodchief_paid_target_removes_only_mana_value_limit(self):
        for kicked in (False,True):
            s=self.start(793020+kicked);source=self.add(s.engine,"Bloodchief's Thirst",zone='hand')
            small=self.add(s.engine,'Grizzly Bears',seat='B');large=self.add(s.engine,'Hill Giant',seat='B');artifact=self.add(s.engine,'Sol Ring',seat='B')
            private=self.private(s);self.ready(s)
            self.reject(s,{'action_id':'cast:'+source.ref,'targets':[artifact.ref],'pay':'auto',**({'cost_option':'kicked'} if kicked else {})},'A')
            if not kicked:self.reject(s,{'action_id':'cast:'+source.ref,'targets':[large.ref],'pay':'auto'},'A')
            target=large if kicked else small;self.cast(s,source,[target.ref],kicked=kicked)
            s=self.replay(s,load=True);self.assertIsNone(self.resolve(s));self.assertEqual('graveyard',s.state.cards[target.object_id].zone);self.private_replay(s,private)

    def test_beckoning_paid_count_is_exactly_two_distinct_owned_graveyard_creatures(self):
        for kicked in (False,True):
            s=self.start(793030+kicked);source=self.add(s.engine,'Blood Beckoning',zone='hand')
            first=self.add(s.engine,'Grizzly Bears',zone='graveyard');second=self.add(s.engine,'Hill Giant',zone='graveyard')
            enemy=self.add(s.engine,'Grizzly Bears',seat='B',zone='graveyard',ref='replacement-foreign-grave');artifact=self.add(s.engine,'Sol Ring',zone='graveyard')
            private=self.private(s);self.ready(s)
            invalid=([first.ref] if kicked else [first.ref,second.ref]);self.reject(s,{'action_id':'cast:'+source.ref,'targets':invalid,'pay':'auto',**({'cost_option':'kicked'} if kicked else {})},'A')
            if kicked:
                for refs in ([first.ref,first.ref],[first.ref,enemy.ref],[first.ref,artifact.ref]):self.reject(s,{'action_id':'cast:'+source.ref,'cost_option':'kicked','targets':refs,'pay':'auto'},'A')
            self.cast(s,source,[first.ref,second.ref] if kicked else [first.ref],kicked=kicked)
            s=self.replay(s,load=True);self.assertIsNone(self.resolve(s));self.assertEqual('hand',s.state.cards[first.object_id].zone)
            self.assertEqual('hand' if kicked else 'graveyard',s.state.cards[second.object_id].zone);self.private_replay(s,private)

    def test_one_eligible_card_advertises_unpaid_beckoning_without_paid_branch(self):
        s=self.start(793040);source=self.add(s.engine,'Blood Beckoning',zone='hand');target=self.add(s.engine,'Grizzly Bears',zone='graveyard')
        private=self.private(s);self.ready(s);rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        row=next((a for a in rows if a['id']=='cast:'+source.ref),None);self.assertIsNotNone(row)
        ids={o['id'] for o in row['cost_options']};self.assertIn('normal',ids);self.assertNotIn('kicked',ids)
        self.cast(s,source,[target.ref]);self.assertIsNone(self.resolve(s));self.assertEqual('hand',s.state.cards[target.object_id].zone);self.private_replay(s,private)

    def test_partial_paid_beckoning_loss_returns_survivor_and_does_not_follow_moved_card(self):
        s=self.start(793050);source=self.add(s.engine,'Blood Beckoning',zone='hand');first=self.add(s.engine,'Grizzly Bears',zone='graveyard');second=self.add(s.engine,'Hill Giant',zone='graveyard')
        response=self.add(s.engine,'Purify the Grave',seat='B',zone='hand');s.state.players['B'].mana_pool['W']=1
        private=self.private(s);self.ready(s);self.cast(s,source,[first.ref,second.ref],kicked=True)
        self.cast(s,response,[first.ref],seat='B');s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('exile',s.state.cards[first.object_id].zone);self.assertEqual('hand',s.state.cards[second.object_id].zone);self.private_replay(s,private)

    def test_paid_copy_keeps_replaced_domain_and_count_without_another_price(self):
        s=self.start(793060);source=self.add(s.engine,'Blood Beckoning',zone='hand');copy=self.add(s.engine,'Reverberate',zone='hand')
        cards=[self.add(s.engine,'Grizzly Bears',zone='graveyard',ref='replacement-copy-grave-'+str(i)) for i in range(4)]
        private=self.private(s);self.ready(s);self.cast(s,source,[cards[0].ref,cards[1].ref],kicked=True);before=sum(s.state.players['A'].mana_pool.values())
        self.cast(s,copy,[s.state.stack[-1].ref]);decision=self.resolve(s);self.assertIsNotNone(decision);self.assertEqual('semantic.choice',decision.kind)
        self.reject(s,{'action_id':'choose','targets':[cards[2].ref]},'A');s=self.replay(s,load=True)
        result=s.act('pilot:A',{'action_id':'choose','targets':[cards[2].ref,cards[3].ref]});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s));self.assertTrue(all(s.state.cards[c.object_id].zone=='hand' for c in cards))
        self.assertEqual(before-2,sum(s.state.players['A'].mana_pool.values()));self.private_replay(s,private)

    def test_all_paid_targets_lost_does_not_return_cards_and_keeps_the_paid_cost(self):
        s=self.start(793070);source=self.add(s.engine,'Blood Beckoning',zone='hand')
        cards=[self.add(s.engine,'Grizzly Bears',zone='graveyard',ref='replacement-lost-'+str(i)) for i in range(2)]
        responses=[self.add(s.engine,'Purify the Grave',seat='B',zone='hand',ref='replacement-purify-'+str(i)) for i in range(2)]
        s.state.players['B'].mana_pool['W']=2;private=self.private(s);self.ready(s);before=sum(s.state.players['A'].mana_pool.values())
        self.cast(s,source,[c.ref for c in cards],kicked=True)
        for response,target in zip(responses,cards,strict=True):self.cast(s,response,[target.ref],seat='B')
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s));self.assertTrue(all(s.state.cards[c.object_id].zone=='exile' for c in cards))
        self.assertEqual(before-4,sum(s.state.players['A'].mana_pool.values()));self.assertEqual('graveyard',s.state.cards[source.object_id].zone);self.private_replay(s,private)

    def test_current_reviewed_kicker_view_requires_exact_source_price_and_both_target_effect_branches(self):
        from quorune.oracle_ir import generated_programs
        from quorune.semantics import SemanticRegistry
        from quorune.card_programs.kicker_view_equivalence import shadowed_reviewed_kicker_target_keys
        record=self.db.lookup('Tear Asunder');generated=tuple(generated_programs(self.db,record,trust_level='trusted',capability_registry=self.registry,capability_profile='commander_review'))
        old=next(p for p in SemanticRegistry().programs_for_oracle(record.oracle_id) if p.ability_id=='spell:front')
        self.assertEqual({old.key},shadowed_reviewed_kicker_target_keys(record,generated,(old,)))
        for field in ('source_oracle_hash','source_rulings_hash'):
            changed=replace(old,provenance={**old.provenance,field:'0'*64})
            self.assertEqual(set(),shadowed_reviewed_kicker_target_keys(record,generated,(changed,)))
        changes=[]
        for update in ({'requirements':{'GENERIC':0,'B':1}},{'requirements':{'GENERIC':True,'B':1}},
                {'target_schema':{'zones':['battlefield'],'categories':['permanent'],'count':1,'types_any':['creature']}},
                {'target_schema':None},
                {'target_schema':{'zones':['battlefield'],'categories':['permanent'],'land':False,'count':2}},
                {'effects':[{'op':'destroy','card':'$target.0'}]},{'unknown':0}):
            value=deepcopy(old.cost_schema);value['optional_costs'][0].update(update);changes.append(replace(old,cost_schema=value))
        changes.extend([replace(old,effects=[{'op':'destroy','card':'$target.0'}]),
            replace(old,target_schema={'zones':['battlefield'],'categories':['permanent'],'types_any':['land'],'count':1}),
            replace(old,event_condition={'field':'cast_option','op':'eq','value':'kicked'}),
            replace(old,provenance={**old.provenance,'authored_by':'oracle-ir-v550'})])
        for changed in changes:self.assertEqual(set(),shadowed_reviewed_kicker_target_keys(record,generated,(changed,)))

    def test_fixed_stat_set_replacement_uses_one_or_two_complete_target_programs(self):
        for kicked in (False,True):
            s=self.start(793080+kicked);source=self.add(s.engine,'Generic Kicker Fixed Stat Set',zone='hand')
            first=self.add(s.engine,'Generic Bound Body',ref='replacement-stat-first');second=self.add(s.engine,'Generic Bound Body',seat='B',ref='replacement-stat-second')
            private=self.private(s);self.ready(s)
            self.cast(s,source,[first.ref,second.ref] if kicked else [first.ref],kicked=kicked)
            s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
            self.assertEqual((7,11) if kicked else (5,9),self.stats(s,first))
            self.assertEqual((7,11) if kicked else (2,6),self.stats(s,second));self.private_replay(s,private)

    def test_divine_resilience_switches_only_cardinality_and_resolves_through_replay(self):
        # CR 702.33 and 601.2 require selecting Kicker before choosing the
        # target count. The paid grant can select zero or any number of
        # distinct creatures controlled by the caster.
        for kicked, count in ((False, 1), (True, 0), (True, 9)):
            with self.subTest(kicked=kicked, count=count):
                s = self.start(793100 + int(kicked) + count)
                spell = self.add(s.engine, "Divine Resilience", zone="hand")
                creatures = [
                    self.add(s.engine, "Generic Bound Body", ref=f"divine-friendly-{index}")
                    for index in range(10)
                ]
                opponent = self.add(s.engine, "Generic Bound Body", seat="B")
                private = self.private(s)
                self.ready(s)
                binding = self.binding(s, spell)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
                if kicked:
                    command["cost_option"] = "kicked"
                self.reject(s, {**command, "targets": [opponent.ref]}, "A")
                invalid = [creatures[0].ref] * 2 if kicked else []
                self.reject(s, {**command, "targets": invalid}, "A")
                self.cast(s, spell, [card.ref for card in creatures[:count]], kicked=kicked)
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                for index, creature in enumerate(creatures):
                    live = s.state.cards[creature.object_id]
                    self.assertEqual(index < count, "indestructible" in s.engine._combat_keywords(live))
                self.assertNotIn("indestructible", s.engine._combat_keywords(s.state.cards[opponent.object_id]))
                self.private_replay(s, private)

    def test_unrestricted_kicker_keyword_grant_rejects_changed_result_or_recipient(self):
        from types import SimpleNamespace

        from quorune.rules.capabilities import capability_dependencies_for_node
        from quorune.rules.fixed_homogeneous_target_set_capability_shapes import (
            announced_target_runtime_dependencies,
        )

        text = ("Target creature you control gains indestructible until end of turn. "
                "If this spell was kicked, instead any number of target creatures you control "
                "gain indestructible until end of turn.")
        compile_component = lambda body: _reviewed_effect_template(body, card_name="Witness")
        result = kicked_target_replacement_template(text, compile_component=compile_component)
        self.assertIsNotNone(result)
        wrapper, = result[1]
        self.assertEqual(2, wrapper["target_binding"]["schema_version"])
        self.assertTrue({CAP, "target.cardinality.any_number",
                         "continuous.resolution.fixed_target_characteristic_set",
                         "resolution.effect.fixed_cast_fact"}.issubset(capability_dependencies_for_node(
            effects=(wrapper,), target_schema=result[2], mechanic_ids=result[3],
        )))
        program = SimpleNamespace(
            effects=(wrapper,), target_schema=result[2], coverage=result[3],
            handlers=(), capability_dependencies=(),
        )
        self.assertTrue({CAP, "target.cardinality.any_number",
                         "continuous.resolution.fixed_characteristics_until_end_of_turn",
                         "continuous.resolution.fixed_target_characteristic_set"}.issubset(
            announced_target_runtime_dependencies(program),
        ))
        malformed = deepcopy(wrapper)
        malformed["effects"][0]["announced_target_count"] = False
        self.assertEqual((), capability_dependencies_for_node(
            effects=(malformed,), target_schema=result[2], mechanic_ids=result[3],
        ))
        program.effects = (malformed,)
        with self.assertRaisesRegex(ValueError, "complete normal and paid target branches"):
            announced_target_runtime_dependencies(program)
        for change in (text.replace("gain indestructible", "gain flying"),
                       text.replace("creatures you control", "creatures an opponent controls")):
            self.assertIsNone(kicked_target_replacement_template(change, compile_component=compile_component))

    def test_verified_withdrawal_and_fresh_source_or_forced_unpaid_schema_omissions_reject(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from scripts.update_capability_evidence import build_index,discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');next(c for c in raw['capabilities'] if c['id']==CAP).update(status='blocked',blockers=['withdrawn replaced targets'],dependency_fail_closed_status='not_run')
        registry=CapabilityRegistry(raw);decl=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        index=build_index(registry_value=raw,declaration_source=decl,discovered_test_ids=set(discover_tests(ROOT).values()));registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
        ir=compile_oracle_card(self.db.lookup('Tear Asunder'),capability_registry=registry,capability_profile='commander_review');blocks=[b for r in ir.material_residuals for b in r.blockers]
        self.assertTrue(any('status:'+CAP+':blocked' in b for b in blocks),blocks);self.assertFalse(any('evidence_index:unverified' in b for b in blocks))
        method='test_three_originals_have_complete_normal_registration_and_independent_both_branch_minima'
        with patch('quorune.compiler.kicked_target_replacements.kicked_target_replacement_template',return_value=None):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        method='test_tear_asunder_paid_domain_is_nonland_and_unpaid_retains_artifact_enchantment'
        original=bound_kicked_replacement_schema
        with patch('quorune.kicked_target_replacement_model.bound_kicked_replacement_schema',side_effect=lambda value,kicked:original(value,False)):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        method='test_three_originals_have_complete_normal_registration_and_independent_both_branch_minima'
        with patch('quorune.card_programs.kicker_view_equivalence.shadowed_reviewed_kicker_target_keys',return_value=set()):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

class KickedCreaturePhasingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "kicked-creature-phasing.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "kicked-creature-phasing-cards.json"], path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Kicked creature phasing",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_exact_phasing_branches_keep_separate_targets_and_derive_their_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import generated_programs
        from quorune.phasing_model import (
            TARGET_PLAYER_CREATURE_PHASE_OUT_CAPABILITY, target_player_creature_phase_out_effect,
        )
        from quorune.replacement.immutable import thaw_value

        card = self.db.lookup("Galadriel's Dismissal")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = (item for item in generated_programs(self.db, card, trust_level="trusted", **options)
                    if item.ability_id == "spell:front" and item.effects)
        wrapper, = thaw_value(tuple(program.effects))
        self.assertEqual(11, wrapper["schema_version"])
        self.assertEqual(["creature"], wrapper["target_binding"]["normal"]["types_any"])
        self.assertEqual(["player"], wrapper["target_binding"]["kicked"]["categories"])
        self.assertEqual([target_player_creature_phase_out_effect()], wrapper["effects"])
        self.assertIn(TARGET_PLAYER_CREATURE_PHASE_OUT_CAPABILITY, program.capability_dependencies)
        self.assertTrue(bind_semantic_program_runtime(program, profile="commander_review",
                                                       capability_registry=self.registry)["strict"])
        invalid = deepcopy(wrapper)
        invalid["target_binding"]["kicked"]["player_relation"] = "opponent"
        modified = replace(program, effects=[invalid], target_schema=invalid["target_binding"]["kicked"])
        self.assertFalse(bind_semantic_program_runtime(
            modified, profile="commander_review", capability_registry=self.registry,
        )["strict"])
        malformed = {**target_player_creature_phase_out_effect(), "player": "$controller"}
        with patch("quorune.phasing_model.target_player_creature_phase_out_effect", return_value=malformed):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def checked_action(self, game, seat, **command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def rejected(self, game, seat, **command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{seat}", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def cast_dismissal(self, game, source, target, *, kicked):
        available = sum(game.state.players["A"].mana_pool.values())
        self.checked_action(
            game, "A", action_id=f"cast:{source.ref}", pay="auto",
            cost_option="kicked" if kicked else "normal", targets=[target],
        )
        self.assertEqual(available - (4 if kicked else 1), sum(game.state.players["A"].mana_pool.values()))
        spell, = game.state.stack
        self.assertIs(kicked, spell.context.get("kicked"))
        return spell

    def test_copies_keep_paid_and_unpaid_domains_and_phase_the_current_group(self):
        from quorune.attachments import attach_objects

        for kicked in (False, True):
            with self.subTest(kicked=kicked):
                game = self.session(702260103 + kicked)
                source = self.add(game.engine, "Galadriel's Dismissal", zone="hand")
                copying = self.add(game.engine, "Twincast", zone="hand")
                sailor = self.add(game.engine, "Grizzly Bears", seat="B", ref="dismiss-b-target")
                companion = self.add(game.engine, "Grizzly Bears", seat="B", ref="dismiss-b-second")
                other = self.add(game.engine, "Grizzly Bears", seat="C", ref="dismiss-c-target")
                another = self.add(game.engine, "Grizzly Bears", seat="C", ref="dismiss-c-second")
                outside = self.add(game.engine, "Grizzly Bears", seat="D", ref="dismiss-d-outside")
                artifact = self.add(game.engine, "Sol Ring", seat="B", ref="dismiss-b-artifact")
                equipment = self.add(game.engine, "Bonesplitter", seat="D", ref="dismiss-external-equipment")
                attach_objects(game.state.cards, equipment, sailor,
                               source_timestamp=equipment.zone_timestamp, players=game.state.players)
                sailor.counters["+1/+1"] = 1
                original_identity = sailor.logical_object_id
                arrival = self.add(game.engine, "Ambush Viper", seat="B", zone="hand") if kicked else None
                self.assert_closed(game, source)
                self.prepare(game, mana={"W": 6, "U": 2})
                if kicked:
                    game.state.players["B"].mana_pool.update({"C": 1, "G": 1})
                self.checkpoint(game)

                option = "kicked" if kicked else "normal"
                original_target = "B" if kicked else sailor.ref
                invalid_target = sailor.ref if kicked else "B"
                for targets in ([invalid_target], [original_target, invalid_target], []):
                    self.rejected(game, "A", action_id=f"cast:{source.ref}", pay="auto",
                                  cost_option=option, targets=targets)
                spell = self.cast_dismissal(game, source, original_target, kicked=kicked)
                if arrival is not None:
                    self.cast(game, "B", arrival)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[arrival.object_id].zone)

                self.cast(game, "A", copying, [spell.ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.rejected(game, "A", action_id="choose", targets=[other.ref if kicked else "C"])
                game = self.replay(game, load=True)
                self.checked_action(game, "A", action_id="choose", targets=["C" if kicked else other.ref])
                copy = game.state.stack[-1]
                self.assertEqual("spell_copy", copy.kind)
                self.assertIs(kicked, copy.context.get("kicked"))
                start = len(game.state.events)
                self.resolve_top(game)
                self.resolve_top(game)
                effects = [set(event.details["out"]) for event in game.state.events[start:]
                           if event.code == "permanent.phase_out"]
                paid_b = {companion.ref, arrival.ref} if kicked else set()
                self.assertEqual(
                    [{other.ref, another.ref} if kicked else {other.ref}, {sailor.ref, equipment.ref} | paid_b],
                    effects,
                )
                self.assertFalse(game.state.cards[artifact.object_id].phased_out)
                self.assertFalse(game.state.cards[outside.object_id].phased_out)
                self.assertTrue(game.state.cards[equipment.object_id].phasing_record.indirect)
                self.assertEqual(sailor.object_id, game.state.cards[equipment.object_id].attached_to)

                self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "upkeep")
                returned = game.state.cards[sailor.object_id]
                self.assertFalse(returned.phased_out)
                self.assertFalse(game.state.cards[equipment.object_id].phased_out)
                self.assertEqual(original_identity, returned.logical_object_id)
                self.assertEqual(1, returned.counters["+1/+1"])
                self.assertTrue(game.state.cards[other.object_id].phased_out)
                self.replay(game, load=True)

    def test_lost_creature_or_player_target_has_no_alternate_phasing_result(self):
        for kicked in (False, True):
            with self.subTest(kicked=kicked):
                game = self.session(702260113 + kicked)
                source = self.add(game.engine, "Galadriel's Dismissal", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="dismiss-lost-target")
                fresh = self.add(game.engine, "Grizzly Bears", seat="C", ref="dismiss-remains")
                blink = None if kicked else self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self.prepare(game, mana={"W": 4})
                if blink is not None:
                    game.state.players["B"].mana_pool["W"] = 1
                self.checkpoint(game)
                self.cast_dismissal(game, source, "B" if kicked else target.ref, kicked=kicked)
                if kicked:
                    self.priority(game, "B")
                    self.checked_action(game, "B", action_id="concede", choices={"confirm_concede": True})
                    self.assertFalse(game.state.players["B"].in_game)
                else:
                    original = target.logical_object_id
                    self.cast(game, "B", blink, [target.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
                start = len(game.state.events)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(any(event.code == "permanent.phase_out" for event in game.state.events[start:]))
                self.assertFalse(game.state.cards[fresh.object_id].phased_out)
                self.replay(game, load=True)

    def test_kicked_self_target_uses_live_control_after_a_response(self):
        game = self.session(702260115)
        source = self.add(game.engine, "Galadriel's Dismissal", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", ref="dismiss-self-owned")
        borrowed = self.add(game.engine, "Grizzly Bears", ref="dismiss-self-borrowed")
        borrowed.owner = "B"
        artifact = self.add(game.engine, "Sol Ring")
        blink = self.add(game.engine, "Flicker of Fate", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"W": 6})
        self.cast_dismissal(game, source, "A", kicked=True)
        self.cast(game, "A", blink, [borrowed.ref])
        self.resolve_top(game)
        returned = game.state.cards[borrowed.object_id]
        self.assertEqual(("battlefield", "B"), (returned.zone, returned.controller))
        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[own.object_id].phased_out)
        self.assertEqual(own.logical_object_id, game.state.cards[own.object_id].logical_object_id)
        self.assertEqual("battlefield", game.state.cards[own.object_id].zone)
        self.assertFalse(game.state.cards[borrowed.object_id].phased_out)
        self.assertFalse(game.state.cards[artifact.object_id].phased_out)
        events = [event for event in game.state.events[start:] if event.code == "permanent.phase_out"]
        self.assertEqual(1, len(events))
        self.replay(game, load=True)
