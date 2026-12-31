from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from fixture_db_support import attach_fixture_db_deck

"""CR608.2b/c/n: a printed self-exile instruction happens only on resolution."""

from pathlib import Path
import json
from copy import deepcopy
from dataclasses import replace
import tempfile
import unittest
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_gain_and_get_sets as controls
from quorune.rules.evidence_storage import read_evidence_document
from native_database_fixture import native_database_teardown, finish_bound_native_database


class SelfExileReturnSpellTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=controls.GainAndGetSetTests.session
    add=controls.GainAndGetSetTests.add
    prepare=controls.GainAndGetSetTests.prepare
    checkpoint=controls.GainAndGetSetTests.checkpoint
    resolve=controls.GainAndGetSetTests.resolve
    replay=controls.GainAndGetSetTests.replay
    binding=controls.GainAndGetSetTests.binding
    priority=controls.GainAndGetSetTests.priority
    cast=controls.GainAndGetSetTests.cast
    actions=controls.GainAndGetSetTests.actions
    private_replay=controls.GainAndGetSetTests.private_replay
    top=controls.GainAndGetSetTests.top
    advance=controls.GainAndGetSetTests.advance

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'self-exile-return.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/attached-protection-cards.json',
            ROOT/'tests/fixtures/self-exile-return-cards.json',ROOT/'tests/fixtures/conditional-color-grant-cards.json',
            ROOT/'tests/fixtures/conditional-exile-cards.json',ROOT/'tests/fixtures/fixed-stack-spell-copy-cards.json',
            ROOT/'tests/fixtures/closed-effect-program-cards.json',ROOT/'tests/fixtures/announced-target-cardinality-cards.json',
            ROOT/'tests/fixtures/undaunted-cards.json',ROOT/'tests/fixtures/alrunds-epiphany-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Self-exile return')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def original(self,name,seed,count,payment,*,target_kinds=None):
        session=self.session(seed);source=self.add(session.engine,name,zone='hand')
        targets=[self.add(session.engine,kind,zone='graveyard',ref='return-target-'+str(i))
            for i,kind in enumerate(target_kinds if target_kinds is not None else ('Grizzly Bears','Generic Bound Growth')[:count])]
        foreign=self.add(session.engine,'Grizzly Bears',seat='B',zone='graveyard',ref='foreign-return-card')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand',ref='unrevealed-return-control')
        self.assertTrue(self.binding(session,source)['strict_capability_ready'],'Complete original '+name+' must admit')
        self.prepare(session,mana=payment)
        return session,source,targets,foreign,private

    def assert_known_returns(self,session,targets,owner='A'):
        for card in targets:
            self.assertEqual('hand',session.state.cards[card.object_id].zone)
            for seat in (s for s in 'ABCD' if s!=owner):
                player=session.packet('pilot:'+seat,full=True)['state']['players'][owner]
                self.assertNotIn('hand',player)
                self.assertIn(card.ref,{c['id'] for c in player.get('known_hand',())})

    def cast_original(self,name,seed,count,payment,*,x=None,discard=False,target_kinds=None):
        session,source,targets,foreign,private=self.original(name,seed,count,payment,target_kinds=target_kinds)
        prices=[self.add(session.engine,kind,zone='hand',ref='self-exile-price-'+str(i))
            for i,kind in enumerate(('Grizzly Bears','Generic Bound Growth')[:count])] if discard else []
        self.prepare(session,mana=payment);self.checkpoint(session)
        command={'action_id':'cast:'+source.ref,'targets':[c.ref for c in targets],'pay':'manual','payment':payment}
        if x is not None:command['x']=x
        if discard:command['discard_cards']=[c.ref for c in prices]
        self.assertTrue(any(r['id']==command['action_id'] for r in self.actions(session)))
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertFalse(session.act('pilot:A',{**command,'targets':[foreign.ref,*[c.ref for c in targets[1:]]]}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        if prices:
            self.assertFalse(session.act('pilot:A',{**command,'targets':[prices[0].ref,*[c.ref for c in targets[1:]]]}).ok)
            self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual('stack',session.state.cards[source.object_id].zone)
        self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in prices))
        self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in targets))
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        if x is not None:self.assertEqual(x,session.state.stack[-1].x_value)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assert_known_returns(session,targets)
        self.assertEqual('exile',session.state.cards[source.object_id].zone)
        self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in prices))
        self.assertEqual('graveyard',session.state.cards[foreign.object_id].zone)
        self.private_replay(session,private)


    def test_all_suns_dawn_offers_distinct_color_groups_and_returns_two_multicolored_cards(self):
        payment = {"C": 3, "G": 2}
        game, source, picks, foreign, private = self.original(
            "All Suns' Dawn", 7511016, 2, payment, target_kinds=("Lightning Helix",) * 2,
        )
        colorless = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="per-color-colorless")
        foreign = self.add(game.engine, "Lightning Helix", seat="B", zone="graveyard", ref="per-color-foreign")
        scenario.prepare_checkpoint(self, game, mana=payment)
        offer, = (row for row in self.actions(game) if row["id"] == f"cast:{source.ref}")
        groups = {row["id"]: row for row in offer["target_schema"]["groups"]}
        self.assertEqual(("white", "blue", "black", "red", "green"), tuple(groups))
        for color in groups:
            refs = set(groups[color]["legal_refs"])
            self.assertEqual({card.ref for card in picks} if color in ("white", "red") else set(), refs)
            self.assertNotIn(colorless.ref, refs)
            self.assertNotIn(foreign.ref, refs)
        targets = {"white": [picks[0].ref], "red": [picks[1].ref]}
        command = {"action_id": offer["id"], "targets": targets, "pay": "manual", "payment": payment}
        before = authoritative_state_hash(game.state)
        for seat, bad in (
            ("D", command),
            ("A", {**command, "targets": {"white": [picks[0].ref], "red": [picks[0].ref]}}),
            ("A", {**command, "targets": {"blue": [picks[0].ref]}}),
            ("A", {**command, "targets": {"white": [foreign.ref]}}),
            ("A", {**command, "targets": {"green": [colorless.ref]}}),
            ("A", {**command, "targets": {"white": [picks[0].ref, picks[1].ref]}}),
        ):
            self.assertFalse(game.act("pilot:" + seat, bad).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(targets["white"], game.state.stack[-1].context["target_groups"]["white"])
        self.assertEqual(targets["red"], game.state.stack[-1].context["target_groups"]["red"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assert_known_returns(game, picks)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.private_replay(game, private)


    def test_all_suns_dawn_zero_partial_and_all_illegal_targets_replay(self):
        payment = {"C": 3, "G": 2}
        for removed in (0, 1, 2):
            with self.subTest(removed=removed):
                game, source, picks, _, private = self.original(
                    "All Suns' Dawn", 7511020 + removed, 2, payment, target_kinds=("Lightning Helix",) * 2,
                )
                removals = [self.add(game.engine, "Cremate", seat="B", zone="hand", ref=f"per-color-cremate-{i}")
                            for i in range(removed)]
                for removal in removals:
                    self.assertTrue(self.binding(game, removal)["strict_capability_ready"])
                game.state.players["B"].mana_pool["B"] = removed
                scenario.prepare_checkpoint(self, game, mana=payment)
                targets = {"white": [picks[0].ref], "red": [picks[1].ref]} if removed else {}
                cast = game.act("pilot:A", {"action_id": f"cast:{source.ref}", "targets": targets,
                                          "pay": "manual", "payment": payment})
                self.assertTrue(cast.ok, cast.summary)
                for removal, target in zip(removals, picks):
                    self.cast(game, "B", removal, [target.ref], {"B": 1})
                    self.top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if removed == 2 else "exile", game.state.cards[source.object_id].zone)
                if removed:
                    self.assert_known_returns(game, picks[removed:])
                    self.assertTrue(all(game.state.cards[target.object_id].zone == "exile" for target in picks[:removed]))
                else:
                    self.assertTrue(all(game.state.cards[target.object_id].zone == "graveyard" for target in picks))
                self.private_replay(game, private)

    def test_all_suns_dawn_color_group_and_terminal_authority_are_independently_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.graveyard_card_targets import PER_COLOR_GRAVEYARD_RETURN_CAPABILITY
        from quorune.rules.spell_self_exile import SELF_EXILE

        payment = {"C": 3, "G": 2}
        game, source, _, _, _ = self.original("All Suns' Dawn", 7511024, 0, payment)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if PER_COLOR_GRAVEYARD_RETURN_CAPABILITY in program.capability_dependencies)
        self.assertEqual("exile", program.destination)
        for cap in (PER_COLOR_GRAVEYARD_RETURN_CAPABILITY, SELF_EXILE.capability):
            kept = tuple(value for value in program.capability_dependencies if value != cap)
            changed = replace(program, capability_dependencies=kept,
                              capability_closure=self.registry.closure(kept, profile="commander_review").to_dict())
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        for value in (True, 2):
            schema = thaw_value(program.target_schema)
            schema["groups"][0]["up_to"] = value
            changed = replace(program, target_schema=schema)
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        record = self.db.lookup("All Suns' Dawn", fuzzy=False)
        with patch("quorune.compiler.return_to_hand_templates.per_color_graveyard_return_target_schema", return_value={}):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)

    def test_alrunds_epiphany_resolves_in_order_from_hand_and_foretell(self):
        from common import advance_fixture_turn

        for foretell in (False, True):
            with self.subTest(foretell=foretell):
                game = self.session(751180 + int(foretell))
                source = self.add(game.engine, "Alrund's Epiphany", zone="hand")
                self.assertTrue(self.binding(game, source)["strict_capability_ready"])
                self.prepare(game, mana={"C": 2} if foretell else {"C": 5, "U": 2})
                self.checkpoint(game)
                if foretell:
                    stage, = (row for row in self.actions(game)
                              if row.get("action") == "stage_cast_lifecycle" and row.get("card") == source.ref)
                    accepted = game.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                    staged = game.state.cards[source.object_id]
                    self.assertEqual(("exile", True), (staged.zone, staged.face_down))
                    self.assertNotIn("Alrund's Epiphany", json.dumps(game.packet("pilot:B", full=True)))
                    command = {"action_id": f"cast:{source.ref}", "cost_option": "foretell", "pay": "auto"}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    advance_fixture_turn(game.engine)
                    scenario.prepare_checkpoint(self, game, mana={"C": 4, "U": 2})
                    accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
                else:
                    self.cast(game, "A", source, payment={"C": 5, "U": 2})
                self.assertEqual("exile" if foretell else "hand", game.state.stack[-1].context["cast_origin"])
                stack_ref = game.state.stack[-1].ref
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                exiled = game.state.cards[source.object_id]
                self.assertEqual(("exile", False), (exiled.zone, exiled.face_down))
                self.assertFalse(any(row["id"] == f"cast:{source.ref}" for row in self.actions(game)))
                birds = [card for card in game.state.cards.values()
                         if card.zone == "battlefield" and card.is_token and card.controller == "A"]
                self.assertEqual(2, len(birds))
                for bird in birds:
                    self.assertEqual("Bird Token", bird.printed_name)
                    self.assertIn("flying", game.engine._combat_keywords(bird))
                    self.assertEqual((1, 1), tuple(game.engine._numeric_stat(bird.object_id, stat)
                                                   for stat in ("power", "toughness")))
                relevant = [event.code for event in game.state.events
                            if event.code in {"token.create", "turn.extra.scheduled"}
                            or event.code == "stack.resolve" and event.details.get("stack") == stack_ref]
                self.assertIn("token.create", relevant)
                self.assertLess(relevant.index("token.create"), relevant.index("turn.extra.scheduled"))
                self.assertLess(relevant.index("turn.extra.scheduled"), relevant.index("stack.resolve"))
                self.replay(game, load=True)

    def test_countered_alrunds_epiphany_goes_to_its_owners_graveyard(self):
        game = self.session(751182)
        source = self.add(game.engine, "Alrund's Epiphany", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "U": 2})
        self.cast(game, "A", source, payment={"C": 5, "U": 2})
        self.cast(game, "B", counter, [game.state.stack[-1].ref], {"U": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.extra_turns)
        self.assertFalse(any(event.code == "token.create" for event in game.state.events))
        self.replay(game, load=True)

    def test_actual_treasured_find_returns_its_card_then_exiles_itself(self):
        self.cast_original('Treasured Find',751100,1,{'B':1,'G':1})

    def test_actual_restock_returns_two_distinct_card_types_then_exiles_itself(self):
        self.cast_original('Restock',751101,2,{'G':2,'C':3})

    def test_actual_wildest_dreams_pays_double_x_for_two_returns_then_self_exile(self):
        self.cast_original('Wildest Dreams',751102,2,{'G':1,'C':4},x=2)

    def test_actual_nostalgic_dreams_pays_hand_price_after_selecting_old_graveyard_targets(self):
        self.cast_original('Nostalgic Dreams',751103,2,{'G':2},x=2,discard=True)

    def test_actual_flood_recollection_returns_an_instant_with_its_printed_restriction(self):
        self.cast_original('Flood of Recollection',751105,1,{'U':2},target_kinds=('Generic Bound Growth',))

    def test_actual_seeds_renewal_uses_existing_undaunted_price_and_returns_two_cards(self):
        self.cast_original('Seeds of Renewal',751106,2,{'G':1,'C':3})

    def test_actual_vivid_revival_returns_three_distinct_multicolored_cards(self):
        self.cast_original('Vivid Revival',751107,3,{'G':1,'C':4},target_kinds=('Lightning Helix',)*3)

    def test_actual_temporal_trespass_retains_delve_and_creates_the_next_extra_turn(self):
        session=self.session(751108);source=self.add(session.engine,'Temporal Trespass',zone='hand')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
        self.assertTrue(self.binding(session,source)['strict_capability_ready'])
        self.prepare(session,mana={'U':3,'C':8});self.checkpoint(session)
        self.cast(session,'A',source,payment={'U':3,'C':8});session=self.replay(session,load=True)
        self.assertIsNone(self.resolve(session));self.assertEqual('exile',session.state.cards[source.object_id].zone)
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        turn=session.state.turn_sequence
        self.advance(session,lambda s:s.state.turn_sequence>turn and s.state.phase=='precombat_main')
        self.assertEqual('A',session.state.active_player);self.private_replay(session,private)

    def pending_original(self,name,seed,count,payment,*,x=None,discard=False):
        session,source,targets,foreign,private=self.original(name,seed,count,payment)
        prices=[self.add(session.engine,kind,zone='hand',ref='pending-price-'+str(i))
            for i,kind in enumerate(('Grizzly Bears','Generic Bound Growth')[:count])] if discard else []
        command={'action_id':'cast:'+source.ref,'targets':[c.ref for c in targets],'pay':'manual','payment':payment}
        if x is not None:command['x']=x
        if discard:command['discard_cards']=[c.ref for c in prices]
        return session,source,targets,prices,foreign,private,command

    def test_countering_prevents_self_exile_and_never_refunds_the_original_price(self):
        for index,(name,count,payment,x,discard) in enumerate((('Treasured Find',1,{'B':1,'G':1},None,False),
                ('Restock',2,{'G':2,'C':3},None,False),('Wildest Dreams',2,{'G':1,'C':4},2,False),('Nostalgic Dreams',2,{'G':2},2,True))):
            with self.subTest(name=name):
                session,source,targets,prices,foreign,private,command=self.pending_original(name,751120+index,count,payment,x=x,discard=discard)
                counter=self.add(session.engine,'Counterspell',seat='B',zone='hand')
                session.state.players['B'].mana_pool.update({'U':2});self.prepare(session,mana=payment);self.checkpoint(session)
                result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
                self.cast(session,'B',counter,[session.state.stack[-1].ref],{'U':2});session=self.replay(session,load=True)
                self.assertIsNone(self.resolve(session));self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
                self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in (*targets,*prices)))
                self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()));self.private_replay(session,private)

    def test_partial_targets_still_self_exile_but_all_illegal_targets_go_to_graveyard(self):
        for index,(name,count,payment,x,discard,removed) in enumerate((('Restock',2,{'G':2,'C':3},None,False,1),
                ('Wildest Dreams',2,{'G':1,'C':4},2,False,2),('Nostalgic Dreams',2,{'G':2},2,True,2),
                ('Treasured Find',1,{'B':1,'G':1},None,False,1))):
            with self.subTest(name=name):
                session,source,targets,prices,foreign,private,command=self.pending_original(name,751130+index,count,payment,x=x,discard=discard)
                removals=[self.add(session.engine,'Cremate',seat='B',zone='hand',ref='remove-grave-target-'+str(i)) for i in range(removed)]
                for card in removals:self.assertTrue(self.binding(session,card)['strict_capability_ready'])
                session.state.players['B'].mana_pool.update({'B':removed});self.prepare(session,mana=payment);self.checkpoint(session)
                result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
                for removal,target in zip(removals,targets):
                    self.cast(session,'B',removal,[target.ref],{'B':1});self.top(session)
                self.assertEqual(1,len(session.state.stack));session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
                self.assertTrue(all(session.state.cards[c.object_id].zone=='exile' for c in targets[:removed]))
                self.assert_known_returns(session,targets[removed:])
                self.assertEqual('graveyard' if removed==count else 'exile',session.state.cards[source.object_id].zone)
                self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in prices));self.private_replay(session,private)

    def test_zero_x_and_zero_optional_targets_resolve_and_self_exile(self):
        for i,(name,payment,x,discard) in enumerate((('Wildest Dreams',{'G':1},0,False),('Nostalgic Dreams',{'G':2},0,True),('Seeds of Renewal',{'G':1,'C':3},None,False))):
            with self.subTest(name=name):self.cast_original(name,751140+i,0,payment,x=x,discard=discard)

    def test_returned_target_incarnation_is_illegal_after_real_exile_and_graveyard_return(self):
        session,source,targets,prices,foreign,private,command=self.pending_original('Treasured Find',751150,1,{'B':1,'G':1})
        exile=self.add(session.engine,'Cremate',seat='B',zone='hand');restore=self.add(session.engine,'Pull from Eternity',seat='B',zone='hand')
        for card in (exile,restore):self.assertTrue(self.binding(session,card)['strict_capability_ready'])
        incarnation=targets[0].logical_object_id
        session.state.players['B'].mana_pool.update({'B':1,'W':1});self.prepare(session,mana=command['payment']);self.checkpoint(session)
        result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.cast(session,'B',exile,[targets[0].ref],{'B':1});self.top(session)
        self.cast(session,'B',restore,[targets[0].ref],{'W':1});self.top(session)
        self.assertEqual('graveyard',session.state.cards[targets[0].object_id].zone)
        self.assertNotEqual(incarnation,session.state.cards[targets[0].object_id].logical_object_id)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.assertEqual('graveyard',session.state.cards[targets[0].object_id].zone);self.private_replay(session,private)

    def test_copied_nostalgic_dreams_retargets_for_its_controller_without_exiling_original_or_repaying(self):
        session,source,targets,prices,foreign,private,command=self.pending_original('Nostalgic Dreams',751160,2,{'G':2},x=2,discard=True)
        copying=self.add(session.engine,'Twincast',seat='B',zone='hand')
        own=[self.add(session.engine,kind,seat='B',zone='graveyard',ref='copied-own-return-'+str(i))
            for i,kind in enumerate(('Grizzly Bears','Generic Bound Growth'))]
        session.state.players['B'].mana_pool.update({'U':2});self.prepare(session,mana=command['payment']);self.checkpoint(session)
        b_hand=len(session.state.players['B'].zones['hand'])
        result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.cast(session,'B',copying,[session.state.stack[-1].ref],{'U':2})
        pending=self.resolve(session);self.assertIsNotNone(pending);self.assertEqual('semantic.choice',pending.kind)
        session=self.replay(session,load=True)
        chosen=session.act('pilot:B',{'action_id':'choose','targets':[c.ref for c in own]});self.assertTrue(chosen.ok,chosen.summary)
        copies=[i for i in session.state.stack if i.kind=='spell_copy'];self.assertEqual(1,len(copies))
        self.assertEqual(('B',2),(copies[0].controller,copies[0].x_value))
        copy_id=copies[0].card_object_id
        self.assertNotEqual(source.object_id,copy_id)
        self.assertTrue(session.state.cards[copy_id].is_spell_copy)
        self.top(session)
        self.assertEqual('stack',session.state.cards[source.object_id].zone)
        self.assertFalse(any(copy_id in zone for player in session.state.players.values() for zone in player.zones.values()))
        self.assert_known_returns(session,own,owner='B');self.assertEqual(b_hand+1,len(session.state.players['B'].zones['hand']))
        self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in (*targets,*prices)))
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session));self.assert_known_returns(session,targets)
        self.assertEqual('exile',session.state.cards[source.object_id].zone)
        self.assertTrue(all(session.state.cards[c.object_id].zone=='graveyard' for c in prices));self.private_replay(session,private)

    def test_commander_return_replacement_load_resumes_before_the_terminal_self_exile(self):
        session,source,targets,foreign,private=self.original('Restock',751170,2,{'G':2,'C':3})
        commander_id=session.state.players['A'].zones['command'][0]
        commander=session.state.cards[commander_id]
        session.engine.move_card(commander_id,'graveyard',reason='Fixture commander return boundary')
        session.engine.permissions.invalidate_current();session.state.pending_decision=None
        self.assertTrue(session.engine._stabilize());self.assertEqual('state.commander_zone',session.state.pending_decision.kind)
        kept=session.act('pilot:A',{'a':'choose','choice':'remain'});self.assertTrue(kept.ok,kept.summary)
        self.prepare(session,mana={'G':2,'C':3});self.checkpoint(session)
        self.cast(session,'A',source,[targets[0].ref,commander.ref],{'G':2,'C':3})
        pending=self.resolve(session);self.assertIsNotNone(pending);self.assertEqual('replacement.order',pending.kind)
        self.assertEqual('stack',session.state.cards[source.object_id].zone)
        self.assertEqual(['pilot:A'],session.pending_principals())
        session=self.replay(session,load=True)
        options=session.packet('pilot:A',full=True)['decision']['ctx']['options']
        offered=[o for o in options if not o.get('decline')];self.assertEqual(1,len(offered))
        before=authoritative_state_hash(session.state)
        for actor,option in (('B',offered[0]['id']),('A','unoffered-self-exile-replacement')):
            self.assertFalse(session.act('pilot:'+actor,{'action_id':'choose','replacement':option}).ok)
            self.assertEqual(before,authoritative_state_hash(session.state))
        chosen=session.act('pilot:A',{'action_id':'choose','replacement':offered[0]['id']});self.assertTrue(chosen.ok,chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('command',session.state.cards[commander_id].zone)
        self.assert_known_returns(session,[targets[0]])
        self.assertEqual('graveyard',session.state.cards[targets[1].object_id].zone)
        self.assertEqual('exile',session.state.cards[source.object_id].zone);self.private_replay(session,private)

    def test_qualified_return_filters_reject_owned_wrong_types_and_monocolored_cards(self):
        for index,(name,payment,legal) in enumerate((('Flood of Recollection',{'U':2},'Generic Bound Growth'),
                ('Vivid Revival',{'G':1,'C':4},'Lightning Helix'))):
            with self.subTest(name=name):
                session,source,targets,foreign,private=self.original(name,751180+index,1,payment,target_kinds=(legal,))
                wrong=self.add(session.engine,'Grizzly Bears',zone='graveyard',ref='wrong-qualified-return')
                self.prepare(session,mana=payment);self.checkpoint(session)
                before=authoritative_state_hash(session.state)
                result=session.act('pilot:A',{'action_id':'cast:'+source.ref,'targets':[wrong.ref],'pay':'manual','payment':payment})
                self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(session.state))
                self.cast(session,'A',source,[targets[0].ref],payment);self.assertIsNone(self.resolve(session))
                self.assert_known_returns(session,targets);self.assertEqual('graveyard',session.state.cards[wrong.object_id].zone)
                self.assertEqual('exile',session.state.cards[source.object_id].zone);self.private_replay(session,private)

    def test_terminal_self_exile_keeps_source_spans_and_rejects_unowned_source_clauses(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        text='Return target card from your graveyard to your hand. Exile Generic Bound Compiler Fixture.'
        ir=compile_oracle_card(record(text,'Sorcery'),capability_registry=self.registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        nodes=[n for f in ir.faces for n in f.nodes if n.effects];self.assertEqual(1,len(nodes));node=nodes[0]
        self.assertEqual(text,node.text);self.assertEqual(text,text[node.span.start:node.span.end])
        self.assertIn('zone.exile.resolving_spell',node.capability_dependencies)
        self.assertEqual('return_graveyard_card_to_owner_hand',node.effects[0]['op'])
        for invalid in (text.replace('Exile Generic Bound Compiler Fixture.','Exile Some Other Spell.'),
                text+' Draw a card.',text+'\nDraw a card.',
                'Perform an unrepresented instruction. '+text,
                text.replace('Exile Generic Bound Compiler Fixture.','If an unrepresented condition holds, exile Generic Bound Compiler Fixture.'),
                text.replace('Return target card from your graveyard to your hand.','Perform an unrepresented instruction.')):
            self.assertNotEqual('exact',compile_oracle_card(record(invalid,'Sorcery'),capability_registry=self.registry,capability_profile='commander_review').status,invalid)

    def test_verified_exit_withdrawal_and_stored_destination_owner_stripping_reject(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from scripts.update_capability_evidence import build_index,discover_tests
        cap='zone.exile.resolving_spell'
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        changed=deepcopy(raw);next(r for r in changed['capabilities'] if r['id']==cap).update(status='blocked',blockers=['withdrawn terminal spell exit owner'])
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        registry=CapabilityRegistry(changed);index=build_index(registry_value=changed,declaration_source=declarations,discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
        closure=registry.closure((cap,),profile='commander_review');self.assertFalse(closure.trusted)
        self.assertTrue(any('status:'+cap+':blocked' in b for b in closure.blockers))
        for name in ('Treasured Find','Restock','Wildest Dreams','Nostalgic Dreams'):
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status,name)
            self.assertFalse(any('evidence_index:unverified' in b for r in ir.material_residuals for b in r.blockers))
        session=self.session(751104);source=self.add(session.engine,'Treasured Find',zone='hand')
        programs=[p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if cap in p.capability_dependencies]
        self.assertEqual(1,len(programs));program=programs[0]
        self.assertEqual('exile',program.destination)
        self.assertTrue(bind_semantic_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict'])
        deps=tuple(c for c in program.capability_dependencies if c!=cap)
        stripped=replace(program,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict() if deps else None)
        bound=bind_semantic_program_runtime(stripped,capability_registry=self.registry,profile='commander_review')
        self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])
        for malformed in (replace(program,destination='graveyard'),
                replace(program,coverage=[m for m in program.coverage if m!='spell-resolution-self-exile']),
                replace(program,provenance={**program.provenance,'template_id':'unknown-exit'})):
            self.assertFalse(bind_semantic_program_runtime(malformed,capability_registry=self.registry,profile='commander_review')['strict'])

    def test_fresh_originals_kill_self_exit_producer_destination_and_binding_omissions(self):
        from quorune.stack_resolution import complete_stack_resolution
        def without_exit(host,*,item,destination,prepared_replacement):
            return complete_stack_resolution(host,item=item,destination='graveyard' if destination=='exile' else destination,prepared_replacement=prepared_replacement)
        cases=(('quorune.compiler.spell_self_exile.terminal_self_exile_body',lambda *a,**k:None,
                'test_actual_treasured_find_returns_its_card_then_exiles_itself'),
            ('quorune.engine.complete_stack_resolution',without_exit,
                'test_actual_treasured_find_returns_its_card_then_exiles_itself'),
            ('quorune.card_programs.zone_result_runtime_requirements.spell_self_exile_runtime_dependencies',lambda *a:(),
                'test_verified_exit_withdrawal_and_stored_destination_owner_stripping_reject'))
        for owner,mutation,method in cases:
            with patch(owner,mutation):
                with self.assertRaises(AssertionError):getattr(type(self)(method),method)()


SIGNAL_NAME = "Ring the Signal!"
SIGNAL_BODY = (
    f"Discard your hand, then draw three cards. {SIGNAL_NAME} deals 2 damage to each opponent. "
    f"Exile {SIGNAL_NAME}"
)
EMBERS_NAME = "Read the Embers"
EMBERS_BODY = f"Draw two cards. Exile {EMBERS_NAME}.\nMiracle {{U}}"


class TerminalMoveCompositionCompilerTests(unittest.TestCase):
    def test_terminal_movement_wraps_only_the_exact_ordered_body(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card

        options = {"capability_registry": load_default_capability_registry(), "capability_profile": "commander_review"}
        source = replace(record(SIGNAL_BODY, "Sorcery"), name=SIGNAL_NAME)
        exact = compile_oracle_card(source, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        body, = exact.faces[0].nodes
        self.assertEqual("resolve", body.event)
        self.assertEqual(("discard_whole_hands", "draw", "damage_each_opponent"),
                         tuple(effect["op"] for effect in body.effects))
        self.assertEqual((3, 2), (body.effects[1]["count"], body.effects[2]["amount"]))
        self.assertIn("zone.exile.resolving_spell", body.capability_dependencies)

        for text in (SIGNAL_BODY.replace(f"Exile {SIGNAL_NAME}", "Exile the wrong object!"),
                     SIGNAL_BODY.replace("each opponent", "a creature you own"),
                     SIGNAL_BODY.replace(", then draw", " and then maybe draw")):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(replace(source, oracle_text=text), **options).status)

    def test_as_drawn_declaration_stays_separate_from_terminal_spell_body(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card

        registry = load_default_capability_registry()
        source = replace(record(EMBERS_BODY, "Instant"), name=EMBERS_NAME, keywords=("Miracle",))
        options = {"capability_registry": registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(source, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        resolved, = (node for node in exact.faces[0].nodes if node.event == "resolve")
        self.assertEqual(("draw",), tuple(effect["op"] for effect in resolved.effects))
        self.assertIn("zone.exile.resolving_spell", resolved.capability_dependencies)
        self.assertEqual({"draw.miracle_reveal", "card.draw.miracle_revealed.self"},
                         {node.event for node in exact.faces[0].nodes if node is not resolved})
        for text in (EMBERS_BODY.replace("Miracle {U}", "Miracle {U/R}"), EMBERS_BODY + "\nAn unknown third instruction."):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(replace(source, oracle_text=text), **options).status)


class TerminalMoveCompositionNativeTests(SelectedCatalogFixture, unittest.TestCase):
    DRAW_NAME = "Invite to Study"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())

        def spell(number, name, type_line, cost, cmc, text, keywords=()):
            color = "R" if "{R}" in cost else "U"
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{number:012d}",
                    "name": name, "type_line": type_line, "mana_cost": cost, "cmc": cmc,
                    "oracle_text": text, "colors": [color], "color_identity": [color],
                    "power": None, "toughness": None, "keywords": list(keywords)}

        additions = [spell(99181, SIGNAL_NAME, "Sorcery", "{R}", 1, SIGNAL_BODY),
                     spell(99182, EMBERS_NAME, "Instant", "{3}{U}", 4, EMBERS_BODY, ("Miracle",)),
                     spell(99183, cls.DRAW_NAME, "Instant", "{U}", 1, "Target player draws a card.")]
        fixture = directory / "terminal-composition.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"][:2], *additions], "rulings": []}), encoding="utf-8")
        database = directory / "terminal-composition.sqlite3"
        build_fixture_database([fixture], database)
        attach_fixture_db_deck(cls, database, 'Original terminal spell composition')

    tearDownClass = native_database_teardown()

    def test_announced_return_and_terminal_exile_share_the_complete_source_span(self):
        from quorune.oracle_ir import compile_oracle_card

        self.use_selected_catalog()
        card = self.db.lookup("Divergent Equation", fuzzy=False)
        self.assertEqual("84681f12-2978-4f62-ab89-b579033c5192", card.oracle_id)
        self.assertEqual("{X}{X}{U}", card.mana_cost)
        for options in ({}, {"capability_profile": "commander_review"}):
            ir = compile_oracle_card(card, capability_registry=self.registry, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = (n for n in ir.faces[0].nodes if n.effects)
            self.assertEqual("resolve", node.event)
            self.assertEqual(card.oracle_text, node.text)
            self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
            self.assertIn("zone.exile.resolving_spell", node.capability_dependencies)
            effect, = node.effects
            self.assertEqual("return_graveyard_targets_to_owner_hand", effect["op"])
            self.assertIs(True, effect["announced_target_count"])
            self.assertEqual("up_to", node.target_schema["count_parameter"]["selection"])
        separate = compile_oracle_card(
            replace(card, oracle_text=card.oracle_text.replace("Exile ", "Draw a card. Exile ")),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(2, len([n for n in separate.faces[0].nodes if n.effects]))
        for invalid in (card.oracle_text.replace("Exile Divergent Equation.", "Exile Some Other Spell."),
                        card.oracle_text.replace("Exile ", "Phase out target creature. Exile "),
                        card.oracle_text + "\nPerform an unrepresented instruction."):
            with self.subTest(text=invalid):
                ir = compile_oracle_card(replace(card, oracle_text=invalid), capability_registry=self.registry,
                                         capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)

    def test_announced_double_x_requires_blue_and_both_generic_payments(self):
        self.use_selected_catalog()
        for pool in ({"C": 5}, {"U": 1, "C": 2}):
            with self.subTest(mana=pool):
                game = self.session(933229)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Divergent Equation", zone="hand")
                target = self.add(game.engine, "Opt", zone="graveyard")
                self.assert_closed(game, source)
                scenario.prepare_checkpoint(self, game, mana=pool)
                command = {"action_id": "cast:" + source.ref, "x": 2, "targets": [target.ref], "pay": "auto"}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_paid_double_x_return_and_terminal_exile_follow_target_legality(self):
        self.use_selected_catalog()
        for index, (x, chosen, response) in enumerate((
            (0, 0, "none"), (2, 0, "none"), (2, 1, "none"), (2, 2, "none"),
            (2, 2, "partial"), (2, 1, "all"), (2, 1, "new_object"), (2, 2, "counter"),
        )):
            with self.subTest(x=x, chosen=chosen, response=response):
                game = self.session(933230 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Divergent Equation", zone="hand")
                targets = [self.add(game.engine, name, zone="graveyard") for name in ("Opt", "Divination", "Shock")]
                creature = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                foreign = self.add(game.engine, "Opt", seat="B", zone="graveyard", ref="foreign-instant")
                private = self.add(game.engine, "Murder", zone="hand", ref="private-nontarget")
                counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                remove = self.add(game.engine, "Cremate", seat="B", zone="hand")
                restore = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                payment = {"U": 1, **({"C": 2 * x} if x else {})}
                game.state.players["B"].mana_pool.update({"U": 2, "B": 1, "W": 1})
                for card in (source, counter, remove, restore):
                    self.assert_closed(game, card)
                self.prepare(game, actor="A", active="B", mana=payment)
                self.checkpoint(game)
                refs = [card.ref for card in targets[:chosen]]
                command = {"action_id": "cast:" + source.ref, "targets": refs,
                           "x": x, "pay": "manual", "payment": payment}
                offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertIn(command["action_id"], {row["id"] for row in offered})
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                for bad in ([foreign.ref], [private.ref], [creature.ref], [targets[0].ref] * 2,
                            [c.ref for c in targets[:x + 1]]):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": bad})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                spell, = game.state.stack
                self.assertEqual((x, refs), (spell.x_value, spell.targets))
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual("stack", game.state.cards[source.object_id].zone)
                self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in targets))
                game = self.replay(game, load=True)
                if response == "counter":
                    self.cast_for(game, "B", counter, [spell.ref])
                elif response != "none":
                    original = targets[0].logical_object_id
                    self.cast_for(game, "B", remove, [targets[0].ref])
                    self.resolve_top(game)
                    self.assertEqual("exile", game.state.cards[targets[0].object_id].zone)
                    if response == "new_object":
                        self.cast_for(game, "B", restore, [targets[0].ref])
                        self.resolve_top(game)
                        self.assertNotEqual(original, game.state.cards[targets[0].object_id].logical_object_id)
                    self.assertEqual("stack", game.state.cards[source.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                resolved = response in ("none", "partial")
                self.assertEqual("exile" if resolved else "graveyard", game.state.cards[source.object_id].zone)
                returned = targets[int(response == "partial"):chosen] if resolved else []
                SelfExileReturnSpellTests.assert_known_returns(self, game, returned)
                for i, card in enumerate(targets):
                    if card in returned:
                        continue
                    exiled = i == 0 and response in ("partial", "all")
                    self.assertEqual("exile" if exiled else "graveyard", game.state.cards[card.object_id].zone)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                for seat in "BCD":
                    self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game, load=True)

    def test_ordered_redraw_and_damage_precede_actual_exile_with_replay(self):
        game = self.session(933216)
        source = self.add(game.engine, SIGNAL_NAME, zone="hand")
        private = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="terminal-private-discard")
        self.prepare(game, mana={"R": 1})
        self.assert_closed(game, source)
        self.checkpoint(game)
        before = game.state.players["A"]
        expected_draws = set(before.zones["library"][-3:])
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.cast(game, "A", source)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual("hand", game.state.cards[private.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[private.object_id].zone)
        self.assertEqual(expected_draws, set(game.state.players["A"].zones["hand"]))
        self.assertEqual((40, 38, 38, 38), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_as_drawn_payment_and_terminal_exile_both_commit_with_replay(self):
        from quorune.drawing.miracle_triggers import miracle_reveal_active

        game = self.session(933296)
        source = self.add(game.engine, EMBERS_NAME, zone="library", ref="terminal-as-drawn")
        draw = self.add(game.engine, self.DRAW_NAME, seat="B", zone="hand")
        game.state.players["A"].mana_pool["U"] = 1
        self.prepare(game, actor="B", active="B", mana={"U": 1})
        self.assert_closed(game, source)
        self.assert_closed(game, draw)
        self.checkpoint(game)
        initial_top = set(game.state.players["A"].zones["library"][-3:-1])
        self.cast(game, "B", draw, ["A"])
        decision = self.resolve(game)
        self.assertEqual("draw.miracle_reveal", decision.kind)
        self.assertEqual(["A"], decision.actors)
        self.assertNotIn(source.ref, json.dumps(game.packet("pilot:C", full=True)))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "reveal"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        revealed = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "reveal"})
        self.assertTrue(miracle_reveal_active(game.state, game.state.cards[source.object_id]))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        paid = game.act("pilot:A", {"action_id": "choose", "choice": "cast", "pay": "auto"})
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool["U"])
        self.assertEqual("B", game.state.active_player)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(initial_top <= set(game.state.players["A"].zones["hand"]))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)
