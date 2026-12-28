from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document
from tests.engine_card_fixture_support import bind_witness_methods

"""Pinned CR701.9b: random selection replaces the affected player's choice."""

from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

from common import ROOT
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.random_discard import RandomDiscardIntent, resolve_random_discard
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as bound_witnesses
from test_bound_effect_programs import record
import test_resolution_public_conditions as combat_witnesses
from native_database_fixture import native_database_teardown, finish_bound_native_database


REDRAW = "Discard your hand. Draw seven cards, then discard three cards at random."
REDRAW_ID = "cc519689-031c-48ba-9c79-3f5a435a0848"
REDRAW_CAPS = ("resolution.effect_program.closed_components", "zone.discard.whole_hand",
               "zone.draw.library_to_hand", "zone.discard.fixed_random")


class RandomDiscardCompilerTests(unittest.TestCase):
    def test_whole_hand_then_redraw_random_discard_is_one_ordered_program(self):
        from quorune.compiler.whole_hand_discard_templates import whole_hand_discard_draw_sequence_template
        from quorune.rules.capabilities import CapabilityRegistry

        registry = load_default_capability_registry()
        for text, draws, discards in ((REDRAW, 7, 3), ("Discard your hand. Draw two cards, then discard a card at random.", 2, 1)):
            ir = compile_oracle_card(record(text, "Sorcery"), capability_registry=registry,
                                     capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual((0, len(text), text), (node.span.start, node.span.end, node.text))
            self.assertIsNone(node.target_schema)
            self.assertEqual([
                {"op": "discard_whole_hands", "actor": "$controller", "players": ["$controller"]},
                {"op": "draw", "player": "$controller", "count": draws, "private": True},
                {"op": "discard_random_cards", "actor": "$controller", "players": ["$controller"], "count": discards},
            ], list(node.effects))
            self.assertTrue(set(REDRAW_CAPS) <= set(node.capability_dependencies))
        for wrong in ("discard three creature cards at random", "target player discards three cards at random",
                      "discard X cards at random", "discard three card at random", "you may discard three cards at random"):
            self.assertIsNone(whole_hand_discard_draw_sequence_template(REDRAW.replace("discard three cards at random", wrong)))
        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for cap in REDRAW_CAPS:
            changed = [{**r, "status": "blocked", "blockers": ["test:withdrawn"]} if r["id"] == cap else r
                       for r in data["capabilities"]]
            ir = compile_oracle_card(record(REDRAW, "Sorcery"),
                                     capability_registry=CapabilityRegistry({**data, "capabilities": changed}),
                                     capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status, cap)

    def test_fixed_random_discard_closes_target_controller_and_apnap_sets(self):
        for text in ('Target player discards two cards at random.', 'Target opponent discards a card at random.',
                     'Discard three cards at random.', 'Each player discards a card at random.'):
            ir=compile_oracle_card(record(text,'Sorcery'),capability_registry=load_default_capability_registry())
            self.assertEqual('exact',ir.status,ir.material_residuals)
            self.assertEqual('discard_random_cards',ir.faces[0].nodes[0].effects[0]['op'])
            self.assertIn('zone.discard.fixed_random',ir.faces[0].nodes[0].capability_dependencies)
        for text in ('Discard X cards at random.', 'Target player discards a creature card at random.',
                     'Target player discards two cards at random unless they pay 2 life.'):
            self.assertNotEqual('exact',compile_oracle_card(record(text,'Sorcery'),capability_registry=load_default_capability_registry()).status,text)
        from quorune.rules.capabilities import CapabilityRegistry
        data=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for cap in ('zone.discard.fixed_random','zone.discard.typed_cause','zone.change.destination_replacement'):
            changed={**data,'capabilities':[{**r,'status':'blocked','blockers':['test:blocked']} if r['id']==cap else r for r in data['capabilities']]}
            ir=compile_oracle_card(record('Target player discards two cards at random.','Sorcery'),capability_registry=CapabilityRegistry(changed))
            self.assertNotEqual('exact',ir.status)

    def test_random_subset_is_deterministic_distinct_and_fails_on_unknown_membership(self):
        cards={f'card:{n}':SimpleNamespace(object_id=f'card:{n}',logical_object_id=f'epoch:{n}',ref=f'hand:{n}',zone='hand',owner='A') for n in range(7)}
        host=SimpleNamespace(active_seats=['A'],state=SimpleNamespace(config=SimpleNamespace(seed=7019),cards=cards,
            players={'A':SimpleNamespace(zones={'hand':list(cards)})}))
        intent=RandomDiscardIntent('A',('A',),3,'stack:one','Random discard witness')
        selected=[]
        resolve_random_discard(host,intent,commit_batch=lambda refs:selected.append(refs))
        resolve_random_discard(host,intent,commit_batch=lambda refs:selected.append(refs))
        self.assertEqual(selected[0],selected[1]);self.assertEqual(3,len(set(selected[0])))
        import random
        expected=tuple(row.ref for row in random.Random('7019|stack:one|random-discard|A').sample(
            sorted(cards.values(),key=lambda row:row.object_id),3))
        self.assertEqual(expected,selected[0])
        with patch('quorune.rules.random_selection.random.Random') as randomizer:
            randomizer.return_value.sample.side_effect=lambda members,count:members[:count]
            mutant=[];resolve_random_discard(host,intent,commit_batch=lambda refs:mutant.append(refs))
        self.assertNotEqual(expected,mutant[0])
        with patch('quorune.compiler.resolution_effect_templates.random_discard_effect_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record('Target player discards two cards at random.','Sorcery'),capability_registry=load_default_capability_registry()).status)
        host.state.players['A'].zones['hand'].append('missing')
        commit=Mock()
        with self.assertRaises(GameRuleError):resolve_random_discard(host,intent,commit_batch=commit)
        commit.assert_not_called()
        for count in (True,0,-1,5):
            with self.assertRaises(ValueError):RandomDiscardIntent('A',('A',),count,'stack:one','Malformed count')


@bind_witness_methods(bound_witnesses.BoundEffectProgramRuntimeTests, "add", "ready", "checkpoint", "resolve", "replay", "session")
class RandomDiscardActionTests(unittest.TestCase):
    finish_combat=combat_witnesses.IndependentDualSourceEventRuntimeTests.finish_combat

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'random-discard.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/random-discard-cards.json',
            ROOT/'tests/fixtures/whole-hand-discard-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Random discard witness')

    tearDownClass = native_database_teardown()

    def test_redraw_original_source_and_production_registration(self):
        from common import resolve_pinned_card_db
        from fixture_db_support import assert_selected_card_matches_fixture
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        assert_selected_card_matches_fixture(self, "Drastic Revelation")
        with CardDatabase(resolve_pinned_card_db()) as db:
            card = db.lookup("Drastic Revelation", fuzzy=False)
            self.assertEqual((REDRAW_ID, "{2}{U}{B}{R}", "Sorcery", "normal", (), REDRAW),
                             (card.oracle_id, card.mana_cost, card.type_line, card.layout, card.faces, card.oracle_text))
            fixture = self.db.lookup(card.name, fuzzy=False)
            self.assertEqual(fixture.legalities, card.legalities)
            self.assertCountEqual(self.db.rulings(fixture), db.rulings(card))
            self.assertEqual(3, len(db.rulings(card)))
            registry = SemanticRegistry()
            deck = DeckDefinition("Ordered redraw", [DeckEntry(card.name)], [])
            row, = semantic_preflight(db, deck, registry=registry, collect_source_diagnostics=True,
                                      capability_profile="commander_review")["cards"]
            self.assertEqual(("fully_playable", [], True), (row["status"], row["unresolved"], row["source_hash_match"]))
            program = registry.card_program_for_oracle(card.oracle_id)
            self.assertEqual(program.fingerprint, row["card_program_fingerprint"])
            bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
            self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
            spell, = registry.programs_for_oracle(card.oracle_id)
            self.assertEqual(("resolve", "stack"), (spell.event, spell.active_zone))
            self.assertTrue(set(REDRAW_CAPS) <= set(spell.capability_dependencies))

    def test_redraw_at_resolution_samples_only_the_new_hand_and_replays(self):
        import random
        from common import resolve_pinned_card_db
        from native_database_fixture import finish_native_database
        from quorune.record import RECORD_SCHEMA_VERSION
        from quorune.semantic_runtime import executor
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject
        from test_self_public_zone_casting import SelfPublicZoneRuntimeTests as actions

        self.assertEqual(3, RECORD_SCHEMA_VERSION)
        self.register_fixture_cards_on_add = True
        finish_native_database(self, resolve_pinned_card_db(), deck_name="Ordered redraw")
        self.addCleanup(self.db.close)
        for index, case in enumerate(("ordinary", "empty", "double", "redirect", "short", "counter", "steal")):
            with self.subTest(case=case):
                game = self.session(701960 + index)
                engine = game.engine
                if case == "empty":
                    for oid in tuple(game.state.players["A"].zones["hand"]):
                        engine.move_card(oid, "library", log=False)
                if case == "short":
                    for oid in tuple(game.state.players["A"].zones["library"])[:-5]:
                        engine.move_card(oid, "graveyard", log=False)
                if case == "double":
                    self.add(engine, "Thought Reflection")
                if case == "steal":
                    self.add(engine, "Notion Thief", seat="B")
                if case == "redirect":
                    self.add(engine, "Dauthi Voidwalker", seat="B")
                if case == "counter":
                    counter = self.add(engine, "Counterspell", seat="B", zone="hand")
                    game.state.players["B"].mana_pool.update({"U": 2})
                original = set(game.state.players["A"].zones["hand"])
                self.assertEqual(case == "empty", not original)
                source = self.add(engine, "Drastic Revelation", zone="hand", ref="redraw-spell")
                self.assertEqual(REDRAW_ID, source.oracle_id)
                mana = {"U": 1, "B": 1, "R": 1, "C": 2}
                if case == "ordinary":
                    actions.prepare(self, game, active="B", mana=mana)
                    offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertNotIn("cast:" + source.ref, [offer["id"] for offer in offers])
                action = self.ready(game, source, mana)
                self.checkpoint(game)
                command = {"action_id": action["id"], "pay": "auto"}
                if case == "ordinary":
                    reject(self, game, "pilot:C", command)
                    other = game.state.players["B"].zones["hand"][0]
                    reject(self, game, "pilot:A", {**command, "action_id": "cast:" + game.state.cards[other].ref})
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual(original, set(game.state.players["A"].zones["hand"]))
                self.assertEqual("stack", game.state.cards[source.object_id].zone)
                if case == "counter":
                    actions.cast(self, game, "B", counter, [game.state.stack[-1].ref])
                game = self.replay(game, load=True)
                others = {s: tuple(game.state.players[s].zones["hand"]) for s in "BCD"}
                library = list(game.state.players["A"].zones["library"])
                cursor = len(game.state.events)
                draw_count = {"double": 14, "short": 5, "counter": 0}.get(case, 7)
                drawn = set(library[-draw_count:]) if draw_count and case != "steal" else set()
                if case == "steal":
                    stolen = tuple(reversed(game.state.players["B"].zones["library"][-7:]))
                    others["B"] += stolen
                destination = "exile" if case == "redirect" else "graveyard"
                execute = executor.execute_random_discard
                samples = []

                def observe(sink, intent):
                    # The short library loss is checked only after this batch.
                    self.assertTrue(game.state.players["A"].in_game)
                    self.assertEqual(drawn, set(game.state.players["A"].zones["hand"]))
                    self.assertTrue(all(game.state.cards[oid].zone == destination for oid in original))
                    self.assertEqual(("A", ("A",), 3), (intent.actor, intent.players, intent.count))
                    rng = random.Random(f"{game.state.config.seed}|{intent.randomization_key}|random-discard|A")
                    selected = set(rng.sample(sorted(drawn), min(3, len(drawn))))
                    result = execute(sink, intent)
                    self.assertEqual(drawn - selected, set(game.state.players["A"].zones["hand"]))
                    self.assertTrue(all(game.state.cards[oid].zone == destination for oid in selected))
                    samples.append(selected)
                    return result

                with patch.object(executor, "execute_random_discard", side_effect=observe):
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(int(case != "counter"), len(samples))
                self.assertEqual(draw_count, sum(e.code == "card.draw" for e in game.state.events[cursor:]))
                self.assertEqual(case != "short", game.state.players["A"].in_game)
                self.assertEqual(others, {s: tuple(game.state.players[s].zones["hand"]) for s in "BCD"})
                if case == "steal":
                    self.assertEqual(library, game.state.players["A"].zones["library"])
                    for viewer in "ACD":
                        packet = json.dumps(game.packet("pilot:" + viewer, full=True))
                        for oid in stolen:
                            self.assertNotIn('"' + game.state.cards[oid].ref + '"', packet)
                if case != "short":
                    self.assertEqual(destination, game.state.cards[source.object_id].zone)
                    survivors = drawn - samples[0] if samples else original
                    self.assertEqual(survivors, set(game.state.players["A"].zones["hand"]))
                    for viewer in "BCD":
                        packet = json.dumps(game.packet("pilot:" + viewer, full=True))
                        for oid in survivors:
                            self.assertNotIn('"' + game.state.cards[oid].ref + '"', packet)
                self.replay(game, load=True)

    def test_announced_random_discard_uses_paid_x_for_one_batch_and_clamps_to_hand(self):
        cases = (("Mind Twist", 0), ("Mind Shatter", 5), ("Mind Twist", 9), ("Greel, Mind Raker", 3))
        for index, (name, amount) in enumerate(cases):
            with self.subTest(card=name, x=amount):
                game = self.session(701950 + index)
                activation = name == "Greel, Mind Raker"
                source = self.add(game.engine, name, ref="MIND", zone="battlefield" if activation else "hand")
                source.acquired_control_turn_count = -1
                action = self.ready(game, source, {"B": 2 if name == "Mind Shatter" else 1, "C": amount})
                self.checkpoint(game)
                command = {"action_id": action["id"], "targets": ["B"], "x": amount, "pay": "auto"}
                if activation:
                    command["cost_cards"] = action["cost_summary"]["choose_cost"][0]["legal_refs"][:2]
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "x": amount + 1}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                initial = set(game.state.players["B"].zones["hand"])
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(amount, game.state.stack[-1].x_value)
                if activation:
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                    self.assertEqual(2, len(game.state.players["A"].zones["graveyard"]))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                hand = set(game.state.players["B"].zones["hand"])
                self.assertEqual(min(amount, len(initial)), len(initial - hand))
                self.assertTrue(all(game.state.cards[oid].zone == "graveyard" for oid in initial - hand))
                observer = json.dumps(game.packet("pilot:C", full=True))
                for oid in hand:
                    self.assertNotIn(game.state.cards[oid].ref, observer)
                self.replay(game, load=True)

    def test_original_hymn_trusted_target_rollback_private_survivors_and_replay(self):
        session=self.session(701900);engine=session.engine
        spell=self.add(engine,'Hymn to Tourach',zone='hand',ref='original-random-hymn')
        private=self.add(engine,'Generic Bound Growth',seat='B',zone='hand',ref='random-private-survivor')
        action=self.ready(session,spell,{'B':2});self.checkpoint(session)
        self.assertNotIn(private.ref,json.dumps(session.packet('pilot:C',full=True)))
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',{'action_id':action['id'],'targets':['B'],'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        original={seat:tuple(player.zones['hand']) for seat,player in session.state.players.items()}
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        resumed=self.replay(session,load=True)
        self.assertIsNone(self.resolve(resumed))
        hand=resumed.state.players['B'].zones['hand'];removed=set(original['B'])-set(hand)
        self.assertEqual(2,len(removed));self.assertTrue(all(resumed.state.cards[key].zone=='graveyard' for key in removed))
        for key in hand:self.assertNotIn(resumed.state.cards[key].ref,json.dumps(resumed.packet('pilot:C',full=True)))
        self.replay(resumed,load=True)

    def test_real_random_discard_batches_apnap_hands_and_clamps_empty_short_hands(self):
        for short in (False,True):
            session=self.session(701901+int(short));engine=session.engine
            spell=self.add(engine,'Generic Random Discard All',zone='hand',ref='random-all-spell')
            if short:
                for seat,keep in (('B',0),('C',1)):
                    for key in tuple(engine.state.players[seat].zones['hand'])[keep:]:engine.move_card(key,'outside',log=False)
            action=self.ready(session,spell,{'B':1});self.checkpoint(session)
            self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
            hands={seat:tuple(player.zones['hand']) for seat,player in session.state.players.items()}
            batches=[];commit=engine.move_objects_simultaneously_intent
            def observe(intent):batches.append(intent);return commit(intent)
            with patch.object(engine,'move_objects_simultaneously_intent',side_effect=observe):self.assertIsNone(self.resolve(session))
            self.assertEqual(1,len(batches))
            for seat in 'ABCD':
                self.assertEqual(max(0,len(hands[seat])-2),len(session.state.players[seat].zones['hand']))
            self.replay(session,load=True)

    def test_original_hymn_revalidates_departed_player_without_discarding_surviving_hands(self):
        # CR 608.2b: a targeted spell does not execute when its only target leaves.
        session=self.session(701904);engine=session.engine
        spell=self.add(engine,'Hymn to Tourach',zone='hand',ref='departed-random-target')
        action=self.ready(session,spell,{'B':2});self.checkpoint(session)
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'targets':['B'],'pay':'auto'}).ok)
        hands={seat:tuple(player.zones['hand']) for seat,player in session.state.players.items() if seat!='B'}
        for _ in range(8):
            if engine.state.priority_player=='B':break
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        self.assertEqual('B',engine.state.priority_player)
        result=session.act('pilot:B',{'action_id':'concede','choices':{'confirm_concede':True}})
        self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session))
        for seat,hand in hands.items():self.assertEqual(hand,tuple(session.state.players[seat].zones['hand']))
        self.assertEqual('graveyard',session.state.cards[spell.object_id].zone)
        self.replay(session,load=True)

    def test_real_optional_random_discard_apply_decline_and_pending_reload(self):
        for index,choice in enumerate(('apply','decline')):
            session=self.session(701910+index);engine=session.engine
            spell=self.add(engine,'Generic Optional Random Discard',zone='hand',ref='optional-random-spell')
            action=self.ready(session,spell,{'B':1});self.checkpoint(session)
            self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
            count=len(session.state.players['A'].zones['hand'])
            self.assertEqual('semantic.choice',self.resolve(session).kind)
            resumed=self.replay(session,load=True)
            result=resumed.act('pilot:A',{'action_id':'choose','choice':choice})
            self.assertTrue(result.ok,result.summary);self.resolve(resumed)
            self.assertEqual(count-int(choice=='apply'),len(resumed.state.players['A'].zones['hand']))
            self.replay(resumed,load=True)

    def test_random_discard_replacement_pending_selection_reload_rollback_and_replay(self):
        session=self.session(701920);engine=session.engine
        self.add(engine,'Dauthi Voidwalker',ref='random-replace-first')
        self.add(engine,'Dauthi Voidwalker',ref='random-replace-second')
        spell=self.add(engine,'Hymn to Tourach',zone='hand',ref='random-replacement-hymn')
        hand=tuple(session.state.players['B'].zones['hand'])
        action=self.ready(session,spell,{'B':2});self.checkpoint(session)
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'targets':['B'],'pay':'auto'}).ok)
        self.assertEqual('replacement.order',self.resolve(session).kind)
        stale=self.replay(session,load=True)
        stale.engine.move_card(hand[-1],'outside',log=False,reason='stale random-hand control')
        principal=stale.pending_principals()[0]
        options=stale.packet(principal,full=True)['decision']['ctx']['options']
        before_stale=authoritative_state_hash(stale.state)
        rejected=stale.act(principal,{'action_id':'choose','replacement':options[0]['id']})
        self.assertFalse(rejected.ok)
        self.assertIn('membership changed',rejected.summary)
        self.assertEqual(before_stale,authoritative_state_hash(stale.state))
        resumed=self.replay(session,load=True)
        before=authoritative_state_hash(resumed.state)
        self.assertFalse(resumed.act('pilot:C',{'action_id':'choose','replacement':'invalid'}).ok)
        self.assertEqual(before,authoritative_state_hash(resumed.state))
        for _ in range(16):
            pending=resumed.state.pending_decision
            if pending is None or pending.kind!='replacement.order':break
            principal=resumed.pending_principals()[0]
            options=resumed.packet(principal,full=True)['decision']['ctx']['options']
            result=resumed.act(principal,{'action_id':'choose','replacement':options[0]['id']})
            self.assertTrue(result.ok,result.summary)
        else:self.fail('Random discard replacements did not finish')
        self.resolve(resumed)
        self.assertEqual(2,sum(resumed.state.cards[key].zone=='exile' for key in hand))
        self.assertEqual(len(hand)-2,len(resumed.state.players['B'].zones['hand']))
        self.replay(resumed,load=True)

    def test_original_entry_and_combat_random_discard_keep_source_and_recipient(self):
        session=self.session(701930);engine=session.engine
        source=self.add(engine,'Spellgorger Barbarian',zone='hand',ref='original-discard-entry')
        action=self.ready(session,source,{'R':1,'C':3});self.checkpoint(session)
        before=len(session.state.players['A'].zones['hand'])
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before-2,len(session.state.players['A'].zones['hand']))
        self.replay(session,load=True)
        from quorune.model import CombatState
        for index,own_source in enumerate((True,False)):
            session=self.session(701931+index);engine=session.engine
            observer=self.add(engine,'Hypnotic Specter',ref='original-random-damage-source')
            other=self.add(engine,'Generic Bound Body',ref='other-random-damage-source')
            for card in (observer,other):card.acquired_control_turn_count=-1
            attacker=observer if own_source else other
            engine.permissions.invalidate_current();engine.state.pending_decision=None
            engine.state.priority_player=None;engine.state.priority_passes=[]
            engine.state.active_player='A';engine.state.phase='combat';engine.state.step='declare_attackers'
            engine.state.phase_index=5;engine.state.combat=CombatState();engine._issue_attackers()
            self.checkpoint(session);hands={seat:len(player.zones['hand']) for seat,player in session.state.players.items()}
            accepted=session.act('pilot:A',{'action_id':'attack','attackers':{attacker.ref:'B'}})
            self.assertTrue(accepted.ok,accepted.summary)
            resumed=self.finish_combat(session,pending_reload=True)
            self.assertEqual(hands['B']-int(own_source),len(resumed.state.players['B'].zones['hand']))
            for seat in 'ACD':self.assertEqual(hands[seat],len(resumed.state.players[seat].zones['hand']))
            self.replay(resumed,load=True)

    def test_original_goblin_lore_draws_before_random_discard_and_replays(self):
        session=self.session(701940);engine=session.engine
        spell=self.add(engine,'Goblin Lore',zone='hand',ref='original-goblin-lore')
        action=self.ready(session,spell,{'R':1,'C':1});self.checkpoint(session)
        before=len(session.state.players['A'].zones['hand'])
        before_draws=sum(event.code=='card.draw' for event in session.state.events)
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before,len(session.state.players['A'].zones['hand']))
        self.assertEqual(before_draws+4,sum(event.code=='card.draw' for event in session.state.events))
        self.replay(session,load=True)

    def test_two_random_instructions_keep_distinct_persisted_sampling_keys(self):
        session=self.session(701941);engine=session.engine
        spell=self.add(engine,'Generic Two Random Discards',zone='hand',ref='two-random-instructions')
        action=self.ready(session,spell,{'B':1});self.checkpoint(session)
        before=len(session.state.players['A'].zones['hand'])
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        from quorune.semantic_runtime import executor
        original=executor.execute_random_discard;keys=[]
        def observe(sink,intent):keys.append(intent.randomization_key);return original(sink,intent)
        with patch.object(executor,'execute_random_discard',side_effect=observe):self.assertIsNone(self.resolve(session))
        self.assertEqual(2,len(keys));self.assertNotEqual(keys[0],keys[1])
        self.assertEqual(before-3,len(session.state.players['A'].zones['hand']))
        self.replay(session,load=True)
