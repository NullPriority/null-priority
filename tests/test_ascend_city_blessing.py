from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""CR 702.131: a persistent public designation precedes trigger checks."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record
import test_bound_effect_programs as actions
import test_self_public_zone_casting as zone_actions


class AscendCompilerTests(unittest.TestCase):
    def test_activation_and_characteristic_conditions_keep_distinct_dependency_schemas(self):
        from quorune.activation_condition_model import ActivationCondition, ActivationConditionKind
        from quorune.characteristic_fragments import characteristic_quantity_capabilities
        from quorune.continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
        activation = ActivationCondition(ActivationConditionKind.CONTROLLER_HAS_CITYS_BLESSING).to_dict()
        characteristic = FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.CONTROLLER_HAS_CITYS_BLESSING).to_dict()
        self.assertEqual(activation['kind'], characteristic['kind'])
        self.assertEqual((), characteristic_quantity_capabilities(activation))
        self.assertEqual(('player.designation.citys_blessing',),
            characteristic_quantity_capabilities(characteristic))
        self.assertEqual(('player.designation.citys_blessing',),
            characteristic_quantity_capabilities({'conditions': [activation, characteristic]}))

    def test_original_activation_guards_bind_without_a_spurious_characteristic_minimum(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.semantics import SemanticRegistry
        cap = 'activation.condition.citys_blessing'
        registry = load_default_capability_registry()
        with _fixture_database() as db:
            for name in ('Arch of Orazca', 'Orazca Relic'):
                card = db.lookup(name, fuzzy=False)
                program = compile_best_available_card_program(db, card, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile='commander_review')
                binding = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
                self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
                guarded = [p for p in program.abilities if cap in p.capability_dependencies]
                self.assertTrue(guarded)
                for ability in guarded:
                    dependencies = tuple(c for c in ability.capability_dependencies if c != cap)
                    missing = replace(ability, capability_dependencies=dependencies,
                        capability_closure=registry.closure(dependencies, profile='commander_review').to_dict())
                    rejected = bind_semantic_program_runtime(missing, capability_registry=registry, profile='commander_review')
                    self.assertFalse(rejected['strict'])
                    self.assertIn('capability:undeclared_runtime_dependency:' + cap, rejected['blockers'])

    def test_city_activation_minimum_omission_is_killed_by_fresh_original_binding(self):
        method = 'test_original_activation_guards_bind_without_a_spurious_characteristic_minimum'
        with patch('quorune.card_programs.runtime_requirements.city_activation_runtime_dependencies', return_value=()):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()

    def test_city_activation_guard_has_no_parameters_and_uses_activator_not_owner(self):
        from quorune.compiler.activated_ability_catalog import compile_activated_ability_catalog
        from quorune.rules.activation.conditions import activation_condition_status
        ability=compile_activated_ability_catalog(record("{T}: Draw a card. Activate only if you have the city's blessing.",'Artifact'))['front'][0]
        condition=ability.activation_conditions[0]
        with self.assertRaises(ValueError):replace(condition,minimum=1)
        host=SimpleNamespace(state=SimpleNamespace(active_player='A',players={
            'A':SimpleNamespace(stats={'citys_blessing':True}),'D':SimpleNamespace(stats={})}))
        source=SimpleNamespace(owner='A',controller='D')
        self.assertEqual(('unavailable','requires_citys_blessing'),activation_condition_status(host,'D',ability,source))
        self.assertEqual(('payable',None),activation_condition_status(host,'A',ability,source))

    def test_withdrawn_city_activation_capability_prevents_guarded_ability_promotion(self):
        from quorune.rules.capabilities import CapabilityRegistry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(cap for cap in raw['capabilities'] if cap['id']=='activation.condition.citys_blessing').update(
            status='blocked',blockers=['withdrawn'])
        ir=compile_oracle_card(record("{T}: Draw a card. Activate only if you have the city's blessing.",'Artifact'),
            capability_registry=CapabilityRegistry(raw),capability_profile='commander_review')
        self.assertNotEqual('exact',ir.status)

    def test_original_city_activation_guards_are_exact_and_round_trip(self):
        from quorune.abilities import ActivatedAbility
        from quorune.compiler.activated_ability_catalog import compile_activated_ability_catalog
        registry=load_default_capability_registry()
        with _fixture_database() as db:
            for name in ('Arch of Orazca','Orazca Relic'):
                with self.subTest(name=name):
                    card=db.lookup(name,fuzzy=False)
                    ir=compile_oracle_card(card,capability_registry=registry,capability_profile='commander_review')
                    self.assertEqual('exact',ir.status,ir.material_residuals)
                    ability=next(a for a in compile_activated_ability_catalog(card)['front'] if a.activation_conditions)
                    self.assertEqual('controller_has_citys_blessing',ability.activation_conditions[0].kind.value)
                    self.assertEqual(ability,ActivatedAbility.from_dict(json.loads(json.dumps(ability.to_dict()))))
                    self.assertTrue(any('activation.condition.citys_blessing' in n.capability_dependencies for n in ir.faces[0].nodes))

    def test_withdrawn_designation_owner_prevents_keyword_and_condition_promotion(self):
        from quorune.rules.capabilities import CapabilityRegistry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(cap for cap in raw['capabilities'] if cap['id']=='player.designation.citys_blessing').update(
            status='blocked',blockers=['withdrawn'])
        for text in ('Ascend','This creature has flying as long as you have the city\'s blessing.'):
            ir=compile_oracle_card(replace(record(text,'Creature — Human'),keywords=('Ascend',) if text=='Ascend' else ()),
                capability_registry=CapabilityRegistry(raw),capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status)

    def test_designation_is_not_a_counter_and_old_absent_state_remains_unchanged(self):
        from quorune.city_blessing_model import player_has_citys_blessing
        player=SimpleNamespace(stats={},counters={})
        self.assertFalse(player_has_citys_blessing(player));self.assertEqual({},player.stats)
        player.stats['citys_blessing']=True
        self.assertTrue(player_has_citys_blessing(player));self.assertEqual({},player.counters)
        for malformed in (1,'true',None):
            player.stats['citys_blessing']=malformed
            with self.assertRaises(ValueError):player_has_citys_blessing(player)

    def test_original_simple_ascend_condition_cards_and_spell_keyword_are_exact(self):
        registry=load_default_capability_registry()
        with _fixture_database() as db:
            for name in ['Skymarcher Aspirant','Dusk Charger','Spire Winder','Storm Fleet Swashbuckler','Generic Ascend Sorcery']:
                with self.subTest(name=name):
                    ir=compile_oracle_card(db.lookup(name,fuzzy=False),capability_registry=registry,capability_profile='commander_review')
                    self.assertEqual('exact',ir.status,ir.material_residuals)
                    node=next(n for n in ir.faces[0].nodes if n.text.startswith('Ascend'))
                    self.assertIn('player.designation.citys_blessing',node.capability_dependencies)
                    if name=='Generic Ascend Sorcery':
                        self.assertEqual('spell_ability',node.kind)
                        self.assertEqual('ascend',node.effects[0]['op'])
                    else:self.assertEqual('static_ability',node.kind)

    def test_unknown_ascend_parameters_and_unestablished_status_stay_residual(self):
        registry=load_default_capability_registry()
        for text in ('Ascend 2','As long as a player secretly chose the city, this creature has flying.'):
            ir=compile_oracle_card(replace(record(text,'Creature — Human'),keywords=('Ascend',)),
                capability_registry=registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status)


class _fixture_database:
    def __enter__(self):
        self.temp=tempfile.TemporaryDirectory()
        path=Path(self.temp.name)/'ascend-compiler.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/ascend-city-blessing-cards.json'],path)
        self.db=CardDatabase(path);return self.db

    def __exit__(self,*args):self.db.close();self.temp.cleanup()


class AscendRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=actions.BoundEffectProgramRuntimeTests.session
    add=actions.BoundEffectProgramRuntimeTests.add
    checkpoint=actions.BoundEffectProgramRuntimeTests.checkpoint
    resolve=actions.BoundEffectProgramRuntimeTests.resolve
    replay=actions.BoundEffectProgramRuntimeTests.replay
    prepare=zone_actions.SelfPublicZoneRuntimeTests.prepare
    cast=zone_actions.SelfPublicZoneRuntimeTests.cast
    assert_closed=zone_actions.SelfPublicZoneRuntimeTests.assert_closed

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        path=Path(cls.temp.name)/'ascend-native.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/event-player-subject-cards.json',
            ROOT/'tests/fixtures/fixed-damage-source-lki-cards.json',
            ROOT/'tests/fixtures/ascend-city-blessing-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Ascend witness',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temp.cleanup()

    def lands(self,engine,count,seat='A'):
        return [self.add(engine,'Generic Bound Plains',seat=seat,ref=f'ascend-{seat}-land-{i}') for i in range(count)]

    def blessed(self,session,seat='A'):
        return session.state.players[seat].stats.get('citys_blessing',False)

    def city_activation(self,session,source,*,actor='A',required=True):
        rows=session.packet('pilot:'+actor,full=True)['decision']['ctx']['legal']['actions']
        action=next((r for r in rows if r['id'].startswith('activate:'+source.ref+':')
            and (r.get('cost_summary',{}).get('sac_self') or r.get('cost_summary',{}).get('m',{}).get('GENERIC')==5)),None)
        if required:self.assertIsNotNone(action,'Missing supported city blessing activation')
        return action

    def test_actual_arch_guard_rejects_before_blessing_and_drawing_uses_private_replay(self):
        session=self.session(409000);engine=session.engine
        self.lands(engine,8)
        source=self.add(engine,'Arch of Orazca',ref='actual-city-guard-arch')
        tenth=self.add(engine,'Generic Bound Body',zone='hand',ref='city-arch-tenth-permanent')
        self.prepare(session,mana={'C':5,'W':1});self.checkpoint(session)
        self.assertIsNone(self.city_activation(session,source,required=False))
        ability=next(a for a in session.engine._activated_abilities(source) if a.activation_conditions)
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:A',{'action_id':'activate:'+source.ref+':'+ability.ability_id,'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        self.cast(session,'A',tenth);self.resolve(session);self.assertTrue(self.blessed(session))
        self.assert_closed(session,source);action=self.city_activation(session,source)
        hand=len(session.state.players['A'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        session=self.replay(session,load=True);self.resolve(session)
        self.assertEqual(hand+1,len(session.state.players['A'].zones['hand']))
        drawn=session.state.cards[session.state.players['A'].zones['hand'][-1]].ref
        for viewer in 'BCD':self.assertNotIn(drawn,json.dumps(session.packet('pilot:'+viewer,full=True)))
        self.replay(session,load=True)

    def test_actual_relic_sacrifice_drops_below_ten_but_keeps_blessing_and_pending_result(self):
        session=self.session(409010);engine=session.engine
        self.lands(engine,9)
        source=self.add(engine,'Orazca Relic',zone='hand',ref='actual-city-guard-relic')
        self.assert_closed(session,source);self.prepare(session,mana={'C':3});self.checkpoint(session)
        self.cast(session,'A',source);self.resolve(session);self.assertTrue(self.blessed(session))
        action=self.city_activation(session,source);hand=len(session.state.players['A'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(('graveyard',9),(session.state.cards[source.object_id].zone,len(session.state.players['A'].zones['battlefield'])))
        self.assertTrue(self.blessed(session));session=self.replay(session,load=True);self.resolve(session)
        self.assertEqual((43,hand+1),(session.state.players['A'].life,len(session.state.players['A'].zones['hand'])))
        self.assertTrue(self.blessed(session));self.replay(session,load=True)

    def test_actual_aspirant_tenth_entry_seals_flying_before_zone_trigger_discovery(self):
        import quorune.zone_transitions as zones
        session=self.session(408000);engine=session.engine
        self.lands(engine,9)
        source=self.add(engine,'Skymarcher Aspirant',zone='hand',ref='actual-ascend-aspirant')
        self.prepare(session,mana={'W':1});self.checkpoint(session)
        self.assertFalse(self.blessed(session));seen=[];original=zones.dispatch_zone_change_occurrence
        def observe(host,occurrence,card,**kwargs):
            if card.object_id==source.object_id and occurrence.destination=='battlefield':
                seen.append((self.blessed(session),[k.casefold() for k in occurrence.current_characteristics.get('keywords',())]))
            return original(host,occurrence,card,**kwargs)
        with patch.object(zones,'dispatch_zone_change_occurrence',side_effect=observe):
            self.cast(session,'A',source);self.resolve(session)
        self.assertEqual(1,len(seen));self.assertTrue(seen[0][0]);self.assertIn('flying',seen[0][1])
        self.assert_closed(session,session.state.cards[source.object_id])
        self.assertTrue(session.packet('pilot:D',full=True)['state']['players']['A']['citys_blessing'])
        self.replay(session,load=True)

    def test_tenth_zero_toughness_token_awards_before_sba_and_source_departure_does_not_revoke(self):
        session=self.session(408010);engine=session.engine
        self.lands(engine,8)
        source=self.add(engine,'Skymarcher Aspirant',ref='ascend-existing-aspirant')
        token=self.add(engine,'Generic Ascend Empty Token',zone='hand',ref='ascend-brief-tenth-permanent')
        kill=self.add(engine,'Generic Damage Source Kill',zone='hand',ref='ascend-source-removal')
        self.prepare(session);self.checkpoint(session)
        self.assertFalse(self.blessed(session));self.cast(session,'A',token);self.resolve(session)
        self.assertTrue(self.blessed(session))
        self.assertEqual(9,len(session.state.players['A'].zones['battlefield']))
        self.assert_closed(session,session.state.cards[source.object_id])
        self.cast(session,'A',kill,[source.ref]);self.resolve(session)
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.assertTrue(self.blessed(session));self.assertNotIn('citys_blessing',session.state.players['A'].counters)
        self.replay(session,load=True)

    def test_spell_ascend_waits_for_resolution_and_countered_spell_does_not_award(self):
        for counter in (False,True):
            with self.subTest(counter=counter):
                session=self.session(408020+counter);engine=session.engine
                self.lands(engine,10)
                source=self.add(engine,'Generic Ascend Sorcery',zone='hand',ref='ascend-spell-source')
                denial=self.add(engine,'Counterspell',seat='B',zone='hand',ref='ascend-spell-counter')
                private=self.add(engine,'Generic Bound Growth',seat='D',zone='hand',ref='ascend-private-hand')
                self.assert_closed(session,source);self.prepare(session);engine.state.players['B'].mana_pool['U']=2
                self.checkpoint(session);hand=len(session.state.players['A'].zones['hand'])
                self.assertFalse(self.blessed(session));self.cast(session,'A',source)
                self.assertFalse(self.blessed(session));spell=session.state.stack[-1]
                if counter:self.cast(session,'B',denial,[spell.ref])
                session=self.replay(session,load=True);self.resolve(session)
                self.assertEqual(not counter,self.blessed(session))
                self.assertEqual(hand-1+(not counter),len(session.state.players['A'].zones['hand']))
                for viewer in 'ABC':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+viewer,full=True)))
                if not counter:
                    drawn=session.state.cards[session.state.players['A'].zones['hand'][-1]].ref
                    for viewer in 'BCD':self.assertNotIn(drawn,json.dumps(session.packet('pilot:'+viewer,full=True)))
                self.replay(session,load=True)

    def test_actual_ability_loss_prevents_award_until_real_source_restoration(self):
        session=self.session(408030);engine=session.engine
        self.lands(engine,9)
        suppression=self.add(engine,'Dress Down',seat='D',ref='ascend-live-ability-suppression')
        source=self.add(engine,'Skymarcher Aspirant',zone='hand',ref='ascend-suppressed-source')
        release=self.add(engine,'Disenchant',zone='hand',ref='ascend-remove-suppression')
        self.prepare(session,mana={'C':1,'W':2});self.checkpoint(session)
        self.cast(session,'A',source);self.resolve(session)
        self.assertFalse(self.blessed(session))
        self.cast(session,'A',release,[suppression.ref]);self.resolve(session)
        self.assertTrue(self.blessed(session))
        self.assertIn('flying',[k.casefold() for k in session.engine._effective_card_data(session.state.cards[source.object_id])['keywords']])
        self.replay(session,load=True)

    def test_real_control_change_awards_current_controller_and_allows_multiple_persistent_holders(self):
        session=self.session(408040);engine=session.engine
        self.lands(engine,8);self.lands(engine,9,'D')
        original=self.add(engine,'Skymarcher Aspirant',ref='ascend-before-control')
        control=self.add(engine,'Generic Event Subject Control',seat='D',zone='hand',ref='ascend-real-control-change')
        bodies=[self.add(engine,'Generic Bound Body',zone='hand',ref='ascend-no-source-body-'+str(i)) for i in range(2)]
        fresh=self.add(engine,'Skymarcher Aspirant',zone='hand',ref='ascend-second-current-source')
        bounce=self.add(engine,'Generic Damage Source Bounce',zone='hand',ref='ascend-return-stolen-source')
        self.prepare(session,mana={'W':3,'U':1});engine.state.players['D'].mana_pool['W']=1
        self.checkpoint(session);self.assertFalse(self.blessed(session));self.assertFalse(self.blessed(session,'D'))
        self.cast(session,'D',control,[original.ref]);self.resolve(session)
        self.assertTrue(self.blessed(session,'D'));self.assertFalse(self.blessed(session))
        self.assertIn('flying',[k.casefold() for k in session.engine._effective_card_data(session.state.cards[original.object_id])['keywords']])
        for body in bodies:self.cast(session,'A',body);self.resolve(session)
        self.assertEqual(10,len(session.state.players['A'].zones['battlefield']));self.assertFalse(self.blessed(session))
        self.cast(session,'A',fresh);self.resolve(session)
        self.assertTrue(self.blessed(session));self.assertTrue(self.blessed(session,'D'))
        self.cast(session,'A',bounce,[original.ref]);self.resolve(session)
        self.assertEqual(9,len(session.state.players['D'].zones['battlefield']));self.assertTrue(self.blessed(session,'D'))
        packet=session.packet('pilot:B',full=True)['state']['players']
        self.assertTrue(packet['A']['citys_blessing']);self.assertTrue(packet['D']['citys_blessing'])
        self.replay(session,load=True)

    def test_actual_clone_copied_ascend_uses_receiver_controller_before_entry_facts(self):
        session=self.session(408050);engine=session.engine
        self.lands(engine,9)
        original=self.add(engine,'Skymarcher Aspirant',seat='B',ref='ascend-public-copy-donor')
        source=self.add(engine,'Clone',zone='hand',ref='ascend-real-clone')
        self.assert_closed(session,source);self.assert_closed(session,original)
        self.prepare(session,mana={'C':3,'U':1});self.checkpoint(session)
        self.cast(session,'A',source);self.assertEqual('replacement.order',self.resolve(session).kind)
        self.assertFalse(self.blessed(session));self.assertFalse(self.blessed(session,'B'))
        session=self.replay(session,load=True)
        options=session.packet('pilot:A',full=True)['decision']['ctx']['options']
        chosen=next(row for row in options if original.ref in row['id'])
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',{'action_id':'choose','replacement':chosen['id']}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':'choose','replacement':chosen['id']})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertTrue(self.blessed(session));self.assertFalse(self.blessed(session,'B'))
        self.assertEqual(source.oracle_id,session.state.cards[source.object_id].oracle_id)
        self.assertIn('flying',[k.casefold() for k in session.engine._effective_card_data(session.state.cards[source.object_id])['keywords']])
        self.replay(session,load=True)

    def test_phased_out_source_cannot_award_despite_ten_other_permanents(self):
        session=self.session(408060);engine=session.engine
        self.lands(engine,10)
        source=self.add(engine,'Skymarcher Aspirant',ref='ascend-phased-source');source.phased_out=True
        spell=self.add(engine,'Generic Ascend Draw',zone='hand',ref='ascend-no-active-source-draw')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        self.assertFalse(self.blessed(session));self.cast(session,'A',spell);self.resolve(session)
        self.assertFalse(self.blessed(session))
        self.assertNotIn('citys_blessing',session.state.players['A'].stats)
        self.replay(session,load=True)


class OcelotPrideCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        fixtures = ROOT / "tests" / "fixtures"
        folder = Path(cls.temporary.name)
        sources = [fixtures / "ascend-city-blessing-cards.json"]
        support = {
            "ability-source-counter-cards.json": {"Sol Ring"},
            "additional-conditional-modifier-cards.json": {"Parallel Lives", "Revitalize"},
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Act of Treason", "Forest", "Grizzly Bears", "Island", "Unsummon", "Wastes"},
        }
        for name, selected in support.items():
            data = json.loads((fixtures / name).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in selected]
            assert {row["name"] for row in data["cards"]} == selected, name
            ids = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            piece = folder / name
            piece.write_text(json.dumps(data), encoding="utf-8")
            sources.append(piece)
        path = folder / "ocelot-pride.sqlite3"
        build_fixture_database(sources, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Ocelot Pride", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_ocelot_whole_card_compiles_and_copy_scope_is_required(self):
        from copy import deepcopy
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.token_copy_recipes import ENTERED_TOKEN_COPY_BATCH_CAPABILITY, TOKEN_COPY_BATCH_FIELD
        from scripts.update_capability_evidence import build_index, discover_tests

        card = self.db.lookup("Ocelot Pride", fuzzy=False)

        def compile_card(original, registry=self.registry):
            return compile_oracle_card(original, capability_registry=registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(set(card.oracle_text.splitlines()), {node.text for node in ir.faces[0].nodes})
        ability, = [node for node in ir.faces[0].nodes if node.event == "step.begin"]
        self.assertIn(ENTERED_TOKEN_COPY_BATCH_CAPABILITY, ability.capability_dependencies)
        self.assertIn("trigger.condition.fixed_public_state", ability.capability_dependencies)
        life_gain = ability.event_condition["all"][1]["condition"]
        self.assertEqual(("controller_life_gained_this_turn", 1), (life_gain["fact"], life_gain["amount"]))
        self.assertIn("player.designation.citys_blessing", ability.capability_dependencies)
        cat, branch = ability.effects
        self.assertEqual(("create_token", "apply_if_public_condition"), (cat["op"], branch["op"]))
        self.assertEqual("controller_has_citys_blessing", branch["condition"]["kind"])
        self.assertEqual({"schema_version": 5, "kind": "controller_entered_tokens"},
                         branch["effects"][0][TOKEN_COPY_BATCH_FIELD])

        for before, after in (
            ("that entered this turn", "that entered under your control this turn"),
            ("you have the city's blessing", "you have an unknown designation"),
            ("you gained life this turn", "you expect to gain life this turn"),
        ):
            with self.subTest(after=after):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                self.assertNotEqual("exact", compile_card(changed).status)
        from quorune.rules.capabilities import read_capability_registry_document
        source = ROOT / "quorune" / "rules" / "capability-registry.json"
        raw = deepcopy(read_capability_registry_document(source))
        owner = next(row for row in raw["capabilities"] if row["id"] == ENTERED_TOKEN_COPY_BATCH_CAPABILITY)
        owner.update(status="blocked", blockers=["Withhold the current-entry token-copy scope"])
        registry = CapabilityRegistry(raw)
        index = build_index(
            registry_value=raw,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual("exact", compile_card(card, registry).status)
        with patch("quorune.compiler.token_copy_templates._token_copy_batch_template", return_value=None):
            self.assertNotEqual("exact", compile_card(card).status)

    def prepare_scene(self, game, source, *, mana=None):
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana)
        self.checkpoint(game)

    def lands(self, game, count):
        for index in range(count):
            self.add(game.engine, "Generic Bound Plains", ref=f"pride-land-{index}")

    def tokens(self, game, seat="A"):
        return {card.object_id: card for card in game.state.cards.values()
                if card.is_token and card.zone == "battlefield" and card.controller == seat}

    def copy_token(self, game, source, *, seat="A", tapped=False):
        ref, = game.engine.create_token(seat, name="", copy_of=source.ref, tapped=tapped,
                                        reason="Prepare the authoritative token incarnation")
        return next(card for card in game.state.cards.values() if card.ref == ref)

    def current_cats(self, game):
        return [card for card in self.tokens(game).values()
                if "cat" in game.engine._type_parts(game.engine._effective_card_data(card)["type_line"])[1]]

    def wait_end_step(self, game):
        self.until(game, lambda current: current.state.step == "end_step"
                   and current.state.pending_decision is not None and current.state.pending_decision.kind == "priority")

    def test_ocelot_first_cat_awards_blessing_before_copy_after_earlier_life_gain(self):
        game = self.session(767001)
        pride = self.add(game.engine, "Ocelot Pride", zone="hand")
        revitalize = self.add(game.engine, "Revitalize", zone="hand")
        self.lands(game, 8)
        self.prepare_scene(game, pride, mana={"W": 2, "C": 1})
        self.cast_for(game, "A", revitalize, reserve={"W": 1})
        self.resolve_top(game)
        self.assertEqual(43, game.state.players["A"].life)
        self.cast_for(game, "A", pride)
        self.resolve_top(game)
        self.assertEqual(9, len(game.state.players["A"].zones["battlefield"]))
        self.assertFalse(game.state.players["A"].stats.get("citys_blessing", False))
        self.assertTrue({"first strike", "lifelink"} <= set(game.engine._combat_keywords(game.state.cards[pride.object_id])))
        self.wait_end_step(game)
        self.assertEqual(1, self.trigger_count(game, pride))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertTrue(game.state.players["A"].stats["citys_blessing"])
        self.assertEqual(2, len(self.current_cats(game)))
        self.assertEqual(11, len(game.state.players["A"].zones["battlefield"]))
        for cat in self.current_cats(game):
            self.assertEqual(game.state.turn_sequence, cat.entered_battlefield_turn_sequence)
            data = game.engine._effective_card_data(cat)
            self.assertEqual(("1", "1"), (str(data["power"]), str(data["toughness"])))
            self.assertEqual(["W"], list(data["colors"]))
        self.replay(game)

    def test_ocelot_uses_current_control_and_copiable_values_after_source_departure(self):
        from collections import Counter

        game = self.session(767002)
        pride = self.add(game.engine, "Ocelot Pride")
        revitalize = self.add(game.engine, "Revitalize", zone="hand")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        model = self.add(game.engine, "Grizzly Bears", seat="B")
        old_model = self.add(game.engine, "Forest")
        lost_model = self.add(game.engine, "Wastes")
        artifact = self.add(game.engine, "Sol Ring")
        self.lands(game, 9)
        turn = game.state.turn_sequence
        game.state.turn_sequence = turn - 1
        old = self.copy_token(game, old_model)
        game.state.turn_sequence = turn
        gained = self.copy_token(game, model, seat="B")
        gained.counters["+1/+1"] = 2
        lost = self.copy_token(game, lost_model)
        game.engine.change_control(lost.object_id, "C", reason="Prepare an earlier transfer of a current token")
        current_artifact = self.copy_token(game, artifact, tapped=True)
        self.add(game.engine, "Parallel Lives")
        self.prepare_scene(game, pride, mana={"W": 1, "R": 1, "C": 3})
        self.cast_for(game, "A", revitalize, reserve={"R": 1, "C": 2})
        self.resolve_top(game)
        self.cast_for(game, "A", steal, [gained.ref])
        self.resolve_top(game)
        self.assertEqual("A", game.state.cards[gained.object_id].controller)
        self.assertEqual(turn, game.state.cards[gained.object_id].entered_battlefield_turn_sequence)
        self.assertTrue(game.state.players["A"].stats["citys_blessing"])
        self.wait_end_step(game)
        self.assertEqual(1, self.trigger_count(game, pride))
        self.cast_for(game, "B", bounce, [pride.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[pride.object_id].zone)
        before = set(self.tokens(game))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        all_tokens = self.tokens(game)
        created = [card for oid, card in all_tokens.items() if oid not in before]
        copied_names = Counter(card.printed_name for card in created)
        self.assertEqual(10, len(created))
        self.assertEqual(2, copied_names["Grizzly Bears"])
        self.assertEqual(2, copied_names["Sol Ring"])
        self.assertEqual(6, len(self.current_cats(game)))
        self.assertEqual(0, copied_names[old.printed_name])
        self.assertEqual(0, copied_names[lost.printed_name])
        self.assertIn(old.object_id, all_tokens)
        self.assertIn(lost.object_id, self.tokens(game, "C"))
        self.assertTrue(game.state.cards[current_artifact.object_id].tapped)
        for token in created:
            self.assertFalse(token.tapped)
            self.assertFalse(token.counters)
            self.assertEqual(turn, token.entered_battlefield_turn_sequence)
        self.replay(game)

    def test_ocelot_does_not_trigger_from_another_players_life_gain(self):
        game = self.session(767003)
        pride = self.add(game.engine, "Ocelot Pride")
        revitalize = self.add(game.engine, "Revitalize", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
        self.prepare_scene(game, pride)
        self.cast_for(game, "B", revitalize)
        self.resolve_top(game)
        self.assertEqual((40, 43), tuple(game.state.players[seat].life for seat in "AB"))
        self.wait_end_step(game)
        self.assertEqual(0, self.trigger_count(game, pride))
        self.assertFalse(self.tokens(game))
        self.replay(game)


if __name__=='__main__':unittest.main()
