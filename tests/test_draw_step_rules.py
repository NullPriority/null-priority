from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path

from common import (
    keep_all,
    load_assets,
    make_session,
    pass_current,
    set_fixture_turn,
    find_fixture_card,
)
from quorune import CommanderSession, GameConfig
from quorune.engine import TURN_STEPS
from quorune.record import replay_record


class DrawStepRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_rules_by_players.clear()
        cls.db.close()

    def make_session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        return session

    @staticmethod
    def prepare_draw_step(
        session,
        *,
        active: str = "A",
        turn_sequence: int = 2,
    ) -> None:
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.active_player = active
        set_fixture_turn(engine, turn_sequence)
        engine.state.phase_index = TURN_STEPS.index(
            ("beginning", "draw")
        )

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    def test_contract_traces_every_cr_504_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root
                / "mechanics"
                / "contracts"
                / "draw-step.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(
            {"504", "504.1", "504.2"},
            set(contract["rule_references"]),
        )

    def test_turn_draw_is_stackless_and_precedes_active_priority(self):
        session = self.make_session(50401, players=2)
        engine = session.engine
        self.prepare_draw_step(session)
        player = engine.state.players["A"]
        top_object_id = player.zones["library"][-1]
        hand_before = len(player.zones["hand"])
        event_before = engine.state.event_sequence

        engine._enter_step()

        self.assertEqual(hand_before + 1, len(player.zones["hand"]))
        self.assertEqual("hand", engine.state.cards[top_object_id].zone)
        self.assertFalse(engine.state.stack)
        self.assertEqual("A", engine.state.priority_player)
        self.assertEqual(
            "turn-based draw",
            player.draw_history[-1]["reason"],
        )
        events = [
            event.code
            for event in engine.state.events
            if event.event_id > event_before
        ]
        self.assertIn("card.draw", events)
        self.assertNotIn("stack.cast", events)
        self.assertNotIn("stack.trigger", events)

    def test_draw_step_triggers_wait_until_after_the_turn_draw(self):
        session = self.make_session(50402, players=4)
        engine = session.engine
        sylvan = self.card(engine, "B", "Sylvan Library")
        engine.move_card(
            sylvan.object_id,
            "battlefield",
            controller="B",
            log=False,
            semantic_events=False,
        )
        self.prepare_draw_step(session, active="B")
        hand_before = len(engine.state.players["B"].zones["hand"])
        engine.schedule_delayed_trigger(
            controller="B",
            label="CR 504 delayed draw-step trigger",
            event_kind="step.begin",
            condition={
                "phase": "beginning",
                "step": "draw",
                "player": "B",
            },
            stack_template={
                "label": "CR 504 delayed draw-step trigger",
                "context": {"test": "CR 504.2"},
            },
        )
        event_before = engine.state.event_sequence

        engine._enter_step()

        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["B"].zones["hand"]),
        )
        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        self.assertEqual(["B"], engine.state.pending_decision.actors)
        self.assertIsNone(engine.state.priority_player)
        trigger_refs = [
            item["id"]
            for item in engine.state.pending_decision.payload_by_actor[
                "B"
            ]["triggers"]
        ]
        events = [
            event.code
            for event in engine.state.events
            if event.event_id > event_before
        ]
        self.assertIn("card.draw", events)
        self.assertNotIn("stack.trigger", events)

        result = scenario.accepted_action(self, session.act,
            "pilot:B",
            {
                "action_id": "order",
                "triggers": trigger_refs,
                "reason": "Order the permanent and delayed triggers.",
            },
        )
        sylvan_trigger, = (program for program in engine.semantics.programs_for_oracle(sylvan.oracle_id)
                            if program.event == "step.begin")
        self.assertEqual(
            {sylvan_trigger.label, "CR 504 delayed draw-step trigger"},
            {item.label for item in engine.state.stack},
        )
        self.assertEqual("B", engine.state.priority_player)
        draw_event = next(
            event
            for event in engine.state.events
            if event.event_id > event_before
            and event.code == "card.draw"
        )
        trigger_events = [
            event
            for event in engine.state.events
            if event.event_id > event_before
            and event.code == "stack.trigger"
        ]
        self.assertEqual(2, len(trigger_events))
        self.assertTrue(
            all(
                draw_event.event_id < event.event_id
                for event in trigger_events
            )
        )

    def test_trusted_draw_replacement_finishes_before_priority(self):
        session = self.make_session(50403, players=2)
        engine = session.engine
        loam = self.card(engine, "B", "Life from the Loam")
        engine.move_card(
            loam.object_id,
            "graveyard",
            log=False,
            semantic_events=False,
        )
        self.prepare_draw_step(session, active="B")
        hand_before = len(engine.state.players["B"].zones["hand"])

        engine._enter_step()

        self.assertEqual(
            "draw.replacement",
            engine.state.pending_decision.kind,
        )
        self.assertEqual(["B"], engine.state.pending_decision.actors)
        self.assertEqual(
            hand_before,
            len(engine.state.players["B"].zones["hand"]),
        )
        self.assertIsNone(engine.state.priority_player)

        result = scenario.accepted_action(self, session.act,
            "pilot:B",
            {
                "action_id": "choose",
                "choice": "draw",
                "reason": "Take the ordinary turn-based draw.",
            },
        )
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["B"].zones["hand"]),
        )
        self.assertEqual("B", engine.state.priority_player)
        self.assertEqual("priority", engine.state.pending_decision.kind)

    def test_draw_replacement_choice_is_visible_only_to_affected_seat(self):
        session = self.make_session(504031, players=4)
        engine = session.engine
        loam = self.card(engine, "B", "Life from the Loam")
        engine.move_card(
            loam.object_id,
            "graveyard",
            log=False,
            semantic_events=False,
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None

        engine._begin_draw_sequence(
            "B",
            1,
            reason="private replacement fixture",
        )

        affected = session.packet("pilot:B", full=True)
        opponent = session.packet("pilot:A", full=True)
        self.assertEqual("draw.replacement", affected["decision"]["kind"])
        self.assertIn(
            f"Dredge 3 — {loam.ref}",
            [
                option["label"]
                for option in affected["decision"]["ctx"]["options"]
            ],
        )
        self.assertIsNone(opponent["decision"])
        self.assertNotIn("hand", opponent["state"]["players"]["B"])

    def test_empty_library_loss_is_checked_before_draw_step_priority(self):
        session = self.make_session(50404, players=4)
        engine = session.engine
        self.prepare_draw_step(session)
        for object_id in list(
            engine.state.players["A"].zones["library"]
        ):
            engine.move_card(
                object_id,
                "exile",
                log=False,
                semantic_events=False,
            )
        engine.schedule_delayed_trigger(
            controller="B",
            label="CR 504 post-draw loss ordering witness",
            event_kind="step.begin",
            condition={
                "phase": "beginning",
                "step": "draw",
                "player": "A",
            },
            stack_template={
                "label": "CR 504 post-draw loss ordering witness",
            },
        )
        event_before = engine.state.event_sequence

        engine._enter_step()

        self.assertFalse(engine.state.players["A"].in_game)
        self.assertTrue(engine.state.players["A"].attempted_empty_draw)
        self.assertEqual("B", engine.state.priority_player)
        self.assertEqual(
            ["CR 504 post-draw loss ordering witness"],
            [item.label for item in engine.state.stack],
        )
        events = [
            event
            for event in engine.state.events
            if event.event_id > event_before
            and event.code in {"player.eliminated", "stack.trigger"}
        ]
        self.assertEqual(
            ["player.eliminated", "stack.trigger"],
            [event.code for event in events],
        )

    def test_omitted_opening_step_does_not_spend_a_scheduled_skip(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.errors import GameRuleError
        from quorune.model import GameConfig
        from quorune import turn_skip_replacements as owner

        state = SimpleNamespace(config=GameConfig(), turn_sequence=1, turn_order=["B", "A"],
                                additional_beginning_phases=None, scheduled_turn_skips=["future"])
        host = SimpleNamespace(state=state)
        with patch.object(owner, "_plan", return_value=None) as plan, patch.object(
            owner, "current_step_is_skipped", return_value=False,
        ):
            self.assertTrue(owner.apply_step_skip_replacement(host, "B", "draw", ()))
            with self.assertRaisesRegex(GameRuleError, "No replacement choice"):
                owner.apply_step_skip_replacement(host, "B", "draw", (), selection="stale")
            plan.assert_not_called()
            self.assertEqual(["future"], state.scheduled_turn_skips)
            state.additional_beginning_phases = SimpleNamespace(active=True)
            self.assertFalse(owner.apply_step_skip_replacement(host, "B", "draw", ()))
            plan.assert_called_once_with(host, "B", "draw")
            state.config.opening_draw_step_version = True
            with self.assertRaisesRegex(GameRuleError, "version"):
                owner.apply_step_skip_replacement(host, "B", "draw", ())

    def test_omitted_duel_draw_has_no_step_event_trigger_or_priority(self):
        session = self.make_session(50407, players=2)
        engine = session.engine
        self.assertEqual(("beginning", "upkeep"), (session.state.phase, session.state.step))
        engine.schedule_delayed_trigger(
            controller="A", label="Opening step probe", event_kind="step.begin",
            condition={"phase": "beginning", "step": "draw", "player": "A"},
            stack_template={"label": "Opening step probe", "context": {"test": "opening"}},
        )
        before = session.state.event_sequence
        for _ in range(2):
            pass_current(session)
        self.assertEqual(("precombat_main", "main"), (session.state.phase, session.state.step))
        self.assertEqual("A", session.state.priority_player)
        self.assertEqual(7, len(session.state.players["A"].zones["hand"]))
        self.assertFalse(session.state.stack)
        self.assertFalse(session.state.pending_trigger_batches)
        for event in session.state.events:
            if event.event_id > before:
                self.assertNotIn(event.code, {"card.draw", "draw.skip", "stack.trigger"})
                self.assertNotEqual("draw", event.step)

    def opening_session(self, seats: str, first_player: str, config: GameConfig):
        decks = {s: self.zimone if i % 2 else self.mishra for i, s in enumerate(seats)}
        if len(seats) not in self.prepared_rules_by_players:
            self.prepared_rules_by_players[len(seats)] = CommanderSession.prepare_rules(
                self.db, decks, review_profile=config.review_profile,
            )
        return CommanderSession.create(
            self.db, decks, first_player=first_player, seed=config.seed, config=config,
            prepared_rules=self.prepared_rules_by_players[len(seats)],
        )

    def test_nondefault_starter_after_plain_keeps(self):
        for seats, order in (("AB", "BA"), ("ABCD", "CDAB")):
            with self.subTest(seats=seats), tempfile.TemporaryDirectory() as temp:
                config = GameConfig(
                    seed=311, auto_pass_empty_priority=False, realistic_mulligan_guard=False,
                )
                session = self.opening_session(seats, order[0], config)
                self.assertFalse(session.state.started)
                self.assertEqual(list(order), list(session.state.turn_order))
                keep_all(session)
                self.assertTrue(session.state.started)
                self.assertEqual(
                    (1, order[0]), (session.state.turn_sequence, session.state.active_player),
                )
                target = Path(temp) / "starter"
                session.save(target)
                replay = replay_record(target, self.db, verify=True)
                self.assertTrue(replay["ok"], replay)

    def test_false_override_still_draws_for_non_a_starter(self):
        for seats in ("ABC", "ABCD"):
            with self.subTest(seats=seats):
                config = GameConfig(
                    seed=15, profile="commander_multiplayer",
                    auto_pass_empty_priority=False, first_player_draws_on_turn_one=False,
                    opening_draw_step_version=1,
                )
                session = self.opening_session(seats, "C", config)
                keep_all(session)
                self.assertEqual("upkeep", session.state.step)
                before = {s: len(session.state.players[s].zones["hand"]) for s in seats}
                for _ in seats:
                    pass_current(session)
                state = session.state
                self.assertEqual(
                    (1, "beginning", "draw", "C"),
                    (state.turn_sequence, state.phase, state.step, state.priority_player),
                )
                for seat in seats:
                    self.assertEqual(
                        before[seat] + int(seat == "C"),
                        len(state.players[seat].zones["hand"]),
                    )
                self.assertFalse(any(e.code == "draw.skip" for e in state.events))

    def test_duel_opening_version_preserves_historical_replay_and_explicit_draw(self):
        from quorune.record import authoritative_state_hash

        config = GameConfig(seed=50408, auto_pass_empty_priority=False)
        legacy = config.to_dict()
        del legacy["opening_draw_step_version"]
        self.assertEqual(legacy, GameConfig.from_dict(legacy).to_dict())
        for invalid in (False, True, 0, 2, None, "1"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                GameConfig.from_dict({**legacy, "opening_draw_step_version": invalid})
        for setup, step, cards in (
            (GameConfig.from_dict(legacy), "draw", 7),
            (config, "main", 7),
            (GameConfig(seed=50409, auto_pass_empty_priority=False,
                        first_player_draws_on_turn_one=True), "draw", 8),
        ):
            with self.subTest(step=step, cards=cards), tempfile.TemporaryDirectory() as temp:
                session = self.opening_session("AB", "B", setup)
                keep_all(session)
                for _ in range(2):
                    pass_current(session)
                self.assertEqual(step, session.state.step)
                self.assertEqual("B", session.state.priority_player)
                self.assertEqual(cards, len(session.state.players["B"].zones["hand"]))
                path = Path(temp) / "duel"
                session.save(path)
                manifest = json.loads((path / "manifest.json").read_bytes())
                self.assertEqual(setup.opening_draw_step_version is not None,
                                 "opening_draw_step_version" in manifest["format"])
                replay = replay_record(path, self.db, verify=True)
                self.assertTrue(replay["ok"], replay)
                self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_first_turn_profile_modifier_and_exact_replay(self):
        duel = self.make_session(50405, players=2)
        duel_hand = len(duel.state.players["A"].zones["hand"])
        for _ in range(2):
            pass_current(duel)
        self.assertEqual(("precombat_main", "main"), (duel.state.phase, duel.state.step))
        self.assertEqual("A", duel.state.priority_player)
        self.assertEqual(duel_hand, len(duel.state.players["A"].zones["hand"]))

        multiplayer = self.make_session(50406, players=4)
        multiplayer_hand = len(
            multiplayer.state.players["A"].zones["hand"]
        )
        for _ in range(4):
            pass_current(multiplayer)
        self.assertEqual(
            ("beginning", "draw"),
            (multiplayer.state.phase, multiplayer.state.step),
        )
        self.assertEqual(
            multiplayer_hand + 1,
            len(multiplayer.state.players["A"].zones["hand"]),
        )

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "draw-step"
            multiplayer.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(len(multiplayer.commands), replay["commands"])


if __name__ == "__main__":
    unittest.main()
