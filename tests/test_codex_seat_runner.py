from __future__ import annotations

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from common import ROOT, make_session
from quorune.carddb import CardDatabase
from quorune.choice_forms import build_action_form
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash, replay_record
from quorune.runtime import GameActor
from quorune.service import GameService
from scripts.build_test_database import build_fixture_database
from server.app import ProjectionHub
from server.codex_seat_runner import run_codex_seats


def _profile(label: str = "advisory", limit: int = 4):
    return SimpleNamespace(
        model="gpt-6.2-sol", reasoning_effort="high", ultrafast=False,
        call_limit=limit, instructions=label,
    )


def _answer(index: int, choices: str = "{}"):
    return {"action_index": index, "choices_json": choices}


def _prompt_data(value: str):
    _, body = value.split("Return only the required structured response.\n", 1)
    return json.loads(body)


class _Actor:
    game_id = "game-runner-test"

    def __init__(self, hub: ProjectionHub):
        self.hub = hub
        self.status = "active"
        self.pending = ["pilot:A"]
        self.revision = 11
        self.decision_actor = "A"
        self.kind = "mulligan.bottom"
        self.actions = [{"id": "bottom-opaque", "action": "bottom"}]
        self.context = {"count": 1, "hand": [{"id": "A:card", "name": "A-only hand"}]}
        self.observations = []
        self.commands = []
        self.pauses = []
        self.dropped = []
        self.public_activity = []
        self.public_reads = 0
        self.public_read = asyncio.Event()

    async def inspect(self):
        return {"status": self.status, "pending_principals": list(self.pending)}

    async def public_events(self, *, after, limit):
        self.public_reads += 1
        self.public_read.set()
        visible = [event for event in self.public_activity if event["id"] > after][:limit]
        return {"events": visible, "next_after": visible[-1]["id"] if visible else after, "has_more": False}

    async def observe(self, principal, *, full, cursor_key, include_lifecycle):
        self.observations.append((principal, full, cursor_key, include_lifecycle))
        actions = []
        for action in self.actions:
            form = build_action_form(action, decision_kind=self.kind, context=self.context)
            actions.append({**action, **({"form": form} if form is not None else {})})
        packet = {
            "principal": principal,
            "view_revision": self.revision,
            "state": {"players": {"A": {"hand": [{"id": "A:card", "cid": "abcdef01"}]},
                                  "B": {"hand_count": 9}},
                      "game": {"id": self.game_id, "over": False}},
            "defs": [{"cid": "abcdef01", "n": "A-only hand"}],
            "decision": {
                "actor": self.decision_actor, "id": "decision-secret", "cap": "capability-secret",
                "kind": self.kind, "allow": [row["action"] for row in self.actions],
                "legal_actions": actions, "ctx": self.context,
            },
        }
        return {"packet": packet, "lifecycle": await self.inspect()}

    async def command(self, principal, envelope):
        self.commands.append((principal, envelope))
        self.status = "complete"
        self.hub.notify(self.game_id)
        return SimpleNamespace(ok=True, state_changed=True, code="accepted")

    async def pause(self, reason, *, kind="administrative_stop"):
        self.pauses.append(reason)
        self.status = "paused"
        return {"changed": True}

    async def drop_projection_cursor(self, cursor):
        self.dropped.append(cursor)


class CodexSeatRunnerBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.hub = ProjectionHub()
        self.actor = _Actor(self.hub)
        self.provider = Mock()
        self.reserve = Mock(return_value=(None, 1, False))
        self.remember = Mock()
        self.release = Mock()

    async def _run_seat(self, slots=None):
        await run_codex_seats(
            game_id=self.actor.game_id, seats={"A": _profile()}, actor=self.actor, hub=self.hub,
            provider=self.provider, reserve_call=self.reserve, remember_thread=self.remember,
            release_call=self.release, provider_slots=slots,
        )

    async def test_uses_a_structured_payload_and_keeps_transport_authority_server_side(self):
        self.provider.choose.return_value = (_answer(0, '{"cards":["A:card"]}'), "thread-A")
        await asyncio.wait_for(self._run_seat(), 3)
        call = self.provider.choose.call_args.kwargs
        prompt = call["prompt"]
        for secret in ("decision-secret", "capability-secret", "bottom-opaque", self.actor.game_id):
            self.assertNotIn(secret, prompt)
        data = _prompt_data(prompt)
        self.assertEqual((3, "A", "advisory"), (data["version"], data["seat"], data["advisory_profile"]))
        self.assertEqual(0, data["offers"][0]["action_index"])
        self.assertEqual("A-only hand", data["definitions"][0]["n"])
        self.assertIs(False, call["schema"]["additionalProperties"])
        principal, command = self.actor.commands[0]
        self.assertEqual(("pilot:A", "decision-secret", "bottom-opaque", "capability-secret", 11),
                         (principal, command.decision_id, command.action_id, command.capability,
                          command.expected_view_revision))
        self.assertEqual({"cards": ["A:card"]}, command.choices)
        self.reserve.assert_called_once_with(self.actor.game_id, "A")

    async def test_pilot_is_shown_targets_inside_an_ordinary_cost_variant(self):
        self.actor.kind = "priority"
        self.actor.actions = [{
            "id": "cast-expertise", "action": "cast",
            "cost_options": [{
                "id": "normal",
                "target_schema": {"groups": [{"id": "target", "min": 0, "max": 3, "legal_refs": ["B:bear"]}]},
            }],
        }]
        self.provider.choose.return_value = (_answer(0, '{"targets":["B:bear"]}'), "thread-A")
        await asyncio.wait_for(self._run_seat(), 3)
        prompt = self.provider.choose.call_args.kwargs["prompt"]
        offer = _prompt_data(prompt)["offers"][0]
        self.assertEqual({"normal": ["targets"]}, offer["target_fields_by_variant"])
        self.assertIn("zero only after reviewing", prompt)
        self.assertNotIn("capability-secret", prompt)
        self.assertFalse(self.actor.pauses)
        self.assertEqual(["B:bear"], self.actor.commands[0][1].choices["targets"])

    async def test_tracks_opponent_actions_without_calling_codex_until_its_decision(self):
        self.actor.pending = ["pilot:B"]
        self.provider.choose.return_value = (_answer(0, '{"cards":["A:card"]}'), "thread-A")
        task = asyncio.create_task(self._run_seat())
        try:
            await asyncio.wait_for(self.actor.public_read.wait(), 3)
            self.actor.public_read.clear()
            self.actor.public_activity.append({
                "id": 1, "code": "stack.cast", "actor": "B", "summary": "B cast a public spell.",
            })
            self.actor.revision += 1
            self.hub.notify(self.actor.game_id)
            await asyncio.wait_for(self.actor.public_read.wait(), 3)
            self.provider.choose.assert_not_called()
            self.reserve.assert_not_called()
            self.actor.pending = ["pilot:A"]
            self.hub.notify(self.actor.game_id)
            await asyncio.wait_for(task, 3)
            payload = _prompt_data(self.provider.choose.call_args.kwargs["prompt"])
            self.assertEqual(self.actor.public_activity, payload["public_activity"])
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self.remember.assert_called_once_with(self.actor.game_id, "A", "thread-A")
        self.release.assert_not_called()
        self.assertEqual({("pilot:A", True, self.actor.dropped[0], True),
                          ("pilot:A", False, self.actor.dropped[0], True)}, set(self.actor.observations))
        self.assertFalse(self.actor.pauses)

    async def test_discards_a_model_result_if_revision_changes_while_provider_waits(self):
        started = asyncio.Event()
        waiting_for_human = asyncio.Event()
        finish = threading.Event()
        loop = asyncio.get_running_loop()
        original_inspect = self.actor.inspect

        def delayed(**kwargs):
            loop.call_soon_threadsafe(started.set)
            self.assertTrue(finish.wait(3))
            return _answer(0, '{"cards":["A:card"]}'), "thread-A"

        self.provider.choose.side_effect = delayed
        task = asyncio.create_task(self._run_seat())

        async def inspect():
            lifecycle = await original_inspect()
            if asyncio.current_task() is task and lifecycle["pending_principals"] == ["pilot:B"]:
                waiting_for_human.set()
            return lifecycle

        self.actor.inspect = inspect
        try:
            await asyncio.wait_for(started.wait(), 3)
            self.actor.revision += 1
            self.actor.pending = ["pilot:B"]
            self.hub.notify(self.actor.game_id)
            self.assertEqual(["pilot:B"], (await self.actor.inspect())["pending_principals"])
            finish.set()
            await asyncio.wait_for(waiting_for_human.wait(), 3)
            self.assertFalse(self.actor.commands)
            self.assertFalse(self.actor.pauses)
            self.actor.status = "complete"
            self.hub.notify(self.actor.game_id)
            await asyncio.wait_for(task, 3)
        finally:
            finish.set()
            if not task.done():
                task.cancel()

    async def test_rejects_missing_payload_out_of_scope_fields_and_duplicate_json(self):
        for response in (
            _answer(0),
            _answer(0, '{"cards":["A:card"],"capability":"forgery"}'),
            _answer(0, '{"cards":[],"cards":["A:card"]}'),
            _answer(0, r'{"cards":["\ud800"]}'),
            _answer(True, '{"cards":["A:card"]}'),
            _answer(1, '{"cards":["A:card"]}'),
        ):
            with self.subTest(response=response):
                self.actor.status = "active"
                self.provider.choose.return_value = (response, "thread-A")
                await asyncio.wait_for(self._run_seat(), 3)
                self.assertFalse(self.actor.commands)
                self.assertEqual("Codex seat A paused because Codex did not return a usable choice.",
                                 self.actor.pauses[-1])

    async def test_stale_reservation_never_starts_provider_and_releases_the_unused_count(self):
        loop = asyncio.get_running_loop()
        event_loop_thread = threading.get_ident()
        reserved = asyncio.Event()
        released = asyncio.Event()
        finish = threading.Event()
        call_count = 0

        def reserve(game_id, seat):
            nonlocal call_count
            self.assertNotEqual(event_loop_thread, threading.get_ident())
            self.assertEqual((self.actor.game_id, "A"), (game_id, seat))
            call_count += 1
            loop.call_soon_threadsafe(reserved.set)
            self.assertTrue(finish.wait(3))
            return None, call_count, False

        def release(game_id, seat, used_count):
            nonlocal call_count
            self.assertNotEqual(event_loop_thread, threading.get_ident())
            self.assertEqual((self.actor.game_id, "A", call_count), (game_id, seat, used_count))
            call_count -= 1
            loop.call_soon_threadsafe(released.set)

        self.reserve.side_effect = reserve
        self.release.side_effect = release
        task = asyncio.create_task(self._run_seat())
        try:
            await asyncio.wait_for(reserved.wait(), 3)
            self.actor.revision += 1
            self.actor.pending = ["pilot:B"]
            self.hub.notify(self.actor.game_id)
            finish.set()
            await asyncio.wait_for(released.wait(), 3)
            self.assertEqual(0, call_count)
            self.provider.choose.assert_not_called()
            self.remember.assert_not_called()
            self.assertFalse(self.actor.commands)
            self.actor.status = "complete"
            self.hub.notify(self.actor.game_id)
            await asyncio.wait_for(task, 3)
        finally:
            finish.set()
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_exhausted_budget_or_foreign_decision_stops_without_invoking_provider(self):
        self.reserve.return_value = None
        await asyncio.wait_for(self._run_seat(), 3)
        self.assertIn("call budget", self.actor.pauses[-1])
        self.actor.status = "active"
        self.actor.decision_actor = "B"
        await asyncio.wait_for(self._run_seat(), 3)
        self.assertIn("could not be read safely", self.actor.pauses[-1])
        self.provider.choose.assert_not_called()
        self.assertFalse(self.actor.commands)

    async def test_provider_failure_uses_a_fixed_pause_reason_and_no_fallback(self):
        self.provider.choose.side_effect = RuntimeError("credential-secret and provider prompt")
        await asyncio.wait_for(self._run_seat(), 3)
        self.assertFalse(self.actor.commands)
        self.assertEqual(["Codex seat A paused because Codex did not return a usable choice."], self.actor.pauses)
        self.assertEqual(1, self.hub.version(self.actor.game_id))

    async def test_only_a_known_payload_free_singleton_skips_model_and_cost(self):
        self.actor.kind = "mulligan.declare"
        self.actor.actions = [{"id": "keep", "action": "keep"}]
        self.actor.context = {}
        await asyncio.wait_for(self._run_seat(), 3)
        self.provider.choose.assert_not_called()
        self.reserve.assert_not_called()
        self.assertEqual(("keep", {}), (self.actor.commands[0][1].action_id, self.actor.commands[0][1].choices))

    async def test_watchdog_keeps_global_provider_slot_until_the_child_thread_exits(self):
        finish = threading.Event()
        entered = threading.Event()

        def delayed(**kwargs):
            entered.set()
            finish.wait(3)
            return _answer(0, '{"cards":["A:card"]}'), "thread-A"

        self.provider.choose.side_effect = delayed
        slots = asyncio.Semaphore(1)
        try:
            with patch("server.codex_seat_runner._CHOOSE_TIMEOUT", 0.12):
                await asyncio.wait_for(self._run_seat(slots), 3)
            self.assertTrue(entered.is_set())
            self.assertTrue(slots.locked())
            self.assertTrue(self.actor.pauses)
            self.assertFalse(self.actor.commands)
        finally:
            finish.set()
        await asyncio.wait_for(slots.acquire(), 3)
        slots.release()


class CodexSeatRunnerNativeActorTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_bot_seats_use_the_real_actor_and_separate_private_opening_hands(self):
        directory_scope = TemporaryDirectory()
        self.addCleanup(directory_scope.cleanup)
        directory = Path(directory_scope.name)
        database = Path(directory) / "seat-runner.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], database)
        db = CardDatabase(database)
        self.addCleanup(db.close)
        commander = "Generic Bound Commander"
        deck = DeckDefinition("Bot opening", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])
        session = make_session(db, deck, deck, seed=577322)
        game_id = session.state.game_id
        hub = ProjectionHub()
        actor = GameActor(GameService(session), publish_command_change=hub.notify)
        self.addAsyncCleanup(actor.close)
        hand_refs = {
            seat: {session.state.cards[value].ref for value in session.state.players[seat].zones["hand"]}
            for seat in ("A", "B")
        }
        received = []

        def choose(**kwargs):
            data = _prompt_data(kwargs["prompt"])
            received.append(data)
            seat = data["seat"]
            wanted = "mulligan" if seat == "A" else "keep"
            index = next(offer["action_index"] for offer in data["offers"] if offer["action"] == wanted)
            return _answer(index), f"thread-{seat}"

        reserve = Mock(return_value=(None, 1, False))
        remember = Mock()
        task = asyncio.create_task(run_codex_seats(
            game_id=game_id, seats={"A": _profile("A strategy"), "B": _profile("B strategy")},
            actor=actor, hub=hub, provider=SimpleNamespace(choose=choose),
            reserve_call=reserve, remember_thread=remember,
        ))
        try:
            version = 0
            while version < 2:
                version = await hub.wait(game_id, version, timeout=25)
            lifecycle = await actor.inspect()
            self.assertEqual(["pilot:C"], lifecycle["pending_principals"])
            self.assertEqual(["A", "B"], [row["seat"] for row in received])
            self.assertEqual(["A strategy", "B strategy"], [row["advisory_profile"] for row in received])
            for data, seat, other in zip(received, ("A", "B"), ("B", "A"), strict=True):
                own_offer_refs = {row["id"] for row in data["context"]["hand"]}
                self.assertEqual(hand_refs[seat], own_offer_refs)
                self.assertTrue(hand_refs[other].isdisjoint(own_offer_refs))
                for private in hand_refs[other]:
                    self.assertNotIn(json.dumps(private), json.dumps(data))
            self.assertEqual(["pilot:A", "pilot:B"], [row["principal"] for row in session.commands])
            self.assertEqual(
                [(game_id, "A", "thread-A"), (game_id, "B", "thread-B")],
                [call.args for call in remember.call_args_list],
            )
            path = Path(directory) / "accepted-bot-commands"
            session.save(path)
            replay = replay_record(path, db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])
            await actor.pause("Test stop")
            hub.notify(game_id)
            await asyncio.wait_for(task, 8)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
