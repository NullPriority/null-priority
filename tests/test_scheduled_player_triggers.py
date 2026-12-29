from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
import json
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.rules.trigger_source_information import (
    TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY, tapped_draw_damage_condition,
)
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record
import test_bound_effect_programs as witnesses
import test_counter_placement_events as counter_witnesses
from tests.engine_card_fixture_support import bind_witness_methods
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class ScheduledPlayerTriggerCompilerTests(unittest.TestCase):
    def test_departure_mode_requires_a_closed_scheduled_step_and_recipient(self):
        from quorune.rules.scheduled_player_shapes import (
            SCHEDULED_PLAYER_CAPABILITY, SCHEDULED_PLAYER_DEPARTURE_COVERAGE,
            SCHEDULED_PLAYER_MECHANIC, scheduled_player_departure_runtime_dependencies,
        )
        text = "At the beginning of each player's upkeep, that player loses 2 life."
        ir = compile_oracle_card(query_record(text), capability_registry=load_default_capability_registry())
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(SCHEDULED_PLAYER_DEPARTURE_COVERAGE, node.runtime_coverage)
        program = dict(coverage=(SCHEDULED_PLAYER_MECHANIC, SCHEDULED_PLAYER_DEPARTURE_COVERAGE),
                       effects=node.effects, capability_dependencies=node.capability_dependencies,
                       target_schema=node.target_schema, event=node.event, event_condition=node.event_condition,
                       active_zone="battlefield", handlers=(), cost_schema=None, trigger_limit=None, provenance={})
        self.assertEqual((SCHEDULED_PLAYER_CAPABILITY,),
                         scheduled_player_departure_runtime_dependencies(SimpleNamespace(**program)))
        for change in (
            {'event': 'permanent.enter'},
            {'event_condition': {'any': [node.event_condition, {'field': 'step', 'op': 'eq', 'value': 'end_step'}]}},
            {'target_schema': {'count': 1, 'zones': ['player']}},
            {'capability_dependencies': ('life.change.effect',)},
            {'effects': ({'op': 'lose_life', 'player': '$controller', 'amount': 2},)},
        ):
            with self.assertRaisesRegex(ValueError, 'closed upkeep or draw result'):
                scheduled_player_departure_runtime_dependencies(SimpleNamespace(**{**program, **change}))

    def test_scheduled_sacrifice_reuses_the_artifact_creature_land_union(self):
        registry = load_default_capability_registry()
        oracle = (
            "At the beginning of each player's upkeep, that player sacrifices "
            "an artifact, creature, or land of their choice."
        )
        effects = []
        for text in (oracle, oracle.replace("an artifact, creature", "a creature, artifact")):
            ir = compile_oracle_card(query_record(text), capability_registry=registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertIsNone(node.target_schema)
            self.assertEqual((0, len(text)), (node.span.start, node.span.end))
            effect, = node.effects
            self.assertEqual(["$context.player"], effect["players"])
            self.assertEqual({"artifact", "creature", "land"}, set(effect["predicate"]["types_any"]))
            effects.append(effect)
        self.assertEqual(effects[0], effects[1])
        unsupported = oracle.replace("creature, or land", "creature, or battle")
        self.assertNotEqual("exact", compile_oracle_card(
            query_record(unsupported), capability_registry=registry,
        ).status)

    def test_additional_draw_step_missing_authority_stays_residual(self):
        from quorune.rules.capabilities import CapabilityRegistry

        record=query_record("At the beginning of each player's draw step, that player draws an additional card.")
        for capability in ('trigger.event.scheduled_player_result','zone.draw.library_to_hand'):
            raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
            next(row for row in raw['capabilities'] if row['id']==capability).update(
                status='blocked',blockers=['draw-step authority omitted'])
            self.assertNotEqual('exact',compile_oracle_card(record,
                capability_registry=CapabilityRegistry(raw),capability_profile='commander_review').status)

    def test_draw_step_schedules_keep_context_and_controller_recipients_distinct(self):
        registry=load_default_capability_registry()
        for text,step,recipient in (
            ("At the beginning of each player's draw step, that player draws an additional card.",'draw','$context.player'),
            ("At the beginning of each other player's draw step, that player draws an additional card.",'draw','$context.player'),
            ("At the beginning of your draw step, draw two additional cards.",'draw','$controller'),
        ):
            with self.subTest(text=text):
                ir=compile_oracle_card(query_record(text),capability_registry=registry,
                                       capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                node=ir.faces[0].nodes[0]
                self.assertEqual(recipient,node.effects[0]['player'])
                self.assertIn(step,str(node.event_condition))

    def test_mixed_scheduled_result_preserves_each_original_recipient(self):
        text = "At the beginning of each opponent's upkeep, that player draws a card and you gain 1 life."
        ir = compile_oracle_card(query_record(text), capability_registry=load_default_capability_registry())
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertEqual(({'op': 'draw', 'player': '$context.player', 'count': 1, 'private': True},
            {'op': 'life', 'player': '$controller', 'delta': 1}), ir.faces[0].nodes[0].effects)

    def test_each_player_and_opponent_results_are_nontargeted_context_bound(self):
        for text in ("At the beginning of each player's upkeep, that player loses 2 life and draws two cards.",
                     "At the beginning of each opponent's upkeep, that player loses 1 life."):
            ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry())
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0];self.assertEqual('step.begin',node.event)
            self.assertIsNone(node.target_schema)
            self.assertTrue(all(e['player']=='$context.player' for e in node.effects))
            self.assertIn('trigger.event.scheduled_player_result',node.capability_dependencies)
            self.assertEqual((0,len(text)),(node.span.start,node.span.end))

    def test_unknown_bound_results_and_monarch_schedules_remain_residual(self):
        for text in ("At the beginning of each player's upkeep, that player wins the game.",
                     "At the beginning of the monarch's end step, that player draws a card.",
                     "At the beginning of each player's upkeep, they draw a card for each creature they control."):
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry()).status)

    def test_bound_player_damage_shape_requires_exact_player_and_positive_amount(self):
        from quorune.rules.scheduled_player_shapes import scheduled_player_node_capabilities
        effect={'op':'damage','source':'$source','target':'$context.player','amount':1}
        args={'effects':(effect,),'target_schema':None,'mechanic_ids':('scheduled-player-event-result',)}
        self.assertIn('damage.result.player_life',scheduled_player_node_capabilities(**args))
        for changes in ({'target':'$controller'},{'amount':True},{'source':'$target.0'},{'extra':1}):
            self.assertEqual((),scheduled_player_node_capabilities(**{**args,'effects':({**effect,**changes},)}))

    def test_mixed_scheduled_shape_rejects_malformed_second_player(self):
        from quorune.rules.scheduled_player_shapes import scheduled_player_node_capabilities
        draw = {'op': 'draw', 'player': '$context.player', 'count': 1, 'private': True}
        for player in ([], {}, None, True, '$target.0'):
            with self.subTest(player=player):
                self.assertEqual((), scheduled_player_node_capabilities(effects=(draw,
                    {'op': 'life', 'player': player, 'delta': 1}), target_schema=None,
                    mechanic_ids=('scheduled-player-event-result',)))


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "checkpoint", "replay")
class AdditionalDrawStepRuntimeTests(unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='additional-draw.sqlite3',
        sources=('bound-effect-program-cards.json', 'additional-draw-step-cards.json'),
        deck_name='Additional draw',
        land_count=12,
    )

    tearDownClass = native_database_teardown()

    resolve=counter_witnesses.CounterPlacementEventRuntimeTests.resolve

    def enter_draw_step(self,session,seat):
        from quorune.engine import TURN_STEPS

        engine=session.engine
        engine.permissions.invalidate_current()
        session.state.pending_decision=None
        session.state.active_player=seat
        session.state.started=True
        session.state.phase='beginning'
        session.state.step='upkeep'
        session.state.phase_index=TURN_STEPS.index(('beginning','upkeep'))
        engine._grant_priority(seat)
        engine.pump()
        self.checkpoint(session)
        for _ in range(16):
            if session.state.step=='draw':break
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        self.assertEqual('draw',session.state.step)

    def assert_admission(self,name):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        program=compile_best_available_card_program(self.db,self.db.lookup(name),
            semantic_registry=SemanticRegistry(),capability_registry=self.registry,
            capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])

    def test_original_kami_draws_for_active_opponent_after_ordinary_draw(self):
        self.assert_admission('Kami of the Crescent Moon')
        session=self.session(346201)
        source=self.add(session.engine,'Kami of the Crescent Moon')
        hands={seat:len(session.state.players[seat].zones['hand']) for seat in 'ABCD'}
        self.enter_draw_step(session,'B')
        self.assertEqual(hands['B']+1,len(session.state.players['B'].zones['hand']))
        trigger=next(item for item in session.state.stack if item.source_object_id==source.object_id)
        self.assertEqual(('A','B'),(trigger.controller,trigger.context['player']))
        self.replay(session,load=True)
        self.resolve(session)
        self.assertEqual(hands['B']+2,len(session.state.players['B'].zones['hand']),
                         'additional draw recipient changed')
        for seat in 'ACD':
            self.assertEqual(hands[seat],len(session.state.players[seat].zones['hand']))
        for seat in 'ACD':
            packet=json.dumps(session.packet('pilot:'+seat,full=True),sort_keys=True)
            for oid in session.state.players['B'].zones['hand']:
                self.assertNotIn(oid,packet)
        self.replay(session)

    def test_original_kami_skips_the_additional_draw_after_the_draw_player_leaves(self):
        self.assert_admission('Kami of the Crescent Moon')
        session = self.session(346_229)
        source = self.add(session.engine, 'Kami of the Crescent Moon')
        before = {seat: len(player.zones['hand']) for seat, player in session.state.players.items()}
        self.enter_draw_step(session, 'B')
        self.assertEqual(before['B'] + 1, len(session.state.players['B'].zones['hand']))
        trigger, = [item for item in session.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(('A', 'B', 'draw'),
                         (trigger.controller, trigger.context['player'], trigger.context['step']))
        departed = session.act('pilot:B', {'action_id': 'concede', 'choices': {'confirm_concede': True}})
        self.assertTrue(departed.ok, departed.summary)
        self.resolve(session)
        self.assertFalse(session.state.stack)
        self.assertEqual({seat: before[seat] for seat in 'ACD'},
                         {seat: len(session.state.players[seat].zones['hand']) for seat in 'ACD'})
        skipped, = [event.details for event in session.state.events if event.code == 'effect.player.skipped']
        self.assertEqual(('B', 'draw'), (skipped['player'], skipped['operation']))
        self.replay(session)

    def test_original_overbeing_additional_draw_occurs_only_on_controller_draw_step(self):
        self.assert_admission('Overbeing of Myth')
        for active in 'AB':
            with self.subTest(active=active):
                session=self.session(346210+int(active=='B'))
                source=self.add(session.engine,'Overbeing of Myth')
                before=len(session.state.players[active].zones['hand'])
                self.enter_draw_step(session,active)
                triggers=[item for item in session.state.stack if item.source_object_id==source.object_id]
                self.assertEqual(int(active=='A'),len(triggers))
                self.resolve(session)
                self.assertEqual(before+1+int(active=='A'),len(session.state.players[active].zones['hand']))
                self.replay(session)

    def test_original_howling_mine_rechecks_untapped_condition_at_resolution(self):
        self.assert_admission('Howling Mine')
        for tapped_at_occurrence,tapped_before_resolution in ((False,False),(True,True),(False,True)):
            with self.subTest(occurrence=tapped_at_occurrence,resolution=tapped_before_resolution):
                session=self.session(346202+int(tapped_at_occurrence)+2*int(tapped_before_resolution))
                source=self.add(session.engine,'Howling Mine')
                tapper=self.add(session.engine,'Icy Manipulator')
                source.tapped=tapped_at_occurrence
                before=len(session.state.players['B'].zones['hand'])
                self.enter_draw_step(session,'B')
                triggers=[item for item in session.state.stack if item.source_object_id==source.object_id]
                self.assertEqual(0 if tapped_at_occurrence else 1,len(triggers))
                if tapped_before_resolution and not tapped_at_occurrence:
                    session.state.players['A'].mana_pool.update({'C':1})
                    session.engine.permissions.invalidate_current()
                    session.state.pending_decision=None
                    session.engine._grant_priority('B')
                    session.engine.pump()
                    self.checkpoint(session)
                    for _ in range(5):
                        if session.state.priority_player=='A':break
                        accepted=session.act(session.pending_principals()[0],{'action_id':'pass'})
                        self.assertTrue(accepted.ok,accepted.summary)
                    actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    action=next(row for row in actions if row['id'].startswith('activate:'+tapper.ref+':'))
                    accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
                    self.assertTrue(accepted.ok,accepted.summary)
                    response_id=session.state.stack[-1].stack_id
                    while any(item.stack_id==response_id for item in session.state.stack):
                        accepted=session.act(session.pending_principals()[0],{'action_id':'pass'})
                        self.assertTrue(accepted.ok,accepted.summary)
                    source=session.engine.state.cards[source.object_id]
                    self.assertTrue(source.tapped)
                self.resolve(session)
                self.assertEqual(before+1+int(not tapped_at_occurrence and not tapped_before_resolution),
                                 len(session.state.players['B'].zones['hand']))
                self.replay(session)

    def test_original_howling_mine_rechecks_departure_tap_status_through_loaded_replay(self):
        self.assert_admission("Howling Mine")
        for name, version, tap_first, extra_draw in (
            ("untapped departure", 2, False, True),
            ("tapped departure", 2, True, False),
            ("version one", 1, False, False),
        ):
            with self.subTest(name=name):
                session = self.session(346240 + version + int(tap_first) * 2)
                session.state.ability_source_information_version = version
                mine = self.add(session.engine, "Howling Mine")
                removal = self.add(session.engine, "Disenchant", zone="hand")
                tapper = self.add(session.engine, "Icy Manipulator")
                session.state.players["A"].mana_pool.update({"W": 1, "C": 1 + int(tap_first)})
                before = len(session.state.players["B"].zones["hand"])
                self.enter_draw_step(session, "B")
                # Draw-step priority empties mana from the previous step.
                session.state.players["A"].mana_pool.update({"W": 1, "C": 1 + int(tap_first)})
                self.checkpoint(session)
                trigger, = [item for item in session.state.stack if item.source_object_id == mine.object_id]
                responses = [f"cast:{removal.ref}"]
                if tap_first:
                    responses.insert(0, f"activate:{tapper.ref}:")
                for action_prefix in responses:
                    for _ in range(4):
                        if session.state.priority_player == "A":
                            break
                        result = session.act(session.pending_principals()[0], {"action_id": "pass"})
                        self.assertTrue(result.ok, result.summary)
                    self.assertEqual("A", session.state.priority_player)
                    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action = next(row for row in actions if row["id"].startswith(action_prefix))
                    result = session.act("pilot:A", {"action_id": action["id"], "targets": [mine.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    response = session.state.stack[-1].stack_id
                    for _ in range(4):
                        result = session.act(session.pending_principals()[0], {"action_id": "pass"})
                        self.assertTrue(result.ok, result.summary)
                        if all(item.stack_id != response for item in session.state.stack):
                            break
                    self.assertEqual([trigger.stack_id], [item.stack_id for item in session.state.stack])
                    if action_prefix.startswith("activate:"):
                        self.assertTrue(session.state.cards[mine.object_id].tapped)
                self.assertEqual("graveyard", session.state.cards[mine.object_id].zone)
                resumed = self.replay(session, load=True)
                self.resolve(resumed)
                self.assertEqual(before + 1 + int(extra_draw), len(resumed.state.players["B"].zones["hand"]))
                self.replay(resumed, load=True)

    def test_additional_draw_active_player_binding_mutant_is_killed(self):
        from quorune.semantic_runtime.values import resolve_semantic_value

        def substitute(host,value,item):
            return item.controller if value=='$context.player' else resolve_semantic_value(host,value,item)
        with patch('quorune.semantic_runtime.values.resolve_semantic_value',side_effect=substitute):
            with self.assertRaisesRegex(AssertionError,'additional draw recipient changed'):
                self.test_original_kami_draws_for_active_opponent_after_ordinary_draw()


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "replay")
class ScheduledPlayerTriggerRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'scheduled.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/scheduled-player-triggers.json'],path)
        native_fixture.finish_bound_native_database(cls, path, deck_name='Scheduled player')
    tearDownClass = native_database_teardown()
    resolve=counter_witnesses.CounterPlacementEventRuntimeTests.resolve
    order_triggers=counter_witnesses.CounterPlacementEventRuntimeTests.order_triggers

    def enter_upkeep_from_untap(self,session,seat):
        engine=session.engine;engine.permissions.invalidate_current();session.state.pending_decision=None
        session.state.active_player=seat;session.state.started=True;session.state.phase='beginning';session.state.step='untap'
        session.state.phase_index=0;engine._grant_priority(seat);engine.pump()
        self.checkpoint(session)
        for _ in range(16):
            if session.state.step=='upkeep':break
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.assertEqual('upkeep',session.state.step)

    def resolve_upkeep_after_participant_leaves(self, name, *, seed, skipped_operation, controller_life):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.rules.scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE

        session = self.session(seed)
        source = self.add(session.engine, name)
        private = self.add(session.engine, 'Generic Bound Body', seat='B', zone='hand', ref='departing-hand-card')
        program = compile_best_available_card_program(
            self.db, self.db.lookup(name, fuzzy=False), semantic_registry=session.engine.semantics,
            capability_registry=self.registry, capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding)
        self.enter_upkeep_from_untap(session, 'B')
        trigger, = [item for item in session.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(('A', 'B', 'upkeep'),
                         (trigger.controller, trigger.context['player'], trigger.context['step']))
        self.assertIn(SCHEDULED_PLAYER_DEPARTURE_COVERAGE,
                      session.engine.semantics.get(trigger.semantic_key).coverage)

        before = authoritative_state_hash(session.state)
        rejected = scenario.rejected_action_without_message(self, session.act, 'pilot:B', {'action_id': 'concede'})
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act('pilot:B', {'action_id': 'concede', 'choices': {'confirm_concede': True}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(session.state.players['B'].in_game)
        self.assertEqual('B', session.state.active_player)
        self.assertIn(trigger.ref, {item.ref for item in session.state.stack})
        for viewer in 'ACD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))

        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertFalse(session.state.stack)
        self.assertEqual({'A': controller_life, 'B': 40, 'C': 40, 'D': 40},
                         {seat: player.life for seat, player in session.state.players.items()})
        skipped, = [event.details for event in session.state.events if event.code == 'effect.player.skipped']
        self.assertEqual({'stack': trigger.ref, 'player': 'B', 'operation': skipped_operation,
                          'reason': 'scheduled_player_departed'}, skipped)
        self.replay(session)

    def test_original_copper_tablet_resolves_when_the_upkeep_participant_concedes(self):
        self.resolve_upkeep_after_participant_leaves('Copper Tablet', seed=800_403_201,
                                                      skipped_operation='damage', controller_life=40)

    def test_departed_upkeep_recipient_does_not_cancel_the_surviving_controller_result(self):
        self.resolve_upkeep_after_participant_leaves('Generic Mixed Opponent Upkeep Result', seed=800_403_202,
                                                      skipped_operation='draw', controller_life=41)

    def test_mixed_upkeep_resolves_draw_and_locked_controller_life_privately(self):
        self.mixed_upkeep(change_controller=True)

    def test_mixed_upkeep_replays_from_before_triggering_step(self):
        self.mixed_upkeep(change_controller=False)

    def mixed_upkeep(self, *, change_controller):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        session = self.session(306020)
        engine = session.engine
        source = self.add(engine, 'Generic Mixed Opponent Upkeep Result')
        program = compile_best_available_card_program(self.db, self.db.lookup(source.printed_name),
            semantic_registry=engine.semantics, capability_registry=self.registry,
            capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        hands = {seat: len(session.state.players[seat].zones['hand']) for seat in 'ABCD'}
        self.enter_upkeep_from_untap(session, 'B')
        trigger = next(item for item in session.state.stack if item.source_object_id == source.object_id)
        self.assertEqual(('A', 'B'), (trigger.controller, trigger.context['player']))
        if change_controller:
            engine.change_control(source.object_id, 'C', reason='Response changes source controller')
            self.checkpoint(session)
        self.resolve(session)
        self.assertEqual({'A': 41, 'B': 40, 'C': 40, 'D': 40},
            {seat: session.state.players[seat].life for seat in 'ABCD'})
        self.assertEqual({**hands, 'B': hands['B'] + 1},
            {seat: len(session.state.players[seat].zones['hand']) for seat in 'ABCD'})
        private = session.state.cards[session.state.players['B'].zones['hand'][-1]].ref
        for seat in 'ACD':
            packet = session.packet('pilot:' + seat, full=True)
            self.assertNotIn(private, str(packet))
            self.assertEqual({'A': 41, 'B': 40, 'C': 40, 'D': 40},
                {seat: row['life'] for seat, row in packet['state']['players'].items()})
        self.replay(session, load=True)

    def test_braids_upkeep_chooser_can_sacrifice_one_eligible_controlled_permanent(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        session = self.session(800_403_204)
        source = self.add(session.engine, "Braids, Cabal Minion")
        body = self.add(session.engine, "Generic Bound Body", seat="B")
        land = self.add(session.engine, "Generic Bound Plains", seat="B")
        enchantment = self.add(session.engine, "Generic Bound Counter Adder", seat="B")
        program = compile_best_available_card_program(
            self.db, self.db.lookup(source.printed_name), semantic_registry=session.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding)

        self.enter_upkeep_from_untap(session, "B")
        trigger, = (row for row in session.state.stack if row.source_object_id == source.object_id)
        self.assertEqual(("A", "B"), (trigger.controller, trigger.context["player"]))
        decision = self.resolve(session)
        self.assertEqual("choice.apnap", decision.kind)
        self.assertEqual(["B"], decision.actors)

        before = authoritative_state_hash(session.state)
        valid = {"action_id": "choose", "cards": [land.ref]}
        self.assertFalse(session.act("pilot:A", valid).ok)
        self.assertFalse(session.act("pilot:B", {**valid, "cards": [enchantment.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = scenario.accepted_action(self, session.act, "pilot:B", valid)
        for card, zone in ((source, "battlefield"), (body, "battlefield"),
                           (enchantment, "battlefield"), (land, "graveyard")):
            self.assertEqual(zone, session.state.cards[card.object_id].zone)
        self.replay(session, load=True)

    def test_actual_seizan_upkeep_affects_active_player_not_source_controller(self):
        session=self.session(306001);engine=session.engine
        source=self.add(engine,'Seizan, Perverter of Truth')
        hand=len(session.state.players['B'].zones['hand'])
        self.enter_upkeep_from_untap(session,'B')
        triggers=[i for i in session.state.stack if i.source_object_id==source.object_id]
        self.assertEqual(1,len(triggers));self.assertEqual('A',triggers[0].controller)
        self.assertEqual('B',triggers[0].context['player'])
        self.resolve(session)
        self.assertEqual(38,session.state.players['B'].life);self.assertEqual(40,session.state.players['A'].life)
        self.assertEqual(hand+2,len(session.state.players['B'].zones['hand']))
        private=session.state.cards[session.state.players['B'].zones['hand'][-1]].ref
        for seat in 'ACD':self.assertNotIn(private,str(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_each_opponent_upkeep_filter_excludes_source_controller(self):
        for seat,count in (('A',0),('B',1),('C',1),('D',1)):
            session=self.session(306002+ord(seat));source=self.add(session.engine,'Generic Opponent Upkeep Loss')
            self.enter_upkeep_from_untap(session,seat)
            self.assertEqual(count,sum(i.source_object_id==source.object_id for i in session.state.stack))
            self.resolve(session)
            self.assertEqual(40-count,session.state.players[seat].life);self.replay(session)

    def test_source_controller_substitution_mutant_is_killed_by_seizan(self):
        from quorune.semantic_runtime.values import resolve_semantic_value
        session=self.session(306010);source=self.add(session.engine,'Seizan, Perverter of Truth')
        self.enter_upkeep_from_untap(session,'B')
        def substitute(host,value,item):
            return item.controller if value=='$context.player' else resolve_semantic_value(host,value,item)
        with patch('quorune.semantic_runtime.values.resolve_semantic_value',side_effect=substitute):
            self.resolve(session)
            with self.assertRaises(AssertionError):self.assertEqual(38,session.state.players['B'].life)

    def test_actual_aura_upkeep_uses_recipient_controller_and_keeps_queued_player(self):
        session=self.session(306011);engine=session.engine
        victim=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Stab Wound',zone='hand')
        treason=self.add(engine,'Generic Scheduled Control Response',zone='hand')
        response_programs=engine.semantics.programs_for_oracle(treason.oracle_id)
        self.assertTrue(response_programs)
        self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in response_programs))
        action=self.ready(session,aura,{'B':1,'R':1,'C':6});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[victim.ref],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session);self.replay(session)
        self.enter_upkeep_from_untap(session,'B')
        triggers=[i for i in session.state.stack if i.source_object_id==aura.object_id]
        self.assertEqual(1,len(triggers));self.assertEqual('A',triggers[0].controller)
        while session.pending_principals()[0]!='pilot:A':
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        session.state.players['A'].mana_pool.update({'R':1,'C':2})
        engine.permissions.invalidate_current();session.state.pending_decision=None;engine._grant_priority('A');engine.pump();self.checkpoint(session)
        offered=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        matching=[a for a in offered if a.get('card')==treason.ref]
        self.assertTrue(matching,{'zone':session.state.cards[treason.object_id].zone,'actions':offered,'mana':session.state.players['A'].mana_pool,'phase':session.state.phase})
        action=matching[0]
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[victim.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual('A',session.state.cards[victim.object_id].controller)
        self.assertEqual(38,session.state.players['B'].life);self.assertEqual(40,session.state.players['A'].life)
        self.replay(session,load=True)

    def test_actual_copper_tablet_deals_damage_to_each_active_upkeep_player(self):
        session=self.session(306012);source=self.add(session.engine,'Copper Tablet')
        self.enter_upkeep_from_untap(session,'D')
        self.assertEqual(1,sum(i.source_object_id==source.object_id for i in session.state.stack))
        self.resolve(session)
        self.assertEqual(39,session.state.players['D'].life)
        self.assertEqual(40,session.state.players['A'].life)
        self.assertTrue(any(e.kind=='player_damaged' and e.target=='D' and e.amount==1 for e in session.state.turn_history.events))
        self.replay(session)




class ManaVaultTriggerTests(InheritedNativeFixture, unittest.TestCase):
    enter_draw_step = AdditionalDrawStepRuntimeTests.enter_draw_step

    setUpClass = native_fixture.bound_native_database_setup(
        filename="mana-vault.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "mana-vault-cards.json",
            "targeted-tap-state-cards.json",
            "announced-x-source-sacrifice-cards.json",
        ),
        deck_name="Source tap status on draw",
    )

    def vault(self, game, *, tapped=True, **other):
        source = self.add(game.engine, "Mana Vault", **other)
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        source.tapped = tapped
        return source

    def lands(self, game, seat, count, *, tapped=False):
        cards = tuple(self.add(game.engine, "Generic Bound Plains", seat=seat, ref=f"vault-{seat}-{i}")
                      for i in range(count))
        for card in cards:
            card.tapped = tapped
        return cards

    def act(self, game, seat, command):
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def offered_ability(self, game, source, *, actor="A"):
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(row["id"] for row in actions if row["id"].startswith(f"activate:{source.ref}:"))

    def vault_triggers(self, game, source, step):
        return [item for item in game.state.stack if item.source_object_id == source.object_id
                and item.context.get("event") == "step.begin" and item.context.get("step") == step]

    def damage(self, game, source):
        return [event.details for event in game.state.events
                if event.code == "effect.damage" and event.details.get("source") == source.ref]

    def test_original_vault_upkeep_pay_or_decline_after_real_untap_and_exact_draw_replay(self):
        from test_fixed_untap_participation import FixedUntapParticipationRuntimeTests as untap

        for index, paid in enumerate((False, True)):
            with self.subTest(paid=paid):
                game = self.session(603_450_110 + index)
                source = self.vault(game)
                foreign = self.vault(game, seat="B", ref="foreign-vault")
                lands = self.lands(game, "A", 4, tapped=True)
                untap.end_step(self, game, active="D")
                self.checkpoint(game)
                untap.next_turn(self, game, active="D")
                self.assertEqual(("A", "upkeep"), (game.state.active_player, game.state.step))
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertTrue(all(not game.state.cards[land.object_id].tapped for land in lands))
                upkeep, = self.vault_triggers(game, source, "upkeep")
                self.assertEqual("A", upkeep.controller)
                self.assertFalse(self.vault_triggers(game, foreign, "upkeep"))

                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "semantic.choice")
                self.assertEqual(["A"], game.state.pending_decision.actors)
                choice = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual(4, choice["cost"]["GENERIC"])
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "pay": paid}
                self.reject(game, "B", command)
                self.reject(game, "A", {**command, "pay": "invalid"})
                self.act(game, "A", command)
                self.assertEqual(not paid, game.state.cards[source.object_id].tapped)
                self.assertTrue(all(game.state.cards[land.object_id].tapped == paid for land in lands))
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))

                self.until(game, lambda s: s.state.active_player == "A" and s.state.step == "draw")
                self.assertFalse(self.vault_triggers(game, foreign, "draw"))
                self.assertEqual(int(not paid), len(self.vault_triggers(game, source, "draw")))
                self.assertEqual(40, game.state.players["A"].life)
                if paid:
                    action = self.offered_ability(game, source)
                    self.reject(game, "A", {"action_id": action, "mana_output": {"C": 2}})
                    self.act(game, "A", {"action_id": action})
                    self.assertEqual(3, game.state.players["A"].mana_pool["C"])
                    self.assertFalse(self.vault_triggers(game, source, "draw"))
                else:
                    self.resolve_top(game)
                self.assertEqual(40 if paid else 39, game.state.players["A"].life)
                self.assertEqual([40, 40, 40], [game.state.players[seat].life for seat in "BCD"])
                self.assertEqual(int(not paid), len(self.damage(game, source)))
                if not paid:
                    hit, = self.damage(game, source)
                    self.assertEqual(("A", 1, 1), (hit["target"], hit["amount"], hit["assigned_amount"]))
                self.replay(game, load=True)

    def test_original_vault_three_colorless_automatically_pays_an_actual_spell_and_replays(self):
        game = self.session(603_450_120)
        source = self.vault(game, tapped=False)
        spell = self.add(game.engine, "Darksteel Ingot", zone="hand")
        scenario.prepare_checkpoint(self, game, spell)
        self.cast_for(game, "A", spell)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual([spell.object_id], [item.card_object_id for item in game.state.stack])
        self.assertFalse(self.damage(game, source))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_original_vault_pending_draw_damage_rechecks_after_a_real_untap(self):
        game = self.session(603_450_130)
        source = self.vault(game)
        key = self.add(game.engine, "Voltaic Key")
        payer, = self.lands(game, "A", 1)
        self.assert_closed(game, key)
        self.enter_draw_step(game, "A")
        trigger, = self.vault_triggers(game, source, "draw")
        self.assertEqual("A", trigger.controller)
        game = self.replay(game, load=True)
        action = self.offered_ability(game, key)
        self.act(game, "A", {"action_id": action, "targets": [source.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertTrue(game.state.cards[payer.object_id].tapped)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual([trigger.ref], [item.ref for item in self.vault_triggers(game, source, "draw")])
        self.resolve_top(game)
        self.assertEqual(40, game.state.players["A"].life)
        self.assertFalse(self.damage(game, source))
        self.replay(game, load=True)

    def test_original_vault_draw_damage_keeps_tapped_last_known_information_after_departure(self):
        game = self.session(603_450_140)
        source = self.vault(game)
        removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        payer = self.lands(game, "B", 2)
        self.assert_closed(game, removal)
        self.enter_draw_step(game, "A")
        trigger, = self.vault_triggers(game, source, "draw")
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in payer))
        pending, = self.vault_triggers(game, source, "draw")
        self.assertEqual(trigger.ref, pending.ref)
        self.assertTrue(pending.context["original_source_tap_status"]["departure_tapped"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        hit, = self.damage(game, source)
        self.assertEqual(("A", 1, 39), (hit["target"], hit["amount"], game.state.players["A"].life))
        self.replay(game, load=True)

    def test_vault_tapped_draw_binding_owns_only_the_exact_trigger_and_condition(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.capabilities import CapabilityRegistry
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Mana Vault", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        damage, = [node for node in ir.faces[0].nodes if TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY in node.capability_dependencies]
        self.assertEqual(tapped_draw_damage_condition(), damage.event_condition)
        self.assertEqual(({"op": "damage", "source": "$source", "target": "$controller", "amount": 1},),
                         tuple(damage.effects))

        for old, new in (
            ("your draw step", "each player's draw step"),
            ("artifact is tapped", "artifact is untapped"),
            ("deals 1 damage to you", "deals 2 damage to you"),
            ("deals 1 damage to you", "deals 1 damage to each opponent"),
        ):
            with self.subTest(replacement=new):
                mutated = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
                self.assertFalse(any(TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY in node.capability_dependencies
                                     for face in mutated.faces for node in face.nodes))
        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in data["capabilities"] if row["id"] == TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY)
        capability.update(status="blocked", blockers=["tapped draw status withdrawn"])
        withdrawn = CapabilityRegistry(data)
        withdrawn.mark_evidence_verified("0" * 64)
        blocked = compile_oracle_card(card, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertEqual(3, sum(node.exact for node in blocked.faces[0].nodes))
        self.assertTrue(any(TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY in blocker
                            for residual in blocked.material_residuals for blocker in residual.blockers))

        report, semantics = register_card(self.db, self.registry, "Mana Vault")
        self.assertTrue(report["strict_capability_ready"], report)
        program, = [p for p in semantics.programs_for_oracle(card.oracle_id)
                    if TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY in p.capability_dependencies]
        for change in ({"event_condition": None},
                       {"effects": [{**program.effects[0], "amount": True}]}):
            with self.subTest(runtime=change):
                mutated = bind_semantic_program_runtime(replace(program, **change),
                    capability_registry=self.registry, profile="commander_review")
                self.assertFalse(mutated["strict"], mutated)

    def test_vault_native_witness_detects_omitted_live_tap_recheck(self):
        with patch("quorune.rules.trigger_source_information.recheck_original_source_tap", return_value=True) as omitted:
            with self.assertRaises(AssertionError):
                self.test_original_vault_pending_draw_damage_rechecks_after_a_real_untap()
        omitted.assert_called_once()

    def test_magus_and_eladamris_vineyard_first_main_mana_and_replay(self):
        from dataclasses import replace
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        class NoRulings:
            def rulings(self, card): return ()

        vineyard_cards = [
            {
                "oracle_id": "fixture:magus-of-the-vineyard",
                "name": "Magus of the Vineyard",
                "mana_cost": "{G}", "cmc": 1.0,
                "type_line": "Creature — Human Wizard",
                "oracle_text": "At the beginning of each player's first main phase, that player adds {G}{G}.",
                "power": "1", "toughness": "1", "loyalty": None, "defense": None,
                "colors": ["G"], "color_identity": ["G"], "keywords": [],
                "produced_mana": ["G"], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2007-05-04",
            },
            {
                "oracle_id": "fixture:eladamris-vineyard",
                "name": "Eladamri's Vineyard",
                "mana_cost": "{G}", "cmc": 1.0,
                "type_line": "Enchantment",
                "oracle_text": "At the beginning of each player's first main phase, that player adds {G}{G}.",
                "power": None, "toughness": None, "loyalty": None, "defense": None,
                "colors": ["G"], "color_identity": ["G"], "keywords": [],
                "produced_mana": ["G"], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "1997-10-14",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "vineyards.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Vineyard witnesses", "cards": vineyard_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "vineyards.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
            db = CardDatabase(db_path)
            try:
                for name in ("Magus of the Vineyard", "Eladamri's Vineyard"):
                    with self.subTest(name=name):
                        rec = db.lookup(name, fuzzy=False)
                        ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                        self.assertEqual("exact", ir.status, ir.material_residuals)
                        program = _compile_best_available_card_program_from_ir(
                            NoRulings(), rec, ir, semantic_registry=SemanticRegistry(),
                            capability_registry=self.registry, capability_profile="commander_review",
                        )
                        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                        self.assertEqual("capability_closed", bound["trust_basis"])
                        trigger, = program.abilities
                        self.assertEqual("step.begin", trigger.event)
                        self.assertEqual({"op": "mana", "player": "$context.player", "color": "G", "amount": 2, "source": "$source"},
                                         dict(trigger.effects[0]))
                # Negative: opponent-only or postcombat main phase or wrong recipient fail closed.
                base = db.lookup("Magus of the Vineyard", fuzzy=False)
                for bad_text in (
                    "At the beginning of each opponent's first main phase, that player adds {G}{G}.",
                    "At the beginning of each player's second main phase, that player adds {G}{G}.",
                    "At the beginning of each player's first main phase, you add {G}{G}.",
                ):
                    with self.subTest(bad_text=bad_text):
                        self.assertNotEqual(
                            "exact",
                            compile_oracle_card(replace(base, oracle_text=bad_text),
                                                capability_registry=self.registry,
                                                capability_profile="commander_review").status,
                        )
                # Runtime: Magus on A's battlefield grants {G}{G} to active player A on A's first main and B on B's first main.
                saved = (self.db, self.deck)
                try:
                    self.db = db
                    self.deck = DeckDefinition("Vineyard witness", [
                        DeckEntry("Generic Bound Commander", 1, "commander"),
                        DeckEntry("Generic Bound Plains", 30),
                    ], ["Generic Bound Commander"])
                    s = self.session(94827520)
                    magus = self.add(s.engine, "Magus of the Vineyard", seat="A", ref="magus-a")
                    self.assert_closed(s, magus)
                    for uid in tuple(s.state.players["A"].zones["hand"])[6:]:
                        s.engine.move_card(uid, "library", log=False)
                    s.state.config.semantic_policy = "trusted_only"
                    s.engine.pump()
                    self.checkpoint(s)
                    # Move to A's precombat main
                    self.until(s, lambda g: g.state.active_player == "A" and g.state.phase == "precombat_main" and g.state.step == "main")
                    a_before = s.state.players["A"].mana_pool.get("G", 0)
                    b_before = s.state.players["B"].mana_pool.get("G", 0)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(a_before + 2, s.state.players["A"].mana_pool.get("G", 0))
                    self.assertEqual(b_before, s.state.players["B"].mana_pool.get("G", 0))
                    s = self.replay(s, load=True)
                    # Move to B's precombat main
                    self.until(s, lambda g: g.state.active_player == "B" and g.state.phase == "precombat_main" and g.state.step == "main")
                    a_before_b = s.state.players["A"].mana_pool.get("G", 0)
                    b_before_b = s.state.players["B"].mana_pool.get("G", 0)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(a_before_b, s.state.players["A"].mana_pool.get("G", 0))
                    self.assertEqual(b_before_b + 2, s.state.players["B"].mana_pool.get("G", 0))
                    self.replay(s, load=True)
                finally:
                    self.db, self.deck = saved
            finally:
                db.close()


class ScheduledPermanentDamageTests(InheritedNativeFixture, unittest.TestCase):
    """CR 503.1, 608.2h, 120.8 and Karma's ruling require a live count at resolution."""

    enter_upkeep_from_untap = ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap
    resolve_after_departure = ScheduledPlayerTriggerRuntimeTests.resolve_upkeep_after_participant_leaves
    cases = (
        ("Karma", "Plains", "Urborg, Tomb of Yawgmoth", 4),
        ("Ancient Runes", "Mountain", "Sol Ring", 2),
        ("Primal Order", "Forest", "Urborg, Tomb of Yawgmoth", 2),
    )

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = folder / "upkeep-damage.json"
        fixtures = ROOT / "tests" / "fixtures"
        shared = {
            "type_line": "Enchantment", "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "keywords": [], "produced_mana": [], "faces": [],
        }
        formats = {
            "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
            "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
            "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
            "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
            "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "not_legal",
            "predh": "legal", "premodern": "legal", "standard": "not_legal",
            "standardbrawl": "not_legal", "timeless": "not_legal", "vintage": "legal",
        }
        cards = [
            {
                **shared, "oracle_id": "fac4da47-f0b2-4b57-9703-e0ed100d3499", "name": "Karma",
                "mana_cost": "{2}{W}{W}", "cmc": 4.0, "released_at": "2022-11-28",
                "colors": ["W"], "color_identity": ["W"],
                "oracle_text": (
                    "At the beginning of each player's upkeep, this enchantment deals damage to that player "
                    "equal to the number of Swamps they control."
                ),
                "legalities": {**formats, "modern": "legal", "tlr": "not_legal"},
            },
            {
                **shared, "oracle_id": "1a128c02-febf-4ce6-b4d1-28274b5c4ff0", "name": "Ancient Runes",
                "mana_cost": "{2}{R}", "cmc": 3.0, "released_at": "1997-10-14",
                "colors": ["R"], "color_identity": ["R"],
                "oracle_text": (
                    "At the beginning of each player's upkeep, this enchantment deals damage to that player "
                    "equal to the number of artifacts they control."
                ),
                "legalities": {**formats, "modern": "not_legal", "tlr": "legal"},
            },
            {
                **shared, "oracle_id": "63136274-df97-49ae-9efe-1385410e744b", "name": "Primal Order",
                "mana_cost": "{2}{G}{G}", "cmc": 4.0, "released_at": "1995-10-01",
                "colors": ["G"], "color_identity": ["G"],
                "oracle_text": (
                    "At the beginning of each player's upkeep, this enchantment deals damage to that player "
                    "equal to the number of nonbasic lands they control."
                ),
                "legalities": {**formats, "modern": "not_legal", "tlr": "not_legal"},
            },
        ]
        source.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards,
            "rulings": [{
                "oracle_id": "fac4da47-f0b2-4b57-9703-e0ed100d3499", "source": "wotc",
                "published_at": "2004-10-04",
                "comment": ("Amount of damage is determined when the ability resolves and not when it is "
                            "placed on the stack."),
            }],
        }), encoding="utf-8")
        support = {
            "activation-restriction-material-cards.json": {"Boomerang", "Sol Ring", "Island", "Swamp", "Plains"},
            "all-kind-counter-cards.json": {"Mountain"},
            "fixed-basic-type-setting-cards.json": {"Darksteel Citadel", "Snow-Covered Island",
                                                    "Urborg, Tomb of Yawgmoth"},
        }
        path = folder / "upkeep-damage.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", source,
            *(write_fixture_card_subset(fixtures, folder, filename, names)
              for filename, names in support.items()),
        ], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Upkeep permanent counts")

    def test_pinned_upkeeps_bind_only_closed_public_damage_queries(self):
        from dataclasses import replace
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
        from quorune.rules.scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        for name, _, _, _ in self.cases:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                face, = ir.faces
                node, = face.nodes
                self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
                self.assertEqual(("step.begin", "battlefield", None),
                                 (node.event, node.active_zone, node.target_schema))
                self.assertEqual({"all": [{"field": "step", "op": "eq", "value": "upkeep"}]}, node.event_condition)
                effect, = node.effects
                self.assertEqual(("damage", "$source", "$context.player"),
                                 (effect["op"], effect["source"], effect["target"]))
                amount = PublicQueryAmountSpec.from_dict(effect["amount"])
                self.assertEqual(("battlefield",), amount.quantity.query.zones)
                self.assertEqual(1, amount.coefficient)
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                program, = semantics.programs_for_oracle(record.oracle_id)
                self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, program.coverage)
                for capability in (SCHEDULED_PLAYER_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY,
                                   "damage.source.stack_current_or_lki", "damage.result.player_life"):
                    self.assertIn(capability, program.capability_dependencies)
                    deps = [dep for dep in program.capability_dependencies if dep != capability]
                    missing = replace(program, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile=profile).to_dict())
                    self.assertFalse(bind_semantic_program_runtime(missing, capability_registry=self.registry,
                                                                  profile=profile)["strict"])
                for changed in (
                    replace(program, coverage=[c for c in program.coverage if c != CURRENT_ABILITY_FRAGMENT_COVERAGE]),
                    replace(program, event_condition={"all": [{"field": "step", "op": "eq", "value": "draw"}]}),
                    replace(program, effects=[{**effect, "target": "$controller"}]),
                    replace(program, effects=[{**effect, "amount": {**effect["amount"], "coefficient": 2}}]),
                    replace(program, effects=[{**effect, "amount": 1}]),
                    replace(program, target_schema={"zones": ["player"], "count": 1}),
                ):
                    self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                                  profile=profile)["strict"])
                for old, new in (("each player's upkeep", "each opponent's upkeep"),
                                 ("they control", "they own"), ("the number", "twice the number")):
                    changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                    self.assertTrue(compile_oracle_card(changed, **options).material_residuals, changed.oracle_text)

    def battlefield(self, game, seat):
        # Urborg makes all four lands Swamps without changing which lands are basic.
        return {name: self.add(game.engine, name, seat=seat) for name in (
            "Swamp", "Snow-Covered Island", "Darksteel Citadel", "Urborg, Tomb of Yawgmoth", "Sol Ring",
        )}

    def assert_damage(self, game, seat, amount):
        self.assertEqual({s: 40 - (amount if s == seat else 0) for s in "ABCD"},
                         {s: player.life for s, player in game.state.players.items()})
        events = [(event.target, event.amount) for event in game.state.turn_history.events
                  if event.kind == "player_damaged"]
        self.assertEqual([(seat, amount)] if amount else [], events)

    def test_own_upkeep_uses_current_types_and_zero_opponent_count_deals_no_damage(self):
        for index, (name, _, _, expected) in enumerate(self.cases):
            for participant in ("A", "C"):
                with self.subTest(name=name, participant=participant):
                    game = self.session(5030900 + 2 * index + int(participant == "C"))
                    source = self.add(game.engine, name)
                    self.battlefield(game, "A")
                    self.assert_closed(game, source)
                    game.state.config.semantic_policy = "trusted_only"
                    self.enter_upkeep_from_untap(game, participant)
                    self.assertEqual(1, self.trigger_count(game, source))
                    self.assertIsNone(self.resolve(game))
                    self.assert_damage(game, participant, expected if participant == "A" else 0)
                    self.replay(game, load=True)

    def test_real_cast_recounts_the_upkeep_players_permanents_after_responses_and_source_loss(self):
        for index, (name, land, removed, _) in enumerate(self.cases):
            with self.subTest(name=name):
                game = self.session(5030910 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, name, zone="hand")
                objects = self.battlefield(game, "B")
                bounce = self.add(game.engine, "Boomerang", seat="C", zone="hand")
                removal = self.add(game.engine, "Disenchant", seat="D", zone="hand")
                private = self.add(game.engine, "Unsummon", ref="held-upkeep-card", seat="C", zone="hand")
                for seat, basic, count in (("A", land, 4), ("C", "Island", 2), ("D", "Plains", 2)):
                    for number in range(count):
                        self.add(game.engine, basic, seat=seat, ref=f"upkeep-mana-{seat}-{number}")
                scenario.prepare_checkpoint(self, game, source, bounce, removal)
                self.cast(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.until(game, lambda g: (g.state.active_player, g.state.step) == ("B", "upkeep"))
                trigger, = game.state.stack
                self.assertEqual((source.object_id, "A", "B"),
                                 (trigger.source_object_id, trigger.controller, trigger.context["player"]))
                self.assertEqual([], trigger.targets)
                self.assert_damage(game, "B", 0)
                for viewer in "ABD":
                    self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
                game = self.replay(game, load=True)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {
                    "action_id": "cast:" + bounce.ref, "pay": "auto", "targets": [objects[removed].ref],
                })
                self.cast(game, "C", bounce, [objects[removed].ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[objects[removed].object_id].zone)
                self.cast(game, "D", removal, [source.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assert_damage(game, "B", 0)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assert_damage(game, "B", 1)
                self.replay(game, load=True)

    def test_upkeep_player_departure_skips_the_damage_instruction(self):
        self.resolve_after_departure("Ancient Runes", seed=5030920, skipped_operation="damage", controller_life=40)


if __name__=='__main__':unittest.main()
