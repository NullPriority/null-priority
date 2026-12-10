"""Nightly-only loop contracts and execution timings for public test fixtures."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from time import perf_counter_ns
from typing import get_args
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from quorune import loop_shortcut as loops
from quorune.loop_replay_command import LOOP_RECORD_ACTION
from quorune.turn_priority_model import PriorityWindowHolds
from test_loop_shortcut import LoopShortcutTests


@dataclass(frozen=True, slots=True)
class Scenario:
    category: str
    pattern: str
    suite: str
    method: str

    @property
    def test_id(self):
        return f"{self.suite}.{self.method}"


_FIXTURES = "test_loop_shortcut.LoopShortcutTests"
_DECKS = "test_commander_deck_card_support.CommanderDeckCardTests"
_MANA = "test_source_counter_placement_activations.SourceCounterPlacementGameplayTests"
_CONSENT = "LoopIntervalAssurance"

SCENARIOS = (
    Scenario("resolved-damage", "_Pattern", _FIXTURES, "test_compiled_prefix_then_named_priority_window_replays"),
    Scenario("queued-damage", "_DeferredDamageCycle", _FIXTURES, "test_stacked_damage_repeats_preserve_pending_damage_their_targets_and_scry_choices"),
    Scenario("queued-damage-consent-boundary", "_DeferredDamageCycle", _CONSENT, "test_complete_prefix_and_native_return_stop"),
    Scenario("queued-damage-over-triggered-stack", "_DeferredDamageCycle", _CONSENT, "test_compact_prefix_keeps_an_existing_trigger"),
    Scenario("queued-damage-fixed-counter-return", "_DeferredDamageCycle", _CONSENT, "test_fixed_queue_matches_native_with_counter_replacement"),
    Scenario("prepared-interval-authority", "_DeferredDamageCycle", _CONSENT, "test_prepared_prefix_requires_matching_live_approval"),
    Scenario("queued-damage-legacy-ballot", "_DeferredDamageCycle", _CONSENT, "test_legacy_ballot_keeps_ordinary_holds"),
    Scenario("named-stop-before-first-return", "_DeferredDamageCycle", _CONSENT, "test_named_window_after_zero_complete_repeats"),
    Scenario("changed-boundary-rejects-approval", "_DeferredDamageCycle", _CONSENT, "test_changed_revision_has_no_authority"),
    Scenario("approval-quotes-only-witnessed-followup", "_DeferredDamageCycle", _CONSENT, "test_short_prefix_narrows_replayed_priority"),
    Scenario("unwitnessed-randomness", "_DeferredDamageCycle", _CONSENT, "test_randomness_leaves_the_approved_boundary_intact"),
    Scenario("mana-production", "_ManaCycle", _MANA, "test_compact_observed_mana_preserves_the_named_untap_hold"),
    Scenario("mana-ability-copy", "_ManaCycle", _DECKS, "test_paid_mana_copy_restores_an_auto_passed_window"),
    Scenario("token-production", "_TokenCycle", _FIXTURES, "test_token_compaction_combines_entry_damage_and_a_named_hold"),
    Scenario("sacrifice-token-replacement", "_SacrificeTokenCycle", _DECKS, "test_sacrifice_token_shortcut_replaces_the_automatically_paid_treasure"),
    Scenario("counter-token-production", "_CounterTokenCycle", _FIXTURES, "test_counter_token_compaction_matches_native_and_preserves_the_hold"),
    Scenario("counter-recharge", "_RechargeCycle", _DECKS, "test_counter_recharge_preserves_an_auto_passed_trigger_window"),
    Scenario("public-graveyard-recast", "_RecastCycle", _FIXTURES, "test_compact_public_recast_preserves_cast_count_and_the_named_response"),
    Scenario("bounce-recast", "_BounceCycle", _DECKS, "test_bounce_recast_reconstructs_both_cards_and_restores_the_second_return_window"),
    Scenario("blink-and-return", "_BlinkCycle", _FIXTURES, "test_blink_compaction_combines_mana_damage_and_a_named_hold"),
    Scenario("life-transfer", "_LifeCycle", _FIXTURES, "test_compact_life_loop_holds_after_three_repeats_at_a_three_player_table"),
    Scenario("linked-spell-recast", "_LinkedSpellCycle", _DECKS, "test_linked_spell_compacts_an_alternating_two_cast_mana_cycle"),
    Scenario("token-spell-copy", "_TokenSpellCopyCycle", _DECKS, "test_spell_copy_tokens_follow_the_current_trigger_source_through_a_named_hold"),
    Scenario("draw-private-knowledge", "_DrawCycle", _DECKS, "test_draw_damage_compacts_only_the_verified_prefix_before_a_new_hand_ability"),
    Scenario("mill-public-occurrence", "_MillCycle", _DECKS, "test_mill_shortcut_starts_at_optional_choice_after_all_seats_auto_pass"),
    Scenario("known-top-turn-advance", "_KnownTopTurnCycle", _DECKS, "test_untargeted_extra_turn_spell_preserves_the_named_response"),
    Scenario("extra-turn-copy", "_ExtraTurnCopyCycle", _DECKS, "test_extra_turn_copy_binds_the_mana_limit_and_restores_priority_before_the_next_turn_is_queued"),
    Scenario("extra-combat", "_CombatCycle", _DECKS, "test_extra_combat_shortcut_stops_at_commander_damage_limit"),
    Scenario("changed-result-stops", "_ManaCycle", _FIXTURES, "test_changed_repeat_restores_full_priority_before_stopping"),
)


class LoopIntervalAssurance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        LoopShortcutTests.setUpClass()
        cls.addClassCleanup(LoopShortcutTests.tearDownClass)

    def _offer(self, *, named_hold=True, approve=True, completed=4, lower_trigger=False):
        fixture = LoopShortcutTests("test_stacked_damage_repeats_preserve_pending_damage_their_targets_and_scry_choices")
        if lower_trigger:
            from quorune.model import StackItem

            original_checkpoint = fixture.checkpoint

            def checkpoint_with_trigger(game):
                state = game.state
                source = next(card for card in state.cards.values() if card.printed_name == "Mikaeus, the Unhallowed")
                program = next(program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                               if program.event == "damage.dealt")
                ref = game.engine._next_ref("S")
                state.stack.append(StackItem(
                    game.engine._stable_runtime_id("stack", ref), ref, "triggered_ability", "A",
                    "Earlier damage trigger", source_object_id=source.object_id, semantic_key=program.key,
                    visibility=["spectator", *state.active_seats()],
                ))
                original_checkpoint(game)

            fixture.checkpoint = checkpoint_with_trigger
        game, ballista, _outlet = fixture.demonstrated_deferred_damage_loop(queue_damage=True)
        shortcut = loops.LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 10, "approve_interval": True})
        self.assertTrue(proposal.public()["interval_consent"])
        for seat in proposal.opponents:
            vote = {**key, "pass_repeats": completed if seat == "B" else 10}
            if approve:
                vote["approve_interval"] = True
            if named_hold and seat == "B":
                vote["hold_step"] = "before-deferred-return"
            shortcut.respond(game, f"pilot:{seat}", vote)
        return fixture, game, ballista, shortcut, proposal

    def test_complete_prefix_and_native_return_stop(self):
        fixture, game, ballista, shortcut, proposal = self._offer()
        saved = {"B": PriorityWindowHolds((), True)}
        start = len(game.commands)
        lower = tuple(game.state.stack)
        shortcut.execute_approved(game, proposal, saved)
        self.assertEqual(4, proposal.completed_repeats, proposal.reason)
        self.assertEqual("before-deferred-return", proposal.reached_step)
        self.assertEqual(("B",), proposal.held)
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual("triggered_ability", game.state.stack[-1].kind)
        self.assertEqual(ballista.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual(lower, tuple(game.state.stack[:len(lower)]))
        self.assertEqual(29, game.commands[start]["payload"]["version"])
        self.assertLess(len(game.commands) - start, 10)
        self.assertTrue(saved["B"].preserve_empty)
        from jsonschema import Draft202012Validator

        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(game.commands[start])
        fixture.replay(game, load=True)

    def test_compact_prefix_keeps_an_existing_trigger(self):
        fixture, game, _source, shortcut, proposal = self._offer(named_hold=False, lower_trigger=True)
        lower = tuple(game.state.stack)
        self.assertEqual("triggered_ability", lower[0].kind)
        start = len(game.commands)
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual(4, proposal.completed_repeats, proposal.reason)
        self.assertEqual(1, len(game.commands) - start)
        self.assertEqual(29, game.commands[-1]["payload"]["version"])
        self.assertEqual(lower, tuple(game.state.stack[:len(lower)]))
        fixture.replay(game, load=True)

    def test_fixed_queue_matches_native_with_counter_replacement(self):
        from copy import deepcopy
        from dataclasses import replace
        from jsonschema import Draft202012Validator
        from quorune.loop_deferred_damage_record import submit_deferred_damage_record
        from quorune.loop_priority_witness import loop_certification_holds

        fixture = LoopShortcutTests("test_stacked_damage_repeats_preserve_pending_damage_their_targets_and_scry_choices")
        holds = {"A": PriorityWindowHolds((), True)}
        game, ballista, outlet = fixture.demonstrated_deferred_damage_loop(
            queue_damage=True, holds=holds, two_counters=True,
        )
        shortcut = loops.LoopShortcut()
        with loop_certification_holds(holds):
            offer = shortcut.view(game, "pilot:A")
            self.assertEqual((2, 3), (offer["queued_damage"], offer["deferred_abilities"]))
            key = {"id": offer["id"], "approve_interval": True}
            proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 6})
            for seat in proposal.opponents:
                shortcut.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 6})

        self.assertIsNotNone(proposal.pattern.prepared_witness)
        native = loops._detached_session(game)
        rejected = loops._detached_session(game)
        loops.LoopShortcut().execute(native, replace(proposal), {})
        lower = tuple(game.state.stack)
        start = len(game.commands)
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual(6, proposal.completed_repeats, proposal.reason)
        self.assertEqual(1, len(game.commands) - start)
        command = game.commands[-1]
        self.assertEqual(31, command["payload"]["version"])
        self.assertTrue(any(step["automatic_passes_after"] for step in command["payload"]["steps"]))
        self.assertEqual(lower, tuple(game.state.stack[:len(lower)]))
        self.assertEqual([ballista.object_id, ballista.object_id, outlet.object_id] * 6,
                         [item.source_object_id for item in game.state.stack[len(lower):]])
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.priority_epoch, game.state.priority_epoch)
        self.assertEqual(native.state.ref_counters, game.state.ref_counters)
        self.assertEqual(native.state.timestamp_sequence, game.state.timestamp_sequence)
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(command)
        tampered = deepcopy(command)
        implicit = next(step for step in tampered["payload"]["steps"] if step["automatic_passes_after"])
        implicit["automatic_passes_after"].clear()
        with self.assertRaisesRegex(ValueError, "rules scope"):
            submit_deferred_damage_record(rejected.engine, tampered, "pilot:A", {})
        fixture.replay(game, load=True)

    def test_prepared_prefix_requires_matching_live_approval(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune import loop_consent
        from quorune.loop_compact_preparation import CompactLoopPreparation, planned_interval
        from quorune.record_checkpoint import authoritative_state_hash

        fixture = LoopShortcutTests("test_stacked_damage_repeats_preserve_pending_damage_their_targets_and_scry_choices")
        game, _, _ = fixture.demonstrated_deferred_damage_loop(queue_damage=True)
        shortcut = loops.LoopShortcut()
        key = {"id": shortcut.view(game, "pilot:A")["id"], "approve_interval": True}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 6})
        detached = loops._detached_session(game)
        detached.commands = list(game.commands)
        detached.decisions = list(game.decisions)
        anchor = authoritative_state_hash(game.state)
        start = len(game.commands)
        prepared = CompactLoopPreparation.prepare(detached, planned_interval(proposal))
        self.assertIsNotNone(prepared)
        self.assertFalse(prepared.install(game, proposal))
        self.assertEqual(anchor, authoritative_state_hash(game.state))
        for seat in proposal.opponents:
            shortcut.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 6})
        changed_votes = {**proposal.responses, proposal.opponents[0]: 5}
        self.assertFalse(prepared.install(game, replace(proposal, responses=changed_votes)))
        self.assertFalse(prepared.install(game, replace(proposal, id="some-other-offer")))
        self.assertFalse(prepared.install(game, replace(proposal, interval_voters=set())))
        self.assertEqual(anchor, authoritative_state_hash(game.state))
        with patch.object(loop_consent, "execute_loop_prefix", side_effect=AssertionError("recomputed verified prefix")):
            shortcut.execute_approved(game, proposal, {}, compact_prepared=prepared)
        self.assertEqual(6, proposal.completed_repeats, proposal.reason)
        self.assertEqual(1, len(game.commands) - start)
        fixture.replay(game, load=True)

    def test_legacy_ballot_keeps_ordinary_holds(self):
        _fixture, game, _ballista, shortcut, proposal = self._offer(named_hold=False, approve=False)
        start = len(game.commands)
        shortcut.execute_approved(game, proposal, {"B": PriorityWindowHolds((), True)})
        self.assertEqual(4, proposal.completed_repeats, proposal.reason)
        self.assertTrue(all(row["action"] != LOOP_RECORD_ACTION for row in game.commands[start:]))
        self.assertGreater(len(game.commands) - start, 4)

    def test_named_window_after_zero_complete_repeats(self):
        fixture, game, ballista, shortcut, proposal = self._offer(completed=0)
        original_stack = tuple(game.state.stack)
        shortcut.execute_approved(game, proposal, {"B": PriorityWindowHolds((), True)})
        self.assertEqual(0, proposal.completed_repeats)
        self.assertEqual("before-deferred-return", proposal.reached_step)
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(original_stack, tuple(game.state.stack[:-3]))
        self.assertEqual(ballista.object_id, game.state.stack[-1].source_object_id)
        fixture.replay(game, load=True)

    def test_short_prefix_narrows_replayed_priority(self):
        from jsonschema import Draft202012Validator

        fixture, game, _ballista, shortcut, proposal = self._offer(named_hold=False, completed=2)
        start = len(game.commands)
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual(2, proposal.completed_repeats, proposal.reason)
        scopes = [entry.get("shortcut_priority", {}).get("v") for entry in game.commands[start:]]
        self.assertIn(13, scopes)
        validator = Draft202012Validator(json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes()))
        for entry in game.commands[start:]:
            validator.validate(entry)
        fixture.replay(game, load=True)

    def test_randomness_leaves_the_approved_boundary_intact(self):
        from unittest.mock import patch
        from quorune.record import authoritative_state_hash

        _fixture, game, _ballista, shortcut, proposal = self._offer(named_hold=False, completed=2)
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        submit = type(game).act

        def record_unwitnessed_randomness(session, *args, **kwargs):
            result = submit(session, *args, **kwargs)
            if session is game and result.ok:
                session.commands[-1]["rng"]["consumed"] = True
            return result

        with patch.object(type(game), "act", record_unwitnessed_randomness):
            shortcut.execute_approved(game, proposal, {})
        self.assertEqual(0, proposal.completed_repeats)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))
        self.assertIn("changed", proposal.reason)

    def test_changed_revision_has_no_authority(self):
        from quorune.record import authoritative_state_hash

        _fixture, game, _ballista, shortcut, proposal = self._offer()
        proposal.revision -= 1
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))
        self.assertEqual(0, proposal.completed_repeats)
        self.assertEqual("finished", proposal.stage)
        self.assertIn("changed", proposal.reason)


class TimingResult(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.active_case = test.id().removeprefix("__main__.")

    def stopTest(self, test):
        self.active_case = None
        super().stopTest(test)


def run_scenarios(scenarios):
    from inspect import unwrap

    observed = defaultdict(list)
    active = defaultdict(list)
    methods = {
        unwrap(loops.LoopShortcut.refresh).__code__: "offer",
        unwrap(loops.LoopShortcut.execute_approved).__code__: "approved-execution",
        unwrap(loops.LoopShortcut.execute).__code__: "native-execution",
    }
    runner = unittest.TextTestRunner(verbosity=2, resultclass=TimingResult)
    result = runner._makeResult()
    result.active_case = None

    def begin(code, _offset):
        if result.active_case is None:
            return
        frame = sys._getframe(1)
        owner = frame.f_locals["self"]
        session = frame.f_locals["session"]
        proposal = frame.f_locals.get("proposal")
        row = (result.active_case, perf_counter_ns(), owner, session, proposal, len(session.commands))
        active[code].append(row)

    def end(code, _offset, _returned):
        if not active[code]:
            return
        case, start, owner, session, proposal, commands = active[code].pop()
        elapsed = (perf_counter_ns() - start) / 1_000_000
        proposal = proposal if proposal is not None else owner.proposal
        if proposal is not None:
            observed[case].append({
                "phase": methods[code], "pattern": type(proposal.pattern).__name__,
                "elapsed_ms": round(elapsed, 3), "completed_repeats": proposal.completed_repeats,
                "commands": len(session.commands) - commands, "reached_window": proposal.reached_step,
            })

    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(
        scenario.test_id, module=sys.modules[__name__] if scenario.suite == _CONSENT else None,
    ) for scenario in scenarios)
    tool = 4
    events = sys.monitoring.events
    sys.monitoring.use_tool_id(tool, "nightly-loop-timing")
    sys.monitoring.register_callback(tool, events.PY_START, begin)
    sys.monitoring.register_callback(tool, events.PY_RETURN, end)
    runner._makeResult = lambda: result
    try:
        for code in methods:
            sys.monitoring.set_local_events(tool, code, events.PY_START | events.PY_RETURN)
        runner.run(suite)
    finally:
        for code in methods:
            sys.monitoring.set_local_events(tool, code, 0)
        sys.monitoring.free_tool_id(tool)

    rows = []
    for scenario in scenarios:
        samples = observed[scenario.test_id]
        matching = [sample for sample in samples if sample["pattern"] == scenario.pattern]
        rows.append({
            "category": scenario.category, "witness": scenario.test_id,
            "expected_pattern": scenario.pattern, "recognized": bool(matching),
            "measurements": matching,
        })
    return {"ok": result.wasSuccessful() and all(row["recognized"] for row in rows),
            "tests_run": result.testsRun, "categories": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[scenario.category for scenario in SCENARIOS], action="append")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    witnessed = {scenario.pattern for scenario in SCENARIOS}
    required = {pattern.__name__ for pattern in (*get_args(loops._ObservedCycle), loops._Pattern)}
    if witnessed != required:
        raise ValueError(f"Loop categories must cover the exact recognized families: {required ^ witnessed}")
    selected = [scenario for scenario in SCENARIOS if not args.case or scenario.category in args.case]
    report = run_scenarios(selected)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    for case in report["categories"]:
        timing = [value for value in case["measurements"] if value["phase"].endswith("-execution")]
        print(case["category"], "recognized" if case["recognized"] else "missing witness",
              [(sample["completed_repeats"], sample["commands"], sample["elapsed_ms"]) for sample in timing])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
