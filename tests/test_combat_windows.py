"""Independent CR 506.8 boundary vectors, followed by four-seat command checks."""

import scenario_protocol_fixture as scenario
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_forced_block_status as controls
from quorune.activation_condition_model import activation_restriction_spec
from quorune.card_programs.runtime import fixed_public_state_condition_matches
from quorune.compiler.self_cast_restriction_nodes import self_cast_restriction_nodes
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from quorune.record import authoritative_state_hash
from quorune.rules.activation.conditions import _typed_condition_status
from quorune.rules.combat_window import combat_condition, record_first_combat_step
from quorune.turn_history import record_begun_combat_phase, reset_turn_history
from quorune.turn_history_model import TurnHistory
from quorune.unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION


class CombatWindowTests(unittest.TestCase):
    def setUp(self):
        self.state = SimpleNamespace(
            turn_order=list("ABCD"),
            players={seat: SimpleNamespace(life=40, in_game=True, zones={"hand": [], "graveyard": []})
                     for seat in "ABCD"},
            phase="precombat_main", step="main", active_player="A", turn_sequence=2,
            turn_history=TurnHistory(turn_sequence=2, combat_phase_history_version=1,
                                     combat_phases_begun=0, first_combat_progress="pending"),
            combat=SimpleNamespace(blockers_declared=False, attackers={}, blockers={}),
            unblocked_attacker_event_version=CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION,
        )
        self.host = SimpleNamespace(state=self.state, _public_object_query_result=lambda *args, **kw: None)

    def enter(self, step):
        self.state.phase, self.state.step = "combat", step
        if step == "beginning_combat":
            self.state.combat.blockers_declared = False
            record_begun_combat_phase(self.state)
        record_first_combat_step(self.state, step)

    def assert_window(self, suffix, expected, seat="A"):
        source = SimpleNamespace(controller=seat, object_id="source", counters={})
        with self.subTest(suffix=suffix, phase=self.state.phase, step=self.state.step, seat=seat):
            # Capture the compiled descriptor after its real handler validation.
            line = "Cast this spell only " + suffix + "."
            with patch("quorune.compiler.self_cast_restriction_nodes.runtime_handler_node",
                       side_effect=lambda **fields: fields["compiled"][1]):
                descriptor, = self_cast_restriction_nodes(
                    node_id="window", line=line, material_line=line, span=None, source_name="Witness",
                    capability_registry=None, capability_profile=None, residuals=[],
                )
            condition = FixedPublicStateConditionSpec.from_dict(descriptor["source_condition"])
            self.assertEqual(expected, fixed_public_state_condition_matches(
                self.state, source, condition, public_object_resolver=None,
                quantity_resolver=None, require_available=True,
            ))
            ability, = activation_restriction_spec(suffix).conditions
            self.assertEqual(condition, ability.public_state)
            self.assertEqual("payable" if expected else "unavailable",
                             _typed_condition_status(self.host, seat, ability, source)[0])

    def test_step_and_phase_boundaries(self):
        self.assert_window("before combat", True)
        self.assert_window("after the combat phase", False)
        self.enter("beginning_combat")
        self.assert_window("before the combat phase", False)
        self.assert_window("before blockers are declared", True)
        self.assert_window("after blockers are declared", False)
        self.enter("declare_attackers")
        self.enter("declare_blockers")
        self.assert_window("before blockers are declared", False)
        self.state.combat.blockers_declared = True
        self.assertEqual({}, self.state.combat.blockers)
        self.assert_window("after blockers are declared", True)
        self.assert_window("before the combat damage step", True)
        self.assert_window("after the combat damage step", False)
        self.enter("combat_damage")
        self.assert_window("before the combat damage step", False)
        self.assert_window("before the end of combat step", True)
        self.enter("end_combat")
        self.assert_window("after the combat damage step", True)
        self.assert_window("before the end of combat step", False)
        self.assert_window("after the end of combat step", False)
        self.state.phase, self.state.step = "postcombat_main", "main"
        self.assert_window("after the end of combat step", True)
        self.assert_window("after combat", True)

    def test_empty_attack_then_extra_combat(self):
        self.enter("beginning_combat")
        self.assert_window("before attackers are declared", True)
        self.enter("declare_attackers")
        self.assertEqual({}, self.state.combat.attackers)
        self.assert_window("before attackers are declared", False)
        self.assert_window("after attackers are declared", True)
        self.assert_window("before the combat damage step", True)
        self.assert_window("during combat before blockers are declared", True)
        self.enter("end_combat")
        self.assert_window("before the combat damage step", False)
        self.assert_window("after the combat damage step", False)
        self.assert_window("during combat after blockers are declared", False)
        self.assert_window("during your combat phase before blockers are declared", False)
        self.state.turn_history = TurnHistory.from_dict(self.state.turn_history.to_dict())
        self.enter("beginning_combat")
        self.assert_window("before attackers are declared", False)
        self.assert_window("after attackers are declared", True)
        self.assert_window("during combat before attackers are declared", True)
        self.assert_window("during your combat phase before blockers are declared", True)
        self.assert_window("during your combat phase before blockers are declared", False, "B")
        self.enter("declare_attackers")
        self.enter("declare_blockers")
        self.state.combat.blockers_declared = True
        self.assert_window("after blockers are declared", False)
        self.assert_window("during combat after blockers are declared", True)

    def test_first_full_combat_remains_authoritative_through_empty_second(self):
        for step in ("beginning_combat", "declare_attackers", "declare_blockers"):
            self.enter(step)
        self.state.combat.blockers_declared = True
        self.enter("combat_damage")
        self.enter("end_combat")
        self.state.turn_history = TurnHistory.from_dict(self.state.turn_history.to_dict())
        self.enter("beginning_combat")
        self.assert_window("after blockers are declared", True)
        self.assert_window("during combat after blockers are declared", False)
        self.assert_window("before the combat damage step", False)
        self.assert_window("during combat before the combat damage step", True)
        self.enter("declare_attackers")
        self.enter("end_combat")
        self.assert_window("after the combat damage step", True)
        self.assert_window("during combat after the combat damage step", False)

    def test_skipped_phase_and_reset(self):
        self.assert_window("before the combat damage step", True)
        record_first_combat_step(self.state, "skipped")
        self.state.phase, self.state.step = "postcombat_main", "main"
        self.assert_window("before the combat damage step", False)
        self.assert_window("after combat", False)
        self.enter("beginning_combat")
        self.assert_window("before attackers are declared", False)
        self.assert_window("during combat before attackers are declared", True)
        self.state.turn_history = reset_turn_history(self.state.turn_history, 3)
        self.state.phase, self.state.step = "precombat_main", "main"
        self.assert_window("before attackers are declared", False)
        self.state.turn_sequence = 3
        self.assert_window("before attackers are declared", True)

    def test_legacy_wire_and_closed_forms(self):
        history = TurnHistory(turn_sequence=2).to_dict()
        self.assertNotIn("first_combat_progress", TurnHistory.from_dict(history).to_dict())
        counted = TurnHistory(turn_sequence=2, combat_phase_history_version=1, combat_phases_begun=0)
        self.state.turn_history = TurnHistory.from_dict(counted.to_dict())
        self.enter("beginning_combat")
        self.assert_window("before attackers are declared", True)
        self.assertNotIn("first_combat_progress", self.state.turn_history.to_dict())
        self.state.turn_history.first_combat_progress = "beginning_combat"
        for value in (None, True, "combat_ended"):
            with self.assertRaises(ValueError):
                TurnHistory.from_dict(dict(self.state.turn_history.to_dict(), first_combat_progress=value))
        for suffix in ("after blockers are declared twice", "before a blocker", "after any combat"):
            self.assertIsNone(combat_condition(suffix))


class CombatWindowCommandTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(controls.ForcedBlockStatusTests.setUpClass.__func__)
    _actions = controls.ForcedBlockStatusTests._actions
    _mana_lands = controls.ForcedBlockStatusTests._mana_lands

    def test_skipped_blockers_reject_cast_and_replay(self):
        game = self.session(506801)
        attacker = self.add(game.engine, "Triton Shorestalker")
        attacker.acquired_control_turn_count = -1
        curtain = self.add(game.engine, controls.CURTAIN, seat="B", zone="hand")
        self._mana_lands(game, "B", "Generic Bound Plains", 2)
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [])
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual("end_empty", game.state.turn_history.first_combat_progress)
        action = "cast:" + curtain.ref
        self.assertNotIn(action, [row["id"] for row in self._actions(game, "B")])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for seat in "ACD":
            self.assertNotIn(curtain.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        replayed = self.replay(game, load=True)
        self.assertEqual("end_empty", replayed.state.turn_history.first_combat_progress)
        self.assertEqual(before, authoritative_state_hash(replayed.state))

    def test_stale_blockers_step_cast_with_still_legal_target_rolls_back(self):
        game = self.session(506802)
        game.state.config.trace_level = "debug"
        attacker = self.add(game.engine, "Triton Shorestalker")
        attacker.acquired_control_turn_count = -1
        beauty = self.add(game.engine, controls.DAZZLING, seat="C", zone="hand")
        curtain = self.add(game.engine, controls.CURTAIN, seat="C", zone="hand")
        self._mana_lands(game, "C", "Generic Bound Plains", 5)
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda s: s.state.step == "declare_blockers" and s.state.combat.blockers_declared)
        action = "cast:" + beauty.ref
        offered = {row["id"]: row for row in self._actions(game, "C")}
        self.assertEqual([attacker.ref], offered[action]["target_schema"]["legal_refs"])
        command = {"action_id": action, "targets": [attacker.ref], "pay": "auto"}
        self.until(game, lambda s: s.state.step == "combat_damage")
        current = {row["id"]: row for row in self._actions(game, "C")}
        self.assertNotIn(action, current)
        self.assertEqual([attacker.ref], current["cast:" + curtain.ref]["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        replayed = self.replay(game, load=True)
        self.assertEqual([e.to_dict() for e in game.state.events], [e.to_dict() for e in replayed.state.events])
        for seat in "ABCD":
            principal = "pilot:" + seat
            left, right = game.packet(principal, full=True), replayed.packet(principal, full=True)
            for packet in (left, right):
                if packet.get("decision") and "cap" in packet["decision"]:
                    self.assertTrue(packet["decision"].pop("cap"))
            self.assertEqual(left, right)
