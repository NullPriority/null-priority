"""Turn-bound flash timing uses the native cast and Suspend boundaries."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
import test_event_spell_copy as native
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.land_play_permissions import (
    TURN_LAND_PLAY_ALLOWANCE_CAPABILITY, TURN_LAND_PLAY_ALLOWANCE_FIELD, TURN_LAND_PLAY_ALLOWANCE_STAT,
    additional_land_plays_this_turn, turn_land_plays_effect_amount,
)
from quorune.semantic_runtime.action_permissions import land_play_accounting, land_play_permission_options
from quorune.rules.temporary_cast_timing import (
    TEMPORARY_CAST_TIMING_CAPABILITY, TEMPORARY_CAST_TIMING_FIELD, TemporaryCastTimingScope,
    temporary_cast_timing_effect_scope,
)
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class TemporaryCastTimingTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = native.EventSpellCopyNativeTests.session
    add = native.EventSpellCopyNativeTests.add
    prepare = native.EventSpellCopyNativeTests.prepare
    cast_for = native.EventSpellCopyNativeTests.cast_for
    priority = native.EventSpellCopyNativeTests.priority
    checkpoint = native.EventSpellCopyNativeTests.checkpoint
    resolve = native.EventSpellCopyNativeTests.resolve
    replay = native.EventSpellCopyNativeTests.replay
    assert_closed = native.EventSpellCopyNativeTests.assert_closed
    until = native.EventSpellCopyNativeTests.until
    action = native.EventSpellCopyNativeTests.action
    finish = native.EventSpellCopyNativeTests.finish

    setUpClass = native_fixture.native_database_setup(
        filename='temporary-cast-timing.sqlite3',
        sources=('bound-effect-program-cards.json', 'event-spell-copy-cards.json', 'temporary-cast-timing-cards.json'),
        deck_name='Temporary cast timing',
        land='Generic Bound Plains',
    )

    tearDownClass = native_database_teardown()

    def offer(self, session, seat, card, action):
        self.priority(session, seat)
        rows = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in rows if row.get("card") == card.ref and row.get("action") == action), None)

    def test_temporary_timing_shape_and_runtime_dependency_are_closed(self):
        session = self.session(70208001)
        source = self.add(session.engine, "Quicken", zone="hand")
        self.assert_closed(session, source)
        program, = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if TEMPORARY_CAST_TIMING_CAPABILITY in p.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != TEMPORARY_CAST_TIMING_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + TEMPORARY_CAST_TIMING_CAPABILITY, bound["blockers"])
        effect = {"op": "grant_cast_permission", "schema_version": 1, "player": "$controller",
                  TEMPORARY_CAST_TIMING_FIELD: "next_sorcery"}
        self.assertIs(TemporaryCastTimingScope.NEXT_SORCERY, temporary_cast_timing_effect_scope(effect))
        for fields in ({"schema_version": True}, {"player": "B"}, {"card": "another-zone-card"},
                       {TEMPORARY_CAST_TIMING_FIELD: "arbitrary"}):
            with self.assertRaises(ValueError):
                temporary_cast_timing_effect_scope({**effect, **fields})
        self.assertTrue(TemporaryCastTimingScope.CREATURE_SPELLS.matches("Creature — Bear"))
        self.assertFalse(TemporaryCastTimingScope.CREATURE_SPELLS.matches("Land Creature — Forest Dryad"))

    def test_removing_timing_producer_leaves_an_unfinished_card(self):
        record = self.db.lookup("Quicken")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        with patch("quorune.compiler.temporary_player_rule_templates._temporary_cast_timing_template", return_value=None):
            changed = replace(record, oracle_id="temporary-cast-timing-mutation-probe")
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)

    def test_quicken_suspends_without_consumption_and_normal_cast_exhausts_both_grants(self):
        session = self.session(70208002)
        engine = session.engine
        first = self.add(engine, "Quicken", zone="hand", ref="first-quicken")
        second = self.add(engine, "Quicken", zone="hand", ref="second-quicken")
        suspend = self.add(engine, "Rift Bolt", zone="hand")
        sorcery = self.add(engine, "Divination", zone="hand", ref="first-divination")
        later = self.add(engine, "Divination", zone="hand", ref="later-divination")
        blaze = self.add(engine, "Blaze", zone="hand")
        creature = self.add(engine, "Grizzly Bears", zone="hand")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand", ref="first-bolt")
        follow = self.add(engine, "Lightning Bolt", seat="B", zone="hand", ref="later-bolt")
        self.assert_closed(session, first)
        self.assert_closed(session, suspend)
        session.state.players["B"].mana_pool["R"] = 2
        scenario.prepare_checkpoint(self, session, mana={"U": 5, "C": 10, "R": 3, "G": 1})
        self.cast_for(session, "A", first)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", second)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", bolt, ["D"])
        self.assertIsNone(self.offer(session, "A", creature, "cast"))
        action = self.offer(session, "A", suspend, "suspend")
        self.assertIsNotNone(action)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("exile", session.state.cards[suspend.object_id].zone)
        action = self.offer(session, "A", blaze, "cast")
        self.assertIsNotNone(action)
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": ["missing"], "x": 1})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", sorcery, reserve={"R": 1})
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", follow, ["C"])
        self.assertIsNone(self.offer(session, "A", later, "cast"))
        self.assertIsNone(self.resolve(session))
        self.replay(session, load=True)

    def test_complete_the_circuit_copies_once_and_keeps_repeat_sorcery_timing(self):
        session = self.session(70208003)
        engine = session.engine
        circuit = self.add(engine, "Complete the Circuit", zone="hand")
        first = self.add(engine, "Divination", zone="hand", ref="circuit-first")
        later = self.add(engine, "Divination", zone="hand", ref="circuit-second")
        creature = self.add(engine, "Grizzly Bears", zone="hand")
        opposing = self.add(engine, "Divination", seat="C", zone="hand", ref="opposing-divination")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        self.assert_closed(session, circuit)
        session.state.players["B"].mana_pool["R"] = 1
        session.state.players["C"].mana_pool.update({"U": 1, "C": 4})
        scenario.prepare_checkpoint(self, session, active="B", mana={"U": 5, "C": 14, "G": 1})
        self.assertIsNone(self.offer(session, "A", first, "cast"))
        self.cast_for(session, "B", bolt, ["D"])
        self.cast_for(session, "A", circuit, reserve={"U": 2, "G": 1})
        self.until(session, lambda game: game.state.cards[circuit.object_id].zone == "graveyard")
        self.assertIsNone(self.offer(session, "C", opposing, "cast"))
        self.assertNotIn(first.ref, str(session.packet("pilot:C", full=True)))
        self.assertIsNone(self.offer(session, "A", creature, "cast"))
        self.assertTrue(any(item.card_object_id == bolt.object_id for item in session.state.stack))
        hand = len(session.state.players["A"].zones["hand"])
        self.cast_for(session, "A", first, reserve={"U": 1, "G": 1})
        self.finish(session)
        self.assertEqual(hand + 5, len(session.state.players["A"].zones["hand"]))
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertNotIn(later.ref, str(session.packet("pilot:C", full=True)))
        self.cast_for(session, "A", later)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(hand + 6, len(session.state.players["A"].zones["hand"]))
        self.replay(session)

    def test_emergence_zone_grant_survives_sacrifice_and_expires_at_cleanup(self):
        session = self.session(70208004)
        engine = session.engine
        zone = self.add(engine, "Emergence Zone")
        first = self.add(engine, "Grizzly Bears", zone="hand", ref="first-bear")
        second = self.add(engine, "Grizzly Bears", zone="hand", ref="second-bear")
        scenario.prepare_checkpoint(self, session, zone, active="B", mana={"G": 2, "C": 5})
        self.assertIsNone(self.offer(session, "A", first, "cast"))
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation = next(row for row in rows if row.get("source") == zone.ref and not row.get("mana_ability"))
        result = session.act("pilot:A", {"action_id": activation["id"], "pay": "auto", "reserve": {"G": 2}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[zone.object_id].zone)
        self.cast_for(session, "A", first, reserve={"G": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", second)
        self.assertIsNone(self.resolve(session))
        turn = session.state.turn_sequence
        self.until(session, lambda game: game.state.turn_sequence > turn and game.state.pending_decision is not None)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.replay(session, load=True)

    def test_split_second_blocks_cast_and_suspend_through_the_grant(self):
        session = self.session(70208005)
        engine = session.engine
        source = self.add(engine, "Quicken", zone="hand")
        suspended = self.add(engine, "Rift Bolt", zone="hand")
        sorcery = self.add(engine, "Divination", zone="hand")
        shock = self.add(engine, "Sudden Shock", seat="B", zone="hand")
        session.state.players["B"].mana_pool.update({"R": 2, "C": 2})
        scenario.prepare_checkpoint(self, session, active="B", mana={"U": 4, "R": 2, "C": 6})
        self.cast_for(session, "A", source, reserve={"R": 1, "U": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", shock, ["D"])
        self.assertIsNone(self.offer(session, "A", suspended, "suspend"))
        self.assertIsNone(self.offer(session, "A", sorcery, "cast"))
        self.assertIsNone(self.resolve(session))
        self.assertIsNotNone(self.offer(session, "A", suspended, "suspend"))
        self.cast_for(session, "A", sorcery)
        self.assertIsNone(self.resolve(session))
        self.replay(session)

    def test_scouts_warning_requires_land_play_timing(self):
        from quorune.rules.temporary_cast_timing import NEXT_CREATURE_CARD_TIMING_CAPABILITY

        session = self.session(70208006)
        source = self.add(session.engine, "Scout's Warning", zone="hand")
        self.assert_closed(session, source)
        scope = TemporaryCastTimingScope.NEXT_CREATURE_CARD
        self.assertTrue(scope.matches("Land Creature — Forest Dryad"))
        self.assertFalse(scope.matches("Land — Mountain"))
        self.assertFalse(scope.matches("Creature — Bear", physical_card=False))
        program, = [row for row in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if NEXT_CREATURE_CARD_TIMING_CAPABILITY in row.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != NEXT_CREATURE_CARD_TIMING_CAPABILITY)
        altered = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + NEXT_CREATURE_CARD_TIMING_CAPABILITY, binding["blockers"])
        from quorune.compiler.temporary_player_rule_templates import _temporary_cast_timing_template
        self.assertIsNone(_temporary_cast_timing_template(
            "The next artifact card you play this turn can be played as though it had flash."
        ))
        record = replace(self.db.lookup("Scout's Warning"), oracle_id="scouts-warning-timing-mutation-probe")
        with patch("quorune.compiler.temporary_player_rule_templates._temporary_cast_timing_template", return_value=None):
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

    def test_scouts_warning_plays_dryad_through_split_second_and_uses_both_grants(self):
        session = self.session(70208008)
        engine = session.engine
        first = self.add(engine, "Scout's Warning", zone="hand", ref="dryad-warning-first")
        second = self.add(engine, "Scout's Warning", zone="hand", ref="dryad-warning-second")
        dryad = self.add(engine, "Dryad Arbor", zone="hand")
        ordinary = self.add(engine, "Mountain", zone="hand")
        creature = self.add(engine, "Grizzly Bears", zone="hand")
        shock = self.add(engine, "Sudden Shock", seat="B", zone="hand")
        self.assert_closed(session, first)
        self.assert_closed(session, dryad)
        session.state.players["B"].mana_pool.update({"R": 1, "C": 2})
        scenario.prepare_checkpoint(self, session, mana={"W": 2, "G": 1, "C": 4})
        self.cast_for(session, "A", first, reserve={"W": 1, "G": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", second, reserve={"G": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", shock, ["D"])
        self.assertIsNone(self.offer(session, "A", ordinary, "play_land"))
        self.assertIsNone(self.offer(session, "A", creature, "cast"))
        offered = self.offer(session, "A", dryad, "play_land")
        self.assertIsNotNone(offered)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": f"play-land:{ordinary.ref}"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offered["id"]})
        self.assertEqual("battlefield", engine.state.cards[dryad.object_id].zone)
        self.assertEqual([shock.object_id], [item.card_object_id for item in session.state.stack])
        self.assertEqual(0, session.state.players["A"].land_plays_remaining)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.resolve(session))
        self.replay(session, load=True)

    def test_scouts_warning_allows_creature_suspend_and_cast_but_no_land_on_opponent_turn(self):
        session = self.session(70208009)
        engine = session.engine
        warning = self.add(engine, "Scout's Warning", zone="hand")
        dryad = self.add(engine, "Dryad Arbor", zone="hand")
        baloth = self.add(engine, "Durkwood Baloth", zone="hand")
        first = self.add(engine, "Grizzly Bears", zone="hand", ref="warning-first-creature")
        later = self.add(engine, "Grizzly Bears", zone="hand", ref="warning-later-creature")
        scenario.prepare_checkpoint(self, session, baloth, active="B", mana={"W": 1, "G": 3, "C": 6})
        self.cast_for(session, "A", warning, reserve={"G": 3})
        self.assertIsNone(self.resolve(session))
        self.assertIsNone(self.offer(session, "A", dryad, "play_land"))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": f"play-land:{dryad.ref}"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        offered = self.offer(session, "A", baloth, "suspend")
        self.assertIsNotNone(offered)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertEqual("exile", engine.state.cards[baloth.object_id].zone)
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.cast_for(session, "A", first, reserve={"G": 1})
        self.assertIsNone(self.resolve(session))
        self.assertIsNone(self.offer(session, "A", later, "cast"))
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.replay(session, load=True)

    def test_scouts_warning_respects_a_used_land_play(self):
        session = self.session(70208010)
        engine = session.engine
        warning = self.add(engine, "Scout's Warning", zone="hand")
        dryad = self.add(engine, "Dryad Arbor", zone="hand")
        mountain = self.add(engine, "Mountain", zone="hand")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        session.state.players["B"].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, session, mana={"W": 1})
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{mountain.ref}"})
        self.cast_for(session, "A", warning)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", bolt, ["D"])
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.offer(session, "A", dryad, "play_land"))
        self.assertIsNone(self.resolve(session))
        self.replay(session)

    def test_resolved_land_allowances_stack_over_completed_plays_and_replay(self):
        session = self.session(70208013)
        engine = session.engine
        survey = self.add(engine, "Generic Turn Land Survey", zone="hand")
        burst = self.add(engine, "Generic Turn Land Burst", zone="hand")
        lands = [
            self.add(engine, "Mountain", ref=f"turn-land-allowance-{slot}", zone="hand")
            for slot in range(6)
        ]
        self.assert_closed(session, survey)
        self.assert_closed(session, burst)
        program, = [
            program for program in engine.semantics.programs_for_oracle(survey.oracle_id)
            if TURN_LAND_PLAY_ALLOWANCE_CAPABILITY in program.capability_dependencies
        ]
        self.assertEqual(["grant_cast_permission", "draw"], [effect["op"] for effect in program.effects])
        self.assertEqual(1, program.effects[0][TURN_LAND_PLAY_ALLOWANCE_FIELD])
        scenario.prepare_checkpoint(self, session, mana={"G": 2, "C": 2})

        first = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{lands[0].ref}"})
        self.assertEqual((1, 1), land_play_accounting(engine, "A"))
        self.assertEqual((), land_play_permission_options(engine, "A"))

        hand_before = len(session.state.players["A"].zones["hand"])
        self.cast_for(session, "A", survey)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(hand_before, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(1, len(land_play_permission_options(engine, "A")))
        self.cast_for(session, "A", burst)
        self.assertIsNone(self.resolve(session))
        turn = session.state.turn_sequence
        self.assertEqual(4, additional_land_plays_this_turn(session.state.players["A"].stats, turn))
        self.assertEqual(0, additional_land_plays_this_turn(session.state.players["D"].stats, turn))
        self.assertEqual(4, len(land_play_permission_options(engine, "A")))

        command = {"action_id": f"play-land:{lands[1].ref}"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        for land in lands[1:5]:
            accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        self.assertEqual((1, 5), land_play_accounting(engine, "A"))
        self.assertIsNone(self.offer(session, "A", lands[-1], "play_land"))
        self.replay(session)

    def test_resolved_land_allowance_expires_at_cleanup(self):
        session = self.session(70208014)
        burst = self.add(session.engine, "Generic Turn Land Burst", zone="hand")
        scenario.prepare_checkpoint(self, session, burst, mana={"G": 1, "C": 1})
        self.cast_for(session, "A", burst)
        self.assertIsNone(self.resolve(session))
        turn = session.state.turn_sequence
        self.assertEqual(4, len(land_play_permission_options(session.engine, "A")))

        self.until(session, lambda game: game.state.turn_sequence > turn and game.state.pending_decision is not None)
        self.assertNotIn(TURN_LAND_PLAY_ALLOWANCE_STAT, session.state.players["A"].stats)
        self.assertEqual(1, len(land_play_permission_options(session.engine, session.state.active_player)))
        self.replay(session, load=True)

    def test_turn_land_allowance_rejects_malformed_and_unowned_grants(self):
        session = self.session(70208015)
        source = self.add(session.engine, "Generic Turn Land Survey", zone="hand")
        self.assert_closed(session, source)
        program, = [
            program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if TURN_LAND_PLAY_ALLOWANCE_CAPABILITY in program.capability_dependencies
        ]
        grant = program.effects[0]
        self.assertEqual(1, turn_land_plays_effect_amount(grant))
        for change in ({TURN_LAND_PLAY_ALLOWANCE_FIELD: True}, {TURN_LAND_PLAY_ALLOWANCE_FIELD: 4},
                       {TURN_LAND_PLAY_ALLOWANCE_FIELD: 0}, {"player": "B"}, {"schema_version": 2},
                       {"op": "draw"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                turn_land_plays_effect_amount({**grant, **change})
        remaining = tuple(value for value in program.capability_dependencies if value != TURN_LAND_PLAY_ALLOWANCE_CAPABILITY)
        omitted = replace(program, capability_dependencies=remaining,
                          capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + TURN_LAND_PLAY_ALLOWANCE_CAPABILITY, binding["blockers"])

    def test_omitting_turn_land_allowance_leaves_a_material_residual(self):
        card = self.db.lookup("Generic Turn Land Survey")
        settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **settings).status)
        with patch("quorune.compiler.temporary_player_rule_templates._temporary_land_play_allowance_template", return_value=None):
            changed = replace(card, oracle_id="turn-land-play-allowance-omission")
            self.assertTrue(compile_oracle_card(changed, **settings).material_residuals)

    def test_borne_upon_a_wind_reuses_flashback_without_granting_zone_access(self):
        session = self.session(70208007)
        engine = session.engine
        source = self.add(engine, "Borne Upon a Wind", zone="hand")
        flashback = self.add(engine, "Call of the Herd", zone="graveyard")
        ordinary = self.add(engine, "Divination", zone="graveyard")
        scenario.prepare_checkpoint(self, session, source, flashback, active="B", mana={"U": 2, "G": 1, "C": 8})
        self.assertIsNone(self.offer(session, "A", flashback, "cast"))
        self.cast_for(session, "A", source, reserve={"G": 1, "U": 1})
        self.assertIsNone(self.resolve(session))
        self.assertIsNone(self.offer(session, "A", ordinary, "cast"))
        self.cast_for(session, "A", flashback)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[flashback.object_id].zone)
        token, = [card for card in session.state.cards.values()
                  if card.zone == "battlefield" and card.controller == "A" and card.object_kind == "token"]
        self.assertIn("elephant", engine._type_parts(engine._effective_card_data(token)["type_line"])[1])
        self.assertEqual((3, 3), tuple(engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")))
        self.replay(session)
