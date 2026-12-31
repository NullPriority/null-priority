"""Independent OR boundaries for type, subtype and supertype graveyard cards."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
from pathlib import Path
import json,tempfile
import unittest
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
import scenario_protocol_fixture as scenario
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from quorune.compiler.return_to_hand_templates import targeted_own_graveyard_return_to_hand_effect_template
from quorune.graveyard_target_unions import mixed_graveyard_target,mixed_graveyard_target_from_schema
from quorune.rules.graveyard_card_targets import OwnGraveyardCardTargetSpec
from quorune.targets import target_plan
from native_database_fixture import finish_bound_native_database


class GraveyardMixedFormModelTests(unittest.TestCase):
    def test_verified_mixed_owner_withdrawal_keeps_ordinary_return_and_draw(self):
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card
        from capability_evidence_support import build_verified_capability_registry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(r for r in raw['capabilities'] if r['id']=='target.card.own_graveyard_mixed_forms').update(status='blocked',blockers=['mixed target owner withdrawn'])
        registry = build_verified_capability_registry(raw)
        for text,expected in (('Return target Spirit, instant, or sorcery card from your graveyard to your hand.',False),
                ('Return target instant or sorcery card from your graveyard to your hand.',True),('Draw a card.',True)):
            self.assertEqual(expected,compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=registry).status=='exact')
    def test_qualities_are_alternatives_and_preserve_the_common_graveyard_header(self):
        for phrase,positives,negative in (
                ('Spirit, instant, or sorcery',(({'creature'},{'spirit'},set()),({'instant'},set(),set()),({'sorcery'},set(),set())),({'artifact'},set(),set())),
                ('artifact, enchantment, or legendary',(({'artifact'},set(),set()),({'enchantment'},set(),set()),({'creature'},set(),{'legendary'})),({'creature'},{'spirit'},set()))):
            spec=mixed_graveyard_target(phrase);self.assertIsNotNone(spec)
            schema=spec.to_target_schema();group=target_plan(schema).groups[0]
            self.assertEqual((['graveyard'],['card'],'you',1),(schema['zones'],schema['categories'],schema['owner_relation'],schema['count']))
            for types,subtypes,supertypes in positives:
                self.assertTrue(group.matches_type_characteristics(types=types,subtypes=subtypes,supertypes=supertypes))
            self.assertFalse(group.matches_type_characteristics(types=negative[0],subtypes=negative[1],supertypes=negative[2]))
            self.assertEqual(schema,OwnGraveyardCardTargetSpec.from_target_schema(schema).to_target_schema())

    def test_mana_value_bound_wraps_the_whole_disjunction(self):
        template=targeted_own_graveyard_return_to_hand_effect_template(
            'Return target creature or Vehicle card with mana value 2 or less from your graveyard to your hand.')
        self.assertIsNotNone(template);schema=template.target_schema;self.assertEqual(2,schema['mana_value_max'])
        group=target_plan(schema).groups[0]
        self.assertTrue(group.matches_type_characteristics(types={'artifact'},subtypes={'vehicle'},supertypes=set()))
        self.assertTrue(group.matches_type_characteristics(types={'creature'},subtypes=set(),supertypes=set()))
        self.assertFalse(group.matches_type_characteristics(types={'artifact'},subtypes={'equipment'},supertypes=set()))
        self.assertEqual(schema,mixed_graveyard_target_from_schema(schema).to_target_schema())

    def test_malformed_duplicate_nested_and_unowned_qualifiers_reject(self):
        spec=mixed_graveyard_target('creature or Vehicle');schema=spec.to_target_schema()
        for changed in ({'owner_relation':'opponent'},{'zones':['battlefield']},{'count':True},
                {'characteristic_forms_any':[]},{'characteristic_forms_any':schema['characteristic_forms_any']*2},
                {'mana_value_max':True},{'unknown':True}):
            with self.subTest(changed=changed),self.assertRaises(ValueError):mixed_graveyard_target_from_schema({**schema,**changed})
        for phrase in ('Spirit or unknownkind','Spirit or Spirit','creature or tapped Vehicle','Spirit or instant or sorcery or artifact or land'):
            self.assertIsNone(mixed_graveyard_target(phrase))
        for field,value in (('types_any',('creature',)),('colors_any',('W',))):
            with self.assertRaises(ValueError):replace(spec,**{field:value})

    def test_homogeneous_old_payload_retains_its_existing_owner(self):
        text='Return target instant or sorcery card from your graveyard to your hand.'
        template=targeted_own_graveyard_return_to_hand_effect_template(text)
        self.assertEqual({'zones':['graveyard'],'categories':['card'],'owner_relation':'you','count':1,
            'types_any':['instant','sorcery']},template.target_schema)
        self.assertIsNone(mixed_graveyard_target('instant or sorcery'))


class GraveyardMixedFormNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'graveyard-mixed.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/graveyard-mixed-target-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Mixed graveyard')

    def choose_target(self,session,selected,excluded=()):
        self.assertEqual('semantic.target',session.state.pending_decision.kind)
        for card in excluded:
            before=authoritative_state_hash(session.state)
            result=session.act('pilot:A',{'action_id':'choose','targets':[card.ref]})
            self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        return self.target(session,'A',[selected.ref])

    def pastcaller_witness(self,seed,index):
        session=self.session(seed);source=self.add(session.engine,'Returned Pastcaller',zone='hand')
        spirit=self.add(session.engine,'Spectral Sailor',zone='graveyard')
        instant=self.add(session.engine,'Counterspell',zone='graveyard')
        sorcery=self.add(session.engine,'Divination',zone='graveyard')
        other=self.add(session.engine,'Sol Ring',zone='graveyard')
        foreign=self.add(session.engine,'Spectral Sailor',seat='B',zone='graveyard',ref='foreign-spirit')
        private=self.add(session.engine,'Counterspell',seat='B',zone='hand',ref='graveyard-private')
        chosen=(spirit,instant,sorcery)[index];identity=chosen.logical_object_id
        self.assert_closed(session,source);self.prepare(session,mana={'C':20,'R':5,'W':5});self.checkpoint(session)
        offered=self.action(session,'A',source)
        result=session.act('pilot:A',{'action_id':offered['id'],'cost_option':offered['cost_options'][0]['id'],'pay':'auto'})
        self.assertTrue(result.ok,result.summary);self.assertEqual('semantic.target',self.resolve(session).kind)
        session=self.replay(session,load=True);self.choose_target(session,chosen,(other,foreign))
        for seat in 'ACD':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.assertIsNone(self.resolve(session))
        self.assertEqual('hand',session.state.cards[chosen.object_id].zone,'each printed alternative must return its selected card')
        self.assertNotEqual(identity,session.state.cards[chosen.object_id].logical_object_id)
        for card in (spirit,instant,sorcery):
            if card.object_id!=chosen.object_id:self.assertEqual('graveyard',session.state.cards[card.object_id].zone)
        self.replay(session,load=True)

    def test_actual_pastcaller_returns_each_alternative_and_rejects_wrong_owner_or_quality(self):
        for index in range(3):
            with self.subTest(index=index):self.pastcaller_witness(992100+index,index)

    def test_actual_adventure_can_return_a_legendary_creature_without_artifact_or_enchantment(self):
        session=self.session(992200);source=self.add(session.engine,'Crystal Dragon // Rob the Hoard',zone='hand')
        chosen=self.add(session.engine,'Isamaru, Hound of Konda',zone='graveyard')
        other=self.add(session.engine,'Grizzly Bears',zone='graveyard')
        self.assert_closed(session,source);self.prepare(session,mana={'C':20,'W':5});self.checkpoint(session)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(a for a in actions if a.get('card')==source.ref and a.get('face')=='Rob the Hoard')
        before=authoritative_state_hash(session.state)
        bad={'action_id':offered['id'],'face':'Rob the Hoard','targets':[other.ref],'pay':'auto'}
        self.assertFalse(session.act('pilot:A',bad).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',{**bad,'targets':[chosen.ref]});self.assertTrue(result.ok,result.summary)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('hand',session.state.cards[chosen.object_id].zone)
        self.assertEqual('exile',session.state.cards[source.object_id].zone)
        self.replay(session,load=True)

    def test_actual_crewed_recovery_unit_applies_mana_bound_to_creature_or_vehicle(self):
        session=self.session(992300);source=self.add(session.engine,'Imperial Recovery Unit')
        pilot=self.add(session.engine,'Grizzly Bears');self.add(session.engine,'Fervor')
        chosen=self.add(session.engine,'Consulate Dreadnought',zone='graveyard')
        expensive=self.add(session.engine,"Renegade Freighter",zone='graveyard')
        unrelated=self.add(session.engine,'Sol Ring',zone='graveyard')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(a for a in actions if a.get('source')==source.ref and any(
            cost.get('k')=='crew' for cost in a.get('cost_summary',{}).get('choose_cost',())))
        result=session.act('pilot:A',{'action_id':offered['id'],'cost_cards':[pilot.ref]});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));self.attack(session,[(source,'B')])
        self.assertEqual('semantic.target',session.state.pending_decision.kind)
        session=self.replay(session,load=True);self.choose_target(session,chosen,(expensive,unrelated))
        self.assertIsNone(self.resolve(session));self.assertEqual('hand',session.state.cards[chosen.object_id].zone)
        self.replay(session,load=True)

    def test_actual_raptor_can_select_food_or_select_zero(self):
        for index,choose in enumerate((True,False)):
            with self.subTest(choose=choose):
                session=self.session(992400+index);source=self.add(session.engine,'Ragamuffin Raptor',zone='hand')
                food=self.add(session.engine,'Candy Trail',zone='graveyard');other=self.add(session.engine,'Sol Ring',zone='graveyard')
                self.assert_closed(session,source);self.prepare(session,mana={'C':20,'G':5});self.checkpoint(session)
                self.cast(session,'A',source);self.assertEqual('semantic.target',self.resolve(session).kind)
                session=self.replay(session,load=True)
                if choose:self.choose_target(session,food,(other,))
                else:
                    result=session.act('pilot:A',{'action_id':'choose','targets':[]});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(session));self.assertEqual('hand' if choose else 'graveyard',session.state.cards[food.object_id].zone)
                self.replay(session,load=True)

    def test_fresh_omitted_subtype_alternative_is_killed(self):
        from quorune.target_forms import TargetCharacteristicForm
        original=TargetCharacteristicForm.matches;observed=[]
        def omitted(form,**kwargs):
            if form.subtypes_any==('spirit',):observed.append(True);return False
            return original(form,**kwargs)
        with patch.object(TargetCharacteristicForm,'matches',omitted):
            with self.assertRaises((AssertionError,StopIteration)):self.pastcaller_witness(992500,0)
        self.assertTrue(observed)


class ThreeTypeGraveyardReturnTests(SelectedCatalogFixture, unittest.TestCase):
    source_name = "Possessed Skaab"
    choose_target = GraveyardMixedFormNativeTests.choose_target

    def setUp(self):
        self.use_selected_catalog()

    def test_homogeneous_three_type_target_and_source_death_replacement_are_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.graveyard_exile_model import GRAVEYARD_EXILE_CAPABILITY, GraveyardExileScope, GraveyardExileSpec
        from quorune.oracle_ir import compile_oracle_card

        card = self.db.lookup(self.source_name, fuzzy=False)
        self.assertEqual("a42b567d-6bfc-49e7-8f91-917e2bb3046c", card.oracle_id)
        self.assertEqual(("{3}{U}{B}", "Creature — Zombie", "3", "2"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        ruling, = self.db.rulings(card)
        self.assertEqual("2015-06-22", ruling.published_at)
        lines = ["When this creature enters, return target instant, sorcery, or creature card from your graveyard to your hand.",
                 "If this creature would die, exile it instead."]
        self.assertEqual(lines, card.oracle_text.splitlines())
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, death = ir.faces[0].nodes
        self.assertTrue(entry.lowerable and death.lowerable)
        self.assertEqual(lines, [card.oracle_text[n.span.start:n.span.end] for n in (entry, death)])
        self.assertEqual("permanent.enter.self", entry.event)
        self.assertEqual({"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                          "count": 1, "types_any": ["creature", "instant", "sorcery"]}, entry.target_schema)
        self.assertEqual("return_graveyard_card_to_owner_hand", entry.effects[0]["op"])
        self.assertEqual("zone.change", death.event)
        handler, = death.handlers
        self.assertEqual(GraveyardExileScope.SOURCE_DIES, GraveyardExileSpec.from_descriptor(handler).scope)
        game = self.session(992600)
        source = self.add(game.engine, self.source_name)
        self.assert_closed(game, source)
        for capability, node in (("card.return.own_graveyard_to_owner_hand", entry),
                                 (GRAVEYARD_EXILE_CAPABILITY, death)):
            with self.subTest(capability=capability):
                self.assertIn(capability, node.capability_dependencies)
                program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                            if capability in p.capability_dependencies)
                self.assertEqual("trusted", program.trust_level)
                self.assertFalse(program.requires_arbiter)
                bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(bound["strict"], bound["blockers"])
                self.assert_shared_capability_required(card.oracle_id, capability)
        for old, new in (("or creature", "or tapped creature"), ("instant, sorcery", "instant, instant"),
                         ("this creature would die", "another creature would die")):
            with self.subTest(change=new):
                altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)

    def test_cast_then_choose_exactly_one_owned_graveyard_card_of_each_type(self):
        for index, name in enumerate(("Counterspell", "Divination", "Grizzly Bears", "Alpha Myr")):
            with self.subTest(target=name):
                game = self.session(992610 + index)
                source = self.add(game.engine, self.source_name, zone="hand")
                choices = [self.add(game.engine, option, zone="graveyard")
                           for option in ("Counterspell", "Divination", "Grizzly Bears", "Alpha Myr")]
                chosen = choices[index]
                original = chosen.logical_object_id
                artifact = self.add(game.engine, "Sol Ring", zone="graveyard")
                foreign = self.add(game.engine, name, zone="graveyard", seat="B", ref="foreign-choice")
                elsewhere = self.add(game.engine, name, zone="exile", ref="exiled-choice")
                hidden = self.add(game.engine, "Counterspell", zone="hand", seat="C", ref="private-counter")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "U": 1, "B": 1})
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:B", {"action_id": "cast:" + source.ref, "pay": "auto"},
                )
                self.cast(game, "A", source)
                self.assertEqual("graveyard", game.state.cards[chosen.object_id].zone)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                game = self.replay(game, load=True)
                for targets in ([], [choices[0].ref, choices[1].ref]):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "targets": targets},
                    )
                self.choose_target(game, chosen, (artifact, foreign, elsewhere))
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual("graveyard", game.state.cards[chosen.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertNotEqual(original, game.state.cards[chosen.object_id].logical_object_id)
                self.assertIn(chosen.object_id, game.state.players["A"].zones["hand"])
                for card in (*choices, artifact, foreign):
                    if card.object_id != chosen.object_id:
                        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.assertEqual("exile", game.state.cards[elsewhere.object_id].zone)
                for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
                self.replay(game, load=True)

    def test_lost_graveyard_target_and_departed_source_have_different_results(self):
        for index, answer_name in enumerate(("Cremate", "Murder")):
            with self.subTest(response=answer_name):
                game = self.session(992620 + index)
                source = self.add(game.engine, self.source_name, zone="hand")
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                answer = self.add(game.engine, answer_name, zone="hand", seat="B")
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                scenario.prepare_checkpoint(self, game, source, answer, mana={"C": 3, "U": 1, "B": 1})
                self.cast(game, "A", source)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                self.choose_target(game, target)
                victim = target if answer_name == "Cremate" else source
                self.cast(game, "B", answer, [game.state.cards[victim.object_id].ref])
                self.resolve_top(game)
                self.assertEqual("exile", game.state.cards[victim.object_id].zone)
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if answer_name == "Cremate" else "hand", game.state.cards[target.object_id].zone)
                self.assertEqual("battlefield" if answer_name == "Cremate" else "exile", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_only_self_death_is_replaced_and_dies_observers_see_no_event(self):
        cases = (("Lightning Bolt", {"R": 1}), ("Puncture Blast", {"C": 2, "R": 1}),
                 ("Village Rites", {"B": 1}), ("Unsummon", {"U": 1}), ("Murder", {"B": 2, "C": 1}))
        for index, (name, price) in enumerate(cases):
            with self.subTest(spell=name):
                game = self.session(992630 + index)
                source = self.add(game.engine, self.source_name, zone="hand")
                observer = self.add(game.engine, "Zulaport Cutthroat")
                other = self.add(game.engine, "Grizzly Bears")
                spell = self.add(game.engine, name, zone="hand")
                self.add(game.engine, "Sol Ring", zone="graveyard")
                mana = {"C": 3, "U": 1, "B": 1}
                for color, amount in price.items():
                    mana[color] = mana.get(color, 0) + amount
                scenario.prepare_checkpoint(self, game, source, observer, spell, mana=mana)
                self.cast(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.stack)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                if name == "Village Rites":
                    self.priority(game, "A")
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": "cast:" + spell.ref, "pay": "auto",
                        "sacrifice_cards": [game.state.cards[source.object_id].ref],
                    })
                    self.assertEqual("exile", game.state.cards[source.object_id].zone)
                    self.assertEqual(0, self.trigger_count(game, observer))
                else:
                    victim = other if name == "Murder" else source
                    self.cast(game, "A", spell, [game.state.cards[victim.object_id].ref])
                self.resolve_top(game)
                ordinary_death = name == "Murder"
                source_zone = "battlefield" if ordinary_death else "hand" if name == "Unsummon" else "exile"
                self.assertEqual(source_zone, game.state.cards[source.object_id].zone)
                self.assertEqual("graveyard" if ordinary_death else "battlefield", game.state.cards[other.object_id].zone)
                self.assertEqual(int(ordinary_death), self.trigger_count(game, observer))
                self.assertIsNone(self.resolve(game))
                self.assertEqual([41, 39, 39, 39] if ordinary_death else [40] * 4,
                                 [game.state.players[seat].life for seat in "ABCD"])
                self.replay(game, load=True)
