from __future__ import annotations

import asyncio
from dataclasses import replace
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import load_assets, make_session
from quorune import (
    CommandEnvelope,
    GameActorClosed,
    GameActorUnavailable,
    GameManager,
    GameService,
    PROTOCOL_VERSION,
)
from quorune.characteristic_read_frames import memoized_characteristic_read
from quorune.decision_bookmark_boundary import (
    DecisionBookmarkBoundary, DecisionBookmarkConflict, DecisionBookmarkDenied, DecisionBookmarkRequest,
)
from quorune.runtime import GameActor, GameLifecycleConflict, GameTurnBoundary
from quorune.turn_priority_model import PriorityWindowHolds, upcoming_turn_player
from quorune.turn_skip_model import ScheduledTurnSkip, TurnBoundary, TurnSkipSpec
from server.turn_clock import TurnClockConflict, TurnClockRegistry
from native_database_fixture import native_database_teardown


class TurnClockBoundaryTests(unittest.TestCase):
    def test_clock_counts_committed_turns_and_keeps_game_and_manual_pause_separate(self):
        now = 100
        registry = TurnClockRegistry(lambda: now)

        def boundary(revision, turn, *, status="active", committed=True):
            return GameTurnBoundary("game", revision, turn, "A", status, committed)

        registry.observe(boundary(0, 0, committed=False))
        armed = registry.change("game", 0, "active", "configure", 5)
        self.assertEqual("waiting", armed["status"])
        registry.observe(boundary(2, 1, committed=False))
        registry.observe(boundary(3, 1))
        self.assertEqual("waiting", registry.snapshot("game", 1, "active")["status"])

        registry.observe(boundary(4, 2))
        now += 1_250
        registry.observe(boundary(5, 2))
        self.assertEqual(3_750, registry.snapshot("game", 2, "active")["remaining_ms"])
        self.assertIsNone(registry.snapshot("game", 1, "active"))
        registry.change("game", 2, "active", "pause")
        now += 20_000
        registry.observe(boundary(5, 2, status="paused"))
        frozen = registry.change("game", 2, "paused", "resume")
        self.assertEqual(("paused", 3_750, False, True), (
            frozen["status"], frozen["remaining_ms"], frozen["manual_paused"], frozen["game_paused"],
        ))
        now += 800
        registry.observe(boundary(5, 2, committed=False, status="paused"))
        self.assertEqual(3_750, registry.snapshot("game", 2, "paused")["remaining_ms"])
        registry.observe(boundary(5, 2))
        now += 3_749
        self.assertEqual(1, registry.snapshot("game", 2, "active")["remaining_ms"])
        now += 1
        self.assertEqual("elapsed", registry.snapshot("game", 2, "active")["status"])
        extended = registry.change("game", 2, "active", "extend")
        self.assertEqual(("running", 30_000), (extended["status"], extended["remaining_ms"]))
        registry.observe(boundary(6, 3))
        fresh = registry.snapshot("game", 3, "active")
        self.assertEqual(("A", 5_000), (fresh["active_player"], fresh["remaining_ms"]))
        with self.assertRaises(TurnClockConflict):
            registry.change("game", 2, "active", "extend")
        registry.observe(boundary(7, 3, status="complete"))
        self.assertIsNone(registry.snapshot("game", 3, "complete"))


class PriorityWindowScheduleTests(unittest.TestCase):
    def test_before_my_turn_respects_extra_turns_skips_and_departed_seats(self):
        state = SimpleNamespace(
            phase="ending", step="end_step", turn_sequence=21, last_normal_turn_player="D",
            turn_order=("A", "B", "C", "D"),
            players={seat: SimpleNamespace(in_game=(seat != "A")) for seat in "ABCD"},
            scheduled_turn_skips=[ScheduledTurnSkip("skip-b", "B", TurnSkipSpec(TurnBoundary.TURN))],
            extra_turns=[],
        )
        hold = PriorityWindowHolds(("before_my_turn",), False)
        self.assertEqual("C", upcoming_turn_player(state))
        self.assertTrue(hold.matches(state, "C"))
        self.assertFalse(hold.matches(state, "B"))
        state.extra_turns = [
            SimpleNamespace(player="A", skip_steps=[]),
            SimpleNamespace(player="B", skip_steps=[]),
            SimpleNamespace(player="D", skip_steps=[]),
        ]
        self.assertEqual("D", upcoming_turn_player(state))
        self.assertTrue(hold.matches(state, "D"))
        self.assertEqual(1, state.scheduled_turn_skips[0].spec.count)
        state.step = "cleanup"
        self.assertFalse(hold.matches(state, "D"))


    def test_seat_steps_match_only_on_the_specified_active_turn(self):
        state = SimpleNamespace(phase="ending", step="end_step", turn_sequence=21, active_player="A")
        hold = PriorityWindowHolds(("draw",), False, seat_steps=(("B", ("end_step",)),))
        self.assertFalse(hold.matches(state, "C"))
        state.active_player = "B"
        self.assertTrue(hold.matches(state, "C"))
        state.active_player = "D"
        state.step = "draw"
        self.assertTrue(hold.matches(state, "C"))
        self.assertEqual(hold, PriorityWindowHolds.from_dict(hold.to_dict()))
        for scoped in [{"Z": ["end_step"]}, {"A": ["end_step", "end_step"]}, {"B": ["before_my_turn"]}]:
            with self.subTest(scoped=scoped), self.assertRaises(ValueError):
                PriorityWindowHolds.from_dict({"steps": [], "preserve_empty": False, "seat_steps": scoped})

    def test_each_phase_and_step_stop_selects_the_current_global_or_seat_scope(self):
        from quorune.turn_priority_model import PRIORITY_STOP_IDS

        boundaries = (
            ("upkeep", "beginning", "upkeep"), ("draw", "beginning", "draw"),
            ("precombat_main", "precombat_main", "main"), ("combat", "combat", "beginning_combat"),
            ("beginning_combat", "combat", "beginning_combat"), ("declare_attackers", "combat", "declare_attackers"),
            ("declare_blockers", "combat", "declare_blockers"), ("first_strike_damage", "combat", "combat_damage"),
            ("combat_damage", "combat", "combat_damage"), ("end_combat", "combat", "end_combat"),
            ("postcombat_main", "postcombat_main", "main"), ("end_step", "ending", "end_step"),
            ("cleanup", "ending", "cleanup"),
        )
        self.assertEqual(set(PRIORITY_STOP_IDS) - {"before_my_turn"}, {stop for stop, _, _ in boundaries})
        other_window = SimpleNamespace(phase="beginning", step="untap", active_player="A")
        for stop, phase, step in boundaries:
            global_hold = PriorityWindowHolds((stop,), False)
            self.assertFalse(global_hold.matches(other_window, "A"))
            for active in "ABCD":
                pending = SimpleNamespace(
                    phase=phase, step=step, active_player=active,
                    combat=SimpleNamespace(first_strike_step=stop == "first_strike_damage", damage_step_index=0),
                )
                self.assertTrue(global_hold.matches(pending, "A"))
                for configured in "ABCD":
                    with self.subTest(stop=stop, active=active, configured=configured):
                        scoped = PriorityWindowHolds((), False, seat_steps=((configured, (stop,)),))
                        self.assertEqual(active == configured, scoped.matches(pending, "A"))

    def test_pass_turn_retains_first_priority_on_the_next_personal_turn(self):
        state = SimpleNamespace(phase="beginning", step="upkeep", turn_sequence=21, active_player="B")
        settings = PriorityWindowHolds((), False, resume_turn_after=21)
        self.assertFalse(settings.matches(state, "A"))
        state.turn_sequence = 22
        self.assertFalse(settings.matches(state, "A"))
        state.active_player = "A"
        self.assertTrue(settings.matches(state, "A"))
        self.assertEqual(settings, PriorityWindowHolds.from_dict(settings.to_dict()))
        with self.assertRaises(ValueError):
            PriorityWindowHolds.from_dict({"steps": [], "preserve_empty": False, "resume_turn_after": True})


    def test_pass_turn_waives_only_identical_optional_activations_on_an_empty_stack(self):
        from quorune.turn_priority_owner import passed_activation_digests, pass_turn_covered_activations

        goldberry = {"action": "activate", "id": "activate:C5:move-counter",
                     "form": {"v": 1, "fields": [{"name": "target", "legal_refs": ["C10"]}]}}
        waived = passed_activation_digests([goldberry], [goldberry["id"]])
        holds = PriorityWindowHolds((), False, 12, 13, waived)
        state = SimpleNamespace(turn_sequence=13, stack=[])
        renewed = {**goldberry, "expiry_revision": 27}
        hints = {"actions": [{"id": "pass", "action": "pass"}, renewed]}
        self.assertEqual(holds, PriorityWindowHolds.from_dict(holds.to_dict()))
        self.assertTrue(pass_turn_covered_activations(holds, state, hints))
        self.assertFalse(pass_turn_covered_activations(holds, state, {
            "actions": [renewed, {"action": "cast", "id": "cast:C12"}],
        }))
        self.assertFalse(pass_turn_covered_activations(holds, state, {
            "actions": [{**renewed, "form": {"v": 1, "fields": [{"name": "target", "legal_refs": ["C11"]}]}}],
        }))
        self.assertFalse(pass_turn_covered_activations(holds, SimpleNamespace(turn_sequence=13, stack=[object()]), hints))
        self.assertFalse(pass_turn_covered_activations(holds, SimpleNamespace(turn_sequence=14, stack=[]), hints))

    def test_updating_stops_preserves_waivers_only_for_the_current_pass_turn(self):
        state = SimpleNamespace(
            game_id="waiver-resync", game_over=False, turn_sequence=13,
            players={"C": SimpleNamespace(in_game=True)},
        )
        previous = PriorityWindowHolds((), False, 13, 13, ("a" * 64,))
        actor = GameActor(SimpleNamespace(session=SimpleNamespace(state=state)), priority_window_holds={"C": previous})
        resynced = PriorityWindowHolds(("end_combat",), False, resume_turn_after=13)
        actor._configure_priority_holds("C", resynced)
        self.assertEqual(("end_combat",), actor.priority_window_holds["C"].steps)
        self.assertEqual(previous.activation_waivers, actor.priority_window_holds["C"].activation_waivers)

        actor._configure_priority_holds("C", PriorityWindowHolds((), False))
        actor._configure_priority_holds("C", resynced)
        self.assertEqual(resynced, actor.priority_window_holds["C"])

        actor.set_priority_window_holds("C", previous)
        state.turn_sequence = 14
        actor._configure_priority_holds("C", resynced)
        self.assertEqual(resynced, actor.priority_window_holds["C"])


class GamePerformanceSamplerTests(unittest.TestCase):
    def test_deep_work_samples_keep_the_entry_and_busy_leaf(self):
        from quorune.game_performance import _MAX_DEPTH, _stack

        boundary = SimpleNamespace()
        frame = boundary
        for depth in range(_MAX_DEPTH * 2):
            frame = SimpleNamespace(f_code=f"quorune.fixture:call_{depth}:1", f_back=frame)
        with patch("quorune.game_performance._label", side_effect=lambda label: label):
            frames = _stack(frame, boundary)
        self.assertEqual(_MAX_DEPTH, len(frames))
        self.assertEqual("quorune.fixture:call_0:1", frames[0])
        self.assertEqual(f"quorune.fixture:call_{_MAX_DEPTH * 2 - 1}:1", frames[-1])
        self.assertIn("[intermediate frames omitted]", frames)

    def test_sampler_keeps_late_hot_paths_and_counts_missing_frames_separately(self):
        from random import Random
        from quorune.game_performance import GameWorkPhase, _RESERVOIR_SIZE

        phase = GameWorkPhase("Rules")
        for n in range(_RESERVOIR_SIZE):
            phase.capture((str(n),))
        self.assertEqual(_RESERVOIR_SIZE, len(phase.payload()["stacks"]))
        with patch("quorune.game_performance._sample_index", Random(582).randrange):
            for n in range(_RESERVOIR_SIZE, 5000):
                phase.capture((str(n),))
            for _ in range(5000):
                phase.capture(("late",))
        phase.capture(())
        data = phase.payload()
        self.assertEqual((10000, 1), (data["mapped_samples"], data["unmapped_samples"]))
        counts = {row["frames"]: row["samples"] for row in data["stacks"]}
        self.assertEqual(_RESERVOIR_SIZE, sum(counts.values()))
        self.assertAlmostEqual(0.5, counts[("late",)] / _RESERVOIR_SIZE, delta=0.1)

    def test_profiles_exact_nested_wait_and_samples_only_code_labels(self):
        from time import perf_counter

        from quorune.game_performance import GameStackSampler, GameWorkTrace, measure_game_work

        observed = threading.Event()

        def wait_for_work():
            return observed.wait(1)

        def label(code):
            if code is wait_for_work.__code__:
                observed.set()
                return "quorune.fixture:wait_for_work:1"
            return None

        sampler = GameStackSampler()
        self.addCleanup(sampler.close)
        trace = GameWorkTrace(sampler, "command", perf_counter())
        # Keep the real sampler handshake. Windows can charge a whole CPU tick
        # to a wait shorter than that tick, so exercise the two clocks independently.
        with (
            patch("quorune.game_performance._label", side_effect=label),
            patch("quorune.game_performance.perf_counter_ns",
                  side_effect=lambda: 17_250_000 if observed.is_set() else 12_000_000),
            patch("quorune.game_performance.thread_time_ns",
                  side_effect=lambda: 3_125_000 if observed.is_set() else 3_000_000),
        ):
            self.assertTrue(trace.run("Rules execution", measure_game_work, "Fetch rule data", wait_for_work))
        phase = trace.payload()["phases"][0]
        self.assertEqual("Rules execution", phase["name"])
        self.assertEqual("Fetch rule data", phase["spans"][0]["name"])
        span = phase["spans"][0]
        self.assertEqual((5.25, 0.125), (span["wall_ms"], span["cpu_ms"]))
        self.assertGreater(span["wall_ms"], span["cpu_ms"])
        self.assertIn("quorune.fixture:wait_for_work:1", phase["stacks"][0]["frames"])


class GameActorIdempotencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_conflicting_request_retains_receipt_and_actor_accepts_next_command(self):
        principal = "pilot:A"
        state = SimpleNamespace(game_id="idempotency-conflict", revision=0, players={"A": SimpleNamespace(in_game=True)})
        calls = []

        def decision_for_revision():
            return SimpleNamespace(
                decision_id=f"decision-{state.revision}",
                kind="mulligan.declare",
                payload_by_actor={"A": {}},
            )

        def capability_for(who):
            if who != principal:
                return None
            return SimpleNamespace(
                token=f"token-{state.revision}",
                actor="A",
                allowed_actions=("keep", "mulligan"),
            )

        def act(who, response, *, client_command_id, priority_window_holds):
            calls.append((who, response["action_id"], client_command_id))
            state.revision += 1
            state.pending_decision = decision_for_revision()
            session.commands.append({"principal": who, "client_command_id": client_command_id})
            return SimpleNamespace(
                ok=True, summary="Accepted keep", state_changed=True, event_ids=[state.revision],
            )

        def envelope(command_id):
            return CommandEnvelope(
                protocol_version=PROTOCOL_VERSION, game_id=state.game_id,
                command_id=command_id, decision_id=state.pending_decision.decision_id,
                action_id="keep", capability=capability_for(principal).token,
                expected_view_revision=state.revision, choices={},
            )

        state.pending_decision = decision_for_revision()
        session = SimpleNamespace(
            state=state, record_status="in_progress", commands=[],
            engine=SimpleNamespace(permissions=SimpleNamespace(capability_for=capability_for)),
            act=act, packet=lambda who, **kwargs: {"principal": who, "view_revision": state.revision},
        )
        original = envelope("original")
        accepted = GameService(session).command(original, principal=principal)
        self.assertTrue(accepted.ok)
        service = GameService(session)
        stored = service.idempotency.get(state.game_id, principal, original.command_id)
        self.assertIsNotNone(stored)
        writes = []
        persistence = SimpleNamespace(save=lambda service: writes.append(service.session.state.revision))
        actor = GameActor(service, persistence=persistence)
        try:
            conflict = await actor.command(principal, replace(original, action_id="mulligan"))
            self.assertFalse(conflict.ok)
            self.assertEqual("idempotency_conflict", conflict.code)
            self.assertFalse(conflict.state_changed)
            self.assertFalse(actor.requires_recovery)
            self.assertIs(stored, service.idempotency.get(state.game_id, principal, original.command_id))
            self.assertEqual([], writes)
            self.assertEqual(1, len(session.commands))
            self.assertEqual(accepted.state_revision, (await actor.observe(principal))["view_revision"])

            next_receipt = await actor.command(principal, envelope("next"))
            self.assertTrue(next_receipt.ok)
            self.assertEqual(accepted.state_revision + 1, next_receipt.state_revision)
            self.assertEqual([next_receipt.state_revision], writes)
            self.assertEqual(
                [(principal, "keep", "original"), (principal, "keep", "next")], calls,
            )

            replayed = await actor.command(principal, original)
            self.assertEqual(replace(accepted, replayed=True), replayed)
            self.assertIs(stored, service.idempotency.get(state.game_id, principal, original.command_id))
            self.assertFalse(actor.requires_recovery)
            self.assertEqual(2, len(session.commands))
            self.assertEqual([next_receipt.state_revision], writes)
        finally:
            await actor.close()


class GameActorTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_service(self, seed: int):
        session = make_session(
            self.db, self.mishra, self.zimone, seed=seed
        )
        return session, GameService(session)

    @staticmethod
    def envelope(session, command_id: str = "actor-1", *, principal: str = "pilot:A", action: str = "keep"):
        capability = session.engine.permissions.capability_for(principal)
        decision = session.state.pending_decision
        return CommandEnvelope(
            protocol_version=PROTOCOL_VERSION,
            game_id=session.state.game_id,
            command_id=command_id,
            decision_id=decision.decision_id,
            action_id=action,
            capability=capability.token,
            expected_view_revision=session.state.revision,
            choices={},
        )

    async def test_actor_serializes_duplicate_concurrent_delivery(self):
        session, service = self.make_service(32001)
        manager = GameManager()
        actor = await manager.add(service)
        envelope = self.envelope(session)
        try:
            first, duplicate = await asyncio.gather(
                actor.command("pilot:A", envelope),
                actor.command("pilot:A", envelope),
            )
            self.assertTrue(first.ok)
            self.assertTrue(duplicate.ok)
            self.assertFalse(first.replayed)
            self.assertTrue(duplicate.replayed)
            self.assertEqual(1, len(session.commands))
            self.assertEqual(2, actor.processed_messages)
            self.assertEqual(0, actor.queue_depth)
        finally:
            await manager.close()

    async def test_response_times_wait_for_a_durable_action_and_hold_simultaneous_windows(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=32511, players=2)
        service = GameService(session)
        now = 20_000_000_000
        events = []
        recorded_guests = []

        def record_time(guest_id, sample):
            recorded_guests.append(guest_id)
            events.append(sample)

        class Persistence:
            def save(self, saved):
                nonlocal now
                now += 250_000_000
                events.append(("saved", len(saved.session.commands)))

        manager = GameManager()
        actor = await manager.add(
            service, persistence=Persistence(), record_response_time=record_time, response_time_clock=lambda: now,
        )
        try:
            a = replace(self.envelope(session, "measured-opening", action="mulligan"),
                        choices={"override_reason": "Measure a paid mulligan"})
            now += 500_000_000
            rejected = await actor.command(
                "pilot:A", replace(a, command_id="rejected", action_id="invalid"), response_guest_id="guest-a",
            )
            self.assertFalse(rejected.ok)
            self.assertEqual([], events)

            now += 750_000_000
            self.assertTrue((await actor.command("pilot:A", a, response_guest_id="guest-a")).ok)
            now += 500_000_000
            duplicate = await actor.command("pilot:A", a, response_guest_id="guest-a")
            self.assertTrue(duplicate.replayed)
            now += 1_000_000_000
            b = replace(self.envelope(session, "other-opening", principal="pilot:B", action="mulligan"),
                        choices={"override_reason": "Measure a paid mulligan"})
            self.assertNotEqual(a.decision_id, b.decision_id)
            self.assertTrue((await actor.command("pilot:B", b, response_guest_id="guest-b")).ok)
            self.assertTrue(session.state.pending_decision.simultaneous)
            bottom_decision = session.state.pending_decision.decision_id
            for seat, delay in (("A", 250_000_000), ("B", 750_000_000)):
                now += delay
                principal = "pilot:" + seat
                card = session.state.cards[session.state.players[seat].zones["hand"][0]]
                bottom = self.envelope(session, "bottom-" + seat, principal=principal, action="bottom")
                self.assertEqual(bottom_decision, bottom.decision_id)
                self.assertTrue((await actor.command(
                    principal, replace(bottom, choices={"cards": [card.ref]}), response_guest_id="guest-" + seat.lower(),
                )).ok)
            self.assertEqual(8, len(events))
            self.assertEqual([("saved", sequence) for sequence in (1, 2, 3, 4)], events[::2])
            self.assertEqual(["guest-a", "guest-b", "guest-a", "guest-b"], recorded_guests)
            self.assertEqual([
                ("A", 1, 0, "mulligan", 1250, "decision"),
                ("B", 2, 0, "mulligan", 1500, "decision"),
                ("A", 3, 0, "bottom", 250, "decision"),
                ("B", 4, 0, "bottom", 1250, "decision"),
            ], [(e.seat, e.command_sequence, e.turn_sequence, e.action, e.elapsed_ms, e.origin)
                for e in events[1::2]])
            self.assertTrue(all("elapsed_ms" not in row for row in session.commands))
        finally:
            await manager.close()

    async def test_response_times_restart_after_pause_and_actor_recovery(self):
        session, service = self.make_service(32512)
        now = 30_000_000_000
        samples = []
        def record_time(_guest_id, sample):
            samples.append(sample)

        persistence = SimpleNamespace(save=lambda saved: {})
        manager = GameManager()
        actor = await manager.add(
            service, persistence=persistence, record_response_time=record_time, response_time_clock=lambda: now,
        )
        try:
            now += 20_000_000_000
            await actor.pause("Timing fixture")
            now += 30_000_000_000
            paused = await actor.command("pilot:A", self.envelope(session, "paused"), response_guest_id="guest-a")
            self.assertEqual("game_paused", paused.code)
            self.assertEqual([], samples)
            await actor.resume()
            now += 625_000_000
            self.assertTrue((await actor.command(
                "pilot:A", self.envelope(session, "after-resume"), response_guest_id="guest-a",
            )).ok)
            self.assertEqual((625, "resumed"), (samples[0].elapsed_ms, samples[0].origin))

            await manager.remove(session.state.game_id)
            now += 60_000_000_000
            actor = await manager.add(
                service, persistence=persistence, record_response_time=record_time,
                response_time_clock=lambda: now, response_time_recovered=True,
            )
            now += 875_000_000
            b = self.envelope(session, "after-recovery", principal="pilot:B")
            self.assertTrue((await actor.command("pilot:B", b, response_guest_id="guest-b")).ok)
            self.assertEqual([(625, "resumed"), (875, "recovered")], [(r.elapsed_ms, r.origin) for r in samples])
        finally:
            await manager.close()

    async def test_only_one_actor_can_own_a_game(self):
        session, service = self.make_service(32002)
        manager = GameManager()
        actor = await manager.add(service)
        self.assertIs(actor, manager.get(session.state.game_id))
        with self.assertRaisesRegex(ValueError, "already has an actor"):
            await manager.add(service)
        await manager.close()

    async def test_observations_use_the_same_mailbox_and_actor_closes(self):
        session, service = self.make_service(32003)
        manager = GameManager()
        actor = await manager.add(service)
        packet = await actor.observe("pilot:A", full=True)
        self.assertEqual(session.state.game_id, packet["state"]["game"]["id"])
        self.assertEqual(1, actor.processed_messages)
        await manager.close()
        with self.assertRaises(GameActorClosed):
            await actor.observe("pilot:A")

    async def test_delayed_spectator_capture_is_fresh_and_contains_only_the_public_view(self):
        session, service = self.make_service(32130)
        cursors = dict(session.cursors)
        manager = GameManager()
        actor = await manager.add(service)
        try:
            earlier = await actor.capture_delayed_spectator()
            again = await actor.capture_delayed_spectator()
            for capture in (earlier, again):
                packet = capture["packet"]
                self.assertEqual(("spectator", "full"), (packet["principal"], packet["mode"]))
                self.assertIsNone(packet["decision"])
                self.assertTrue(packet["defs"])
                for seat in packet["state"]["players"].values():
                    self.assertNotIn("hand", seat)
                    self.assertNotIn("known_top", seat)
            self.assertEqual(earlier["packet"]["defs"], again["packet"]["defs"])
            self.assertEqual(earlier["history"], (await actor.public_events(newest=True, limit=200))["events"])
            self.assertEqual(cursors, session.cursors)
            self.assertEqual([], session.commands)
        finally:
            await manager.close()

    async def test_turn_boundary_is_published_after_persistence_and_tracks_game_pause(self):
        session, service = self.make_service(32017)
        events = []

        class Persistence:
            def save(self, saved):
                events.append(("persist", saved.session.state.revision, saved.session.state.turn_sequence))
                return {}

        manager = GameManager()
        actor = await manager.add(service, persistence=Persistence(), publish_turn_boundary=events.append)
        try:
            start = events.pop()
            self.assertEqual((False, "active", 0), (start.committed, start.status, start.turn_sequence))
            envelope = self.envelope(session, "timed-boundary-keep")
            result = await actor.command("pilot:A", envelope)
            self.assertTrue(result.ok)
            persisted, published = events
            self.assertEqual(("persist", published.state_revision, published.turn_sequence), persisted)
            self.assertTrue(published.committed)
            self.assertTrue((await actor.command("pilot:A", envelope)).replayed)
            self.assertEqual(2, len(events))

            await actor.pause("Informational clock fixture")
            self.assertEqual("paused", events[-1].status)
            await actor.resume()
            self.assertEqual("active", events[-1].status)
            self.assertEqual(published.turn_sequence, events[-1].turn_sequence)
            self.assertEqual(1, len(session.commands))
            with patch.object(service, "event_page", return_value={"events": []}) as page:
                await actor.public_events(after=1, limit=2)
                page.assert_called_once_with("spectator", after=1, limit=2)
                page.reset_mock()
                await actor.public_events(newest=True, before=9, limit=2)
                page.assert_called_once_with("spectator", after=0, limit=2, newest=True, before=9)
        finally:
            await manager.close()

    async def test_hand_display_serializes_only_current_printed_rows_and_uses_no_projection_cursor(self):
        from quorune.card_printing import CardPrinting

        session, service = self.make_service(32013)
        manager = GameManager()
        actor = await manager.add(service)
        hand = [session.state.cards[oid] for oid in session.state.players["A"].zones["hand"]]
        hand[0].printing = CardPrinting(set_code="abc", collector_number="1", provider_id="hidden", faces=("private",))
        before = session.state.revision
        cursor_count = len(session.cursors)
        pending = tuple(cap.token for cap in session.engine.permissions.pending_capabilities())
        try:
            cards = await actor.hand_display("A")
            self.assertEqual(sorted(card.printed_name for card in hand), sorted(
                row.name for row in cards for _ in range(row.quantity)
            ))
            printed = [row.printing.to_dict() for row in cards if row.printing and row.printing.set_code == "abc"]
            self.assertEqual([{"set_code": "abc", "collector_number": "1"}], printed)
            self.assertIsNone(await actor.hand_display("missing"))
            self.assertEqual(before, session.state.revision)
            self.assertEqual(cursor_count, len(session.cursors))
            self.assertEqual(pending, tuple(cap.token for cap in session.engine.permissions.pending_capabilities()))
            self.assertEqual([], session.commands)
            spectator = await actor.observe("spectator", full=True)
            self.assertNotIn("hand", spectator["state"]["players"]["A"])
            self.assertIsNone(spectator["decision"])
        finally:
            await manager.close()

    async def test_decision_bookmark_captures_an_exact_boundary_without_mutating_the_actor(self):
        session, service = self.make_service(32014)
        manager = GameManager()
        actor = await manager.add(service)
        state = session.state
        decision_id = state.pending_decision.decision_id
        revision = state.revision
        cap = session.engine.permissions.capability_for("pilot:A")
        cursor_count = len(session.cursors)
        request = DecisionBookmarkRequest("A", decision_id, revision)
        try:
            self.assertEqual(
                DecisionBookmarkBoundary(state.game_id, "A", decision_id, revision, 0, state.event_sequence),
                await actor.decision_bookmark(request),
            )
            with self.assertRaises(DecisionBookmarkConflict):
                await actor.decision_bookmark(replace(request, revision=revision + 1))
            with self.assertRaises(DecisionBookmarkDenied):
                await actor.decision_bookmark(replace(request, seat="spectator"))
            self.assertEqual(revision, session.state.revision)
            self.assertEqual([], session.commands)
            self.assertEqual(cursor_count, len(session.cursors))
            self.assertIs(cap, session.engine.permissions.capability_for("pilot:A"))
            self.assertFalse(cap.consumed)

            moved = await actor.command("pilot:A", self.envelope(session, "bookmark-advance"))
            self.assertTrue(moved.ok)
            with self.assertRaises((DecisionBookmarkConflict, DecisionBookmarkDenied)):
                await actor.decision_bookmark(request)
            self.assertFalse(actor.requires_recovery)
            self.assertEqual(1, len(session.commands))
        finally:
            await manager.close()

    async def test_repeated_observations_reuse_only_the_same_principal_and_boundary(self):
        session, service = self.make_service(32011)
        manager = GameManager()
        actor = await manager.add(service)
        try:
            first = await actor.observe("pilot:A", full=True)
            first["state"]["rev"] = -1
            next_packet = await actor.observe("pilot:A", full=True)
            self.assertEqual(first["view"], next_packet["view"])
            self.assertEqual(session.state.revision, next_packet["view_revision"])
            self.assertNotEqual(-1, next_packet["state"]["rev"])
            self.assertEqual([], (await actor.observe("pilot:A"))["patch"])
            other = await actor.observe("pilot:B", full=True)
            self.assertFalse("hand" in other["state"]["players"]["A"])
            self.assertTrue((await actor.command("pilot:A", self.envelope(session))).ok)
            changed = await actor.observe("pilot:A", full=True)
            self.assertNotEqual(first["view"], changed["view"])
            self.assertIsNone(changed["decision"])
        finally:
            await manager.close()

    async def test_queued_observations_share_rules_reads_until_the_next_command(self):
        session, service = self.make_service(32012)
        manager = GameManager()
        actor = await manager.add(service)
        initial_revision = session.state.revision
        read_revisions = []
        original_observe = service.observe

        def read_current_revision():
            read_revisions.append(session.state.revision)
            return session.state.revision

        def observe(principal, **kwargs):
            revision = memoized_characteristic_read(
                session.engine, ("observation-batch-test",), read_current_revision,
            )
            packet = original_observe(principal, **kwargs)
            self.assertEqual(revision, packet["view_revision"])
            return packet

        try:
            with patch.object(service, "observe", side_effect=observe):
                before_a, before_b, receipt, after_a, after_b = await asyncio.gather(
                    actor.observe("pilot:A", full=True),
                    actor.observe("pilot:B", full=True),
                    actor.command("pilot:A", self.envelope(session)),
                    actor.observe("pilot:A", full=True),
                    actor.observe("pilot:B", full=True),
                )
                self.assertTrue(receipt.ok)
                self.assertGreater(receipt.state_revision, initial_revision)
                self.assertEqual([initial_revision, receipt.state_revision], read_revisions)
                independent = await actor.observe("pilot:B", full=True)
                self.assertEqual(receipt.state_revision, read_revisions[-1])
                self.assertEqual(3, len(read_revisions))

            for a_packet, b_packet in ((before_a, before_b), (after_a, after_b)):
                self.assertIn("hand", a_packet["state"]["players"]["A"])
                self.assertNotIn("hand", b_packet["state"]["players"]["A"])
                self.assertIn("hand", b_packet["state"]["players"]["B"])
                self.assertNotIn("hand", a_packet["state"]["players"]["B"])
            self.assertEqual(after_b["view"], independent["view"])
        finally:
            await manager.close()

    async def test_projector_exception_leaves_the_actor_worker_available(self):
        calls = 0

        def observe(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise ValueError("Projection unavailable")
            return {"observation": calls}

        session = SimpleNamespace(state=SimpleNamespace(game_id="actor-read"), record_status="in_progress")
        service = SimpleNamespace(session=session, observe=observe)
        actor = GameActor(service)
        try:
            with self.assertRaisesRegex(ValueError, "Projection unavailable"):
                await actor.observe("pilot:A")
            second = await asyncio.wait_for(actor.observe("pilot:A"), timeout=2)
            self.assertEqual({"observation": 2}, second)
            self.assertFalse(actor.requires_recovery)
        finally:
            if actor._worker.done():
                await asyncio.gather(actor._worker, return_exceptions=True)
            else:
                await asyncio.wait_for(actor.close(), timeout=2)

    async def test_close_cannot_overtake_a_request_waiting_for_mailbox_space(self):
        in_flight = asyncio.Event()
        release = asyncio.Event()

        class BlockingActor(GameActor):
            async def _handle_command(self, message):
                in_flight.set()
                await release.wait()
                return "finished"

        session = SimpleNamespace(state=SimpleNamespace(game_id="actor-close"), record_status="in_progress")
        service = SimpleNamespace(session=session, observe=lambda *args, **kwargs: {"observed": True})
        actor = BlockingActor(service, queue_limit=1)
        envelope = CommandEnvelope(PROTOCOL_VERSION, "actor-close", "close-test", "decision", "pass", "cap", 0, {})
        first = asyncio.create_task(actor.command("pilot:A", envelope))
        await asyncio.wait_for(in_flight.wait(), timeout=2)
        queued = asyncio.create_task(actor.observe("pilot:A"))
        await asyncio.sleep(0)
        waiting = asyncio.create_task(actor.observe("pilot:B"))
        await asyncio.sleep(0)
        self.assertEqual(1, actor.queue_depth)
        self.assertFalse(waiting.done())
        release.set()
        closed = asyncio.create_task(actor.close())
        values = await asyncio.wait_for(asyncio.gather(first, queued, waiting, closed), timeout=2)
        self.assertEqual(["finished", {"observed": True}, {"observed": True}, None], values)
        self.assertEqual(0, actor.queue_depth)

    async def test_invalid_command_data_does_not_require_actor_recovery(self):
        session, service = self.make_service(32008)
        actor = GameActor(service)
        valid = self.envelope(session)
        try:
            for value in (chr(0xD800), float("nan")):
                receipt = await actor.command("pilot:A", replace(valid, choices={"unusable": value}))
                self.assertEqual("invalid_envelope", receipt.code)
                self.assertFalse(receipt.state_changed)
                self.assertFalse(actor.requires_recovery)
            self.assertEqual(0, len(session.commands))
            receipt = await actor.command("pilot:A", valid)
            self.assertTrue(receipt.ok)
            self.assertFalse(receipt.replayed)
            self.assertEqual(1, len(session.commands))
        finally:
            await actor.close()

    async def test_command_publishes_priority_after_its_request_waiter_disconnects(self):
        saving = threading.Event()
        release = threading.Event()
        published = asyncio.Event()

        class DelayedPersistence:
            def save(self, service):
                saving.set()
                if not release.wait(timeout=30):
                    raise TimeoutError("Test did not release persistence")

        session, service = self.make_service(32009)
        updates = []

        def notify(game_id):
            updates.append(game_id)
            published.set()

        actor = GameActor(service, persistence=DelayedPersistence(), publish_command_change=notify)
        envelope = self.envelope(session)
        request = asyncio.create_task(actor.command("pilot:A", envelope))
        try:
            self.assertTrue(await asyncio.to_thread(saving.wait, 30))
            request.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await request
            self.assertFalse(published.is_set())
            release.set()
            await asyncio.wait_for(published.wait(), timeout=30)
            self.assertEqual([session.state.game_id], updates)
            self.assertEqual(1, len(session.commands))
            self.assertTrue((await actor.command("pilot:A", envelope)).replayed)
            self.assertEqual([session.state.game_id], updates)
        finally:
            release.set()
            await actor.close()

    async def test_persistence_failure_sends_no_ack_and_fails_closed(self):
        # These bounds detect a deadlock; command preparation has no five-second SLA.
        watchdog_seconds = 30
        save_started = threading.Event()
        release_failure = threading.Event()

        class BrokenPersistence:
            def save(self, service):
                save_started.set()
                if not release_failure.wait(timeout=watchdog_seconds):
                    raise TimeoutError("test did not release persistence failure")
                raise OSError("disk unavailable")

        session, service = self.make_service(32004)
        manager = GameManager()
        samples = []
        actor = await manager.add(
            service, persistence=BrokenPersistence(), record_response_time=lambda _guest, sample: samples.append(sample),
        )
        command = asyncio.create_task(actor.command("pilot:A", self.envelope(session), response_guest_id="guest-a"))
        try:
            self.assertTrue(await asyncio.to_thread(save_started.wait, watchdog_seconds))
            self.assertFalse(command.done(), "A command must not be acknowledged before persistence completes")
            release_failure.set()
            with self.assertRaisesRegex(
                GameActorUnavailable, "failed durable command commit"
            ):
                await asyncio.wait_for(command, timeout=watchdog_seconds)
            self.assertEqual(1, len(session.commands))
            self.assertEqual([], samples)
            with self.assertRaisesRegex(
                GameActorUnavailable, "requires recovery"
            ):
                await asyncio.wait_for(actor.poll(), timeout=watchdog_seconds)
        finally:
            release_failure.set()
            if not command.done():
                command.cancel()
            await asyncio.gather(command, return_exceptions=True)
            await asyncio.wait_for(manager.close(), timeout=watchdog_seconds)

    async def test_slow_persistence_keeps_progress_observable_before_ack(self):
        # These are deadlock watchdogs, not a persistence performance budget.
        # First-command preparation may exceed five seconds on a loaded
        # cross-platform runner; the barriers still prove progress before ack.
        watchdog_seconds = 30
        save_started = threading.Event()
        release_save = threading.Event()

        class SlowPersistence:
            def save(self, service):
                save_started.set()
                if not release_save.wait(timeout=watchdog_seconds):
                    raise TimeoutError("test did not release persistence")
                return {
                    "authoritative_seconds": 0.25,
                    "derived_review_seconds": 0.0,
                    "total_seconds": 0.25,
                }

        session, service = self.make_service(32008)
        manager = GameManager()
        actor = await manager.add(service, persistence=SlowPersistence())
        command = asyncio.create_task(
            actor.command("pilot:A", self.envelope(session))
        )
        try:
            started = await asyncio.to_thread(save_started.wait, watchdog_seconds)
            self.assertTrue(started)

            # Persistence runs outside the event loop.  Public progress remains
            # readable even though the command cannot be acknowledged yet.
            await asyncio.sleep(0)
            snapshot = actor.progress_snapshot()
            self.assertEqual("command", snapshot["processing_kind"])
            self.assertTrue(snapshot["persistence"]["pending"])
            self.assertIsNotNone(
                snapshot["persistence"]["pending_seconds"]
            )
            self.assertFalse(command.done())

            release_save.set()
            receipt = await asyncio.wait_for(command, timeout=watchdog_seconds)
            self.assertTrue(receipt.ok)
            complete = actor.progress_snapshot()
            self.assertFalse(complete["persistence"]["pending"])
            self.assertGreaterEqual(
                complete["persistence"]["last_total_seconds"], 0.0
            )
            self.assertEqual(
                0.25,
                complete["persistence"][
                    "last_authoritative_seconds"
                ],
            )
            self.assertEqual(
                0.0,
                complete["persistence"]["last_derived_review_seconds"],
            )
        finally:
            release_save.set()
            await asyncio.wait_for(manager.close(), timeout=watchdog_seconds)

    async def test_network_projection_cursors_are_connection_isolated(self):
        session, service = self.make_service(32005)
        manager = GameManager()
        actor = await manager.add(service)
        first_key = "network:pilot:A:first"
        second_key = "network:pilot:A:second"
        snapshots = self.enterContext(patch.object(session.projector, "_snapshot", wraps=session.projector._snapshot))
        try:
            first = await actor.observe(
                "pilot:A", full=True, cursor_key=first_key
            )
            second = await actor.observe(
                "pilot:A", full=True, cursor_key=second_key
            )
            self.assertEqual(first["view"], second["view"])
            self.assertEqual(1, snapshots.call_count)
            self.assertEqual(1, first["pkt"])
            self.assertEqual(1, second["pkt"])

            first["state"]["players"]["A"]["hand"].clear()
            self.assertTrue(second["state"]["players"]["A"]["hand"])
            public = await actor.observe("spectator", full=True, cursor_key="network:watcher")
            self.assertNotIn("hand", public["state"]["players"]["A"])
            self.assertEqual(2, snapshots.call_count)
            receipt = await actor.command("pilot:A", self.envelope(session))
            self.assertTrue(receipt.ok)
            first_delta = await actor.observe(
                "pilot:A", cursor_key=first_key
            )
            second_delta = await actor.observe(
                "pilot:A", cursor_key=second_key
            )
            self.assertEqual("delta", first_delta["mode"])
            self.assertEqual("delta", second_delta["mode"])
            self.assertEqual(3, snapshots.call_count)
            self.assertEqual(first["view"], first_delta["base"])
            self.assertEqual(second["view"], second_delta["base"])
            await actor.drop_projection_cursor(first_key)
            self.assertNotIn(first_key, session.cursors)
            self.assertIn(second_key, session.cursors)
        finally:
            await manager.close()

    async def test_browser_resume_cannot_override_a_rules_pause(self):
        session, service = self.make_service(32006)
        session.pause(
            {
                "kind": "semantic_unsupported",
                "label": "Material rules semantics require arbitration",
            }
        )
        manager = GameManager()
        actor = await manager.add(service)
        try:
            with self.assertRaisesRegex(
                GameLifecycleConflict,
                "cannot be resumed from the browser",
            ):
                await asyncio.wait_for(actor.resume(), timeout=5)
            inspection = await asyncio.wait_for(actor.inspect(), timeout=5)
            self.assertEqual("paused", inspection["status"])
            self.assertEqual(
                "semantic_unsupported",
                inspection["pause_reason"]["kind"],
            )
        finally:
            await asyncio.wait_for(manager.close(), timeout=5)

    async def test_codex_pause_only_applies_at_the_current_mailbox_decision(self):
        session, service = self.make_service(32008)
        manager = GameManager()
        actor = await manager.add(service)
        try:
            previous = self.envelope(session)
            receipt = await actor.command("pilot:A", previous)
            self.assertTrue(receipt.ok)
            stale = await actor.pause_codex(
                "Superseded choice", principal="pilot:A", revision=previous.expected_view_revision,
                decision_id=previous.decision_id,
            )
            self.assertEqual(("active", False), (stale["status"], stale["changed"]))

            principal, *_ = session.pending_principals()
            decision = session.state.pending_decision
            wrong_decision = await actor.pause_codex(
                "Wrong decision", principal=principal, revision=session.state.revision, decision_id="wrong-decision",
            )
            self.assertEqual(("active", False), (wrong_decision["status"], wrong_decision["changed"]))
            paused = await actor.pause_codex(
                "Current pilot choice stopped", principal=principal, revision=session.state.revision,
                decision_id=decision.decision_id,
            )
            self.assertEqual(("paused", True), (paused["status"], paused["changed"]))
            self.assertEqual("codex_pilot", paused["pause_reason"]["kind"])
            self.assertEqual("administrative_stop", session.pause_reason["kind"])
            restored = await actor.resume()
            self.assertEqual(("active", True), (restored["status"], restored["changed"]))
            self.assertIn(principal, restored["pending_principals"])
        finally:
            await manager.close()

    async def test_lifecycle_reauthenticates_after_waiting_in_the_actor_queue(self):
        entered = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()

        class HoldingPersistence:
            def save(self, service):
                loop.call_soon_threadsafe(entered.set)
                if not release.wait(5):
                    raise RuntimeError("The test did not release the writer")

        _, service = self.make_service(32008)
        manager = GameManager()
        actor = await manager.add(service, persistence=HoldingPersistence())
        allowed = True

        def check_permission():
            if not allowed:
                raise PermissionError("The moderator grant was revoked")

        def schedule_abort():
            check_permission()
            return asyncio.create_task(actor.abort("Pending abandonment", admit=check_permission))

        try:
            paused = asyncio.create_task(actor.pause("Wait for persistence"))
            await asyncio.wait_for(entered.wait(), timeout=5)
            queued = schedule_abort()
            await asyncio.sleep(0)
            allowed = False
            release.set()
            self.assertEqual("paused", (await paused)["status"])
            with self.assertRaises(PermissionError):
                await queued
            self.assertEqual("paused", (await actor.inspect())["status"])
        finally:
            release.set()
            await manager.close()

    async def test_lifecycle_persistence_failure_fails_actor_closed(self):
        class BrokenPersistence:
            def save(self, service):
                raise OSError("record volume unavailable")

        _, service = self.make_service(32007)
        manager = GameManager()
        actor = await manager.add(service, persistence=BrokenPersistence())
        try:
            with self.assertRaisesRegex(
                GameActorUnavailable,
                "failed durable lifecycle commit",
            ):
                await asyncio.wait_for(
                    actor.pause("Persistence boundary"), timeout=5
                )
            with self.assertRaisesRegex(
                GameActorUnavailable,
                "requires recovery",
            ):
                await asyncio.wait_for(actor.inspect(), timeout=5)
        finally:
            await asyncio.wait_for(manager.close(), timeout=5)


if __name__ == "__main__":
    unittest.main()
