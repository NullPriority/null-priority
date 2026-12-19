"""Focused Rules B15-w7 audit tests for CR 703 Turn-Based Actions.

Covers the 7 currently blocked IDs in ``rules/conformance-reviews/cr-703-turn-based-actions.json``:
- ``703.1``, ``703.2``, ``703.3`` (umbrella TBA invariants verified on implemented subsets)
- ``703.4h`` (single-defender multiplayer variant fails closed; Commander has all opponents)
- ``703.4i`` (declare attackers fail-closed/rollback boundary & post-declaration trigger timing)
- ``703.4j`` (declare blockers fail-closed/rollback boundary)
- ``703.4p`` (cleanup damage/EOT expiry timing, SBA/trigger deferral, 4-player replay)

None of the 7 blocked rules are promoted here because ``703.4h``, ``703.4i``, ``703.4j``,
and ``703.4p`` have real unimplemented engine blockers mirroring CR 507.1, 508.1, 509.1,
and 514.2 respectively.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from common import add_fixture_permanent, keep_all, load_assets, make_session
from quorune import CommanderEngine, GameConfig
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.semantics import SemanticProgram


class RulesB15w7TurnBasedActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def _session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _assert_replay_ok(self, session, label: str, *, min_commands: int = 1):
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertGreaterEqual(replay["commands"], min_commands)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_703_1_2_3_untap_and_draw_tbas_are_stackless_automatic_and_precede_priority(self):
        """CR 703.1/703.2/703.3 — Implemented TBAs do not use the stack, cannot be controlled
        by players, and complete before SBAs, triggers, and priority."""
        session = self._session(703101, players=4)
        engine = session.engine
        state = engine.state

        perm = add_fixture_permanent(
            engine, self.db, seat="A", name="Grizzly Bears", ref="b15w7-tba-bear"
        )
        perm.tapped = True
        engine.semantics.put(
            SemanticProgram(
                key=f"{perm.oracle_id}:test:b15w7-upkeep-trigger",
                label="B15w7 upkeep trigger",
                oracle_id=perm.oracle_id,
                ability_id="test:b15w7-upkeep-trigger",
                active_zone="battlefield",
                event="step.begin",
                event_condition={
                    "all": [
                        {"field": "phase", "op": "eq", "value": "beginning"},
                        {"field": "step", "op": "eq", "value": "upkeep"},
                    ]
                },
                effects=[],
            )
        )

        before_event = state.event_sequence
        state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        engine._enter_step()

        # Untap TBA happened automatically without priority or stack usage.
        self.assertFalse(perm.tapped)
        self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))
        self.assertEqual("A", state.priority_player)
        self.assertEqual(["B15w7 upkeep trigger"], [item.label for item in state.stack])

        new_events = [e for e in state.events if e.event_id > before_event]
        self.assertFalse(
            any(e.code == "priority.grant" and e.details.get("step") == "untap" for e in new_events)
        )

        # Draw step TBA: turn draw is stackless and precedes active priority.
        hand_before = len(state.players["A"].zones["hand"])
        state.stack.clear()
        state.phase_index = TURN_STEPS.index(("beginning", "draw"))
        engine._enter_step()

        self.assertEqual(hand_before + 1, len(state.players["A"].zones["hand"]))
        self.assertEqual([], list(state.stack))
        self.assertEqual("A", state.priority_player)

    def test_703_4h_single_defender_variant_fails_closed_while_commander_sets_all_opponents(self):
        """CR 703.4h — Single-defender multiplayer variants remain unsupported and fail closed."""
        with self.assertRaisesRegex(ValueError, "Unsupported Commander format profile"):
            CommanderEngine.create(
                self.db,
                {"A": self.mishra, "B": self.zimone, "C": self.mishra},
                first_player="A",
                config=GameConfig(profile="attack_left"),
            )

        session = self._session(703408, players=4)
        engine = session.engine
        engine.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        engine._enter_step()
        engine.pump()

        self.assertEqual(["B", "C", "D"], engine.state.combat.defending_players)
        self.assertEqual("A", engine.state.priority_player)

    def test_703_4i_attack_declaration_invalid_target_fails_closed_without_partial_state(self):
        """CR 703.4i — Invalid attacker declaration rolls back without leaving partial combat state."""
        session = self._session(703409, players=2)
        engine = session.engine
        state = engine.state

        bear_ref = engine.create_token(
            "A",
            name="Grizzly Bears",
            characteristics={
                "type_line": "Token Creature — Bear",
                "power": "2",
                "toughness": "2",
            },
            temporary_keywords=("Haste",),
        )[0]
        bear = engine._resolve_object("A", bear_ref, zones={"battlefield"})
        bear.tapped = False

        state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine._enter_step()
        self.assertEqual("combat.attackers", state.pending_decision.kind)

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        before_hash = authoritative_state_hash(session.state)
        # Attempt to attack self (invalid defending player).
        result = session.act(
            "pilot:A",
            {"a": "attack", "atk": {bear.ref: "A"}},
        )
        self.assertFalse(result.ok)
        restored = session.state
        self.assertEqual(before_hash, authoritative_state_hash(restored))
        self.assertFalse(restored.cards[bear.object_id].tapped)
        self.assertFalse(restored.combat.attackers_declared)
        self.assertEqual({}, dict(restored.combat.attackers))
        self.assertEqual("combat.attackers", restored.pending_decision.kind)

    def test_703_4j_blocker_declaration_invalid_assignment_fails_closed(self):
        """CR 703.4j — Invalid blocker declaration fails closed without corrupting combat state."""
        session = self._session(703410, players=2)
        engine = session.engine
        state = engine.state

        attacker_ref = engine.create_token(
            "A",
            name="Grizzly Bears",
            characteristics={
                "type_line": "Token Creature — Bear",
                "power": "2",
                "toughness": "2",
            },
            temporary_keywords=("Haste",),
        )[0]
        blocker_ref = engine.create_token(
            "B",
            name="Grizzly Bears",
            characteristics={
                "type_line": "Token Creature — Bear",
                "power": "2",
                "toughness": "2",
            },
            temporary_keywords=("Haste",),
        )[0]
        attacker = engine._resolve_object("A", attacker_ref, zones={"battlefield"})
        blocker = engine._resolve_object("B", blocker_ref, zones={"battlefield"})
        self.assertIsNotNone(blocker)

        state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine._enter_step()
        self.assertEqual("combat.attackers", state.pending_decision.kind)

        res_atk = session.act("pilot:A", {"a": "attack", "atk": {attacker.ref: "B"}})
        self.assertTrue(res_atk.ok, res_atk.summary)
        for seat in ("A", "B"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)

        self.assertEqual(("combat", "declare_blockers"), (state.phase, state.step))
        self.assertEqual("combat.blockers", state.pending_decision.kind)

        before_hash = authoritative_state_hash(session.state)
        # Attempt to block with a nonexistent ref.
        res_blk = session.act(
            "pilot:B",
            {"a": "block", "blk": {"missing-blocker": attacker.ref}},
        )
        self.assertFalse(res_blk.ok)
        restored = session.state
        self.assertEqual(before_hash, authoritative_state_hash(restored))
        self.assertFalse(restored.combat.blockers_declared)
        self.assertEqual({}, dict(restored.combat.blockers))
        self.assertEqual("combat.blockers", restored.pending_decision.kind)

    def test_703_4p_cleanup_clears_damage_and_eot_effects_in_4p_and_replays(self):
        """CR 703.4p — Cleanup removes marked damage and represented until-end-of-turn effects
        before advancing to the next turn, with deterministic 4-player replay."""
        session = self._session(703416, players=4)
        engine = session.engine
        state = engine.state

        creature = add_fixture_permanent(
            engine, self.db, seat="A", name="Grizzly Bears", ref="b15w7-cleanup-bear"
        )
        creature.marked_damage = 1
        creature.annotations["until_end_of_turn"] = {"power": 2, "toughness": 2}
        state.players["A"].mana_pool["G"] = 2

        # Force a cleanup discard so we can capture a command checkpoint and replay.
        player_a = state.players["A"]
        player_a.max_hand_size = len(player_a.zones["hand"]) - 1

        state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()

        decision = state.pending_decision
        self.assertEqual("cleanup.discard", decision.kind)
        # Damage and EOT effects have not been cleared before the discard TBA resolves.
        self.assertEqual(1, creature.marked_damage)
        self.assertIn("until_end_of_turn", creature.annotations)

        choice = decision.payload_by_actor["A"]["hand"][0]["id"]
        session.initial_checkpoint = checkpoint_envelope(state)
        result = session.act("pilot:A", {"a": "discard", "cards": [choice]})
        self.assertTrue(result.ok, result.summary)

        self.assertEqual(0, creature.marked_damage)
        self.assertNotIn("until_end_of_turn", creature.annotations)
        self.assertEqual(0, state.players["A"].mana_pool.get("G", 0))
        self.assertEqual("B", state.active_player)
        self._assert_replay_ok(session, "b15w7-703-4p-4p-replay", min_commands=1)


if __name__ == "__main__":
    unittest.main()
