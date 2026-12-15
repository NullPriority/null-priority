from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from common import ROOT, keep_all, make_session
from quorune.carddb import CardDatabase
from quorune.choice_forms import build_action_form
from quorune.deck import DeckDefinition, DeckEntry
from quorune.protocol import apply_json_patch, view_hash
from quorune.record import authoritative_state_hash, replay_record
from quorune.runtime import GameActor, PilotPriorityWindow
from quorune.service import GameService
from quorune.turn_priority_model import PriorityWindowHolds
from scripts.build_test_database import build_fixture_database
from server.app import ProjectionHub
from server.codex_pilot_provider import PILOT_INSTRUCTIONS, CodexPilotProviderError
from server.codex_seat_runner import (
    _PilotFrame, _PilotPass, _UnusableReply, _decision_prompt, _full_decision_frame, _idle_main_phase_pass,
    _pass_option, _read_decision, _validate_response, run_codex_seats,
)
from server.store import StoreConflict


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
        return {"status": self.status, "state_revision": self.revision, "pending_principals": list(self.pending)}

    async def public_events(self, *, after, limit):
        self.public_reads += 1
        self.public_read.set()
        visible = [event for event in self.public_activity if event["id"] > after][:limit]
        return {"events": visible, "next_after": visible[-1]["id"] if visible else after, "has_more": False}

    async def observe(self, principal, *, full, cursor_key, include_lifecycle, include_pilot_priority=False):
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

    async def pilot_decision_is_current(self, principal, *, revision, decision_id, kind, capability):
        return (self.status == "active" and principal in self.pending and principal == f"pilot:{self.decision_actor}"
                and revision == self.revision and decision_id == "decision-secret"
                and capability == "capability-secret" and kind == self.kind)

    def progress_snapshot(self, principal):
        return {"last_command": {"queue_ms": 1, "execution_ms": 2, "persistence_ms": 3, "actor_ms": 6}}

    async def command(self, principal, envelope):
        self.commands.append((principal, envelope))
        self.status = "complete"
        self.hub.notify(self.game_id)
        return SimpleNamespace(ok=True, state_changed=True, code="accepted", state_revision=self.revision + 1)

    async def pause_codex(self, reason, *, principal, revision, decision_id):
        if (self.status != "active" or principal not in self.pending or revision != self.revision
                or decision_id not in (None, "decision-secret")):
            return {"status": self.status, "changed": False}
        self.pauses.append(reason)
        self.status = "paused"
        return {"status": self.status, "changed": True}

    async def drop_projection_cursor(self, cursor):
        self.dropped.append(cursor)


class CodexSeatRunnerBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def test_own_empty_main_does_not_float_mana_without_a_play(self):
        tap = {"id": "mana", "action": "activate", "mana_ability": True, "cost_summary": {"tap": 1}}
        actions = [{"id": "pass", "action": "pass"}, tap]
        base = {"principal": "pilot:A", "view_revision": 2, "decision": {
            "id": "d", "cap": "c", "kind": "priority", "actor": "A", "ctx": {},
            "allow": ["pass", "activate", "undo_mana", "cast", "play_land"],
        }}
        main = {"turn": {"phase": "precombat_main", "active": "A"}, "stack": []}
        for state, offers, expected in (
            (main, actions, "pass"),
            (main, actions + [{"id": "undo", "action": "undo_mana"}], None),
            (main, [actions[0], {**tap, "form": {"fields": [{"name": "choice"}]}}], None),
            (main, actions + [{"id": "cast", "action": "cast"}], None),
            (main, actions + [{"id": "land", "action": "play_land"}], None),
            (main, actions + [{**tap, "id": "pay", "cost_summary": {"tap": 1, "mana": 1}}], None),
            ({**main, "stack": [{"id": "s"}]}, actions, None),
            ({**main, "turn": {"phase": "precombat_main", "active": "B"}}, actions, None),
        ):
            with self.subTest(state=state, offers=len(offers), expected=expected):
                packet = {**base, "decision": {**base["decision"], "legal_actions": offers}, "state": state}
                self.assertEqual(expected, _idle_main_phase_pass(_read_decision(packet, "A"), packet, "A"))

    def setUp(self):
        self.hub = ProjectionHub()
        self.actor = _Actor(self.hub)
        self.provider = Mock()
        self.reserve = Mock(return_value=(None, 1, False, 0))
        self.remember = Mock()
        self.release = Mock()
        self.forget = Mock()

    async def _run_seat(self, slots=None):
        await run_codex_seats(
            game_id=self.actor.game_id, seats={"A": _profile()}, actor=self.actor, hub=self.hub,
            provider=self.provider, reserve_call=self.reserve, remember_thread=self.remember,
            release_call=self.release, forget_thread=self.forget, provider_slots=slots,
        )

    async def test_table_talk_is_advice_in_the_pilot_prompt_and_does_not_replace_offers(self):
        packet = (await self.actor.observe("pilot:A", full=True, cursor_key="fixture", include_lifecycle=True))["packet"]
        decision = _read_decision(packet, "A")
        note = {"from_seat": "B", "message": "Consider holding that land open."}
        prompt, payload = _full_decision_frame("A", packet, decision, "", {}, (), None, table_talk=[note])
        self.assertEqual([note], _prompt_data(prompt)["table_talk"])
        self.assertNotIn("table_talk", payload["context"])
        self.assertEqual("bottom", payload["offers"][0]["action"])
        self.assertIn("Table talk is advice", prompt)

    async def test_priority_prompt_deduplicates_only_the_same_ordered_stack_summary(self):
        self.actor.kind = "priority"
        self.actor.actions = [{"id": "pass", "action": "pass"}]
        self.actor.context = {"stack": [{"id": "s1", "controller": "B", "label": "Trigger"}]}
        capture = await self.actor.observe("pilot:A", full=True, cursor_key="fixture", include_lifecycle=True)
        packet = capture["packet"]
        packet["state"]["stack"] = [{"id": "s1", "ctl": "B", "label": "Trigger", "targets": ["A"]}]
        decision = _read_decision(packet, "A")
        result = _prompt_data(_decision_prompt("A", packet, decision, "", {}, (), None))
        self.assertNotIn("stack", result["context"])
        self.assertEqual(packet["state"]["stack"], result["game"]["stack"])
        self.actor.context["stack"][0]["hint"] = "Additional decision context"
        decision = _read_decision(packet, "A")
        result = _prompt_data(_decision_prompt("A", packet, decision, "", {}, (), None))
        self.assertEqual(self.actor.context["stack"], result["context"]["stack"])

    def test_warm_frame_reconstructs_only_the_current_view_and_retains_full_choices(self):
        old = {
            "seat": "A", "advisory_profile": "", "game": {"players": {"B": {
                "bf": [{"id": f"b{index}", "name": "Visible fixture permanent"} for index in range(80)],
                "known_top": [{"id": "previously-visible"}], "life": 40,
            }}},
            "events": [{"id": 1}], "public_activity": [], "definitions": [{"cid": "known"}],
            "offers": [{"action_index": 0, "action": "obsolete"}], "context": {},
        }
        current = {
            **old,
            "game": {"players": {"B": {"bf": old["game"]["players"]["B"]["bf"], "life": 39}}},
            "events": [{"id": 2}], "definitions": [],
            "offers": [{"action_index": 0, "action": "choose", "form": {"options": ["A:own"]}}],
            "context": {"private_options": ["A:own"]},
        }
        baseline = _PilotFrame("thread-A", 5, 11, old)
        inputs = {"thread_id": "thread-A", "generation": 5, "revision": 12, "full_prompt": json.dumps(current)}
        prompt = baseline.warm_prompt(current, **inputs)
        self.assertIsNotNone(prompt)
        self.assertIn(PILOT_INSTRUCTIONS, prompt.split("\n", 1)[0])
        self.assertLess(len(prompt), len(inputs["full_prompt"]))
        payload = json.loads(prompt.split("\n", 1)[1])
        fields = ("game", "events", "public_activity", "definitions")
        old_frame = {key: old[key] for key in fields}
        new_frame = {key: current[key] for key in fields}
        self.assertEqual(old_frame.keys(), new_frame.keys())
        self.assertEqual(new_frame, apply_json_patch(old_frame, payload["frame_patch"]))
        self.assertEqual(view_hash(old_frame), payload["base_frame"])
        self.assertEqual(view_hash(new_frame), payload["frame"])
        self.assertEqual(current["offers"], payload["offers"])
        self.assertEqual(current["context"], payload["context"])
        self.assertNotIn("obsolete", prompt)
        self.assertNotIn("previously-visible", prompt)
        for change in ({"generation": 6}, {"thread_id": "thread-B"}, {"revision": 11}):
            self.assertIsNone(baseline.warm_prompt(current, **{**inputs, **change}))
        self.assertIsNone(baseline.warm_prompt({**current, "seat": "B"}, **inputs))
        self.assertIsNone(baseline.warm_prompt({**current, "retry": {}}, **inputs))

    def test_warm_public_log_slides_only_over_exact_rows(self):
        rows = [{"id": i, "summary": f"Fixture activity {i}", "detail": {"amount": 1}} for i in range(60)]
        old = {
            "seat": "A", "advisory_profile": "Steady", "game": {"life": 40}, "events": [{"id": 11}],
            "definitions": [], "public_activity": rows[:48],
        }
        frame = _PilotFrame("thread-A", 0, 11, old)
        for shift, changed in ((1, False), (12, False), (1, True)):
            with self.subTest(shift=shift, changed=changed):
                activity = rows[shift:48 + shift]
                if changed:
                    activity[4] = {**activity[4], "detail": {"amount": True}}
                new = {**old, "game": {"life": 38}, "events": [{"id": 12}], "public_activity": activity}
                prompt = frame.warm_prompt(
                    new, thread_id="thread-A", generation=0, revision=12, full_prompt="x" * 50_000,
                )
                patch = json.loads(prompt.split("\n", 1)[1])["frame_patch"]
                fields = ("game", "events", "public_activity", "definitions")
                rebuilt = apply_json_patch({key: old[key] for key in fields}, patch)
                self.assertEqual(view_hash({key: new[key] for key in fields}), view_hash(rebuilt))
                if not changed:
                    activity_edits = [op for op in patch if op["path"].startswith("/public_activity/")]
                    self.assertEqual(2 * shift, len(activity_edits))
                    self.assertNotIn("Fixture activity 21", prompt)
                self.assertEqual(rows[:48], old["public_activity"])

    async def test_optional_stop_cannot_evict_history_or_definitions(self):
        packet = (await self.actor.observe(
            "pilot:A", full=True, cursor_key="fixture", include_lifecycle=True,
        ))["packet"]
        inputs = ("A", packet, _read_decision(packet, "A"), "", {"abcdef01": packet["defs"][0]},
                  ({"id": 3, "summary": "Public action"},), None)
        prompt, payload = _full_decision_frame(*inputs)
        with patch("server.codex_seat_runner._PREFERRED_PROMPT_WIRE_BYTES", len(json.dumps(prompt).encode())):
            self.assertEqual((prompt, payload), _full_decision_frame(*inputs, priority_pass={"stops": ["end_step"]}))

    async def test_quiet_pass_admission_rejects_intervening_activity_and_lost_authority(self):
        prior = PilotPriorityWindow("A", 20, 0, object(), 0)
        now = replace(prior, revision=21, events=3)
        events = [
            SimpleNamespace(code="decision.response", details={"action": "pass"}),
            SimpleNamespace(code="priority.pass"), SimpleNamespace(code="step.begin"),
        ]
        actor = SimpleNamespace(
            _worker=asyncio.current_task(), _pilot_priority_window=lambda seat: now,
            service=SimpleNamespace(session=SimpleNamespace(state=SimpleNamespace(
                events=events, stack=[], config=SimpleNamespace(manual_active_main_phase=False)))),
        )
        self.assertTrue(GameActor.pilot_pass_is_current(actor, now, prior))
        self.assertFalse(GameActor.pilot_pass_is_current(actor, now, replace(prior, policy_epoch=object())))
        self.assertFalse(GameActor.pilot_pass_is_current(actor, now, replace(prior, loop_version=1)))
        for code in ("stack.cast", "stack.resolve", "card.draw.private", "zone.move", "control.change",
                     "combat.attack", "unknown"):
            with self.subTest(code=code):
                events[-1].code = code
                self.assertFalse(GameActor.pilot_pass_is_current(actor, now, prior))
        events[-1].code = "step.begin"
        events[0].details["action"] = "choose"
        self.assertFalse(GameActor.pilot_pass_is_current(actor, now, prior))
        actor._pilot_priority_window = lambda seat: None
        self.assertFalse(GameActor.pilot_pass_is_current(actor, now, now))

    def test_warm_frame_falls_back_when_json_types_would_be_lost(self):
        old = {
            "seat": "A", "advisory_profile": "", "game": {"is_active": 1},
            "events": [], "public_activity": [], "definitions": [],
        }
        current = {**old, "game": {"is_active": True}}
        frame = _PilotFrame("thread-A", 0, 11, old)
        warm = frame.warm_prompt(current, thread_id="thread-A", generation=0, revision=12, full_prompt="x" * 5000)
        if warm is not None:
            patch = json.loads(warm.split("\n", 1)[1])["frame_patch"]
            self.assertIs(apply_json_patch(old, patch)["game"]["is_active"], True)

    def test_optional_stop_requires_exact_reviewed_activations_and_current_visible_facts(self):
        ctx = {"stack": []}
        single = {"id": "pass", "action": "pass"}
        single["form"] = build_action_form(single, decision_kind="priority", context=ctx)
        activation = {
            "id": "activate:x:a", "kind": "activate", "action": "activate", "from": "battlefield",
            "source": "x", "ability": "a", "seat": "A", "expiry_revision": 10, "proposal_fingerprint": "one",
            "cost_summary": {"tap": 1}, "target_schema": {"legal_refs": ["x"]},
            "form": {"v": 1, "fields": [{"name": "targets", "required": True}]},
        }
        packet = {
            "principal": "pilot:A", "view_revision": 10,
            "state": {
                "rev": 10, "event": 30, "game": {"id": "game"},
                "turn": {"seq": 2, "phase": "beginning", "step": "draw", "active": "B",
                         "priority": "A", "graveyard_activity": 3, "fast_empty_priority": True},
                "players": {"A": {"bf": [{"id": "x"}, {"id": "y", "at": "x"}]}, "B": {"bf": []}},
                "combat": {"atk": {}, "blk": {}}, "stack": [],
            },
            "decision": {
                "actor": "A", "id": "d", "cap": "c", "sim": 0, "kind": "priority", "ctx": ctx,
                "allow": ["pass", "activate", "cast", "undo_mana"], "legal_actions": [single, activation],
            },
        }
        window = PilotPriorityWindow("A", 10, 30, object(), 0)
        decision = _read_decision(packet, "A")
        first = _pass_option(window, packet, decision, {}, ())
        self.assertIsNotNone(first)
        from server.codex_seat_runner import _automatic_choice

        # Mana abilities and instants require an affirmative decision first.
        richer = deepcopy(packet)
        richer["state"]["players"]["A"]["hand"] = [{"id": "h"}]
        richer["decision"]["legal_actions"].extend([
            {**activation, "id": "mana", "mana_ability": True},
            {"id": "cast:h", "kind": "cast", "action": "cast", "seat": "A", "expiry_revision": 10,
             "from": "hand", "card": "h"},
        ])
        choices = _read_decision(richer, "A")
        extended = _pass_option(window, richer, choices, {}, ())
        self.assertIsNotNone(extended)
        self.assertEqual((None, None), _automatic_choice(choices, richer, "A", window, None, extended, None))
        quiet = deepcopy(packet)
        quiet["decision"]["legal_actions"] = [single]
        only = _read_decision(quiet, "A")
        self.assertEqual(("pass", None), _automatic_choice(only, quiet, "A", window, None, None, None))
        self.assertEqual((None, None), _automatic_choice(only, quiet, "A", None, None, None, None))
        grant = _PilotPass(first, "end_step", "thread", 1, 2)
        frame = _PilotFrame("thread", 2, 10, {})
        self.assertEqual(("pass", {}), _validate_response(_answer(0), decision, stops=first.stops))
        valid = '{"pass_until":"end_step"}'
        self.assertEqual(("pass", {"pass_until": "end_step"}), _validate_response(
            _answer(0, valid), decision, stops=first.stops,
        ))
        for index, text, stops in (
            (0, valid, ()), (1, valid, first.stops), (0, '{"pass_until":"draw"}', first.stops),
            (0, '{"pass_until":true}', first.stops), (0, '{"yield":"until_my_turn"}', first.stops),
            (0, '{"pass_until":"end_step","ignored_activation_ids":["x"]}', first.stops),
            (0, '{"pass_until":"end_step","pass_until":"postcombat_main"}', first.stops),
        ):
            with self.subTest(index=index, choices=text, stops=stops), self.assertRaises(_UnusableReply):
                _validate_response(_answer(index, text), decision, stops=stops)

        now = replace(window, revision=11, events=34)
        packet["view_revision"] = packet["state"]["rev"] = 11
        packet["state"]["turn"].update(phase="precombat_main", step="main")
        activation.update(expiry_revision=11, proposal_fingerprint="two")

        def option(current, boundary=now, defs=None, talk=()):
            return _pass_option(boundary, current, _read_decision(current, "A"), defs or {}, talk)

        same = option(packet)
        self.assertTrue(grant.covers(same, frame))
        self.assertFalse(grant.covers(same, replace(frame, generation=3)))
        self.assertFalse(grant.covers(same, replace(frame, thread_id="other")))
        self.assertFalse(grant.covers(option(packet, replace(now, loop_version=1)), frame))
        self.assertFalse(grant.covers(option(packet, replace(now, policy_epoch=object())), frame))
        self.assertFalse(grant.covers(option(packet, None), frame))
        self.assertFalse(grant.covers(option(packet, defs={"abcdef": {"n": "New"}}), frame))
        self.assertFalse(grant.covers(option(packet, talk=[{"message": "Wait"}]), frame))
        self.assertFalse(replace(grant, stop="precombat_main").covers(same, frame))
        for path, value in (
            (("state", "players", "A", "bf", 1, "at"), "z"),
            (("state", "players", "A", "bf", 0, "id"), "z"),
            (("state", "players", "A", "bf", 0, "ctr"), {"c": 1}),
            (("state", "players", "A", "bf", 0, "ctl"), "B"),
            (("state", "players", "B", "hand_n"), 5),
            (("state", "turn", "active"), "A"), (("state", "turn", "seq"), 3),
            (("state", "turn", "phase"), "unknown"), (("state", "turn", "step"), "draw"),
            (("state", "turn", "priority"), "B"), (("state", "turn", "graveyard_activity"), 4),
            (("state", "turn", "fast_empty_priority"), False), (("state", "combat", "atk"), {"x": "B"}),
            (("state", "stack"), [{"id": "spell", "targets": ["x"]}]),
            (("decision", "kind"), "combat.attackers"), (("decision", "kind"), "search.choose"),
            (("decision", "ctx", "manual_main_priority"), True), (("decision", "ctx", "counterable_spells"), ["s"]),
            (("decision", "legal_actions", 0, "form", "fields", 0, "required"), True),
            (("decision", "legal_actions", 1, "target_schema", "legal_refs"), ["y"]),
            (("decision", "legal_actions", 1, "form", "fields", 0, "required"), False),
            (("decision", "legal_actions", 1, "cost_summary"), {"tap": 1, "life": 2}),
            (("decision", "legal_actions", 1, "mana_ability"), True),
            (("decision", "legal_actions", 1, "source"), "y"),
        ):
            with self.subTest(change=path, value=value):
                changed = deepcopy(packet)
                target = changed
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.assertFalse(grant.covers(option(changed), frame))
        for action in ("cast", "undo_mana", "activate"):
            changed = deepcopy(packet)
            changed["decision"]["legal_actions"].append({"id": "new", "action": action})
            self.assertFalse(grant.covers(option(changed), frame))

    async def test_large_prompt_keeps_the_live_stack_and_complete_legal_offers(self):
        capture = await self.actor.observe("pilot:A", full=True, cursor_key="fixture", include_lifecycle=True)
        packet = capture["packet"]
        packet["state"]["stack"] = [{
            "id": "stack-1", "label": "Fixture ability", "ctl": "B", "targets": ["A"],
            "trace": {"history": "x" * 80_000},
        }]
        packet["state"]["players"]["B"]["bf"] = [
            {"id": f"B{index}", "n": "Fixture public permanent " + "x" * 420}
            for index in range(140)
        ]
        decision = _read_decision(packet, "A")
        prompt = _decision_prompt("A", packet, decision, "", {}, (), None)
        self.assertGreater(len(prompt), 52 * 1024)
        source = _prompt_data(prompt)
        self.assertEqual(
            [{"id": "stack-1", "label": "Fixture ability", "ctl": "B", "targets": ["A"]}],
            source["game"]["stack"],
        )
        self.assertEqual(140, len(source["game"]["players"]["B"]["bf"]))
        self.assertEqual(decision.actions[0]["form"], source["offers"][0]["form"])
        self.assertEqual(0, source["offers"][0]["action_index"])

    async def test_codex_presents_detected_loop_before_requesting_model_consent(self):
        observed_consent = asyncio.Event()
        responses = []
        shortcut = {
            "id": "fixture-loop", "revision": self.actor.revision, "stage": "offer",
            "proposer": "A", "target": "B", "max_repeats": 4, "repeat_count": None,
            "opponents": ["B"], "responses": {},
        }

        async def loop_shortcut(principal, response=None):
            if response is not None:
                responses.append((principal, response))
                shortcut.update(stage="consent", repeat_count=response["repeat_count"])
                self.hub.notify(self.actor.game_id)
            elif shortcut["stage"] == "consent":
                observed_consent.set()
            return dict(shortcut)

        self.actor.loop_shortcut = loop_shortcut
        runner = asyncio.create_task(self._run_seat())
        try:
            await asyncio.wait_for(observed_consent.wait(), 3)
            self.assertEqual([("pilot:A", {"id": "fixture-loop", "repeat_count": 4})], responses)
            self.assertEqual([], self.actor.commands)
            self.provider.choose.assert_not_called()
        finally:
            self.actor.status = "complete"
            self.hub.notify(self.actor.game_id)
            await asyncio.wait_for(runner, 3)

    async def test_uses_a_structured_payload_and_keeps_transport_authority_server_side(self):
        self.provider.choose.return_value = (_answer(0, '{"cards":["A:card"]}'), "thread-A")
        with self.assertLogs("server.codex_seat_runner", level="DEBUG") as logs:
            await asyncio.wait_for(self._run_seat(), 3)
        timing = " ".join(logs.output)
        self.assertRegex(timing, r"utc_ms=\d+ revision=12 action=other ")
        self.assertIn("thread_store_ms=", timing)
        self.assertIn("actor_persistence_ms=3", timing)
        for private in ("A-only hand", "thread-A", "A:card", "capability-secret", self.actor.game_id):
            self.assertNotIn(private, timing)
        call = self.provider.choose.call_args.kwargs
        prompt = call["prompt"]
        for secret in ("decision-secret", "capability-secret", "bottom-opaque", self.actor.game_id):
            self.assertNotIn(secret, prompt)
        data = _prompt_data(prompt)
        self.assertEqual((2, "A", "advisory"), (data["version"], data["seat"], data["advisory_profile"]))
        self.assertEqual(0, data["offers"][0]["action_index"])
        self.assertEqual("A-only hand", data["definitions"][0]["n"])
        self.assertIs(False, call["schema"]["additionalProperties"])
        principal, command = self.actor.commands[0]
        self.assertEqual(("pilot:A", "decision-secret", "bottom-opaque", "capability-secret", 11),
                         (principal, command.decision_id, command.action_id, command.capability,
                          command.expected_view_revision))
        self.assertEqual({"cards": ["A:card"]}, command.choices)
        self.reserve.assert_called_once_with(self.actor.game_id, "A")
        self.assertEqual(1, len(self.actor.observations))

    async def test_two_commander_zone_offers_retry_an_invalid_index_from_fresh_projection(self):
        self.actor.kind = "state.commander_zone"
        self.actor.context = {"origin": "graveyard", "commander": "A:card"}
        self.actor.actions = [{"id": "command", "action": "choose"}, {"id": "remain", "action": "choose"}]
        self.reserve.side_effect = [(None, 201, False, 4), ("thread-A", 202, False, 4)]
        self.provider.choose.side_effect = [(_answer(-1), "thread-A"), (_answer(0), "thread-A")]
        await asyncio.wait_for(self._run_seat(), 3)
        self.assertEqual(2, self.provider.choose.call_count)
        self.assertEqual(2, sum(full for _principal, full, _cursor, _lifecycle in self.actor.observations))
        self.assertEqual([], self.actor.pauses)
        for request in self.provider.choose.call_args_list:
            prompt = _prompt_data(request.kwargs["prompt"])
            self.assertEqual("state.commander_zone", prompt["decision_kind"])
            self.assertEqual([0, 1], [row["action_index"] for row in prompt["offers"]])
        first, second = [_prompt_data(call.kwargs["prompt"]) for call in self.provider.choose.call_args_list]
        self.assertNotIn("retry", first)
        self.assertEqual("action_not_offered", second["retry"]["reason"])
        self.forget.assert_not_called()
        (principal, chosen), = self.actor.commands
        self.assertEqual(("pilot:A", "command", {}), (principal, chosen.action_id, chosen.choices))

    async def test_two_unusable_replies_spend_only_the_final_attempt_in_a_fresh_chat(self):
        self.reserve.side_effect = [(None, 201, False, 4), ("old-chat", 202, False, 4), (None, 203, False, 5)]
        self.provider.choose.side_effect = [
            (_answer(-1), "old-chat"),
            (_answer(0, '{"cards":["A:card"],"private":"untrusted-previous-reply"}'), "old-chat"),
            (_answer(0, '{"cards":["A:card"]}'), "new-chat"),
        ]
        await asyncio.wait_for(self._run_seat(), 3)
        calls = [call.kwargs for call in self.provider.choose.call_args_list]
        self.assertEqual([None, "old-chat", None], [call["thread_id"] for call in calls])
        prompts = [_prompt_data(call["prompt"]) for call in calls]
        self.assertNotIn("retry", prompts[0])
        self.assertEqual(
            ["action_not_offered", "invalid_choices"],
            [prompt["retry"]["reason"] for prompt in prompts[1:]],
        )
        self.assertNotIn("untrusted-previous-reply", calls[2]["prompt"])
        self.assertNotIn("capability-secret", calls[2]["prompt"])
        self.forget.assert_called_once_with(self.actor.game_id, "A", "old-chat", 202, 4)
        self.remember.assert_called_with(self.actor.game_id, "A", "new-chat", 203, 5)
        self.assertEqual(1, len(self.actor.commands))
        self.assertFalse(self.actor.pauses)

    async def test_same_decision_command_rejection_sends_only_closed_feedback(self):
        accepted = self.actor.command
        rejection_codes = iter(["invalid_choices", "action_rejected", None])
        self.reserve.side_effect = [("old-chat", 1, False, 0), ("old-chat", 2, False, 0), (None, 3, False, 1)]
        self.provider.choose.side_effect = [
            (_answer(0, '{"cards":["A:card"]}'), thread)
            for thread in ("old-chat", "old-chat", "new-chat")
        ]

        async def command(principal, envelope):
            code = next(rejection_codes)
            if code:
                return SimpleNamespace(ok=False, state_changed=False, code=code, summary="private receipt details")
            return await accepted(principal, envelope)

        with patch.object(self.actor, "command", side_effect=command):
            await asyncio.wait_for(self._run_seat(), 3)
        calls = [call.kwargs for call in self.provider.choose.call_args_list]
        self.assertEqual(["old-chat", "old-chat", None], [call["thread_id"] for call in calls])
        for call in calls[1:]:
            self.assertEqual("command_rejected", _prompt_data(call["prompt"])["retry"]["reason"])
            self.assertNotIn("private receipt details", call["prompt"])
        self.forget.assert_called_once_with(self.actor.game_id, "A", "old-chat", 2, 0)
        self.assertEqual(1, len(self.actor.commands))

    async def test_replacement_cannot_rebind_the_retired_chat(self):
        self.reserve.side_effect = [("old-chat", 1, False, 0), ("old-chat", 2, False, 0), (None, 3, False, 1)]
        self.provider.choose.side_effect = [
            (_answer(-1), "old-chat"),
            (_answer(-1), "old-chat"),
            (_answer(0, '{"cards":["A:card"]}'), "old-chat"),
        ]
        await asyncio.wait_for(self._run_seat(), 3)
        self.forget.assert_called_once_with(self.actor.game_id, "A", "old-chat", 2, 0)
        self.assertEqual(2, self.remember.call_count)
        self.assertFalse(self.actor.commands)
        self.assertEqual(
            ["Codex seat A paused because its Codex thread identity could not be verified."], self.actor.pauses,
        )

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
        self.remember.assert_called_once_with(self.actor.game_id, "A", "thread-A", 1, 0)
        self.release.assert_not_called()
        self.assertEqual([("pilot:A", True, self.actor.dropped[0], True)], self.actor.observations)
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
                self.reserve.side_effect = [(None, 1, False, 0), ("thread-A", 2, False, 0), (None, 3, False, 1)]
                self.provider.choose.side_effect = [
                    (response, "thread-A"), (response, "thread-A"), (response, "thread-fresh"),
                ]
                await asyncio.wait_for(self._run_seat(), 3)
                self.assertFalse(self.actor.commands)
                self.assertEqual("Codex seat A paused because Codex did not return a usable choice after 3 attempts.",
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
            return None, call_count, False, 0

        def release(game_id, seat, used_count, generation):
            nonlocal call_count
            self.assertNotEqual(event_loop_thread, threading.get_ident())
            self.assertEqual((self.actor.game_id, "A", call_count, 0), (game_id, seat, used_count, generation))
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

    async def test_missing_reservation_or_foreign_decision_stops_without_invoking_provider(self):
        self.reserve.return_value = None
        await asyncio.wait_for(self._run_seat(), 3)
        self.assertIn("seat reservation was unavailable", self.actor.pauses[-1])
        self.actor.status = "active"
        self.actor.decision_actor = "B"
        await asyncio.wait_for(self._run_seat(), 3)
        self.assertIn("could not be read safely", self.actor.pauses[-1])
        self.provider.choose.assert_not_called()
        self.assertFalse(self.actor.commands)

    async def test_loop_ballot_defaults_only_on_connection_failure_and_preserves_a_hold(self):
        failure = CodexPilotProviderError("transport failed", stage="connect")
        for replies, expected, calls, intervention_ref in (
            ([failure], {"pass_repeats": 12}, 1, None),
            ([(_answer(0, '{"pass_repeats":0}'), "thread-A")],
             {"pass_repeats": 0, "hold_after": True}, 1, None),
            ([(_answer(0, '{"pass_repeats":4,"intervention_ref":"A7"}'), "thread-A")],
             {"pass_repeats": 4, "hold_after": True}, 1, "A7"),
            ([CodexPilotProviderError("invalid response", stage="response")] * 3, None, 3, None),
        ):
            with self.subTest(expected=expected):
                self.actor.status = "active"
                self.provider.choose.reset_mock()
                self.provider.choose.side_effect = replies
                responses = []
                shortcut = {
                    "id": "fixture-loop", "revision": self.actor.revision, "stage": "consent",
                    "proposer": "D", "target": "A", "repeat_count": 12,
                    "opponents": ["A"], "responses": {},
                }

                async def loop_shortcut(principal, response=None, *, intervention=None):
                    if response is not None:
                        self.assertEqual(response.get("hold_after", False), intervention is not None)
                        if intervention is not None:
                            self.assertEqual(intervention_ref, intervention.source_ref)
                        responses.append((principal, response))
                        self.actor.status = "complete"
                    return dict(shortcut)

                async def fail_ballot(principal, proposal_id):
                    responses.append((principal, None))
                    self.actor.status = "complete"

                self.actor.loop_shortcut = loop_shortcut
                self.actor.fail_loop_ballot = fail_ballot
                await asyncio.wait_for(self._run_seat(), 3)
                ballot = {"id": "fixture-loop", **expected} if expected is not None else None
                self.assertEqual([("pilot:A", ballot)], responses)
                self.assertEqual(calls, self.provider.choose.call_count)
                self.assertFalse(self.actor.commands)


    async def test_provider_failure_uses_a_fixed_pause_reason_and_no_fallback(self):
        self.reserve.side_effect = [("same-thread", count, False, 0) for count in (1, 2, 3)]
        self.provider.choose.side_effect = CodexPilotProviderError(
            "credential-secret and provider prompt", stage="turn/completed",
        )
        await asyncio.wait_for(self._run_seat(), 3)
        self.assertFalse(self.actor.commands)
        self.forget.assert_not_called()
        calls = [call.kwargs for call in self.provider.choose.call_args_list]
        self.assertEqual(["same-thread"] * 3, [call["thread_id"] for call in calls])
        self.assertTrue(all("retry" not in _prompt_data(call["prompt"]) for call in calls))
        self.assertEqual(["Codex seat A paused because Codex could not finish a decision after 3 attempts."], self.actor.pauses)
        self.assertEqual(1, self.hub.version(self.actor.game_id))

    async def test_resume_failure_retries_fresh_chat_from_the_same_authorized_state(self):
        self.reserve.side_effect = [("old-thread", 201, False, 4), (None, 202, False, 5)]
        self.provider.choose.side_effect = [
            CodexPilotProviderError("private provider error", stage="thread/resume", renew_thread=True),
            (_answer(0, '{"cards":["A:card"]}'), "fresh-thread"),
        ]
        with self.assertLogs("server.codex_seat_runner", level="WARNING") as log:
            await asyncio.wait_for(self._run_seat(), 3)
        self.assertIn("stage=thread/resume", log.output[0])
        self.assertNotIn("private provider error", log.output[0])
        self.forget.assert_called_once_with(self.actor.game_id, "A", "old-thread", 201, 4)
        self.remember.assert_called_once_with(self.actor.game_id, "A", "fresh-thread", 202, 5)
        first, second = [call.kwargs for call in self.provider.choose.call_args_list]
        self.assertEqual(("old-thread", None), (first["thread_id"], second["thread_id"]))
        self.assertEqual(first["prompt"], second["prompt"])
        self.assertEqual(1, len(self.actor.commands))
        self.assertFalse(self.actor.pauses)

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
    async def test_explicit_priority_stop_preserves_actions_and_replay_and_cancels_at_admission(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        database = directory / "priority.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "announced-treasure-sacrifice-cards.json",
            "counter-qualified-zone-cards.json",
        )], database)
        db = CardDatabase(database)
        self.addCleanup(db.close)
        commander = "Generic Bound Commander"
        deck = DeckDefinition("Priority", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Swamp", 20), DeckEntry("Carrion Feeder", 10),
        ], [commander])
        all_steps = ["upkeep", "draw", "precombat_main", "beginning_combat", "declare_attackers",
                     "end_combat", "postcombat_main", "end_step"]
        prepared = {}
        for mode, expected in (
            ("once", all_steps), ("until", ["upkeep", "draw", "end_step"]),
            ("hold", all_steps[:2] + all_steps[3:]), ("rotated", all_steps), ("edit", all_steps),
        ):
            with self.subTest(mode=mode):
                session = make_session(
                    db, deck, deck, seed=577322, players=2, auto_pass_empty=True, prepared_rules_by_players=prepared,
                )
                keep_all(session)
                service = GameService(session)
                # Develop a real, optional sacrifice activation and pass to B.
                for name in ("play_land", "cast", *("pass",) * 6):
                    offers = service.observe("pilot:A", full=True)["decision"]["legal_actions"]
                    selected = next(row["id"] for row in offers if row["action"] == name)
                    result = session.act("pilot:A", {"action_id": selected, **({"pay": "auto"} if name == "cast" else {})})
                    self.assertTrue(result.ok, result.summary)
                hub = ProjectionHub()
                actor = GameActor(service, publish_command_change=hub.notify)
                if mode == "hold":
                    await actor.configure_priority_window_holds("A", PriorityWindowHolds(
                        (), False, seat_steps=(("B", ("beginning_combat",)),),
                    ))
                requests = []
                calls = {"A": 0, "B": 0}
                submitted = []
                command = actor.command

                async def submit(principal, envelope, **kwargs):
                    if mode == "edit" and len(submitted) == 3:
                        # An edit back to identical settings racing the fourth command
                        # still cancels its consent before the actor can apply the pass.
                        await actor.configure_priority_window_holds("A", PriorityWindowHolds((), True))
                        await actor.configure_priority_window_holds("A", PriorityWindowHolds((), False))
                    submitted.append((principal, envelope))
                    return await command(principal, envelope, **kwargs)

                def reserve(_, seat):
                    calls[seat] += 1
                    return f"thread-{seat}", calls[seat], False, 0

                def require_thread(_, seat, thread, used, generation):
                    if mode == "rotated" and len(submitted) == 4:
                        raise StoreConflict("Thread rotated")

                def choose(**kwargs):
                    data = _prompt_data(kwargs["prompt"])
                    turn = data["game"]["turn"]
                    step = turn["phase"] if turn["step"] == "main" else turn["step"]
                    if data["seat"] == "A":
                        requests.append((step, data))
                    choice = '{"pass_until":"end_step"}' if mode != "once" and step == "draw" else "{}"
                    index = next(row["action_index"] for row in data["offers"] if row["action"] == "pass")
                    return _answer(index, choice), f"thread-{data['seat']}"

                task = asyncio.create_task(run_codex_seats(
                    game_id=actor.game_id, seats={"A": _profile(), "B": _profile()}, actor=actor,
                    hub=hub, provider=SimpleNamespace(choose=choose), reserve_call=reserve, remember_thread=Mock(),
                    require_thread=require_thread,
                ))
                try:
                    version = 0
                    with patch.object(actor, "command", submit):
                        while version < 10:
                            version = await hub.wait(actor.game_id, version, timeout=20)
                        self.assertEqual(["pilot:B"], (await actor.inspect())["pending_principals"])
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    await actor.close()
                self.assertEqual(expected, [step for step, _ in requests])
                self.assertEqual({"A": len(expected), "B": 2}, calls)
                self.assertIn("end_step", requests[1][1]["priority_pass"]["stops"])
                self.assertNotIn("priority_pass", requests[-1][1])
                self.assertTrue(all(env.action_id == "pass" and not env.choices for _, env in submitted))
                self.assertEqual(10 + int(mode in {"rotated", "edit"}), len(submitted))
                self.assertEqual(20, len(session.commands))
                self.assertNotIn("pass_until", json.dumps(session.commands))
                if mode == "until":
                    end = requests[-1][1]
                    self.assertEqual(["decision.response"] * 6, [row["c"] for row in end["events"]])
                    self.assertNotIn("card.draw.private", json.dumps(requests))
                    self.assertTrue(end["game"]["players"]["A"]["bf"])
                    self.assertEqual(["pass", "activate", "concede"], [row["action"] for row in end["offers"]])
                    path = directory / "priority-record"
                    session.save(path)
                    replay = replay_record(path, db, verify=True)
                    self.assertTrue(replay["ok"], replay)
                    self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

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
        initial = await actor.observe("pilot:A", full=True)
        observed = initial["decision"]
        boundary = {"revision": initial["view_revision"], "decision_id": observed["id"],
                    "kind": observed["kind"], "capability": observed["cap"]}
        self.assertTrue(await actor.pilot_decision_is_current("pilot:A", **boundary))
        self.assertFalse(await actor.pilot_decision_is_current("pilot:B", **boundary))
        self.assertFalse(await actor.pilot_decision_is_current("spectator", **boundary))
        self.assertFalse(await actor.pilot_decision_is_current(
            "pilot:A", **{**boundary, "revision": boundary["revision"] + 1},
        ))
        self.assertFalse(await actor.pilot_decision_is_current(
            "pilot:A", **{**boundary, "capability": "invalid"},
        ))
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

        reserve = Mock(return_value=(None, 1, False, 0))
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
            self.assertFalse(await actor.pilot_decision_is_current("pilot:A", **boundary))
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
                [(game_id, "A", "thread-A", 1, 0), (game_id, "B", "thread-B", 1, 0)],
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
