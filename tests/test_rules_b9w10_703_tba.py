"""Focused Rules B9-w10 audit tests for CR 703 Turn-Based Actions.

Covers the 7 currently blocked entries in
``rules/conformance-reviews/cr-703-turn-based-actions.json``:
- ``703.1``, ``703.2``, ``703.3`` (umbrella TBA invariants on implemented subsets)
- ``703.4h`` (Commander all-opponents vs fixed VariantSpec attack directions vs
  unsupported single-defender choice profile)
- ``703.4i`` (legal declare attackers is stackless and taps non-vigilance attacker)
- ``703.4j`` (legal declare blockers is stackless and binds block relationships)
- ``703.4p`` (cleanup clears damage including phased-out permanents, EOT shields,
  EOT continuous effects, temporary keywords, player EOT stats, and re-enters
  cleanup after SBA priority exception in 4-player replay)

All 7 rules remain honestly unpromoted because ``703.4h``, ``703.4i``,
``703.4j``, and ``703.4p`` mirror blocked CR 507.1, 508.1, 509.1, and 514.2
engine gaps respectively.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from common import add_fixture_permanent, keep_all, load_assets, make_session
from quorune import CommanderEngine, GameConfig
from quorune.continuous_effect_model import ContinuousEffectDuration
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.continuous_effects import ContinuousOperation, Layer
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionMode,
)
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.team_combat import TeamCombat
from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.semantics import SemanticProgram


class RulesB9w10TurnBasedActionTests(unittest.TestCase):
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

    def test_b9w10_703_1_2_3_precombat_and_cleanup_tbas_are_stackless_and_ordered(self):
        """CR 703.1/703.2/703.3 — Implemented untap, draw, mana-empty, and cleanup TBAs
        execute automatically without using the stack before triggers and priority."""
        session = self._session(703910, players=4)
        engine = session.engine
        state = engine.state

        bear = add_fixture_permanent(
            engine, self.db, seat="A", name="Grizzly Bears", ref="b9w10-tba-bear"
        )
        bear.tapped = True
        engine.semantics.put(
            SemanticProgram(
                key=f"{bear.oracle_id}:test:b9w10-upkeep-trigger",
                label="B9w10 upkeep trigger",
                oracle_id=bear.oracle_id,
                ability_id="test:b9w10-upkeep-trigger",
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

        # Untap TBA: automatic, stackless, no priority granted in untap.
        before = state.event_sequence
        state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        engine._enter_step()
        self.assertFalse(bear.tapped)
        self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))
        self.assertEqual(["B9w10 upkeep trigger"], [item.label for item in state.stack])
        self.assertEqual("A", state.priority_player)
        new_events = [e for e in state.events if e.event_id > before]
        self.assertFalse(
            any(e.code == "priority.grant" and e.details.get("step") == "untap" for e in new_events)
        )

        # Mana emptying TBA at step end precedes the draw step TBA without using the stack.
        state.players["A"].mana_pool["U"] = 2
        state.stack.clear()
        engine.pump()
        hand_before = len(state.players["A"].zones["hand"])
        session.initial_checkpoint = checkpoint_envelope(state)
        for seat in ("A", "B", "C", "D"):
            res = session.act(f"pilot:{seat}", {"a": "pass"})
            self.assertTrue(res.ok, res.summary)

        self.assertEqual(("beginning", "draw"), (state.phase, state.step))
        self.assertEqual(0, state.players["A"].mana_pool.get("U", 0))
        self.assertEqual(hand_before + 1, len(state.players["A"].zones["hand"]))
        self.assertEqual([], list(state.stack))
        self.assertEqual("A", state.priority_player)
        self._assert_replay_ok(session, "b9w10-703-123-replay", min_commands=4)

    def test_b9w10_703_4h_commander_all_opponents_vs_variant_attack_directions(self):
        """CR 703.4h — Supported Commander assigns all active opponents; attack_left
        profile fails closed; fixed VariantSpec LEFT/RIGHT only narrows to neighbor."""
        with self.assertRaisesRegex(ValueError, "Unsupported Commander format profile"):
            CommanderEngine.create(
                self.db,
                {"A": self.mishra, "B": self.zimone, "C": self.mishra},
                first_player="A",
                config=GameConfig(profile="attack_left"),
            )

        session = self._session(703948, players=4)
        engine = session.engine
        engine.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        engine._enter_step()
        engine.pump()
        self.assertEqual(["B", "C", "D"], engine.state.combat.defending_players)
        self.assertEqual("priority", engine.state.pending_decision.kind)

        # Fixed directional multiplayer spec narrows to one adjacent seat (no interactive choice).
        seats = ("A", "B", "C", "D")
        left_spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats, attack=Attack.LEFT)
        right_spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats, attack=Attack.RIGHT)
        self.assertEqual(("B",), left_spec.turn_start(seats).attack_seats("A"))
        self.assertEqual(("D",), right_spec.turn_start(seats).attack_seats("A"))

        engine.state.config.multiplayer = left_spec
        sides = TeamCombat.read(engine, opening=True)
        self.assertEqual(("B",), sides.defending)

    def test_b9w10_703_4i_valid_attack_declaration_is_stackless_and_taps_attacker(self):
        """CR 703.4i — Legal attacker declaration does not use the stack, taps non-vigilance
        attackers, records combat assignments, grants active priority, and replays."""
        session = self._session(703949, players=2)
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
        attacker = engine._resolve_object("A", attacker_ref, zones={"battlefield"})
        self.assertFalse(attacker.tapped)

        state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine._enter_step()
        self.assertEqual("combat.attackers", state.pending_decision.kind)

        session.initial_checkpoint = checkpoint_envelope(state)
        res = session.act("pilot:A", {"a": "attack", "atk": {attacker.ref: "B"}})
        self.assertTrue(res.ok, res.summary)

        self.assertTrue(state.combat.attackers_declared)
        self.assertEqual({attacker.object_id: "B"}, dict(state.combat.attackers))
        self.assertEqual("B", state.cards[attacker.object_id].attacking)
        self.assertTrue(state.cards[attacker.object_id].tapped)
        self.assertEqual([], list(state.stack))
        self.assertEqual("A", state.priority_player)
        self._assert_replay_ok(session, "b9w10-703-4i-replay", min_commands=1)

    def test_b9w10_703_4j_valid_blocker_declaration_is_stackless_and_records_blocks(self):
        """CR 703.4j — Legal blocker declaration does not use the stack, records blocking
        relationships, grants active priority, and replays."""
        session = self._session(703950, players=2)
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

        state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine._enter_step()
        session.initial_checkpoint = checkpoint_envelope(state)
        self.assertTrue(session.act("pilot:A", {"a": "attack", "atk": {attacker.ref: "B"}}).ok)
        for seat in ("A", "B"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)

        self.assertEqual(("combat", "declare_blockers"), (state.phase, state.step))
        self.assertEqual("combat.blockers", state.pending_decision.kind)

        res_blk = session.act("pilot:B", {"a": "block", "blk": {blocker.ref: attacker.ref}})
        self.assertTrue(res_blk.ok, res_blk.summary)

        self.assertTrue(state.combat.blockers_declared)
        self.assertEqual([blocker.object_id], list(state.combat.blockers.get(attacker.object_id, [])))
        self.assertEqual(attacker.object_id, state.cards[blocker.object_id].blocking)
        self.assertEqual([], list(state.stack))
        self.assertEqual("A", state.priority_player)
        self._assert_replay_ok(session, "b9w10-703-4j-replay", min_commands=4)

    def test_b9w10_703_4p_cleanup_clears_damage_phased_out_and_eot_effects_with_exception_repeat(self):
        """CR 703.4p — Cleanup removes marked/deathtouch damage (including phased-out
        permanents), regeneration shields, temporary keywords, until-end-of-turn
        annotations/continuous effects/damage shields, player EOT flags, and mana; when
        expiry triggers an SBA, active receives priority and cleanup repeats."""
        session = self._session(703956, players=4)
        engine = session.engine
        state = engine.state

        phased_bear = add_fixture_permanent(
            engine, self.db, seat="A", name="Grizzly Bears", ref="b9w10-phased-bear"
        )
        eot_effect = create_resolution_continuous_effect(
            engine,
            targets=(phased_bear,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            source=ResolutionEffectSource(
                "direct:" + phased_bear.ref,
                phased_bear.object_id,
                phased_bear.logical_object_id,
                phased_bear.ref,
            ),
            operations=(ContinuousOperation("modify_power_toughness", (2, 2)),),
        )
        self.assertIsNotNone(eot_effect)
        # Apply the EOT continuous effect before phasing out, then verify cleanup
        # removes marked damage and expires EOT effects even while phased out.
        phased_bear.phased_out = True
        phased_bear.marked_damage = 1
        phased_bear.deathtouch_damage = True
        phased_bear.regeneration_shields = 1
        phased_bear.temporary_keywords.append("Haste")
        phased_bear.annotations["until_end_of_turn"] = {"power": 2, "toughness": 2}

        fragile_ref = engine.create_token(
            "A",
            name="Fragile Token",
            characteristics={
                "type_line": "Token Creature — Construct",
                "power": "1",
                "toughness": "0",
            },
        )[0]
        fragile = engine._resolve_object("A", fragile_ref, zones={"battlefield"})
        fragile.annotations["until_end_of_turn"] = {"toughness": 1}
        state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="b9w10-shield",
                source_id="b9w10-shield-src",
                controller="A",
                subject=DamageSubject(ref="A", kind="player", controller="A"),
                mode=PreventionMode.AMOUNT,
                remaining=3,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=state.turn_sequence,
            )
        )
        state.players["A"].stats["spells_cant_be_countered_until_end"] = True
        state.players["A"].stats["hexproof_from_colors_until_end"] = ["R"]
        state.players["A"].mana_pool["G"] = 2

        player_a = state.players["A"]
        player_a.max_hand_size = len(player_a.zones["hand"]) - 1
        turn = state.turn_sequence

        state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()
        decision = state.pending_decision
        self.assertEqual("cleanup.discard", decision.kind)
        # Damage and EOT effects are still intact before discard finishes.
        self.assertEqual(1, phased_bear.marked_damage)
        self.assertTrue(phased_bear.deathtouch_damage)
        self.assertEqual(1, len(state.damage_prevention_shields))

        choice = decision.payload_by_actor["A"]["hand"][0]["id"]
        session.initial_checkpoint = checkpoint_envelope(state)
        res = session.act("pilot:A", {"a": "discard", "cards": [choice]})
        self.assertTrue(res.ok, res.summary)

        # All represented cleanup expirations ran before SBA check.
        self.assertEqual(0, phased_bear.marked_damage)
        self.assertFalse(phased_bear.deathtouch_damage)
        self.assertEqual(0, phased_bear.regeneration_shields)
        self.assertEqual([], list(phased_bear.temporary_keywords))
        self.assertNotIn("until_end_of_turn", phased_bear.annotations)
        self.assertNotIn("b9w10-shield", [s.shield_id for s in state.damage_prevention_shields])
        self.assertNotIn(eot_effect.effect_id, [e.effect_id for e in (state.continuous_effects or ())])
        self.assertNotIn("spells_cant_be_countered_until_end", state.players["A"].stats)
        self.assertNotIn("hexproof_from_colors_until_end", state.players["A"].stats)
        self.assertEqual(0, state.players["A"].mana_pool.get("G", 0))

        # Expiring fragile token's +0/+1 triggered a toughness-0 SBA -> graveyard then
        # token ceases to exist ("outside") -> CR 514.3a priority.
        self.assertEqual("outside", state.cards[fragile.object_id].zone)
        self.assertEqual(("ending", "cleanup"), (state.phase, state.step))
        self.assertEqual("A", state.active_player)
        self.assertEqual("A", state.priority_player)

        # Pass around to trigger the second cleanup step and advance to B's turn.
        for seat in ("A", "B", "C", "D"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)
        self.assertEqual("B", state.active_player)
        self.assertEqual(turn + 1, state.turn_sequence)
        self.assertEqual(
            2,
            sum(
                e.code == "turn.cleanup" and e.turn_sequence == turn
                for e in state.events
            ),
        )
        self._assert_replay_ok(session, "b9w10-703-4p-replay", min_commands=5)


if __name__ == "__main__":
    unittest.main()
