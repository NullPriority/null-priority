from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
from pathlib import Path
import json,tempfile,unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
import scenario_protocol_fixture as scenario
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.resolution_mana_model import ResolutionManaChoiceSpec,RESOLUTION_MANA_CHOICE_CAPABILITY as CAP
from scripts.build_test_database import build_fixture_database
import test_turn_cast_grants as controls
from native_database_fixture import native_database_teardown, finish_bound_native_database

NAMES=('Quirion Sentinel','Manamorphose','Lotus Cobra','Crumbling Vestige','Traitorous Greed','Outcaster Trailblazer')


class ResolutionManaChoiceTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=controls.TurnCastGrantTests.session
    add=controls.TurnCastGrantTests.add
    prepare=controls.TurnCastGrantTests.prepare
    checkpoint=controls.TurnCastGrantTests.checkpoint
    resolve=controls.TurnCastGrantTests.resolve
    replay=controls.TurnCastGrantTests.replay
    binding=controls.TurnCastGrantTests.binding
    actions=controls.TurnCastGrantTests.actions
    cast=controls.TurnCastGrantTests.cast
    reject=controls.TurnCastGrantTests.reject
    private_replay=controls.TurnCastGrantTests.private_replay
    priority=controls.TurnCastGrantTests.priority
    advance=controls.TurnCastGrantTests.advance
    options=controls.TurnCastGrantTests.options
    use=controls.TurnCastGrantTests.use
    top=controls.TurnCastGrantTests.top

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'resolution-mana.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/resolution-mana-choice-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Resolution mana choices')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def mana_choice(self,s):
        for _ in range(12):
            pending=self.resolve(s);self.assertIsNotNone(pending)
            if pending.kind=='trigger.order':
                triggers=s.packet('pilot:A',full=True)['decision']['ctx']['triggers']
                command={'action_id':'order','triggers':[r['id'] for r in triggers]}
                result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary);continue
            self.assertEqual('semantic.choice',pending.kind)
            context=s.packet('pilot:A',full=True)['decision']['ctx'];self.assertEqual('choose_mana',context['operation'])
            return context
        self.fail('Resolution mana choice did not arrive')

    def choose(self,s,**response):
        command={'action_id':'choose',**response};self.reject(s,command,'pilot:D')
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def test_originals_have_normal_complete_admission_and_independent_runtime_minimum(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s=self.session(805000)
        for name in NAMES:
            card=self.add(s.engine,name);binding=self.binding(s,card)
            self.assertTrue(binding['strict_capability_ready'],(name,binding['blockers']))
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=self.registry,capability_profile='commander_review')
            self.assertEqual('exact',ir.status,(name,ir.material_residuals))
            program=next((p for p in s.engine.semantics.programs_for_oracle(card.oracle_id) if CAP in p.capability_dependencies),None)
            self.assertIsNotNone(program,name);deps=tuple(c for c in program.capability_dependencies if c!=CAP)
            changed=replace(program,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            runtime=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(runtime['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+CAP,runtime['blockers'])

    def test_closed_payloads_colors_and_existing_fixed_symbol_bundles_are_distinct(self):
        from quorune.compiler.fixed_resolution_mana import fixed_resolution_mana_effect_template as compile_mana
        for text,mode,amount in (('Add one mana of any color.','one_color',1),('Add two mana of any one color.','one_color',2),
                ('Add two mana in any combination of colors.','combination',2)):
            compiled=compile_mana(text);self.assertIsNotNone(compiled);effect=compiled[1][0]
            self.assertEqual(ResolutionManaChoiceSpec(mode,amount),ResolutionManaChoiceSpec.from_effect(effect))
            self.assertEqual(effect,ResolutionManaChoiceSpec.from_effect(json.loads(json.dumps(effect))).effect())
        for bad in ('Add zero mana of any color.','Add eleven mana of any color.','Add X mana of any color.',
                'Add one mana of any color an opponent could produce.','Add one mana of any type.',
                'Add two mana of any color. Spend this mana only to cast creature spells.'):
            self.assertIsNone(compile_mana(bad),bad)
        self.assertEqual(({'op':'mana','player':'$controller','color':'B','amount':3,'source':'$source'},),compile_mana('Add {B}{B}{B}.')[1])
        for change in ({'amount':True},{'amount':0},{'amount':11},{'schema_version':1},{'selection':['combination']},{'extra':True}):
            with self.assertRaises((TypeError,ValueError)):ResolutionManaChoiceSpec.from_effect({**ResolutionManaChoiceSpec('combination',2).effect(),**change})
        from quorune.resolution_mana_model import resolution_mana_choice_dependencies
        stripped={k:v for k,v in ResolutionManaChoiceSpec('combination',2).effect().items() if k not in {'schema_version','selection'}}
        with self.assertRaises(ValueError):resolution_mana_choice_dependencies(stripped)

    def test_independent_siblings_and_genuine_activation_rules_remain_held(self):
        for name in ('Berta, Wise Extrapolator', 'Realm-Scorcher Hellkite', 'Mox Opal', 'Cosmic Crucible'):
            promoted=compile_oracle_card(self.db.lookup(name),capability_registry=self.registry,capability_profile='commander_review')
            self.assertEqual('exact',promoted.status,(name,promoted.material_residuals))
        nissa = self.db.lookup('Nissa, Resurgent Animist')
        ir = compile_oracle_card(nissa, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(['choose_mana', 'apply_if_public_condition'], [effect['op'] for effect in node.effects])
        self.assertTrue({CAP, 'resolution.effect.second_land_entry_reveal_until_subtype'}
                        <= set(node.capability_dependencies))
        session = self.session(805009)
        source = self.add(session.engine, nissa.name, zone='hand')
        self.assertTrue(self.binding(session, source)['strict_capability_ready'])
        branch = self.db.lookup('Branch of Vitu-Ghazi')
        ir = compile_oracle_card(branch, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        changed = replace(branch, oracle_text=branch.oracle_text.replace('Until end of turn', 'Until your next turn'))
        ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile='commander_review')
        self.assertNotEqual('exact', ir.status)
        self.assertTrue(ir.material_residuals)
        apex=compile_oracle_card(self.db.lookup('Apex of Power'),capability_registry=self.registry,capability_profile='commander_review')
        self.assertEqual('exact',apex.status,apex.material_residuals)
        held=('Boommobile',)
        for name in held:
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=self.registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status,name);self.assertTrue(ir.material_residuals,name)

    def test_actual_sentinel_entry_chooses_each_color_and_can_spend_the_result(self):
        for i,color in enumerate('WUBRG'):
            s=self.session(805010+i);source=self.add(s.engine,'Quirion Sentinel',zone='hand')
            body=self.add(s.engine,'Generic Bound Body',zone='hand');private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
            self.prepare(s,mana={'C':1,'G':1});self.checkpoint(s);self.cast(s,'A',source);context=self.mana_choice(s)
            self.assertEqual('one_color',context['selection']);self.assertEqual(1,context['amount']);self.assertTrue(s.state.stack)
            self.reject(s,{'action_id':'choose','choice':'C'})
            s=self.replay(s,load=True);self.choose(s,choice=color);self.assertIsNone(self.resolve(s))
            self.assertEqual(1,s.state.players['A'].mana_pool[color]);self.assertEqual(1,sum(s.state.players['A'].mana_pool.values()))
            if color=='W':
                option=next((o for o in self.options(s,body) if o['id']=='normal'),None);self.assertIsNotNone(option)
                self.use(s,body,option,{'W':1});self.assertIsNone(self.resolve(s));self.assertEqual('battlefield',s.state.cards[body.object_id].zone)
            self.private_replay(s,private)

    def test_actual_manamorphose_allocates_then_draws_exactly_once_and_spends_mana(self):
        s=self.session(805020);spell=self.add(s.engine,'Manamorphose',zone='hand');body=self.add(s.engine,'Generic Bound Body',zone='hand')
        drawn=self.top(s,'Sol Ring','morphose-top');private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s,mana={'C':1,'R':1});self.checkpoint(s);self.cast(s,'A',spell);context=self.mana_choice(s)
        self.assertEqual(('combination',2),(context['selection'],context['amount']));self.assertEqual('library',s.state.cards[drawn.object_id].zone)
        schema=context['legal_actions'][0]['choice_schema'];self.assertEqual('mana_bundle',schema['type']);self.assertEqual(list('WUBRG'),schema['allowed_colors'])
        from quorune.choice_forms import build_action_form,delegated_choice_fields
        action=context['legal_actions'][0];form=build_action_form(action,decision_kind='semantic.choice',context=context)
        field=next((f for f in form['fields'] if f['name']=='mana'),None);self.assertIsNotNone(field)
        self.assertEqual('mana_modes',field['control']);self.assertEqual(2,field['total']);self.assertFalse(field['single_color'])
        self.assertIn('mana',delegated_choice_fields(action,decision_kind='semantic.choice',context=context))
        s=self.replay(s,load=True);self.choose(s,mana={'W':1,'U':1});self.assertIsNone(self.resolve(s))
        self.assertEqual('hand',s.state.cards[drawn.object_id].zone);self.assertEqual('graveyard',s.state.cards[spell.object_id].zone)
        self.assertEqual({'W':1,'U':1},{k:v for k,v in s.state.players['A'].mana_pool.items() if v})
        option=next((o for o in self.options(s,body) if o['id']=='normal'),None);self.assertIsNotNone(option)
        self.use(s,body,option,{'W':1});self.assertIsNone(self.resolve(s));self.assertEqual(1,s.state.players['A'].mana_pool['U']);self.private_replay(s,private)

    def test_restricted_allocations_apply_to_every_color_and_only_pay_for_dragon_spells(self):
        from quorune.mana_provenance import mana_provenance_lots
        from quorune.resolution_mana_model import DRAGON_SPELL_MANA, ResolutionManaChoiceSpec

        for index, name in enumerate(("Sarkhan, Fireblood", "Desolation of Smaug")):
            with self.subTest(name=name):
                game = self.session(805090+index)
                source = self.add(game.engine, name, zone="hand" if index else "battlefield")
                dragon = self.add(game.engine, "Dragon Hatchling", zone="hand")
                ring = self.add(game.engine, "Sol Ring", zone="hand")
                other = self.add(game.engine, "Generic Bound Body", seat="B")
                self.assertTrue(self.binding(game, source)["strict_capability_ready"])
                if not index:
                    source.counters["loyalty"] = 3
                self.prepare(game, mana={"C": 2, "R": 2} if index else {})
                self.checkpoint(game)
                if index:
                    self.cast(game, "A", source)
                else:
                    ability = next(a for a in game.engine._activated_abilities(source)
                                   if "Add two mana" in a.effect_text)
                    paid = game.act("pilot:A", {"action_id": f"activate:{source.ref}:{ability.ability_id}", "pay": "auto"})
                    self.assertTrue(paid.ok, paid.summary)
                    self.assertEqual(4, game.state.cards[source.object_id].counters["loyalty"])
                context = self.mana_choice(game)
                amount = 4 if index else 2
                self.assertEqual(("combination", amount), (context["selection"], context["amount"]))
                game = self.replay(game, load=True)
                self.choose(game, mana={"R": 1, "U": amount-1})
                self.assertIsNone(self.resolve(game))
                if index:
                    self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
                    self.assertEqual(3, game.state.cards[other.object_id].marked_damage)
                lots = mana_provenance_lots(game.state.players["A"])
                self.assertEqual({DRAGON_SPELL_MANA}, {lot.restriction for lot in lots})
                self.assertEqual(amount, sum(qty for lot in lots for _, qty in lot.bundle))
                self.priority(game, "A")
                self.assertFalse(game.act("pilot:A", {"action_id": f"cast:{ring.ref}", "pay": "auto"}).ok)
                self.cast(game, "A", dragon)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[dragon.object_id].zone)
                self.assertEqual(amount-2, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)
        original = ResolutionManaChoiceSpec("combination", 2, spend_restriction=DRAGON_SPELL_MANA).effect()
        for change in ({"spend_restriction": None}, {"schema_version": 2},
                       {"amount": True}, {"selection": "one_color"}):
            with self.assertRaises(ValueError):
                ResolutionManaChoiceSpec.from_effect({**original, **change})

    def test_invalid_partial_unknown_and_colorless_allocations_roll_back(self):
        s=self.session(805030);spell=self.add(s.engine,'Manamorphose',zone='hand');drawn=self.top(s,'Sol Ring','rejected-top')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s,mana={'C':1,'R':1});self.checkpoint(s);self.cast(s,'A',spell);self.mana_choice(s)
        for allocation in ({},{'R':1},{'R':3},{'C':2},{'R':True,'G':1},{'R':-1,'G':3},{'R':1.5,'G':0.5},{'R':2,'unowned':0}):
            self.reject(s,{'action_id':'choose','mana':allocation});self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()))
            self.assertEqual('library',s.state.cards[drawn.object_id].zone)
        self.reject(s,{'action_id':'choose','mana':{'R':2},'player':'B'})
        s=self.replay(s,load=True);self.choose(s,mana={'R':2});self.assertIsNone(self.resolve(s));self.private_replay(s,private)

    def test_actual_landfall_uses_stack_and_locked_controller_after_source_returns_to_hand(self):
        s=self.session(805040);source=self.add(s.engine,'Lotus Cobra');land=self.add(s.engine,'Generic Bound Plains',zone='hand',ref='cobra-land')
        island=self.add(s.engine,'Island');bounce=self.add(s.engine,'Unsummon',zone='hand');private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s);self.checkpoint(s)
        offer=next((a for a in self.actions(s) if a.get('kind')=='play_land' and a.get('card')==land.ref),None);self.assertIsNotNone(offer)
        result=s.act('pilot:A',{'action_id':offer['id']});self.assertTrue(result.ok,result.summary);self.assertTrue(s.state.stack)
        self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.cast(s,'A',bounce,[source.ref])
        self.mana_choice(s);self.assertEqual('hand',s.state.cards[source.object_id].zone);self.assertTrue(s.state.cards[island.object_id].tapped)
        s=self.replay(s,load=True);self.choose(s,choice='G');self.assertIsNone(self.resolve(s))
        self.assertEqual(1,s.state.players['A'].mana_pool['G']);self.assertEqual(0,sum(s.state.players['B'].mana_pool.values()));self.private_replay(s,private)

    def test_actual_vestige_enters_tapped_and_retains_normal_colorless_ability(self):
        s=self.session(805050);land=self.add(s.engine,'Crumbling Vestige',zone='hand');private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s);self.checkpoint(s);offer=next((a for a in self.actions(s) if a.get('kind')=='play_land' and a.get('card')==land.ref),None);self.assertIsNotNone(offer)
        result=s.act('pilot:A',{'action_id':offer['id']});self.assertTrue(result.ok,result.summary);self.mana_choice(s)
        self.assertTrue(s.state.cards[land.object_id].tapped);self.assertTrue(s.state.stack)
        s=self.replay(s,load=True);self.choose(s,choice='B');self.assertIsNone(self.resolve(s));self.assertEqual(1,s.state.players['A'].mana_pool['B'])
        ir=compile_oracle_card(self.db.lookup('Crumbling Vestige'),capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(any(n.kind=='mana_ability' for face in ir.faces for n in face.nodes));self.private_replay(s,private)

    def test_current_land_entry_views_require_exact_source_and_preserve_legacy_payloads(self):
        from quorune.card_programs.reviewed_overlay_rules import shadowed_reviewed_resolution_mana_keys
        from quorune.semantics import SemanticRegistry
        s=self.session(805055);card=self.add(s.engine,'Lotus Cobra');record=self.db.lookup('Lotus Cobra')
        current=next((p for p in s.engine.semantics.programs_for_oracle(card.oracle_id) if CAP in p.capability_dependencies),None)
        self.assertIsNotNone(current);legacy=SemanticRegistry().programs_for_oracle(card.oracle_id)
        keys=shadowed_reviewed_resolution_mana_keys(record,[current],legacy)
        self.assertEqual(2,len(keys));self.assertEqual({p.key for p in legacy},keys)
        for changes in ({'event_condition':None},{'trust_level':'provisional'},
                {'provenance':{**current.provenance,'source_oracle_hash':'changed'}},
                {'effects':[ResolutionManaChoiceSpec('combination',1).effect()]}):
            self.assertEqual(set(),shadowed_reviewed_resolution_mana_keys(record,[replace(current,**changes)],legacy))
        trigger=next((p for p in legacy if p.event=='land.enter'),None);self.assertIsNotNone(trigger)
        changed=replace(trigger,effects=[{'op':'choose_mana','player':'$controller','amount':2}])
        self.assertEqual(set(),shadowed_reviewed_resolution_mana_keys(record,[current],[changed,*[p for p in legacy if p.key!=trigger.key]]))
        self.assertEqual([{'op':'choose_mana','player':'$controller','amount':1}],trigger.effects)
        empty=next((p for p in legacy if p.event=='resolve'),None);self.assertIsNotNone(empty)
        changed_empty=replace(empty,destination='exile')
        selected=shadowed_reviewed_resolution_mana_keys(record,[current],[changed_empty,trigger])
        self.assertNotIn(empty.key,selected);self.assertIn(trigger.key,selected)
        self.assertTrue(self.binding(s,card)['strict_capability_ready'])

    def test_lotus_cobra_reviewed_landfall_ruling_revision(self):
        from quorune.card_programs.reviewed_overlay_rules import shadowed_reviewed_resolution_mana_keys
        from quorune.compiler.program_generation import generated_programs
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup("Lotus Cobra", fuzzy=False)
        original = self.db.rulings(record)
        self.assertEqual(8, len(original))
        updated = tuple(
            replace(row, published_at="2025-07-25", comment=row.comment.replace("\xa0\xa0", "").replace(
                "landfall ability of the permanents", "landfall ability of permanents").replace(
                " (As a result, you can have those abilities resolve in the order of your choosing.).",
                ". As a result, you can have those abilities resolve in the order of your choosing."))
            if row.published_at == "2024-11-08" else row
            for row in original
        )
        expected = "a0ec45a61510db718888dffb0765ab85339f069ac1f450fe1676c201a66d7007"
        registry = SemanticRegistry()
        reviewed = registry.programs_for_oracle(record.oracle_id)
        self.assertEqual(2, len(reviewed))
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        with patch.object(self.db, "rulings", return_value=updated):
            compiled = generated_programs(self.db, record, trust_level="trusted", **options)
            self.assertEqual({expected}, {p.provenance["source_rulings_hash"] for p in compiled})
            self.assertEqual({p.key for p in reviewed},
                             shadowed_reviewed_resolution_mana_keys(record, compiled, reviewed))
            deck = DeckDefinition("Landfall ruling revision", [DeckEntry(record.name, 1)], [])
            row, = semantic_preflight(self.db, deck, registry=registry)["cards"]
        self.assertTrue(row["card_program_strict_capability_ready"], row["unresolved"])
        self.assertTrue(row["source_hash_match"])
        current, = registry.programs_for_oracle(record.oracle_id)
        self.assertEqual("land.enter", current.event)
        self.assertEqual(expected, current.provenance["source_rulings_hash"])
        unknown = replace(current, provenance={**current.provenance, "source_rulings_hash": "0" * 64})
        self.assertFalse(shadowed_reviewed_resolution_mana_keys(record, (unknown,), reviewed))

    def test_foreign_land_does_not_trigger_and_real_stifle_counters_own_land_trigger(self):
        for foreign in (True,False):
            s=self.session(805057+foreign);source=self.add(s.engine,'Lotus Cobra')
            land=self.add(s.engine,'Generic Bound Plains',seat='B' if foreign else 'A',zone='hand',ref='observed-land')
            self.add(s.engine,'Island',seat='B');counter=self.add(s.engine,'Stifle',seat='B',zone='hand')
            private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
            seat='B' if foreign else 'A';self.prepare(s,actor=seat,active=seat);self.checkpoint(s)
            actions=s.packet('pilot:'+seat,full=True)['decision']['ctx']['legal']['actions']
            offer=next((a for a in actions if a.get('kind')=='play_land' and a.get('card')==land.ref),None);self.assertIsNotNone(offer)
            result=s.act('pilot:'+seat,{'action_id':offer['id']});self.assertTrue(result.ok,result.summary)
            if foreign:self.assertFalse(s.state.stack)
            else:
                self.assertTrue(s.state.stack);self.cast(s,'B',counter,[s.state.stack[-1].ref]);self.assertIsNone(self.resolve(s))
            self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.assertTrue(self.binding(s,source)['strict_capability_ready']);self.private_replay(s,private)

    def test_actual_greed_preserves_control_untap_haste_then_adds_one_chosen_color(self):
        s=self.session(805060);spell=self.add(s.engine,'Traitorous Greed',zone='hand');body=self.add(s.engine,'Generic Bound Body',seat='B')
        body.tapped=True;private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s,mana={'C':3,'R':1});self.checkpoint(s);self.cast(s,'A',spell,[body.ref]);context=self.mana_choice(s)
        self.assertEqual(2,context['amount']);current=s.state.cards[body.object_id]
        self.assertEqual('A',current.controller);self.assertFalse(current.tapped);self.assertIn('haste',s.engine._combat_keywords(current))
        s=self.replay(s,load=True);self.choose(s,choice='U');self.assertIsNone(self.resolve(s));self.assertEqual(2,s.state.players['A'].mana_pool['U'])
        self.advance(s,lambda q:q.state.active_player!='A');self.assertEqual('B',s.state.cards[body.object_id].controller)
        self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.private_replay(s,private)

    def test_actual_trailblazer_retains_power_trigger_and_mana_entry_result(self):
        s=self.session(805070);source=self.add(s.engine,'Outcaster Trailblazer',zone='hand');drawn=self.top(s,'Sol Ring','trailblazer-top')
        second=self.add(s.engine,'Outcaster Trailblazer',zone='hand',ref='trailblazer-second');self.add(s.engine,'Forest');self.add(s.engine,'Mountain')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.prepare(s,mana={'C':2,'G':1});self.checkpoint(s);self.cast(s,'A',source);self.mana_choice(s)
        s=self.replay(s,load=True);self.choose(s,choice='R');self.assertIsNone(self.resolve(s));self.assertEqual(1,s.state.players['A'].mana_pool['R'])
        self.assertEqual('library',s.state.cards[drawn.object_id].zone)
        self.cast(s,'A',second);self.mana_choice(s);self.choose(s,choice='G');self.assertIsNone(self.resolve(s))
        self.assertEqual('hand',s.state.cards[drawn.object_id].zone);self.assertEqual(4,int(s.engine._effective_card_data(s.state.cards[source.object_id])['power']));self.private_replay(s,private)

    def test_verified_withdrawal_and_fresh_production_omissions_reject(self):
        from capability_evidence_support import build_verified_capability_registry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');next(c for c in raw['capabilities'] if c['id']==CAP).update(status='blocked',blockers=['withdrawn fixed color result'],dependency_fail_closed_status='not_run')
        registry = build_verified_capability_registry(raw)
        for name in ('Quirion Sentinel','Manamorphose'):
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review');blockers=[b for r in ir.material_residuals for b in r.blockers]
            self.assertTrue(any('status:'+CAP+':blocked' in b for b in blockers),blockers);self.assertFalse(any('evidence_index:unverified' in b for b in blockers))
        from quorune.semantic_choices import resolution_mana as owner
        from quorune.semantic_choices.model import SemanticChoiceCompletion
        method='test_actual_manamorphose_allocates_then_draws_exactly_once_and_spends_mana'
        with patch.object(owner,'complete_resolution_mana',return_value=SemanticChoiceCompletion()):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()


class LandfallManaPairTests(SelectedCatalogFixture, unittest.TestCase):
    source_name = "Dal R'El, Augment Orphan"
    mana_choice = ResolutionManaChoiceTests.mana_choice

    def setUp(self):
        self.use_selected_catalog()

    def test_landfall_pair_and_land_sacrifice_are_separate_trusted_abilities(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.fixed_resolution_mana import fixed_resolution_mana_effect_template

        card = self.db.lookup(self.source_name, fuzzy=False)
        self.assertEqual("7cecf129-3df9-4ebf-b194-28d1b34faaab", card.oracle_id)
        self.assertEqual(("{1}{R}{G}", "Legendary Creature — Human Mutant Rogue", "3", "3"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertEqual(4, len(self.db.rulings(card)))
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        landfall, draw = ir.faces[0].nodes
        self.assertEqual(["Landfall — Whenever a land you control enters, add {R} or {G}.",
                          "{3}, Sacrifice a land: Draw a card."],
                         [card.oracle_text[n.span.start:n.span.end] for n in (landfall, draw)])
        self.assertEqual(("land.enter", "activate"), (landfall.event, draw.event))
        self.assertIn(CAP, landfall.capability_dependencies)
        self.assertNotIn(CAP, draw.capability_dependencies)
        mana, = landfall.effects
        self.assertEqual(ResolutionManaChoiceSpec("one_color", 1, ("G", "R")).effect(), mana)
        self.assertEqual("draw", draw.effects[0]["op"])
        sacrifice, = draw.cost["choices"]
        self.assertEqual(("sacrifice_one", "battlefield", ["land"]),
                         (sacrifice["k"], sacrifice["z"], sacrifice["q"]["types_any"]))
        for altered in ("Add {R} or {R}.", "Add {R} or {G}{G}.", "Add {R} or {G}. Draw a card."):
            self.assertIsNone(fixed_resolution_mana_effect_template(altered))
        game = self.session(805080)
        source = self.add(game.engine, card.name)
        self.assert_closed(game, source)
        programs = game.engine.semantics.programs_for_oracle(card.oracle_id)
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
        trigger, = (p for p in programs if p.event == "land.enter")
        deps = tuple(c for c in trigger.capability_dependencies if c != CAP)
        stripped = replace(trigger, capability_dependencies=deps,
                           capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAP, bound["blockers"])

    def test_played_land_mana_waits_for_resolution_and_remains_with_trigger_controller(self):
        for index, color in enumerate(("G", "R")):
            with self.subTest(color=color):
                game = self.session(805081 + index)
                source = self.add(game.engine, self.source_name, zone="hand")
                land = self.add(game.engine, "Forest", zone="hand", ref="land-to-play")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "R": 1, "G": 1})
                self.cast_for(game, "A", source)
                self.assertIsNone(self.resolve(game))
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                play = next(a for a in actions if a.get("kind") == "play_land" and a.get("card") == land.ref)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play["id"]})
                item, = game.state.stack
                self.assertEqual(("land.enter", source.object_id, "A", []),
                                 (item.context["event"], item.source_object_id, item.controller, item.targets))
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.cast_for(game, "B", bounce, [game.state.cards[source.object_id].ref])
                ctx = self.mana_choice(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertEqual({"G", "R"}, set(ctx["colors"]))
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                game = self.replay(game, load=True)
                for pilot, selection in (("B", color), ("A", "U"), ("A", "C")):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:" + pilot, {"action_id": "choose", "choice": selection},
                    )
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": color})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, game.state.players["A"].mana_pool[color])
                self.assertEqual(1, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
                self.replay(game, load=True)

    def test_spell_returned_land_triggers_can_resolve_in_either_chosen_order(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                game = self.session(805083 + reverse)
                source = self.add(game.engine, self.source_name)
                cobra = self.add(game.engine, "Lotus Cobra")
                land = self.add(game.engine, "Forest")
                blink = self.add(game.engine, "Flicker", zone="hand")
                scenario.prepare_checkpoint(self, game, source, cobra, mana={"C": 1, "W": 1})
                self.cast_for(game, "A", blink, [land.ref])
                self.resolve_top(game)
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                group = game.state.pending_trigger_batches[0].groups[0]
                by_source = {item.source_object_id: item.ref for item in group.items}
                refs = [by_source[source.object_id], by_source[cobra.object_id]]
                if reverse:
                    refs.reverse()
                command = {"action_id": "order", "triggers": refs}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(refs, [item.ref for item in game.state.stack])
                for ref in reversed(refs):
                    ctx = self.mana_choice(game)
                    self.assertEqual(ref, game.state.stack[-1].ref)
                    restricted = ref == by_source[source.object_id]
                    self.assertEqual(set("GR" if restricted else "WUBRG"), set(ctx["colors"]))
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": "choose", "choice": "G" if restricted else "U"})
                self.assertIsNone(self.resolve(game))
                self.assertEqual((1, 1), tuple(game.state.players["A"].mana_pool[c] for c in "GU"))
                self.replay(game, load=True)

    def test_existing_permanent_becoming_a_land_and_foreign_entry_do_not_trigger(self):
        game = self.session(805085)
        source = self.add(game.engine, self.source_name)
        bear = self.add(game.engine, "Grizzly Bears")
        aura = self.add(game.engine, "Song of the Dryads", zone="hand")
        land = self.add(game.engine, "Forest", seat="B")
        flicker = self.add(game.engine, "Flicker", zone="hand")
        identity = bear.logical_object_id
        scenario.prepare_checkpoint(self, game, source, mana={"G": 1, "W": 1, "C": 3})
        self.cast_for(game, "A", aura, [bear.ref], reserve={"W": 1})
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        current = game.state.cards[bear.object_id]
        self.assertEqual(identity, current.logical_object_id)
        self.assertEqual({"land"}, game.engine._effective_type_parts(current)[0])
        self.cast_for(game, "A", flicker, [land.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[land.object_id].controller)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_sacrifice_is_paid_before_private_draw_and_the_ability_survives_source_removal(self):
        game = self.session(805086)
        source = self.add(game.engine, self.source_name)
        land = self.add(game.engine, "Forest")
        foreign = self.add(game.engine, "Island", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        top = self.add(game.engine, "Sol Ring", zone="library", ref="unseen-draw")
        top.known_to = []
        top.revealed_to = []
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3})
        self.assertEqual(top.object_id, game.state.players["A"].zones["library"][-1])
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (a for a in actions if a["id"].startswith("activate:" + source.ref + ":"))
        command = {"action_id": offer["id"], "pay": "manual", "payment": {"C": 3}, "cost_cards": [land.ref]}
        for pilot, invalid in (("B", command), ("A", {**command, "payment": {"C": 2}}),
                               ("A", {**command, "cost_cards": [source.ref]}),
                               ("A", {**command, "cost_cards": [foreign.ref]})):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:" + pilot, invalid)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        self.assertNotIn(top.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertFalse(game.state.stack[-1].targets)
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        drawn = game.state.cards[top.object_id]
        self.assertEqual("hand", drawn.zone)
        self.assertIn(drawn.printed_name, json.dumps(game.packet("pilot:A", full=True)))
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(drawn.ref, packet)
            self.assertNotIn(drawn.printed_name, packet)
        self.replay(game, load=True)
