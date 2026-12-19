from __future__ import annotations

import json
import tempfile
import unittest
from itertools import groupby
from pathlib import Path

from common import keep_all, load_assets, make_session
from quorune.engine import GameRuleError, TURN_STEPS
from quorune.model import TurnEntry
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)


class TurnStructureRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def make_session(self, seed: int, *, players: int = 4):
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
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def enter_precombat_main(session, *, issue_task: bool) -> None:
        engine = session.engine
        engine.state.phase_index = TURN_STEPS.index(
            ("precombat_main", "main")
        )
        engine._enter_step()
        if issue_task:
            engine.pump()

    def test_contract_traces_every_cr_500_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root
                / "mechanics"
                / "contracts"
                / "turn-structure.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            {
                "500",
                "500.1",
                "500.2",
                "500.3",
                "500.4",
                "500.5",
                "500.5a",
                "500.5b",
                "500.6",
                "500.7",
                "500.8",
                "500.9",
                "500.10",
                "500.10a",
                "500.11",
                "500.12",
            },
            set(contract["rule_references"]),
        )

    def test_ordinary_turn_table_has_all_five_phases_in_order(self):
        self.assertEqual(
            [
                "beginning",
                "precombat_main",
                "combat",
                "postcombat_main",
                "ending",
            ],
            [
                phase
                for phase, _ in groupby(
                    phase for phase, _step in TURN_STEPS
                )
            ],
        )

    def test_empty_stack_window_requires_every_player_to_pass_and_replays(
        self,
    ):
        session = self.make_session(50002, players=4)
        engine = session.engine
        self.enter_precombat_main(session, issue_task=True)
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        for seat in ("A", "B", "C"):
            result = session.act(
                f"pilot:{seat}",
                {
                    "a": "pass",
                    "reason": "Pass the current empty-stack priority window.",
                },
            )
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(
                ("precombat_main", "main"),
                (engine.state.phase, engine.state.step),
            )

        final = session.act(
            "pilot:D",
            {
                "a": "pass",
                "reason": "Complete the empty-stack priority round.",
            },
        )
        self.assertTrue(final.ok, final.summary)
        self.assertEqual(
            ("combat", "beginning_combat"),
            (engine.state.phase, engine.state.step),
        )
        self.assertEqual("A", engine.state.priority_player)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "turn-priority"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(4, replay["commands"])

    def _boundary_boost(self, engine, duration):
        from common import add_fixture_permanent
        from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
        from quorune.continuous_effects import ContinuousOperation, Layer

        card = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="bear-boundary")
        effect = create_resolution_continuous_effect(
            engine, targets=(card,), layer=Layer.POWER_TOUGHNESS, sublayer="7c", duration=duration,
            source=ResolutionEffectSource("direct:" + card.ref, card.object_id, card.logical_object_id, card.ref),
            operations=(ContinuousOperation("modify_power_toughness", (2, 2)),),
        )
        self.assertIsNotNone(effect)
        self.assertEqual(4, int(engine._effective_card_data(card)["power"]))
        return card

    def test_end_combat_expires_after_priority_before_retention_and_replays(self):
        from unittest.mock import patch
        from quorune import engine as runtime
        from quorune.continuous_effect_model import ContinuousEffectDuration
        from quorune.rules.step_mana_retention import current_mana_retention

        session = self.make_session(51102)
        engine = session.engine
        state = engine.state
        bear = self._boundary_boost(engine, ContinuousEffectDuration.UNTIL_END_OF_COMBAT)
        state.phase_index = TURN_STEPS.index(("combat", "end_combat"))
        observed = []
        collect = runtime.collect_trigger_items

        def triggers(host, event, context, **kwargs):
            if event == "step.begin" and context.get("step") == "end_combat":
                observed.append(int(host._effective_card_data(bear)["power"]))
            return collect(host, event, context, **kwargs)

        with patch.object(runtime, "collect_trigger_items", triggers):
            engine._enter_step()
        self.assertEqual([4], observed)
        state.players["B"].mana_pool["U"] = 1
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)
        from quorune.projection import StateProjector
        projector = StateProjector(self.db, state)
        self.assertIsNotNone(projector._decision("pilot:A"))
        self.assertIsNone(projector._decision("pilot:D"))
        before = authoritative_state_hash(state)
        self.assertFalse(session.act("pilot:D", {"a": "pass"}).ok)
        self.assertEqual(before, authoritative_state_hash(state))
        for seat in "ABC":
            result = session.act(f"pilot:{seat}", {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("end_combat", state.step)
            self.assertEqual(4, int(engine._effective_card_data(bear)["power"]))

        def retention(host):
            observed.append(int(host._effective_card_data(bear)["power"]))
            return current_mana_retention(host)

        with patch("quorune.rules.step_mana_retention.current_mana_retention", retention):
            result = session.act("pilot:D", {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual([4, 2], observed)
        self.assertFalse(any(state.players["B"].mana_pool.values()))
        self.assertEqual(("postcombat_main", "main", "A"), (state.phase, state.step, state.priority_player))
        self.assertFalse(state.stack)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "combat-expiry"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(4, replay["commands"])

    def test_next_upkeep_boost_misses_current_upkeep_and_expires_before_triggers(self):
        from unittest.mock import patch
        from quorune import engine as runtime
        from quorune.continuous_effect_model import ContinuousEffectDuration
        from quorune import untap_step_coordination

        session = self.make_session(50004)
        engine = session.engine
        state = engine.state
        self.assertEqual("upkeep", state.step)
        bear = self._boundary_boost(engine, ContinuousEffectDuration.UNTIL_NEXT_UPKEEP)
        engine._advance_step()
        self.assertEqual("draw", state.step)
        self.assertEqual(4, int(engine._effective_card_data(bear)["power"]))
        observed = []
        collect = runtime.collect_trigger_items
        untap = untap_step_coordination.coordinate_untap_step

        def on_untap(host, **kwargs):
            observed.append(("untap", int(host._effective_card_data(bear)["power"])))
            return untap(host, **kwargs)

        def triggers(host, event, context, **kwargs):
            if event == "step.begin" and context.get("step") == "upkeep":
                observed.append(("upkeep", int(host._effective_card_data(bear)["power"])))
            return collect(host, event, context, **kwargs)

        state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        with patch.object(runtime, "collect_trigger_items", triggers), patch.object(
            untap_step_coordination, "coordinate_untap_step", on_untap,
        ):
            engine._enter_step()
        self.assertEqual([("untap", 4), ("upkeep", 2)], observed)


    def test_unspent_mana_empties_before_the_next_step_begins(self):
        session = self.make_session(50003, players=4)
        engine = session.engine
        self.enter_precombat_main(session, issue_task=False)
        engine.state.players["A"].mana_pool["G"] = 1
        engine.state.players["C"].mana_pool["U"] = 2
        before_event = engine.state.event_sequence

        for seat in ("A", "B", "C", "D"):
            engine._pass_priority(seat)

        self.assertEqual(
            ("combat", "beginning_combat"),
            (engine.state.phase, engine.state.step),
        )
        self.assertFalse(
            any(
                any(player.mana_pool.values())
                for player in engine.state.players.values()
            )
        )
        events = [
            event
            for event in engine.state.events
            if event.event_id > before_event
        ]
        mana_events = [
            event for event in events if event.code == "mana.empty"
        ]
        next_step = next(
            event
            for event in events
            if event.code == "step.begin"
            and event.phase == "combat"
            and event.step == "beginning_combat"
        )
        self.assertEqual({"A", "C"}, {event.actor for event in mana_events})
        self.assertTrue(
            all(event.event_id < next_step.event_id for event in mana_events)
        )
        self.assertTrue(
            all(
                event.phase == "precombat_main"
                and event.step == "main"
                for event in mana_events
            )
        )

    def test_serialized_extra_turns_skip_only_newest_matching_grant(self):
        from quorune.model import GameState
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec

        engine = self.make_session(500701).engine
        owner = engine.turn_steps
        original = owner.next_normal_player()
        order = tuple(engine.apnap_order())
        self.assertEqual(4, len(order))
        grants = [owner.schedule_extra_turn(seat, source="separate grants") for seat in order]
        last = owner.schedule_extra_turn(order[-1], source="latest")
        owner.schedule_skip(order[-1], TurnSkipSpec(TurnBoundary.TURN))
        restored = GameState.from_dict(json.loads(json.dumps(engine.state.to_dict())))
        self.assertEqual([last.turn_id, *(g.turn_id for g in reversed(grants))],
                         [entry.turn_id for entry in restored.extra_turns])
        self.assertEqual(engine.state.scheduled_turn_skips, restored.scheduled_turn_skips)
        sequence = engine.state.turn_sequence
        owner.begin_turn(owner.select_next_turn())
        self.assertEqual(grants[-1].turn_id, engine.state.current_turn.turn_id)
        self.assertEqual(sequence + 1, engine.state.turn_sequence)
        self.assertFalse(engine.state.scheduled_turn_skips)
        self.assertEqual([g.turn_id for g in reversed(grants[:-1])],
                         [owner.select_next_turn().turn_id for _ in grants[:-1]])
        normal = owner.select_next_turn()
        self.assertFalse(normal.extra)
        self.assertEqual(original, normal.player)

    def test_one_shot_phase_and_step_skips_emit_no_beginning(self):
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec

        for boundary, start, following in (
            (TurnBoundary.UPKEEP, ("beginning", "upkeep"), ("beginning", "draw")),
            (TurnBoundary.COMBAT, ("combat", "beginning_combat"), ("postcombat_main", "main")),
        ):
            with self.subTest(boundary=boundary):
                engine = self.make_session(5001109).engine
                state = engine.state
                engine.turn_steps.schedule_skip(state.active_player, TurnSkipSpec(boundary))
                for expected in (following, start):
                    before = state.event_sequence
                    state.phase_index = TURN_STEPS.index(start)
                    engine._enter_step()
                    starts = [(event.phase, event.step) for event in state.events
                              if event.event_id > before and event.code == "step.begin"]
                    self.assertEqual([expected], starts)
                    self.assertFalse(state.scheduled_turn_skips)

    def test_unimplemented_skip_schedule_is_rejected_without_mutation(
        self,
    ):
        session = self.make_session(50011, players=2)
        engine = session.engine
        entry = TurnEntry(
            turn_id="skip-test",
            player="B",
            extra=True,
            source="CR 500.11 regression",
            created_sequence=engine.state.turn_sequence,
            skip_steps=["draw"],
        )
        before_hash = authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(
            GameRuleError,
            "Skipped-step turn entries are not implemented",
        ):
            engine._begin_turn(entry)

        self.assertEqual(before_hash, authoritative_state_hash(engine.state))


if __name__ == "__main__":
    unittest.main()
