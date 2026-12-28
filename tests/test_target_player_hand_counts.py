from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from tests.engine_card_fixture_support import bind_witness_methods

"""CR 402.3/608.2h: hand size belongs to the selected player at resolution."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import PublicQueryAmountError
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry,load_default_capability_registry
from quorune.scalar_effect_amount_model import ScalarEffectAmountSpec,ScalarAmountOrigin,TARGET_HAND_COUNT_CAPABILITY as CAP
from quorune.scalar_effect_amounts import resolve_scalar_effect_amount
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record
import test_compound_damage_recipients as controls
from native_database_fixture import native_database_teardown, finish_bound_native_database


EXCESS_DRAW_TEXT = "If target opponent has more cards in hand than you, draw cards equal to the difference."
EXCESS_DRAW_ID = "c57ee68e-6832-4d4c-b710-fc03a2c10a9c"


class TargetHandCountModelTests(unittest.TestCase):
    def test_private_hand_draw_node_rejects_equal_but_mistyped_fields(self):
        from quorune.rules.target_hand_count_shapes import target_hand_count_draw_node_capabilities

        schema = {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"}
        for version, origin in ((4, ScalarAmountOrigin.TARGET_HAND_COUNT), (22, ScalarAmountOrigin.TARGET_HAND_EXCESS)):
            count = ScalarEffectAmountSpec(origin, schema_version=version).to_dict()
            effect = {"op": "draw", "player": "$controller", "private": True, "count": count}
            self.assertIn(CAP, target_hand_count_draw_node_capabilities(effects=[effect], target_schema=schema))
            for change in ({"private": 1}, {"count": {**count, "coefficient": True}},
                           {"count": {**count, "schema_version": float(version)}}):
                with self.subTest(version=version, change=change):
                    self.assertEqual((), target_hand_count_draw_node_capabilities(
                        effects=[{**effect, **change}], target_schema=schema))

    def test_opposing_hand_excess_native_wire_and_live_arithmetic(self):
        from quorune.rules.target_hand_count_shapes import target_hand_count_draw_node_capabilities

        ir = compile_oracle_card(record(EXCESS_DRAW_TEXT, "Sorcery"),
                                 capability_registry=load_default_capability_registry(),
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(EXCESS_DRAW_TEXT, node.text)
        self.assertEqual(EXCESS_DRAW_TEXT, node.text[node.span.start:node.span.end])
        self.assertEqual("opponent", node.target_schema["player_relation"])
        effect, = node.effects
        wire = effect["count"]
        self.assertEqual((22, "target_opponent_hand_excess"), (wire["schema_version"], wire["origin"]))
        self.assertEqual(wire, ScalarEffectAmountSpec.from_dict(wire).to_dict())
        players = {s: SimpleNamespace(in_game=True, zones={"hand": []}) for s in "ABC"}
        host = SimpleNamespace(state=SimpleNamespace(players=players))
        item = SimpleNamespace(controller="A", targets=["B"], context={})
        for own, opposing, expected in ((0, 0, 0), (0, 3, 3), (2, 5, 3), (5, 5, 0), (6, 1, 0)):
            players["A"].zones["hand"] = list(range(own))
            players["B"].zones["hand"] = list(range(opposing))
            self.assertEqual(expected, resolve_scalar_effect_amount(host, wire, item))
        for targets in ([], ["A"], ["B", "C"], ["missing"]):
            with self.assertRaises(PublicQueryAmountError):
                resolve_scalar_effect_amount(host, wire, SimpleNamespace(
                    controller="A", targets=targets, context={}))
        for change in ({"schema_version": 4}, {"origin": "target_player_hand_count"}, {"coefficient": 2},
                       {"binding_id": "early"}, {"target_group": "target_0"}, {"coefficient": True}):
            with self.assertRaises((TypeError, ValueError)):
                ScalarEffectAmountSpec.from_dict({**wire, **change})
        for schema, changed in (({**node.target_schema, "player_relation": "player"}, effect),
                                (node.target_schema, {**effect, "private": False}),
                                (node.target_schema, {**effect, "player": "$target.0"})):
            self.assertEqual((), target_hand_count_draw_node_capabilities(effects=[changed], target_schema=schema))
        for bad in ("target player", "each opponent", "two target opponents"):
            text = EXCESS_DRAW_TEXT.replace("target opponent", bad)
            self.assertNotEqual("exact", compile_oracle_card(record(text, "Sorcery"),
                                capability_registry=load_default_capability_registry(),
                                capability_profile="commander_review").status, text)

    def test_versioned_scalar_reads_target_current_count_and_binds_declarations_to_that_seat(self):
        spec=ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET_HAND_COUNT,schema_version=4)
        self.assertEqual(spec,ScalarEffectAmountSpec.from_dict(spec.to_dict()))
        players={s:SimpleNamespace(in_game=True,zones={'hand':['private-'+s+str(i) for i in range(n)]}) for s,n in (('A',1),('B',4),('C',2))}
        host=SimpleNamespace(state=SimpleNamespace(players=players));item=SimpleNamespace(controller='A',targets=['B'],context={})
        self.assertEqual(4,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        players['B'].zones['hand'].pop();self.assertEqual(3,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        bound=replace(spec,binding_id='declaration');self.assertEqual(3,resolve_scalar_effect_amount(host,bound.to_dict(),item))
        players['B'].zones['hand'].clear();self.assertEqual(3,resolve_scalar_effect_amount(host,bound.to_dict(),item))
        item.targets=['C']
        with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(host,bound.to_dict(),item)
        for targets in ([],['B','C'],['unknown-seat']):
            item.targets=targets;item.context={}
            with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(host,spec.to_dict(),item)
        for change in ({'schema_version':1},{'schema_version':4.0},{'counter_name':'charge'},{'characteristic':'power'},{'extra':'value'}):
            with self.assertRaises((ValueError,TypeError)):ScalarEffectAmountSpec.from_dict({**spec.to_dict(),**change})

    def test_source_grammar_keeps_player_identity_and_rejects_private_predicates_and_ambiguous_targets(self):
        registry=load_default_capability_registry()
        text="Generic Bound Compiler Fixture deals damage to target player equal to the number of cards in that player's hand."
        ir=compile_oracle_card(record(text),capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0];self.assertIn(CAP,node.capability_dependencies)
        self.assertEqual((['player'],1),(node.target_schema['zones'],node.target_schema['count']))
        self.assertEqual('target_player_hand_count',node.effects[0]['amount']['origin'])
        self.assertEqual(text,node.text)
        for bad in (text.replace('target player','target creature'),
                text.replace("that player's hand","that creature's controller's hand"),
                text.replace('number of cards','number of creature cards'),
                text.replace('target player','two target players'),
                text.replace("that player's hand.","that player's hand minus 4.")):
            self.assertNotEqual('exact',compile_oracle_card(record(bad),capability_registry=registry,capability_profile='commander_review').status,bad)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for cap in (CAP,'quantity_expression.scalar_effect_amount','damage.source.stack_current_or_lki'):
            changed=deepcopy(raw)
            next(r for r in changed['capabilities'] if r['id']==cap).update(status='blocked',blockers=['withdrawn'])
            self.assertNotEqual('exact',compile_oracle_card(record(text),capability_registry=CapabilityRegistry(changed),capability_profile='commander_review').status,cap)


@bind_witness_methods(controls.CompoundDamageRuntimeTests, "session", "add", "prepare", "checkpoint", "cast", "resolve", "replay", "binding", "actions", "action", "private_replay")
class TargetHandCountRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'target-hand.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/target-player-hand-count-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Target hand count')

    tearDownClass = native_database_teardown()

    def private_hands(self,session):
        cards=[self.add(session.engine,'Generic Bound Growth',seat='B',zone='hand',ref='hand-count-b-'+str(i)) for i in range(3)]
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand',ref='hand-count-c')
        return cards,private

    def assert_b_private(self,session,cards):
        for seat in 'ACD':
            packet=json.dumps(session.packet('pilot:'+seat,full=True))
            for card in cards:self.assertNotIn(card.ref,packet)

    def test_opposing_hand_excess_selected_source_and_strict_registration(self):
        from common import resolve_pinned_card_db
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        with CardDatabase(resolve_pinned_card_db()) as db:
            card = db.lookup("Balance of Power", fuzzy=False)
            self.assertEqual((EXCESS_DRAW_ID, "{3}{U}{U}", 5, "Sorcery", "normal", (), EXCESS_DRAW_TEXT),
                             (card.oracle_id, card.mana_cost, card.mana_value, card.type_line, card.layout,
                              card.faces, card.oracle_text))
            ruling, = db.rulings(card)
            self.assertEqual(("2004-10-04", "wotc", "The number of cards is counted during resolution."),
                             (ruling.published_at, ruling.source, ruling.comment))
            registry = SemanticRegistry()
            deck = DeckDefinition("Hand comparison", [DeckEntry(card.name)], [])
            row, = semantic_preflight(db, deck, registry=registry, collect_source_diagnostics=True,
                                      capability_profile="commander_review")["cards"]
            self.assertEqual(("fully_playable", [], True), (row["status"], row["unresolved"], row["source_hash_match"]))
            card_program = registry.card_program_for_oracle(card.oracle_id)
            self.assertEqual(card_program.fingerprint, row["card_program_fingerprint"])
            binding = bind_card_program_runtime(card_program, capability_registry=self.registry, profile="commander_review")
            self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
            spell, = registry.programs_for_oracle(card.oracle_id)
            self.assertEqual(("resolve", "stack"), (spell.event, spell.active_zone))
            for cap in (CAP, "quantity_expression.scalar_effect_amount", "target.revalidate_resolution",
                        "zone.draw.library_to_hand"):
                self.assertIn(cap, spell.capability_dependencies)
                deps = tuple(c for c in spell.capability_dependencies if c != cap)
                altered = replace(spell, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    altered, capability_registry=self.registry, profile="commander_review")["strict"])

    def test_target_opponent_hand_excess_at_resolution(self):
        from common import resolve_pinned_card_db
        from native_database_fixture import finish_native_database
        from quorune.record import RECORD_SCHEMA_VERSION
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject

        self.assertEqual(3, RECORD_SCHEMA_VERSION)
        finish_native_database(self, resolve_pinned_card_db(), deck_name="Opposing hand difference")
        self.addCleanup(self.db.close)
        # B casts Inspiration from hand in the response cases. A's sorcery
        # has already left its hand. C has more cards than either player.
        for index, (response, gap, draws) in enumerate((
            ("B", 3, 4), ("A", 4, 1), ("B", 0, 1), (None, 2, 2),
            (None, 0, 0), (None, -2, 0), ("counter", 3, 0), ("depart", 3, 0),
        )):
            with self.subTest(response=response, gap=gap):
                game = self.session(729940 + index)
                source = self.add(game.engine, "Balance of Power", zone="hand", ref="hand-comparison")
                self.assertEqual(EXCESS_DRAW_ID, source.oracle_id)
                reply = None
                if response in ("A", "B", "counter"):
                    counter = response == "counter"
                    reply = self.add(game.engine, "Counterspell" if counter else "Inspiration",
                                     seat="B", zone="hand", ref="response-spell")
                    game.state.players["B"].mana_pool.update({"U": 2} if counter else {"U": 1, "C": 3})
                hands = {s: game.state.players[s].zones["hand"] for s in "ABCD"}
                own = max(len(hands["A"]) - 1, len(hands["B"]) - gap)
                for seat, count in (("A", own + 1), ("B", own + gap), ("C", own + 6)):
                    for i in range(len(hands[seat]), count):
                        self.add(game.engine, "Plains", seat=seat, zone="hand", ref=f"held-{seat}-{i}")
                mana = {"U": 2, "C": 3}
                if index == 0:
                    self.prepare(game, active="B", mana=mana)
                    self.assertNotIn("cast:" + source.ref, [a["id"] for a in self.actions(game)])
                scenario.prepare_checkpoint(self, game, mana=mana)
                spell, = game.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(spell))
                action = self.action(game, source)
                self.assertCountEqual(["B", "C", "D"], action["target_schema"]["legal_refs"])
                command = {"action_id": action["id"], "targets": ["B"], "pay": "auto"}
                if index == 0:
                    reject(self, game, "pilot:B", command)
                    reject(self, game, "pilot:A", {**command, "targets": ["A"]})
                    reject(self, game, "pilot:A", {**command, "action_id": "cast:" + reply.ref})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(["B"], list(game.state.stack[-1].targets))
                self.assertEqual(own, len(game.state.players["A"].zones["hand"]))
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                before = {s: set(game.state.players[s].zones["hand"]) for s in "ABCD"}
                if reply:
                    self.cast(game, "B", reply, [game.state.stack[-1].ref if response == "counter" else response])
                elif response == "depart":
                    for _ in range(8):
                        if game.state.priority_player == "B":
                            break
                        scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertFalse(game.state.players["B"].in_game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                after = {s: set(game.state.players[s].zones["hand"]) for s in "ABCD"}
                self.assertEqual(draws + (2 if response == "A" else 0), len(after["A"]) - own)
                self.assertTrue(before["A"] <= after["A"])
                self.assertEqual((before["C"], before["D"]), (after["C"], after["D"]))
                if response != "depart":
                    self.assertEqual(own + gap - int(reply is not None) + (2 if response == "B" else 0),
                                     len(after["B"]))
                    packets = {s: json.dumps(game.packet("pilot:" + s, full=True)) for s in "ABCD"}
                    for owner in "AB":
                        for oid in after[owner]:
                            ref = game.state.cards[oid].ref
                            self.assertIn(ref, packets[owner])
                            for viewer in set("ABCD") - {owner}:
                                self.assertNotIn('"' + ref + '"', packets[viewer])
                self.replay(game, load=True)

    def test_three_originals_damage_only_selected_player_by_current_public_hand_size(self):
        for name,mana in (('Sudden Impact',{'R':1,'C':3}),('Storm Seeker',{'G':1,'C':3}),
                ('Gaze of Adamaro',{'R':2,'C':2})):
            session=self.session(729901+len(name));source=self.add(session.engine,name,zone='hand')
            cards,private=self.private_hands(session)
            self.prepare(session,mana=mana);self.checkpoint(session)
            self.assertTrue(self.binding(session,source)['strict_capability_ready'])
            from quorune.preflight import card_semantic_status
            status=card_semantic_status(self.db.lookup(name),session.engine.semantics,db=self.db,
                capability_registry=self.registry,capability_profile='commander_review')
            self.assertEqual('fully_playable',status['status'],(name,status['unresolved']))
            before=authoritative_state_hash(session.state);action=self.action(session,source)
            command={'action_id':action['id'],'targets':['B'],'pay':'auto'}
            denied=session.act('pilot:B',command);self.assertFalse(denied.ok)
            self.assertEqual(before,authoritative_state_hash(session.state))
            accepted=session.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
            amount=len(session.state.players['B'].zones['hand'])
            self.assertNotEqual(amount,len(session.state.players['A'].zones['hand']))
            session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
            self.assertEqual([40,40-amount,40,40],[session.state.players[s].life for s in 'ABCD'])
            self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
            self.assert_b_private(session,cards);self.private_replay(session,private)

    def test_actual_draw_response_changes_count_after_cast_and_remains_private(self):
        session=self.session(729920);source=self.add(session.engine,'Sudden Impact',zone='hand')
        draw=self.add(session.engine,'Inspiration',seat='B',zone='hand')
        cards,private=self.private_hands(session)
        session.state.players['B'].mana_pool.update({'U':1,'C':3})
        self.prepare(session,mana={'R':1,'C':3});self.checkpoint(session)
        amount=len(session.state.players['B'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':self.action(session,source)['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.cast(session,'B',draw,['B']);session=self.replay(session,load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(amount+1,len(session.state.players['B'].zones['hand']))
        self.assertEqual(40-(amount+1),session.state.players['B'].life)
        drawn=[session.state.cards[oid] for oid in session.state.players['B'].zones['hand'][-2:]]
        self.assert_b_private(session,[*cards,*drawn]);self.private_replay(session,private)

    def test_fresh_originals_kill_caster_hand_and_zero_count_mutations(self):
        def caster(host,seat):return len(host.state.players['A'].zones['hand'])
        for mutant in (caster,lambda host,seat:0):
            method='test_three_originals_damage_only_selected_player_by_current_public_hand_size'
            with patch('quorune.scalar_effect_amounts._current_target_hand_count',side_effect=mutant):
                with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

    def test_actual_discard_response_makes_zero_damage_without_refunding_cost(self):
        session=self.session(729921);source=self.add(session.engine,'Sudden Impact',zone='hand')
        discard=self.add(session.engine,'One with Nothing',seat='B',zone='hand')
        _cards,private=self.private_hands(session)
        session.state.players['B'].mana_pool.update({'B':1})
        self.prepare(session,mana={'R':1,'C':3});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':self.action(session,source)['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.cast(session,'B',discard)
        session=self.replay(session,load=True);pending=self.resolve(session)
        if pending is not None:
            self.assertEqual(['pilot:B'],session.pending_principals())
            session=self.replay(session,load=True)
            refs=[session.state.cards[oid].ref for oid in session.state.players['B'].zones['hand']]
            accepted=session.act('pilot:B',{'action_id':'choose','cards':refs})
            self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(self.resolve(session))
        self.assertEqual([],session.state.players['B'].zones['hand'])
        self.assertEqual([40]*4,[session.state.players[s].life for s in 'ABCD'])
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.private_replay(session,private)

    def test_original_storm_seeker_can_target_its_caster_after_the_card_leaves_hand(self):
        session=self.session(729922);source=self.add(session.engine,'Storm Seeker',zone='hand')
        cards,private=self.private_hands(session)
        self.prepare(session,mana={'G':1,'C':3});self.checkpoint(session)
        before=len(session.state.players['A'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':self.action(session,source)['id'],'targets':['A'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual([40-(before-1),40,40,40],[session.state.players[s].life for s in 'ABCD'])
        self.assert_b_private(session,cards);self.private_replay(session,private)

    def test_countered_original_keeps_paid_cost_and_does_not_damage_the_selected_player(self):
        session=self.session(729923);source=self.add(session.engine,'Sudden Impact',zone='hand')
        counter=self.add(session.engine,'Counterspell',seat='B',zone='hand')
        cards,private=self.private_hands(session)
        session.state.players['B'].mana_pool.update({'U':2})
        self.prepare(session,mana={'R':1,'C':3});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':self.action(session,source)['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.cast(session,'B',counter,[session.state.stack[-1].ref]);session=self.replay(session,load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([40]*4,[session.state.players[s].life for s in 'ABCD'])
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.assert_b_private(session,cards);self.private_replay(session,private)

    def test_actual_copy_queries_its_new_target_and_preserves_original_target(self):
        session=self.session(729924);source=self.add(session.engine,'Sudden Impact',zone='hand')
        copy=self.add(session.engine,'Reverberate',seat='B',zone='hand')
        cards,private=self.private_hands(session)
        session.state.players['B'].mana_pool.update({'R':2})
        self.prepare(session,mana={'R':1,'C':3});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':self.action(session,source)['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);original=session.state.stack[-1]
        self.cast(session,'B',copy,[original.ref]);pending=self.resolve(session)
        self.assertEqual('semantic.choice',pending.kind)
        before=authoritative_state_hash(session.state)
        denied=session.act('pilot:A',{'action_id':'choose','targets':['D']})
        self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        session=self.replay(session,load=True)
        accepted = scenario.accepted_action(self, session.act, 'pilot:B',{'action_id':'choose','targets':['D']})
        copied=next(item for item in session.state.stack if item.kind=='spell_copy')
        self.assertEqual((['D'],'B'),(copied.targets,copied.controller))
        self.assertEqual(['B'],next(item for item in session.state.stack if item.ref==original.ref).targets)
        b_count=len(session.state.players['B'].zones['hand']);d_count=len(session.state.players['D'].zones['hand'])
        self.assertNotEqual(b_count,d_count)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual([40,40-b_count,40,40-d_count],[session.state.players[s].life for s in 'ABCD'])
        self.assertEqual(2,len(session.engine._current_turn_history('spell_cast')))
        self.assert_b_private(session,cards);self.private_replay(session,private)

    def test_departed_sole_target_prevents_query_and_resolution(self):
        session=self.session(729925);source=self.add(session.engine,'Sudden Impact',zone='hand')
        _cards,private=self.private_hands(session)
        self.prepare(session,mana={'R':1,'C':3});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':self.action(session,source)['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(8):
            if session.state.priority_player=='B':break
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        else:self.fail('Selected player did not receive priority before departure')
        accepted=session.act('pilot:B',{'action_id':'concede','choices':{'confirm_concede':True}})
        self.assertTrue(accepted.ok,accepted.summary);self.assertFalse(session.state.players['B'].in_game)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual([40]*3,[session.state.players[s].life for s in 'ACD'])
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        self.private_replay(session,private)

    def test_runtime_requires_hand_count_scalar_and_target_revalidation_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(729926);source=self.add(session.engine,'Sudden Impact',zone='hand')
        program=next(p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if CAP in p.capability_dependencies)
        self.assertTrue(bind_semantic_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict'])
        for cap in (CAP,'quantity_expression.scalar_effect_amount','target.revalidate_resolution'):
            dependencies=tuple(c for c in program.capability_dependencies if c!=cap)
            changed=replace(program,capability_dependencies=dependencies,
                capability_closure=self.registry.closure(dependencies,profile='commander_review').to_dict())
            bound=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])

    def test_recurring_insight_draws_target_opponent_hand_count_and_guards_fail_closed(self):
        from pathlib import Path
        import json, tempfile
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.target_hand_count_shapes import target_hand_count_draw_node_capabilities
        from quorune.semantics import SemanticRegistry
        from scripts.build_test_database import build_fixture_database

        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "recurring.json"
            fixture.write_text(json.dumps({
                "schema_version": 1,
                "source": "Pinned Recurring Insight witness",
                "cards": [{
                    "oracle_id": "fixture:recurring-insight",
                    "name": "Recurring Insight",
                    "mana_cost": "{4}{U}{U}", "cmc": 6.0, "type_line": "Sorcery",
                    "oracle_text": (
                        "Draw cards equal to the number of cards in target opponent's hand.\n"
                        "Rebound (If you cast this spell from your hand, exile it as it resolves. "
                        "At the beginning of your next upkeep, you may cast this card from exile without paying its mana cost.)"
                    ),
                    "power": None, "toughness": None, "loyalty": None, "defense": None,
                    "colors": ["U"], "color_identity": ["U"], "keywords": ["Rebound"],
                    "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                    "released_at": "2010-04-23",
                }],
            }), encoding="utf-8")
            db_path = Path(tmp) / "recurring.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
            db = CardDatabase(db_path)
            try:
                record = db.lookup("Recurring Insight", fuzzy=False)
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                class NoRulings:
                    def rulings(self, card): return ()
                program = _compile_best_available_card_program_from_ir(
                    NoRulings(), record, ir, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                spell, = (a for a in program.abilities if a.event == "resolve")
                self.assertTrue(target_hand_count_draw_node_capabilities(
                    effects=spell.effects, target_schema=spell.target_schema,
                ))
                self.assertEqual((), target_hand_count_draw_node_capabilities(
                    effects=spell.effects, target_schema=None,
                ))
                self.assertEqual((), target_hand_count_draw_node_capabilities(
                    effects=[{**spell.effects[0], "player": "$target.0"}], target_schema=spell.target_schema,
                ))
                saved = (self.db, self.deck)
                try:
                    self.db = db
                    self.deck = DeckDefinition("Recurring Insight witness", [
                        DeckEntry("Generic Bound Commander", 1, "commander"),
                        DeckEntry("Generic Bound Plains", 30),
                    ], ["Generic Bound Commander"])
                    session = self.session(94827331)
                    source = self.add(session.engine, "Recurring Insight", zone="hand", ref="rec-insight")
                    for i in range(3):
                        self.add(session.engine, "Generic Bound Plains", seat="B", zone="hand", ref=f"b-hand-{i}")
                    for i in range(12):
                        self.add(session.engine, "Generic Bound Plains", zone="library", ref=f"a-lib-{i}")
                    scenario.prepare_checkpoint(self, session, mana={"U": 2, "C": 4})
                    before_hand = len(session.state.players["A"].zones["hand"]) - 1
                    target_hand = len(session.state.players["B"].zones["hand"])
                    self.assertGreaterEqual(target_hand, 3)
                    accepted = session.act("pilot:A", {"action_id": f"cast:{source.ref}", "targets": ["B"], "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                    session = self.replay(session, load=True)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(before_hand + target_hand, len(session.state.players["A"].zones["hand"]))
                    self.assertEqual("exile", session.state.cards[source.object_id].zone)
                    self.replay(session, load=True)
                finally:
                    self.db, self.deck = saved
            finally:
                db.close()
