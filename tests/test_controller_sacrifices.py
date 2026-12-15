from __future__ import annotations

"""Pinned CR701.21a and 608.2c: the resolving controller sacrifices its permanent."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as bound_witnesses
from test_bound_effect_programs import record


class ControllerSacrificeCompilerTests(unittest.TestCase):
    def test_mandatory_controller_sacrifice_uses_affected_player_choice(self):
        cap=load_default_capability_registry()
        for text in ('Sacrifice a creature.', 'You sacrifice a permanent.', 'Sacrifice two lands.'):
            ir=compile_oracle_card(record(text,'Sorcery'),capability_registry=cap)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            effect=ir.faces[0].nodes[0].effects[0]
            self.assertEqual(['$controller'],effect['players'])
            self.assertEqual('sacrifice',effect['then'])
            self.assertIsNone(ir.faces[0].nodes[0].target_schema)
        for text in ('Sacrifice another creature.', 'Sacrifice any number of creatures.',
                     'You sacrifices a creature.', 'Target player sacrifice a creature.',
                     'Sacrifice a creature. If you do, draw cards equal to its power.'):
            self.assertNotEqual('exact',compile_oracle_card(record(text,'Sorcery'),capability_registry=cap).status,text)
        text='At the beginning of your upkeep, sacrifice a Homunculus.'
        ir=compile_oracle_card(record(text,'Creature'),capability_registry=cap)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        self.assertEqual(['homunculus'],ir.faces[0].nodes[0].effects[0]['predicate']['subtypes_all'])
        from quorune.compiler.affected_player_sacrifice_templates import fixed_affected_player_sacrifice_effect_template
        from quorune.rules.affected_player_sacrifice_capability_shapes import fixed_affected_player_sacrifice_node_capabilities
        template=fixed_affected_player_sacrifice_effect_template('Sacrifice a Homunculus.')
        effect=template.effects[0]
        for change in ({'count':True},{'players':['$context.player']},{'then':'destroy'}):
            self.assertEqual((),fixed_affected_player_sacrifice_node_capabilities(
                effects=({**effect,**change},),target_schema=None,mechanic_ids=template.mechanics))
        for predicate_change in ({'types_all':[]},{'owner':'A'},{'keywords_all':['flying']}):
            changed={**effect,'predicate':{**effect['predicate'],**predicate_change}}
            self.assertEqual((),fixed_affected_player_sacrifice_node_capabilities(
                effects=(changed,),target_schema=None,mechanic_ids=template.mechanics))
        with patch('quorune.compiler.resolution_effect_templates.fixed_affected_player_sacrifice_effect_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record('Sacrifice a creature.','Sorcery'),capability_registry=cap).status)


class ControllerSacrificeActionTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    add=bound_witnesses.BoundEffectProgramRuntimeTests.add
    ready=bound_witnesses.BoundEffectProgramRuntimeTests.ready
    checkpoint=bound_witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve=bound_witnesses.BoundEffectProgramRuntimeTests.resolve
    replay=bound_witnesses.BoundEffectProgramRuntimeTests.replay
    session=bound_witnesses.BoundEffectProgramRuntimeTests.session

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'controller-sacrifice.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/controller-sacrifice-cards.json',ROOT/'tests/fixtures/whole-hand-discard-cards.json',
            ROOT/'tests/fixtures/conditional-exile-cards.json',ROOT/'tests/fixtures/typed-land-entry-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Controller sacrifice witness',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    def complete_sacrifice(self,session,ref):
        self.assertEqual('choice.apnap',self.resolve(session).kind)
        packet=session.packet('pilot:A',full=True)['decision']['ctx']
        self.assertIn(ref,str(packet))
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B',{'action_id':'choose','cards':[ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        resumed=self.replay(session,load=True)
        accepted=resumed.act('pilot:A',{'action_id':'choose','cards':[ref]})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(resumed)
        self.replay(resumed,load=True)
        return resumed

    def test_original_entry_sacrifice_can_choose_the_source_or_another_controlled_creature(self):
        for index,self_choice in enumerate((True,False)):
            session=self.session(701210+index);engine=session.engine
            source=self.add(engine,'Accursed Centaur',zone='hand',ref='original-controller-sacrifice')
            other=self.add(engine,'Generic Bound Body',ref='own-sacrifice-contrast')
            enemy=self.add(engine,'Generic Bound Body',seat='B',ref='other-controller-sacrifice')
            action=self.ready(session,source,{'B':1});self.checkpoint(session)
            self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
            chosen=source if self_choice else other
            self.assertEqual('choice.apnap',self.resolve(session).kind)
            before=authoritative_state_hash(session.state)
            self.assertFalse(session.act('pilot:A',{'action_id':'choose','cards':[enemy.ref]}).ok)
            self.assertEqual(before,authoritative_state_hash(session.state))
            resumed=self.complete_sacrifice(session,chosen.ref)
            self.assertEqual('graveyard',resumed.state.cards[chosen.object_id].zone)
            self.assertEqual('battlefield',resumed.state.cards[enemy.object_id].zone)
            survivor=other if self_choice else source
            self.assertEqual('battlefield',resumed.state.cards[survivor.object_id].zone)

    def test_original_lotus_field_hexproof_does_not_prevent_controller_sacrifice(self):
        # CR 702.11b restricts opposing targets; CR 701.21 sacrifice is not targeting.
        session=self.session(701216);engine=session.engine
        field=self.add(engine,'Lotus Field',zone='hand',ref='hexproof-sacrifice-field')
        spell=self.add(engine,'Perilous Research',zone='hand',ref='controller-land-sacrifice')
        self.ready(session,field,{'U':1,'C':1});self.checkpoint(session)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions if row.get('card')==field.ref)
        result=session.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(result.ok,result.summary)
        self.assertEqual('choice.apnap',self.resolve(session).kind)
        self.assertTrue(session.act('pilot:A',{'action_id':'choose','cards':[field.ref]}).ok)
        self.resolve(session)
        self.assertEqual('graveyard',session.state.cards[field.object_id].zone)
        self.replay(session,load=True)

        session=self.session(701217);engine=session.engine
        field=self.add(engine,'Lotus Field',ref='hexproof-research-field')
        spell=self.add(engine,'Perilous Research',zone='hand',ref='hexproof-research')
        action=self.ready(session,spell,{'U':1,'C':1});self.checkpoint(session)
        self.assertIn('hexproof',engine._combat_keywords(field))
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        hand_size=len(session.state.players['A'].zones['hand'])
        resumed=self.complete_sacrifice(session,field.ref)
        self.assertEqual('graveyard',resumed.state.cards[field.object_id].zone)
        self.assertEqual(hand_size+2,len(resumed.state.players['A'].zones['hand']))

    def test_subtype_sacrifice_uses_current_type_after_response_and_rejects_stale_choice(self):
        session=self.session(701220);engine=session.engine
        self.add(engine,'Puppet Conjurer',ref='subtype-observer')
        body=self.add(engine,'Generic Sacrifice Homunculus',ref='original-subtype-subject')
        other=self.add(engine,'Generic Bound Body',ref='become-subtype-subject')
        response=self.add(engine,'Generic Sacrifice Type Change',zone='hand',ref='type-change-response')
        action=self.ready(session,response,{'U':1})
        engine.state.active_player='A';engine.state.phase='beginning';engine.state.step='upkeep';engine.state.phase_index=1
        engine.permissions.invalidate_current();engine.state.pending_decision=None;engine.state.priority_player=None;engine.state.priority_passes=[]
        engine._enter_step()
        # The trigger is queued by real step entry; replay begins before the response.
        engine.state.players['A'].mana_pool['U']=1
        engine.permissions.invalidate_current();engine.state.pending_decision=None;engine._grant_priority('A');engine.pump()
        self.checkpoint(session)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(row for row in actions if row.get('card')==response.ref)
        accepted=session.act('pilot:A',{'action_id':offered['id'],'targets':[other.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('choice.apnap',self.resolve(session).kind)
        packet=session.packet('pilot:A',full=True)['decision']['ctx']
        self.assertIn(other.ref,str(packet))
        stale=self.replay(session,load=True)
        stale.engine.move_card(body.object_id,'outside',log=False)
        before=authoritative_state_hash(stale.state)
        self.assertFalse(stale.act('pilot:A',{'action_id':'choose','cards':[body.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(stale.state))
        resumed=self.complete_sacrifice(session,other.ref)
        self.assertEqual('graveyard',resumed.state.cards[other.object_id].zone)

    def test_original_upkeep_sacrifice_is_current_controller_scoped_and_replays(self):
        session=self.session(701214);engine=session.engine
        spell=self.add(engine,'Smothering Abomination',zone='hand',ref='original-upkeep-sacrifice')
        body=self.add(engine,'Generic Bound Body',ref='upkeep-sacrifice-choice')
        action=self.ready(session,spell,{'B':2,'C':2});self.checkpoint(session)
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        self.resolve(session)
        engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.priority_player=None;engine.state.priority_passes=[]
        engine.state.active_player='A';engine.state.phase='beginning';engine.state.step='untap';engine.state.phase_index=0
        engine._grant_priority('A');engine.pump()
        self.checkpoint(session);before=len(session.state.players['A'].zones['hand'])
        for _ in range(8):
            if session.state.step=='upkeep':break
            result=session.act(session.pending_principals()[0],{'action_id':'pass'})
            self.assertTrue(result.ok,result.summary)
        self.assertEqual('upkeep',session.state.step)
        resumed=self.complete_sacrifice(session,body.ref)
        self.assertEqual('graveyard',resumed.state.cards[body.object_id].zone)
        self.assertEqual(before+1,len(resumed.state.players['A'].zones['hand']))

    def test_original_perilous_research_draws_before_controller_sacrifice_choice(self):
        session=self.session(701215);engine=session.engine
        spell=self.add(engine,'Perilous Research',zone='hand',ref='original-research-sacrifice')
        body=self.add(engine,'Generic Bound Body',ref='research-sacrifice-choice')
        action=self.ready(session,spell,{'U':1,'C':1});self.checkpoint(session)
        before=len(session.state.players['A'].zones['hand'])
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        self.assertEqual('choice.apnap',self.resolve(session).kind)
        self.assertEqual(before+1,len(session.state.players['A'].zones['hand']))
        resumed=self.complete_sacrifice(session,body.ref)
        self.assertEqual('graveyard',resumed.state.cards[body.object_id].zone)
        self.assertEqual(before+1,len(resumed.state.players['A'].zones['hand']))

    def test_original_puppet_upkeep_uses_current_creature_subtype_and_empty_sets(self):
        for index,eligible in enumerate((True,False)):
            session=self.session(701216+index);engine=session.engine
            source=self.add(engine,'Puppet Conjurer',ref='original-puppet-sacrifice')
            own=self.add(engine,'Generic Sacrifice Homunculus' if eligible else 'Generic Bound Body',ref='own-subtype-choice')
            enemy=self.add(engine,'Generic Sacrifice Homunculus',seat='B',ref='other-subtype-choice')
            engine.state.active_player='A';engine.state.phase='beginning';engine.state.step='untap';engine.state.phase_index=0
            engine._grant_priority('A');engine.pump();self.checkpoint(session)
            for _ in range(8):
                if session.state.step=='upkeep':break
                result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
            self.assertEqual('upkeep',session.state.step)
            if eligible:
                resumed=self.complete_sacrifice(session,own.ref)
                self.assertEqual('graveyard',resumed.state.cards[own.object_id].zone)
            else:
                self.assertIsNone(self.resolve(session));resumed=session;self.replay(resumed,load=True)
                self.assertEqual('battlefield',resumed.state.cards[own.object_id].zone)
            self.assertEqual('battlefield',resumed.state.cards[enemy.object_id].zone)

    def test_original_controller_sacrifice_keeps_choice_across_destination_replacement(self):
        session=self.session(701224);engine=session.engine
        first=self.add(engine,'Dauthi Voidwalker',seat='B',ref='controller-replacement-first')
        second=self.add(engine,'Dauthi Voidwalker',seat='B',ref='controller-replacement-second')
        body=self.add(engine,'Generic Bound Body',ref='replacement-sacrifice-subject')
        spell=self.add(engine,'Perilous Research',zone='hand',ref='replacement-research')
        action=self.ready(session,spell,{'U':1,'C':1});self.checkpoint(session)
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        self.assertEqual('choice.apnap',self.resolve(session).kind)
        accepted=session.act('pilot:A',{'action_id':'choose','cards':[body.ref]})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('replacement.order',session.state.pending_decision.kind)
        self.assertEqual('battlefield',session.state.cards[body.object_id].zone)
        resumed=self.replay(session,load=True)
        principal=resumed.pending_principals()[0]
        options=resumed.packet(principal,full=True)['decision']['ctx']['options']
        before=authoritative_state_hash(resumed.state)
        self.assertFalse(resumed.act('pilot:D',{'action_id':'choose','replacement':options[0]['id']}).ok)
        self.assertEqual(before,authoritative_state_hash(resumed.state))
        for _ in range(8):
            pending=resumed.state.pending_decision
            if pending is None or pending.kind!='replacement.order':break
            principal=resumed.pending_principals()[0]
            options=resumed.packet(principal,full=True)['decision']['ctx']['options']
            result=resumed.act(principal,{'action_id':'choose','replacement':options[0]['id']})
            self.assertTrue(result.ok,result.summary)
        else:self.fail('Controller sacrifice replacement did not finish')
        self.resolve(resumed)
        self.assertEqual('exile',resumed.state.cards[body.object_id].zone)
        self.assertEqual('battlefield',resumed.state.cards[first.object_id].zone)
        self.assertEqual('battlefield',resumed.state.cards[second.object_id].zone)
        self.replay(resumed,load=True)


from inherited_composition_fixture import InheritedNativeFixture


class SacrificeLesserOptionalReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Harvest of Reckoning", "Enchantment", "{2}", 2, None, None,
             "Whenever you sacrifice a creature, you may return target creature card with lesser mana value "
             "from your graveyard to the battlefield tapped. Do this only once each turn."),
            ("Forested Gable", "Artifact Creature — Golem", "{4}", 4, "2", "3",
             "Sacrifice this creature: Draw a card."),
            ("Small Quarry Rover", "Artifact Creature — Golem", "{1}", 1, "1", "2", ""),
            ("Peer Quarry Rover", "Artifact Creature — Golem", "{4}", 4, "3", "3", ""),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original sacrifice choice and paid departure mana-value fixtures", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124300 + index:012d}", "name": name, "mana_cost": mana,
             "cmc": value, "type_line": type_line, "oracle_text": oracle_text, "colors": [],
             "color_identity": [], "power": power, "toughness": toughness,
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for index, (name, type_line, mana, value, power, toughness, oracle_text) in enumerate(specs)]}
        fixture = folder / "original-lesser-return.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "original-lesser-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original lesser return", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _sacrifice(self, game, payer):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{payer.ref}:")]
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[payer.object_id].zone)

    def _use_one_return(self):
        import json
        from quorune.record import authoritative_state_hash

        game = self.session(124300)
        game.state.config.semantic_policy = "trusted_only"
        enchantment = self.add(game.engine, "Harvest of Reckoning")
        payers = [self.add(game.engine, "Forested Gable", ref=f"gable-paid-{index}") for index in range(3)]
        first = self.add(game.engine, "Small Quarry Rover", zone="graveyard", ref="lesser-first")
        second = self.add(game.engine, "Small Quarry Rover", zone="graveyard", ref="lesser-second")
        equal = self.add(game.engine, "Peer Quarry Rover", zone="graveyard", ref="equal-card")
        foreign = self.add(game.engine, "Small Quarry Rover", seat="B", zone="graveyard", ref="foreign-graveyard")
        for card in (enchantment, *payers):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        for payer, chosen in zip(payers[:2], (first, second)):
            self._sacrifice(game, payer)
            self.assertEqual("semantic.target", game.state.pending_decision.kind)
            packet = game.packet("pilot:A", full=True)["decision"]
            self.assertIn(first.ref, json.dumps(packet))
            self.assertNotIn(equal.ref, json.dumps(packet))
            self.assertNotIn(foreign.ref, json.dumps(packet))
            self.target(game, "A", [chosen.ref])
        self.assertEqual(2, self.trigger_count(game, enchantment))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "choice": "apply"}
        prior = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(prior, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        declined = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(declined.ok, declined.summary)
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        chosen = game.act("pilot:A", command)
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual(("battlefield", True), (game.state.cards[first.object_id].zone, game.state.cards[first.object_id].tapped))
        self._sacrifice(game, payers[2])
        self.assertEqual(0, self.trigger_count(game, enchantment))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.replay(game, load=True)

    def test_decline_does_not_spend_the_use_but_choosing_a_legal_return_does(self):
        self._use_one_return()

    def test_changing_strict_mana_value_ceiling_is_killed_by_ordered_native_choice(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.sacrifice_lesser_return import CAPABILITY, native

        self._use_one_return()
        game = self.session(124302)
        source = self.add(game.engine, "Harvest of Reckoning")
        original, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        retained = tuple(cap for cap in original.capability_dependencies if cap != CAPABILITY)
        altered = replace(original, capability_dependencies=retained,
            capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            altered, capability_registry=self.registry, profile="commander_review")["strict"])
        with patch.object(native, "sacrificed_creature_return_ceiling", side_effect=lambda facts: facts["mana_value"]):
            with self.assertRaises(AssertionError):
                self._use_one_return()


class OriginalSacrificeSourcePowerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Fens Keeper", "Creature — Human Shaman", "3", "4",
             "Whenever you sacrifice another nontoken permanent during your turn, put a number of +1/+1 counters "
             "equal to Fens Keeper's power on up to one other target creature."),
            ("Lantern Gauge", "Artifact", None, None, "Sacrifice this artifact: Draw a card."),
            ("Siltbank Crafter", "Artifact Creature — Golem", "2", "2", ""),
            ("Rally the Fen", "Instant", None, None, "Target creature gets +2/+2 until end of turn."),
            ("Return Below", "Instant", None, None, "Return target creature to its owner's hand."),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original own-turn sacrifice and other-creature power counters", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{125001 + i:012d}", "name": name, "mana_cost": "{0}", "cmc": 0,
             "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "power": power, "toughness": toughness, "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, power, toughness, oracle_text) in enumerate(specs)]}
        fixture = folder / "sacrifice-original-source-power.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "sacrifice-original-source-power.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original sacrifice source power", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _trigger(self, *, active, mode):
        from quorune.record import authoritative_state_hash

        game = self.session(125000)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Fens Keeper")
        gauge = self.add(game.engine, "Lantern Gauge")
        other = self.add(game.engine, "Siltbank Crafter", seat="C", ref="other-controller-counter-recipient")
        grow = self.add(game.engine, "Rally the Fen", seat="B", zone="hand")
        bounce = self.add(game.engine, "Return Below", seat="B", zone="hand")
        for card in (source, gauge, grow, bounce):
            self.assert_closed(game, card)
        self.prepare(game, active=active, actor="A")
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = [row for row in actions if row["id"].startswith(f"activate:{gauge.ref}:")]
        paid = game.act("pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.assertTrue(paid.ok, paid.summary)
        if active != "A":
            self.assertEqual(0, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
            return
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [source.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [] if mode == "declined" else [other.ref])
        if mode != "declined":
            self.cast_for(game, "B", grow, [source.ref])
            self.resolve_top(game)
            if mode == "departed":
                self.cast_for(game, "B", bounce, [source.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0 if mode == "declined" else 5, game.state.cards[other.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_scoped_sacrifice_uses_original_live_or_last_known_power_and_optional_other_target(self):
        for mode in ("current", "departed", "declined"):
            with self.subTest(mode=mode):
                self._trigger(active="A", mode=mode)
        self._trigger(active="B", mode="current")

    def test_changed_source_counter_amount_is_detected_on_native_resolution(self):
        from unittest.mock import patch
        from quorune.rules import sacrifice_source_power as owner

        self._trigger(active="A", mode="departed")
        original = owner.bind_sacrifice_source_power_counters

        def undercount(host, item, raw, *, instruction_pointer):
            result = original(host, item, raw, instruction_pointer=instruction_pointer)
            return {**result, "amount": result["amount"] - 1} if result is not None else None

        with patch.object(owner, "bind_sacrifice_source_power_counters", side_effect=undercount):
            with self.assertRaises(AssertionError):
                self._trigger(active="A", mode="departed")

    def test_sacrifice_source_power_scope_requires_independent_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        specifications = [('Fens Keeper', 'counter.producer.sacrifice_source_power_optional_other')]
        for index, (name, capability) in enumerate(specifications):
            with self.subTest(name=name):
                game = self.session(125890 + index)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if capability in p.capability_dependencies]
                retained = tuple(c for c in program.capability_dependencies if c != capability)
                without = replace(program, capability_dependencies=retained,
                    capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    without, capability_registry=self.registry, profile="commander_review")["strict"])
