import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import DB_PATH, ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.loop_shortcut import LoopIntervention, LoopShortcut, _actions, _repeated_action_suffix
from quorune.loop_native_forecast import NativeForecastBoundary, NativeLoopForecast
from quorune.record import authoritative_state_hash
from quorune.review_artifacts import write_review_artifacts
from quorune.persistence import DirectoryGamePersistence
from quorune.runtime import GameActor
from quorune.service import GameService
from quorune.session import CommanderSession
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from server.app import ServerRuntime
from server.codex_seat_runner import _UnusableReply, _shortcut_decision, _validate_response


def demonstrated_counter_token_cycle(fixture, *, observer_in_hand=False):
    game = fixture.session(7126646)
    fixture.add(game.engine, "Synthetic Green Counter Standard")
    oak = fixture.add(game.engine, "Scurry Oak")
    seed = fixture.add(game.engine, "Elvish Mystic", zone="hand")
    observer = fixture.add(game.engine, "All Will Be One", zone="hand") if observer_in_hand else None
    fixture.prepare(game, mana={"G": 1})
    fixture.checkpoint(game)
    cast, = (row for row in _actions(game, "A") if row.get("card") == seed.ref)
    fixture.assertTrue(game.act("pilot:A", {"action_id": cast["id"], "pay": "auto"}).ok)
    choices = 0
    for _ in range(45):
        principal, = game.pending_principals()
        kind = game.state.pending_decision.kind
        if kind == "semantic.target":
            offer, = _actions(game, "A", decision_kind=kind)
            group, = offer["target_schema"]["groups"]
            response = {"action_id": "choose", "targets": {group["id"]: [oak.ref]}}
            choices += 1
        elif kind == "semantic.choice":
            response = {"action_id": "choose", "choice": "apply"}
        else:
            fixture.assertEqual("priority", kind)
            response = {"action_id": "pass"}
        accepted = game.act(principal, response)
        fixture.assertTrue(accepted.ok, accepted.summary)
        if choices == 3:
            break
    fixture.assertEqual(3, choices)
    return game, oak, observer


class LoopShortcutTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "loop-shortcut-fixtures.sqlite3"
        build_fixture_database([ROOT / "tests" / "fixtures" / name for name in (
            "darkness-crystal-linked-cards.json", "enchanted-player-static-cards.json",
            "mikaeus-unhallowed-cards.json", "activation-view-equivalence-cards.json", "loop-token-cards.json",
            "countered-ability-activation-lock-cards.json", "fixed-triggered-mana-cards.json",
            "self-cast-restriction-cards.json", "empty-permanent-cards.json",
            "opponent-life-gain-to-loss-cards.json", "ability-source-counter-cards.json",
            "soulbond-cards.json", "untargeted-untap-cards.json", "attacking-token-result-cards.json",
            "mixed-counter-recipient-replacement-cards.json", "announced-populate-cards.json",
            "event-player-optional-entry-loss-cards.json", "urza-saga-pinned-cards.json",
            "temporary-keyword-removal-cards.json", "typed-trigger-participation-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Loop witnesses", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def pass_table(self):
        game = self.session(330_921_023)
        self.prepare(game)
        self.checkpoint(game)
        return game

    def test_pass_plan_requires_common_meaning_and_final_vote(self):
        from quorune.loop_consent import RepeatPasses, ShortcutPlan
        from quorune.loop_shortcut import _detached_session
        from quorune.turn_priority_model import PriorityWindowHolds

        game = self.pass_table()
        explicit = _detached_session(game)
        before = authoritative_state_hash(game.state)
        plan = ShortcutPlan(game, "pilot:A", (RepeatPasses(1, ("A", "B")),))
        with self.assertRaisesRegex(ValueError, "interpretations"):
            plan.vote(game, "pilot:B", ("A",))
        for seat in "BC":
            plan.vote(game, f"pilot:{seat}", ("A", "B"))
        with self.assertRaisesRegex(ValueError, "remaining"):
            plan.commit(game)
        self.assertEqual(before, authoritative_state_hash(game.state))
        plan.vote(game, "pilot:D", ("A", "B"))
        plan.commit(game)
        self.assertEqual("C", game.state.priority_player)
        holds = {seat: PriorityWindowHolds((), True) for seat in "ABCD"}
        for seat in "AB":
            self.assertTrue(explicit.act(
                f"pilot:{seat}", {"action_id": "pass"}, priority_window_holds=holds,
            ).ok)
        self.assertEqual(authoritative_state_hash(explicit.state), authoritative_state_hash(game.state))
        with self.assertRaisesRegex(ValueError, "closed"):
            plan.commit(game)
        self.replay(game, load=True)

    def test_nested_pass_shortening_binds_new_choice_atomically(self):
        from quorune.loop_consent import RepeatPasses, ShortcutPlan

        game = self.pass_table()
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        parts = (RepeatPasses(2, (RepeatPasses(1, ("A", "B")), "C", "D")),)
        plan = ShortcutPlan(game, "pilot:A", parts)
        with self.assertRaisesRegex(ValueError, "turn"):
            plan.vote(game, "pilot:C", parts)
        plan.vote(game, "pilot:B", parts, stop=5)
        self.assertEqual(5, plan.stop)
        self.assertIsNone(plan.ballot(game, "spectator"))
        self.assertIsNone(plan.ballot(game, "pilot:D"))
        self.assertEqual(tuple("ABCDA"), plan.ballot(game, "pilot:C"))
        with self.assertRaisesRegex(ValueError, "earlier"):
            plan.vote(game, "pilot:C", tuple("ABCDA"), stop=6)
        with self.assertRaisesRegex(ValueError, "earlier"):
            plan.vote(game, "pilot:C", tuple("ABCDA"), stop=1)
        plan.vote(game, "pilot:C", tuple("ABCDA"), stop=2)
        self.assertEqual(2, plan.stop)
        plan.vote(game, "pilot:D", ("A", "B"))
        for response in ({"action_id": "pass"}, {"a": "p"}, {"action": "pass"}):
            with self.assertRaisesRegex(ValueError, "different"):
                plan.commit(game, principal="pilot:C", response=response)
        with self.assertRaisesRegex(ValueError, "shortening"):
            plan.commit(game, principal="pilot:B", response={"action_id": "concede"})
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))
        plan.commit(game, principal="pilot:C", response={
            "action_id": "concede", "choices": {"confirm_concede": True},
        })
        self.assertFalse(game.state.players["C"].in_game)
        self.assertEqual(["A", "B", "C"], [row["seat"] for row in game.decisions[before[2]:]])
        self.replay(game, load=True)

    def test_pass_plan_refusal_illegal_offer_and_stale_boundary(self):
        from quorune.loop_consent import RepeatPasses, ShortcutPlan

        game = self.pass_table()
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        for parts in ((), ("A", "C"), ("A", {"if_draw": "pass"}),
                      (RepeatPasses(True, ("A",)),), (RepeatPasses(513, ("A",)),)):
            with self.subTest(parts=parts), self.assertRaises(ValueError):
                ShortcutPlan(game, "pilot:A", parts)
        with self.assertRaisesRegex(ValueError, "priority holder"):
            ShortcutPlan(game, "pilot:B", ("B",))
        plan = ShortcutPlan(game, "pilot:A", ("A",))
        plan.vote(game, "pilot:B", None)
        with self.assertRaisesRegex(ValueError, "closed"):
            plan.commit(game)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))
        plan = ShortcutPlan(game, "pilot:A", ("A",))
        for seat in "BCD":
            plan.vote(game, f"pilot:{seat}", ("A",))
        self.assertTrue(game.act("pilot:A", {"action_id": "pass"}).ok)
        changed = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        with self.assertRaisesRegex(ValueError, "stale"):
            plan.commit(game)
        self.assertEqual(changed, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))

    def test_ten_repeat_offer_three_approved_or_refused(self):
        for count in (0, 3):
            with self.subTest(count=count):
                game, owner, _, _ = self.demonstrated_loop()
                key = {"id": owner.view(game, "pilot:A")["id"]}
                before = authoritative_state_hash(game.state)
                life = game.state.players["B"].life
                proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 10})
                owner.respond(game, "pilot:B", {**key, "pass_repeats": count})
                if count:
                    for seat in "CD":
                        owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 10})
                self.assertEqual(before, authoritative_state_hash(game.state))
                owner.execute_approved(game, proposal, {})
                self.assertEqual(count, proposal.completed_repeats)
                self.assertEqual(("B",), proposal.held)
                self.assertEqual(life - count, game.state.players["B"].life)
                if count:
                    self.replay(game, load=True)
                else:
                    self.assertEqual(before, authoritative_state_hash(game.state))

    def test_pass_ballot_wraps_around_proposer(self):
        from quorune.loop_consent import ShortcutPlan

        game = self.pass_table()
        self.assertTrue(game.act("pilot:A", {"action_id": "pass"}).ok)
        plan = ShortcutPlan(game, "pilot:B", ("B",))
        with self.assertRaisesRegex(ValueError, "turn"):
            plan.vote(game, "pilot:A", ("B",))
        for seat in "CDA":
            plan.vote(game, f"pilot:{seat}", ("B",))
        plan.commit(game)
        self.assertEqual("C", game.state.priority_player)
        self.replay(game, load=True)

    def test_pass_plan_rejects_private_scry_endpoint(self):
        from quorune.loop_consent import ShortcutPlan

        game, _, _ = self.demonstrated_deferred_damage_loop()
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        with self.assertRaisesRegex(ValueError, "ordinary priority"):
            ShortcutPlan(game, "pilot:A", tuple("ABCD"))
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))
        self.assertEqual(3, len(game.state.stack))
        self.assertEqual("A", game.state.priority_player)

    def test_nested_pass_plan_crosses_end_step_into_next_upkeep(self):
        from quorune.loop_consent import RepeatPasses, ShortcutPlan
        from quorune.turn_step_owner import TURN_STEPS

        game = self.session(330_921_023)
        self.prepare(game)
        game.engine.permissions.invalidate_current()
        state = game.state
        state.pending_decision = None
        state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        state.phase, state.step = "ending", "end_step"
        state.priority_passes = []
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        parts = (RepeatPasses(1, (RepeatPasses(1, ("A", "B")), "C", "D")),)
        plan = ShortcutPlan(game, "pilot:A", parts)
        for seat in "BCD":
            plan.vote(game, f"pilot:{seat}", tuple("ABCD"))
        plan.commit(game)
        self.assertEqual(("B", "upkeep", "B"),
                         (game.state.active_player, game.state.step, game.state.priority_player))
        self.replay(game, load=True)

    def demonstrated_loop(self, *, life=None, borrowed=False, mana_only=False, response_card=None):
        game = self.session(330_921_023)
        self.add(game.engine, "Mikaeus, the Unhallowed")
        feeder = self.add(game.engine, "Carrion Feeder")
        ballista = self.add(game.engine, "Walking Ballista")
        ballista.counters["+1/+1"] = 1
        if mana_only:
            self.add(game.engine, "Plains", seat="B")
        if response_card is not None:
            self.add(game.engine, "Island", seat="C")
            self.add(game.engine, response_card, seat="C", zone="hand", ref="held-instant")
        if borrowed:
            land = self.add(game.engine, "Plains", seat="B", ref="borrowed-land")
            game.engine.change_control(land.object_id, "A", reason="Prepare controlled opponent card")
            outgoing = self.add(game.engine, "Plains", seat="A", ref="loaned-land")
            game.engine.change_control(outgoing.object_id, "B", reason="Prepare departing controller")
        self.prepare(game)
        for seat, total in (life or {}).items():
            game.state.players[seat].life = total
        self.checkpoint(game)
        shortcut = LoopShortcut()
        self.assertIsNone(shortcut.view(game, "pilot:A"))
        for _ in range(2):
            self.play_resolved_damage_repeat(game, feeder, ballista)
        return game, shortcut, feeder, ballista

    def play_resolved_damage_repeat(self, game, feeder, ballista):
        ping = next(row for row in _actions(game, "A") if row.get("source") == ballista.ref
                    and (row.get("cost_summary") or {}).get("remove_source_counter"))
        group = ping["target_schema"]["groups"][0]["id"]
        result = game.act("pilot:A", {
            "action_id": ping["id"], "choices": {"targets": {group: ["B"]}},
        })
        self.assertTrue(result.ok, result.summary)
        sacrifice = next(row for row in _actions(game, "A") if row.get("source") == feeder.ref
                         and (row.get("cost_summary") or {}).get("choose_cost"))
        result = game.act("pilot:A", {
            "action_id": sacrifice["id"], "choices": {"cost_cards": [ballista.ref]},
        })
        self.assertTrue(result.ok, result.summary)
        while game.state.stack:
            result = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)

    def demonstrated_deferred_damage_loop(self, *, target_life=160, queue_damage=False, holds=None, two_counters=False):
        game = self.session(330921025)
        self.add(game.engine, "Mikaeus, the Unhallowed")
        outlet = self.add(game.engine, "Viscera Seer")
        ballista = self.add(game.engine, "Walking Ballista")
        if two_counters:
            self.add(game.engine, "Lae'zel, Vlaakith's Champion")
        ballista.counters["+1/+1"] = 2 if two_counters else 1
        self.prepare(game)
        if holds:
            from dataclasses import replace

            game.state.config = replace(game.state.config, auto_pass_empty_priority=True)
        game.state.players["B"].life = target_life
        self.checkpoint(game)

        def pass_until(stack_size):
            for _ in range(12):
                if len(game.state.stack) == stack_size and game.state.priority_player == "A":
                    return
                principal, = game.pending_principals()
                result = game.act(principal, {"action_id": "pass"}, priority_window_holds=holds)
                self.assertTrue(result.ok, result.summary)
            self.fail("The demonstrated damage loop did not return to its priority boundary.")

        for _ in range(3):
            below = len(game.state.stack)
            for _ in range(2 if two_counters else 1):
                ping, = (row for row in _actions(game, "A") if row.get("source") == ballista.ref
                         and (row.get("cost_summary") or {}).get("remove_source_counter"))
                group = ping["target_schema"]["groups"][0]["id"]
                result = game.act("pilot:A", {"action_id": ping["id"], "choices": {"targets": {group: ["B"]}}},
                                  priority_window_holds=holds)
                self.assertTrue(result.ok, result.summary)
            if not queue_damage:
                pass_until(below)
            sacrifice, = (row for row in _actions(game, "A") if row.get("source") == outlet.ref)
            result = game.act("pilot:A", {"action_id": sacrifice["id"], "choices": {"cost_cards": [ballista.ref]}},
                              priority_window_holds=holds)
            self.assertTrue(result.ok, result.summary)
            pass_until(below + 1 + int(queue_damage) + int(two_counters))
        return game, ballista, outlet

    def test_stacked_discovery_does_not_block_pause_or_publish_a_stale_offer(self):
        game, _, _ = self.demonstrated_deferred_damage_loop(queue_damage=True)
        started, release = Event(), Event()
        refresh = LoopShortcut.refresh

        def wait_for_pause(shortcut, session):
            self.assertIsNot(session, game)
            started.set()
            if not release.wait(30):
                raise TimeoutError("The game actor could not pause while discovery was running.")
            return refresh(shortcut, session)

        async def exercise():
            actor = GameActor(GameService(game))
            pending = None
            try:
                with patch.object(LoopShortcut, "refresh", wait_for_pause):
                    pending = asyncio.create_task(actor.loop_shortcut("pilot:A"))
                    self.assertTrue(await asyncio.to_thread(started.wait, 30))
                    await actor.pause("Pause during detached loop discovery")
                    release.set()
                    self.assertIsNone(await pending)
                    self.assertFalse((await actor.inspect())["loop_pending"])
                await actor.resume()
                result = await actor.loop_shortcut("pilot:A")
                self.assertEqual((0, 1, 2), (result["life_loss"], result["queued_damage"], result["deferred_abilities"]))
            finally:
                release.set()
                if pending is not None:
                    await asyncio.gather(pending, return_exceptions=True)
                await actor.close()

        asyncio.run(exercise())

    def test_detached_discovery_honors_an_empty_priority_stop(self):
        from quorune.turn_priority_model import PriorityWindowHolds

        holds = {"B": PriorityWindowHolds((), True)}
        game, _, _ = self.demonstrated_deferred_damage_loop(queue_damage=True, holds=holds)
        self.assertIsNone(LoopShortcut().view(game, "pilot:A"))
        initial = authoritative_state_hash(game.state)

        async def find_offer():
            actor = GameActor(GameService(game), priority_window_holds=holds)
            try:
                offer = await actor.loop_shortcut("pilot:A")
                self.assertIsNotNone(offer)
                self.assertEqual((1, 2), (offer["queued_damage"], offer["deferred_abilities"]))
                self.assertEqual(initial, authoritative_state_hash(game.state))
            finally:
                await actor.close()

        asyncio.run(find_offer())

    def test_detached_discovery_discards_results_after_hold_settings_change(self):
        from quorune.turn_priority_model import PriorityWindowHolds

        game, _, _ = self.demonstrated_deferred_damage_loop(queue_damage=True)
        started, release = Event(), Event()
        refresh = LoopShortcut.refresh

        def wait_for_change(shortcut, session):
            started.set()
            if not release.wait(30):
                raise TimeoutError("The priority preference did not change.")
            return refresh(shortcut, session)

        async def exercise():
            actor = GameActor(GameService(game))
            request = None
            try:
                with patch.object(LoopShortcut, "refresh", wait_for_change):
                    request = asyncio.create_task(actor.loop_shortcut("pilot:A"))
                    self.assertTrue(await asyncio.to_thread(started.wait, 30))
                    revision = game.state.revision
                    actor.set_priority_window_holds("B", PriorityWindowHolds((), True))
                    release.set()
                    self.assertIsNone(await request)
                    self.assertEqual(revision, game.state.revision)
                self.assertIsNotNone(await actor.loop_shortcut("pilot:A"))
            finally:
                release.set()
                if request is not None:
                    await asyncio.gather(request, return_exceptions=True)
                await actor.close()

        asyncio.run(exercise())

    def test_deferred_damage_leaves_every_scry_unresolved(self):
        from dataclasses import replace

        from quorune.loop_shortcut import _detached_session

        game, ballista, outlet = self.demonstrated_deferred_damage_loop()
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("damage", "B", 1, 1),
                         (offer["kind"], offer["target"], offer["life_loss"], offer["deferred_abilities"]))
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 5})
        for seat in proposal.opponents:
            shortcut.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 5})
        prior = tuple(game.state.stack)
        library = tuple(game.state.players["A"].zones["library"])
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual(5, proposal.completed_repeats, proposal.reason)
        self.assertEqual(prior, tuple(game.state.stack[:len(prior)]))
        self.assertEqual(8, len(game.state.stack))
        self.assertTrue(all(item.source_object_id == outlet.object_id for item in game.state.stack))
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(152, game.state.players["B"].life)
        command = game.commands[-1]
        self.assertEqual(27, command["payload"]["version"])
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.cards, game.state.cards)
        from jsonschema import Draft202012Validator
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(command)
        self.assertEqual({"+1/+1": 1}, game.state.cards[ballista.object_id].counters)
        self.replay(game, load=True)

    def test_stacked_damage_repeats_preserve_pending_damage_their_targets_and_scry_choices(self):
        from dataclasses import replace
        from jsonschema import Draft202012Validator
        from quorune.loop_shortcut import _detached_session

        game, ballista, outlet = self.demonstrated_deferred_damage_loop(target_life=4, queue_damage=True)
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("damage", "B", 0, 1, 2), (
            offer["kind"], offer["target"], offer["life_loss"], offer["queued_damage"], offer["deferred_abilities"],
        ))
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 5})
        before = tuple(game.state.stack)
        library = tuple(game.state.players["A"].zones["library"])
        for seat in proposal.opponents:
            shortcut.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 5})
        native = _detached_session(game)
        LoopShortcut().execute(native, replace(proposal), {})
        shortcut.execute_approved(game, proposal, {})

        self.assertEqual(5, proposal.completed_repeats, proposal.reason)
        self.assertEqual(4, game.state.players["B"].life)
        self.assertEqual(before, tuple(game.state.stack[:len(before)]))
        self.assertEqual(tuple((source, targets) for _ in range(5) for source, targets in (
            (ballista.object_id, ["B"]), (outlet.object_id, []),
        )), tuple((item.source_object_id, item.targets) for item in game.state.stack[len(before):]))
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(native.state.stack, game.state.stack)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.cards, game.state.cards)
        command = game.commands[-1]
        self.assertEqual(28, command["payload"]["version"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        Draft202012Validator(schema).validate(command)
        self.replay(game, load=True)

    def test_public_transcript_omits_only_declared_bookkeeping(self):
        from quorune.loop_transcript import public_effect_events

        decision = SimpleNamespace(code="decision.response", visibility=["A"])
        draw_identity = SimpleNamespace(code="card.draw.private", visibility=["A"])
        draw_count = SimpleNamespace(code="card.draw", visibility=["spectator"])
        passed = SimpleNamespace(code="priority.pass", visibility=["spectator"])
        allowed = {"card.draw", "priority.pass"}
        events = [decision, passed, draw_identity, draw_count]
        self.assertIsNone(public_effect_events(events, allowed))
        self.assertEqual([draw_count], public_effect_events(
            events, allowed, omit_passes=True, private_bookkeeping={"card.draw.private"},
        ))
        passed.visibility = ["A"]
        self.assertIsNone(public_effect_events(
            events, allowed, omit_passes=True, private_bookkeeping={"card.draw.private"},
        ))

    def test_transcript_matches_relative_turns_and_rejects_a_new_response_window(self):
        from quorune.loop_transcript import collect_transcript, matching_suffix_sizes

        def transcript(turn, *, meaningful=False, unaccounted=False):
            rows = [
                {"turn": turn, "phase": "precombat_main", "step": "main", "decision_id": "start",
                 "actor": "A", "principal": "pilot:A", "accepted": True},
                {"turn": turn + 1, "phase": "beginning", "step": "draw", "decision_id": "end",
                 "actor": "A", "principal": "pilot:A", "accepted": True},
            ]
            windows = [{"event_sequence": 11, "seat": "B", "turn_sequence": turn,
                        "phase": "ending", "step": "end_step", "outcome": "pass_only_auto_pass",
                        "meaningful_actions_exist": meaningful}]
            if unaccounted:
                windows.append({"event_sequence": 12, "seat": "B", "turn_sequence": turn,
                                "phase": "ending", "step": "end_step", "outcome": "pilot_task_issued",
                                "decision_id": "unanswered"})
            return collect_transcript(rows, {"start": 10, "end": 12}, windows, first_turn=turn, end_event=13)

        first, second = transcript(5), transcript(6)
        signatures = tuple((entry.actor, entry.clock, entry.response is None) for entry in (*first, *second))
        self.assertEqual([3], list(matching_suffix_sizes(signatures)))
        self.assertEqual((), transcript(6, meaningful=True))
        self.assertEqual((), transcript(6, unaccounted=True))

    def test_witnessed_announcement_pass_requires_the_public_stack_receipt(self):
        from quorune.record_trust import submit_with_resolution_capture
        from quorune.shortcut_priority import ShortcutPriorityScope, WitnessedAnnouncementPass

        scope = WitnessedAnnouncementPass(
            ("A", "B"), "cast", "C1", None, (5, "precombat_main", "main"), 3, 9, ("S1",), ("B",),
        )
        state = SimpleNamespace(
            priority_player="A", pending_decision=SimpleNamespace(kind="priority"), turn_sequence=5,
            phase="precombat_main", step="main", priority_epoch=3, event_sequence=9,
            priority_passes=[], stack=[SimpleNamespace(ref="S1")], events=[], game_over=False,
            active_seats=lambda: ["A", "B"],
        )
        self.assertEqual(scope, ShortcutPriorityScope.from_record(scope.to_dict(), ("A", "B")))
        self.assertTrue(scope.matches_announcement(state, "A", "cast", {"card": "C1", "targets": ["B"]}))
        self.assertFalse(scope.matches_announcement(state, "A", "cast", {"card": "C2", "targets": ["B"]}))
        result, _ = submit_with_resolution_capture(
            SimpleNamespace(state=state), None, token="unused", principal="pilot:A", action="cast",
            payload={"card": "C1", "targets": ["A"]}, shortcut_priority=scope,
        )
        self.assertFalse(result.ok)
        self.assertFalse(result.state_changed)
        state.stack.append(SimpleNamespace(ref="S2", controller="A", kind="spell", targets=["B"]))
        receipt = SimpleNamespace(
            event_id=10, code="stack.cast", actor="A", visibility=["spectator"],
            details={"stack": "S2", "object": "C1"},
        )
        self.assertFalse(scope.permits_pass(state, "A"))
        state.events.append(receipt)
        self.assertTrue(scope.permits_pass(state, "A"))
        self.assertFalse(scope.permits_pass(state, "B"))
        state.priority_passes.append("A")
        self.assertTrue(scope.permits_pass(state, "B"))
        receipt.visibility = ["A"]
        self.assertFalse(scope.permits_pass(state, "B"))
        receipt.visibility = ["spectator"]
        state.stack[-1].targets = ["A"]
        self.assertFalse(scope.permits_pass(state, "B"))
        state.stack[-1].targets = ["B"]
        state.priority_epoch += 1
        self.assertFalse(scope.permits_pass(state, "B"))

    def test_trigger_pass_prefix_starts_with_active_player_after_exact_target_choice(self):
        from quorune.shortcut_priority import ObservedPriorityScope, ShortcutPriorityScope

        scope = ObservedPriorityScope(
            "B", ("A",), 5, "precombat_main", "main", ("S1",), "creature", "trigger-key", 10,
            targets=("A",), trigger_ref="S2", trigger_pass_prefix=True,
        )
        trigger = SimpleNamespace(
            ref="S2", kind="triggered_ability", controller="B", source_object_id="creature",
            semantic_key="trigger-key", context={"trigger_target_selection_pending": True}, targets=[],
            visibility=["A", "B", "C", "spectator"],
        )
        state = SimpleNamespace(
            pending_decision=SimpleNamespace(kind="semantic.target", payload_by_actor={"B": {"stack": "S2"}}),
            turn_sequence=5, phase="precombat_main", step="main", event_sequence=10, game_over=False,
            stack=[SimpleNamespace(ref="S1"), trigger], active_player="A", priority_passes=[],
            cards={"creature": object()}, active_seats=lambda: ["A", "B", "C"],
        )
        self.assertEqual(scope, ShortcutPriorityScope.from_record(scope.to_dict(), ("A", "B", "C")))
        self.assertTrue(scope.matches_trigger_choice(state, "B", "choose", {"targets": ["A"]}))
        self.assertFalse(scope.matches_trigger_choice(state, "B", "choose", {"targets": ["C"]}))
        trigger.visibility = ["B"]
        self.assertFalse(scope.matches_trigger_choice(state, "B", "choose", {"targets": ["A"]}))
        trigger.visibility = ["A", "B", "C", "spectator"]
        self.assertFalse(scope.permits_pass(state, "A"))

        trigger.targets = ["A"]
        trigger.context = {"targets_chosen_at_creation": True}
        self.assertTrue(scope.permits_pass(state, "A"))
        self.assertFalse(scope.permits_pass(state, "B"))
        state.stack.append(SimpleNamespace(ref="ward"))
        self.assertFalse(scope.permits_pass(state, "A"))

    def test_observed_projection_restores_state_when_closing_repeat_is_interrupted(self):
        from quorune.loop_observed_record import apply_observed_projection
        from quorune.loop_shortcut import _ObservedReplay, _RollbackBoundary

        game = self.session(412)
        before = authoritative_state_hash(game.state)
        command_count = len(game.commands)
        repeats = 0

        def native_repeat():
            nonlocal repeats
            boundary = _RollbackBoundary.capture(game)
            repeats += 1
            game.state.players["A"].life -= 1
            game.commands.append({"test_repeat": repeats})
            return _ObservedReplay(boundary, False, interrupted=repeats == 2)

        def project_middle(initial):
            self.assertEqual(initial.players["A"].life - 1, game.state.players["A"].life)
            game.state.players["A"].life -= 5
            return True

        self.assertFalse(apply_observed_projection(game, native_repeat, project_middle))
        self.assertEqual(2, repeats)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(command_count, len(game.commands))

    def test_shared_priority_projection_reads_live_consent_and_keeps_knowledge_boundaries_independent(self):
        from quorune import loop_observed_record as owner
        from quorune.loop_shortcut import _ObservedReplay, _RollbackBoundary

        game = self.session(413)
        for options in ({}, {"known_top_turn": object()}, {"draw_outcome": object()},
                        {"mill_outcome": object()}, {"at_window": lambda *_: False}):
            with self.subTest(loaned=not options):
                roster = ["A", "B"]
                witnesses = []

                def replay(session, steps, holds, *, consented, verify, _outer_boundary, **replay_options):
                    witnesses.append((consented, _outer_boundary))
                    self.assertEqual(options, replay_options)
                    return _ObservedReplay(_outer_boundary or _RollbackBoundary.capture(session), False)

                def middle(before):
                    if not options:
                        self.assertIs(before, witnesses[0][1].state)
                    roster.append("C")
                    return True

                with patch.object(owner, "_replay_observed_priority_cycle", side_effect=replay):
                    self.assertTrue(owner.apply_observed_priority_projection(
                        game, (), {}, middle, consented=lambda: roster, verify=lambda *_: True, **options,
                    ))
                self.assertEqual([frozenset({"A", "B"}), frozenset({"A", "B", "C"})],
                                 [seats for seats, _ in witnesses])
                self.assertEqual(bool(options), witnesses[0][1] is None)
                self.assertIsNone(witnesses[1][1])

    def test_witnessed_pass_round_is_limited_to_one_priority_grant(self):
        from quorune.shortcut_priority import ShortcutPriorityScope, WitnessedPassRound

        scope = WitnessedPassRound(("A", "B"), (5, "combat", "beginning_combat"), 10, ())
        state = SimpleNamespace(
            game_over=False, turn_sequence=5, phase="combat", step="beginning_combat",
            priority_epoch=10, priority_passes=["A"], stack=[], active_seats=lambda: ["A", "B"],
        )
        self.assertEqual(scope, ShortcutPriorityScope.from_record(scope.to_dict(), ("A", "B")))
        self.assertTrue(scope.permits_pass(state, "B"))
        self.assertFalse(scope.permits_pass(state, "A"))
        state.stack.append(SimpleNamespace(ref="new-spell"))
        self.assertFalse(scope.permits_pass(state, "B"))
        state.stack.clear()
        state.priority_epoch += 1
        self.assertFalse(scope.permits_pass(state, "B"))
        with self.assertRaises(ValueError):
            ShortcutPriorityScope.from_record({**scope.to_dict(), "pass_order": ["A", "A"]}, ("A", "B"))

    def test_repeat_evidence_compares_order_and_choices_across_passes(self):
        from quorune.loop_shortcut import _repeated_action_pairs

        state = SimpleNamespace(turn_sequence=5, phase="main", step="main")

        def action(action_id, *, actor="A", payload=None, action_type="activate", turn=5):
            return {"accepted": True, "turn": turn, "phase": "main", "step": "main",
                    "actor": actor, "action": action_type, "action_id": action_id, "payload": payload or {}}

        make_mana = action("make-mana")
        untap = action("untap", payload={"targets": {"target": ["A1"]}})
        pass_priority = action("pass", actor="B", action_type="pass")
        trace = [make_mana, untap, pass_priority, make_mana, untap, pass_priority]
        self.assertEqual((make_mana, untap), _repeated_action_suffix(trace, state, "A"))
        pairs = _repeated_action_pairs([make_mana] * 4, state, "A", max_actions=4)
        self.assertEqual([(1, 1), (2, 2)], [(len(old), len(new)) for old, new in pairs])
        self.assertEqual((), _repeated_action_suffix([make_mana, untap, untap | {"payload": {}}, make_mana], state, "A"))
        self.assertEqual((), _repeated_action_suffix([make_mana, make_mana, untap, untap | {"payload": {}}], state, "A"))
        self.assertEqual((), _repeated_action_suffix([make_mana, untap, action("respond", actor="B"), make_mana, untap], state, "A"))
        self.assertEqual((), _repeated_action_suffix([make_mana, untap, make_mana | {"turn": 6}, untap | {"turn": 6}], state, "A"))
        undo_mana = action("undo-mana", action_type="undo_mana")
        self.assertEqual((), _repeated_action_suffix([make_mana, undo_mana] * 2, state, "A"))

        first = action("choose", payload={
            "target_schema": {"groups": [{"id": "creature", "legal_refs": ["A1"]}]},
            "targets": {"creature": ["A1"]},
        })
        later = action("choose", payload={
            "target_schema": {"groups": [{"id": "creature", "legal_refs": ["A1", "token"]}]},
            "targets": {"creature": ["A1"]},
        })
        self.assertEqual((later,), _repeated_action_suffix([first, later], state, "A"))
        changed = later | {"payload": {**later["payload"], "targets": {"creature": ["token"]}}}
        self.assertEqual((), _repeated_action_suffix([first, changed], state, "A"))

    def test_guests_consent_to_repeat_and_stop_at_the_first_hold(self):
        game, shortcut, feeder, ballista = self.demonstrated_loop()
        self.assertIsNone(shortcut.view(game, "spectator"))
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("A", "B"), (offer["proposer"], offer["target"]))
        mikaeus = next(card for card in game.state.cards.values()
                       if game.engine.display_name(card.object_id) == "Mikaeus, the Unhallowed")
        self.assertEqual(
            [ballista.ref, feeder.ref, mikaeus.ref, feeder.ref, ballista.ref],
            [step["source"] for step in offer["steps"]],
        )
        self.assertEqual(game.state.players["B"].life, offer["max_repeats"])
        before = authoritative_state_hash(game.state)
        record_count = len(game.commands)
        saves = []

        class RecordingPersistence:
            def save(self, service):
                saves.append(authoritative_state_hash(service.session.state))

        async def consent():
            actor = GameActor(GameService(game), persistence=RecordingPersistence())
            try:
                candidate = await actor.loop_shortcut("pilot:A")
                identity = {"id": candidate["id"]}
                with self.assertRaises(ValueError):
                    await actor.loop_shortcut("pilot:B", {**identity, "repeat_count": 3})
                await actor.loop_shortcut("pilot:A", {**identity, "repeat_count": 3})
                await actor.loop_shortcut("pilot:B", {**identity, "pass_repeats": 3, "hold_after": True})
                await actor.loop_shortcut("pilot:C", {**identity, "pass_repeats": 1})
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual(record_count, len(game.commands))
                pending = await actor.loop_shortcut("pilot:D", {**identity, "pass_repeats": 3})
                self.assertEqual("executing", pending["stage"])
                finished = await actor.loop_shortcut("pilot:A")
                self.assertEqual((1, ["C"], None),
                                 (finished["completed_repeats"], finished["held"], finished["reason"]))
                lifecycle = await actor.inspect()
                self.assertEqual(["C"], lifecycle["loop_holds"])
                self.assertEqual({"id": candidate["id"], "selected": 3, "completed": 1, "reason": None,
                                  "damage_motion": {"source": ballista.ref, "feeder": feeder.ref},
                                  "playback": [{"seat": "B", "starting_life": 38, "repeats": 1}]},
                                 lifecycle["loop_result"])
                self.assertTrue(actor.priority_window_holds["C"].preserve_empty)
                await actor.loop_shortcut("pilot:B", {"release_hold": True})
                self.assertIn("C", actor.priority_window_holds)
                await actor.loop_shortcut("pilot:C", {"release_hold": True})
                self.assertNotIn("C", actor.priority_window_holds)
            finally:
                await actor.close()

        asyncio.run(consent())
        self.assertEqual([authoritative_state_hash(game.state)], saves)
        self.assertEqual(37, game.state.players["B"].life)
        self.assertEqual(3, game.state.cards[feeder.object_id].counters["+1/+1"])
        self.assertEqual(1, game.state.cards[ballista.object_id].counters["+1/+1"])
        self.assertEqual([], game.state.stack)
        repeated = game.commands[record_count:]
        self.assertEqual(["activate", "activate"], [row["action"] for row in repeated])
        self.assertTrue(all("shortcut_priority" in row and row["client_command_id"].startswith("loop-") for row in repeated))
        self.assertTrue(any(row["outcome"] == "consented_shortcut" for row in game.state.action_opportunities))
        self.replay(game, load=True)

    def test_named_step_waits_for_consent_then_persists_the_earliest_live_window(self):
        game, _, feeder, ballista = self.demonstrated_loop()
        before_life = game.state.players["B"].life
        before_revision = game.state.revision
        saves = []

        class RecordingPersistence:
            def save(self, service):
                saves.append(service.session.state.revision)

        async def consent():
            actor = GameActor(GameService(game), persistence=RecordingPersistence())
            try:
                offer = await actor.loop_shortcut("pilot:A")
                key = {"id": offer["id"]}
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 2})
                with self.assertRaises(ValueError):
                    await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 2, "hold_step": "damage"})
                reply = await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 0, "hold_step": "damage"})
                self.assertEqual("consent", reply["stage"])
                self.assertEqual(before_revision, game.state.revision)
                await actor.loop_shortcut("pilot:C", {**key, "pass_repeats": 0, "hold_step": "undying"})
                await actor.loop_shortcut("pilot:D", {**key, "pass_repeats": 2})
                finished = await actor.loop_shortcut("pilot:A")
                self.assertEqual(("finished", 0, ["C"]),
                                 (finished["stage"], finished["completed_repeats"], finished["held"]))
                self.assertIn("Resolve undying", finished["reason"])
                self.assertEqual(["pilot:C"], game.pending_principals())
                self.assertEqual("triggered_ability", game.state.stack[-1].kind)
                self.assertEqual(feeder.object_id, game.state.stack[-2].source_object_id)
            finally:
                await actor.close()

        asyncio.run(consent())
        self.assertEqual([game.state.revision], saves)
        self.assertEqual(before_life, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[ballista.object_id].zone)
        self.replay(game, load=True)

    def demonstrated_recast_loop(self, *, with_response=False):
        game = self.session(3260217)
        crawler = self.add(game.engine, "Gravecrawler")
        altar = self.add(game.engine, "Phyrexian Altar")
        self.add(game.engine, "Carrion Feeder")
        counter = None
        if with_response:
            self.add(game.engine, "Island", seat="B", ref="first-island")
            self.add(game.engine, "Island", seat="B", ref="second-island")
            counter = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="answer")
        self.prepare(game)
        self.checkpoint(game)

        for _ in range(2):
            sacrifice, = (row for row in _actions(game, "A") if row.get("source") == altar.ref)
            result = game.act("pilot:A", {
                "action_id": sacrifice["id"], "cost_cards": [crawler.ref], "mana_output": {"B": 1},
            })
            self.assertTrue(result.ok, result.summary)
            cast, = (row for row in _actions(game, "A") if row.get("card") == crawler.ref and row["action"] == "cast")
            result = game.act("pilot:A", {"action_id": cast["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
        return game, crawler, counter

    def test_public_recast_cycle_holds_on_the_same_physical_spell(self):
        game, crawler, counter = self.demonstrated_recast_loop(with_response=True)
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("recast", "Gravecrawler"), (offer["kind"], offer["recast_card"]))
        self.assertEqual("Sacrifice Gravecrawler to add {B}.", offer["steps"][0]["description"])
        window, = (
            step["window"] for step in offer["steps"] if "window" in step
        )
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 3})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 2, "hold_step": window})
        for seat in ("C", "D"):
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 3})
        owner.execute_approved(game, proposal, {})

        self.assertEqual(2, proposal.completed_repeats)
        self.assertEqual(window, proposal.reached_step)
        self.assertEqual(("B",), proposal.held)
        self.assertEqual("B", game.state.priority_player)
        spell, = game.state.stack
        self.assertEqual(crawler.object_id, spell.card_object_id)
        self.assertTrue(any(row.get("card") == counter.ref for row in _actions(game, "B")))
        scopes = [row["shortcut_priority"] for row in game.commands if "shortcut_priority" in row]
        self.assertEqual([4, 5, 4, 3], [scope["v"] for scope in scopes])
        self.assertTrue(all(scope["recast_card"] == crawler.object_id for scope in scopes[::2]))
        self.assertEqual(["normal", "normal"], [
            row["payload"].get("cost_option") for row in game.commands
            if row["action"] == "cast" and "shortcut_priority" in row
        ])
        self.replay(game, load=True)

    def test_compact_public_recast_preserves_cast_count_and_the_named_response(self):
        game, crawler, counter = self.demonstrated_recast_loop(with_response=True)
        prior = game.state.spell_resolution_name_ledger.cast_history.count("A", crawler.printed_name)
        prior_counter = game.state.cards[crawler.object_id].zone_change_counter
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        window, = (step["window"] for step in offer["steps"] if "window" in step)
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 12})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 10, "hold_step": window})
        for seat in "CD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 12})
        start = len(game.commands)
        owner.execute_approved(game, proposal, {})
        self.assertEqual((10, window, ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        row, = [row for row in game.commands[start:] if row["action"] == "loop_shortcut"]
        self.assertEqual(25, row["payload"]["version"])
        current = game.state.cards[crawler.object_id]
        from quorune.stack_resolution_authority_model import permanent_entry_counter
        cycle_step = permanent_entry_counter(2, game.state.permanent_entry_identity_version)
        self.assertEqual(prior_counter + 10 * cycle_step + 2, current.zone_change_counter)
        history = game.state.spell_resolution_name_ledger.cast_history
        self.assertEqual(prior + 11, history.count("A", crawler.printed_name))
        self.assertEqual(crawler.object_id, game.state.stack[-1].card_object_id)
        self.assertTrue(any(row.get("card") == counter.ref for row in _actions(game, "B")))
        self.replay(game, load=True)

    def demonstrated_life_loop(self, *, target_life=None, departed_seat=None, auto_pass=False):
        game = self.session(2112001)
        for name in ("Exquisite Blood", "Sanguine Bond"):
            self.assert_closed(game, self.add(game.engine, name))
        shock = self.add(game.engine, "Shock", zone="hand")
        if departed_seat is not None:
            game.state.players[departed_seat].life = 0
            game.engine._eliminate_players([departed_seat], reason="life")
        self.prepare(game, mana={"R": 1})
        game.state.config.auto_pass_empty_priority = auto_pass
        if target_life is not None:
            game.state.players["B"].life = target_life
        self.checkpoint(game)
        cast, = (row for row in _actions(game, "A") if row.get("card") == shock.ref)
        group, = cast["target_schema"]["groups"]
        self.assertTrue(game.act("pilot:A", {
            "action_id": cast["id"], "choices": {"targets": {group["id"]: ["B"]}, "pay": "auto"},
        }).ok)
        target_choices = 0
        for _ in range(42):
            principal, = game.pending_principals()
            if game.state.pending_decision.kind == "semantic.target":
                offer, = _actions(game, "A", decision_kind="semantic.target")
                group, = offer["target_schema"]["groups"]
                result = game.act(principal, {
                    "action_id": "choose", "choices": {"targets": {group["id"]: ["B"]}},
                })
                target_choices += 1
                self.assertTrue(result.ok, result.summary)
                if target_choices == 3:
                    break
            else:
                self.assertTrue(game.act(principal, {"action_id": "pass"}).ok)
        self.assertEqual(3, target_choices)
        return game

    def test_life_loop_preserves_the_hold_between_loss_and_gain(self):
        import jsonschema

        game = self.demonstrated_life_loop()
        gain_triggers = [event for event in game.state.events
                         if event.code == "stack.trigger" and event.details.get("event") == "life.lost"]
        with patch.dict(gain_triggers[-2].details, semantic_program="another-public-trigger"):
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))

        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertEqual(("life", "B", 2, 2), tuple(offer[key] for key in ("kind", "target", "life_loss", "life_gain")))
        self.assertEqual((game.state.players["B"].life - 1) // 2, offer["max_repeats"])
        prior_a, prior_b = (game.state.players[seat].life for seat in "AB")
        async def consent():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                key = {"id": offer["id"]}
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 3})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 2, "hold_step": "life-gain"})
                for seat in ("C", "D"):
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 3})
                finished = await actor.loop_shortcut("pilot:A")
                self.assertEqual((2, ["B"]), (finished["completed_repeats"], finished["held"]))
                self.assertIn("gains 2 life", finished["reason"])
                playback = (await actor.inspect())["loop_result"]["life_playback"]
                self.assertEqual([
                    {"seat": "B", "starting_life": prior_b, "delta": -2},
                    {"seat": "A", "starting_life": prior_a, "delta": 2},
                ], playback)
            finally:
                await actor.close()

        asyncio.run(consent())
        self.assertEqual([prior_a + 4, prior_b - 6], [game.state.players[seat].life for seat in "AB"])
        self.assertEqual("B", game.state.priority_player)
        recorded = [row for row in game.commands if row.get("shortcut_priority", {}).get("v") == 6]
        self.assertEqual(4, len(recorded))
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        for command in recorded:
            jsonschema.validate(command, schema)
        self.replay(game, load=True)

    def test_compact_life_loop_holds_after_three_repeats_at_a_three_player_table(self):
        import jsonschema

        game = self.demonstrated_life_loop(departed_seat="D")
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(["B", "C"], offer["opponents"])
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 4})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "life-gain"})
        owner.respond(game, "pilot:C", {**key, "pass_repeats": 4})
        prior_life = tuple(game.state.players[seat].life for seat in "AB")
        facts_start = len(game.state.turn_history.events)
        owner.execute_approved(game, proposal, {})
        self.assertEqual((3, "life-gain", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual((prior_life[0] + 6, prior_life[1] - 8), tuple(game.state.players[seat].life for seat in "AB"))
        self.assertEqual(0, game.state.players["D"].life)
        self.assertEqual(1, sum(event.code == "life.shortcut" for event in game.state.events))
        row, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(15, row["payload"]["version"])
        jsonschema.validate(row, json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes()))
        facts = game.state.turn_history.events[facts_start:]
        self.assertEqual(["player_lost_life", "player_gained_life", "crime_committed"] * 3 + ["player_lost_life"],
                         [fact.kind for fact in facts])
        crime_ids = [fact.target for fact in facts if fact.kind == "crime_committed"]
        top_ref = int(game.state.stack[-1].ref[1:])
        self.assertEqual([game.engine._stable_runtime_id("stack", f"S{ref}") for ref in range(top_ref - 5, top_ref, 2)],
                         crime_ids)
        self.replay(game, load=True)

    def test_life_shortcut_restores_an_auto_passed_window_from_the_pending_target(self):
        game = self.demonstrated_life_loop(auto_pass=True)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("life", "B"), (offer["kind"], offer["target"]))
        key = {"id": offer["id"]}
        start_hash = authoritative_state_hash(game.state)
        owner.respond(game, "pilot:A", {**key, "repeat_count": 5})
        self.assertEqual(start_hash, authoritative_state_hash(game.state))

        # A model cannot hold from a required target choice without a concrete
        # action available at a named window. The human can still request one.
        owner.respond(game, "pilot:C", {**key, "pass_repeats": 0},
                      intervention=LoopIntervention(game.state.cards[next(iter(game.state.cards))].ref, None))
        proposal = owner.respond(game, "pilot:B", {**key, "pass_repeats": 3, "hold_step": "life-gain"})
        owner.respond(game, "pilot:D", {**key, "pass_repeats": 5})
        prior = tuple(game.state.players[seat].life for seat in "AB")
        start = len(game.commands)
        facts_start = len(game.state.turn_history.events)
        owner.execute_approved(game, proposal, {})
        self.assertEqual(5, proposal.responses["C"])
        self.assertEqual((3, "life-gain", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual((prior[0] + 6, prior[1] - 8), tuple(game.state.players[seat].life for seat in "AB"))
        self.assertEqual(15, game.commands[start]["payload"]["version"])
        facts = game.state.turn_history.events[facts_start:]
        self.assertEqual(["crime_committed", "player_lost_life", "player_gained_life"] * 3
                         + ["crime_committed", "player_lost_life"], [fact.kind for fact in facts])
        self.replay(game, load=True)

    def demonstrated_blink_mana_loop(
        self, *, observer_in_hand=False, entry_ping=False, opposing_trigger=None, flash_response=False,
    ):
        game = self.session(4001271)
        drake = self.add(game.engine, "Peregrine Drake")
        navigator = self.add(game.engine, "Deadeye Navigator", zone="hand")
        lands = [self.add(game.engine, "Island", ref=f"blink-island-{i}") for i in range(5)]
        observer = self.add(game.engine, "Mesmeric Orb", seat="B", zone="hand") if observer_in_hand else None
        if entry_ping:
            self.add(game.engine, "Impact Tremors")
        if opposing_trigger is not None:
            self.add(game.engine, opposing_trigger, seat="B")
        if flash_response:
            self.add(game.engine, "Pestermite", seat="B", zone="hand")
        self.prepare(game, mana={"U": 2, "C": 4})
        if flash_response:
            game.state.players["B"].mana_pool.update({"U": 1, "C": 2})
        if entry_ping:
            for seat in "BCD":
                game.state.players[seat].life = 200
        self.checkpoint(game)

        def resolve_choices():
            while (decision := self.resolve(game)) is not None:
                actor, = decision.actors
                ctx = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
                if actor == "B":
                    self.assertEqual("offer_optional_effect", ctx.get("operation"))
                    response = {"action_id": "choose", "choice": "apply"}
                elif decision.kind == "trigger.order":
                    response = {"action_id": "order", "triggers": [row["id"] for row in ctx["triggers"]]}
                elif ctx.get("operation") == "choose_untap_lands":
                    response = {"action_id": "choose", "objects": [land.ref for land in lands]}
                else:
                    self.assertEqual("offer_soulbond_pair", ctx.get("operation"))
                    response = {"action_id": "choose", "cards": [drake.ref]}
                result = game.act(f"pilot:{actor}", response)
                self.assertTrue(result.ok, result.summary)

        cast, = (offer for offer in _actions(game, "A") if offer.get("card") == navigator.ref)
        self.assertTrue(game.act("pilot:A", {"action_id": cast["id"], "pay": "auto"}).ok)
        resolve_choices()
        for _ in range(2):
            for land in lands:
                tap, = (offer for offer in _actions(game, "A")
                        if offer.get("source") == land.ref and offer.get("mana_ability"))
                self.assertTrue(game.act("pilot:A", {"action_id": tap["id"]}).ok)
            blink, = (offer for offer in _actions(game, "A")
                      if offer.get("source") == drake.ref and offer["action"] == "activate")
            self.assertTrue(game.act("pilot:A", {"action_id": blink["id"], "pay": "auto"}).ok)
            resolve_choices()
        return game, drake, lands, observer

    def test_blink_compaction_combines_mana_damage_and_a_named_hold(self):
        game, _, _, _ = self.demonstrated_blink_mana_loop(entry_ping=True)
        starting_life = {seat: game.state.players[seat].life for seat in "BCD"}

        async def play():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                damage = offer["entry_damage"]
                self.assertEqual((1, ["B", "C", "D"]), (damage["amount"], damage["opponents"]))
                self.assertEqual({"U": 3}, offer["mana_gain"])
                window, = (row["window"] for row in offer["steps"] if row["source"] == damage["source"])
                key = {"id": offer["id"]}
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 12})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 10, "hold_step": window})
                for seat in "CD":
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 12})
                result = await actor.loop_shortcut("pilot:A")
                self.assertEqual((10, ["B"]), (result["completed_repeats"], result["held"]))
                self.assertIn("Reached the requested priority window", result.get("reason") or "", result)
                playback = (await actor.inspect())["loop_result"]
                self.assertEqual([
                    {"seat": seat, "starting_life": starting_life[seat], "delta": -1} for seat in "BCD"
                ], playback["life_playback"])
                self.assertEqual({"seat": "A", "gain": {"U": 3}}, playback["mana_playback"])
            finally:
                await actor.close()

        asyncio.run(play())
        self.assertTrue(any(row["action"] == "loop_shortcut" and row["payload"]["version"] == 23
                            for row in game.commands))
        self.assertEqual({seat: starting_life[seat] - 10 for seat in "BCD"},
                         {seat: game.state.players[seat].life for seat in "BCD"})
        self.assertEqual("B", game.state.priority_player)
        self.replay(game, load=True)

    def test_blink_loop_rebinds_fresh_trigger_order_and_replays(self):
        import jsonschema

        game, drake, lands, _ = self.demonstrated_blink_mana_loop()
        demonstrated_orders = [row["payload"]["triggers"] for row in game.decisions
                               if row["kind"] == "trigger.order"]
        self.assertEqual(2, len(demonstrated_orders))
        self.assertNotEqual(demonstrated_orders[0], demonstrated_orders[1])
        changed_order = next(row for row in reversed(game.decisions) if row["kind"] == "trigger.order")
        with patch.dict(changed_order["payload"], triggers=list(reversed(demonstrated_orders[-1]))):
            self.assertIsNone(LoopShortcut().view(game, "pilot:A"))

        owner = LoopShortcut()
        offer = owner.view(game, "pilot:A")
        self.assertEqual({"U": 3}, offer["mana_gain"])
        self.assertTrue(any("Order the demonstrated" in step["description"] for step in offer["steps"]))
        before = game.state.players["A"].mana_pool["U"]
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 3})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 2, "hold_step": "return-trigger-1"})
        for seat in ("C", "D"):
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 3})
        owner.execute_approved(game, proposal, {})
        self.assertEqual(2, proposal.completed_repeats)
        self.assertEqual(before + 9, game.state.players["A"].mana_pool["U"])
        self.assertEqual(("return-trigger-1", ("B",)), (proposal.reached_step, proposal.held))
        self.assertEqual(drake.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual("B", game.state.priority_player)
        all_orders = [row["payload"]["triggers"] for row in game.decisions if row["kind"] == "trigger.order"]
        self.assertEqual(5, len({tuple(order) for order in all_orders}))
        mana_followups = [row for row in game.commands
                          if row.get("shortcut_priority", {}).get("v") == 7]
        self.assertEqual(10, len(mana_followups))
        self.assertEqual(drake.object_id, mana_followups[4]["shortcut_priority"]["next_source"])
        self.assertEqual(drake.object_id, mana_followups[-1]["shortcut_priority"]["next_source"])
        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_bytes())
        ordered_passes = [row for row in game.commands if row.get("shortcut_priority", {}).get("v") == 8]
        self.assertEqual(2, len(ordered_passes))
        for command in ordered_passes:
            self.assertEqual(command["payload"]["triggers"][-1], command["shortcut_priority"]["trigger_ref"])
            self.assertEqual(command["payload"]["triggers"][:-1], command["shortcut_priority"]["lower_stack"])
        untap_passes = [row for row in game.commands if row.get("shortcut_priority", {}).get("v") == 9]
        self.assertEqual(2, len(untap_passes))
        for command, ordered in zip(untap_passes, ordered_passes, strict=True):
            self.assertEqual(ordered["payload"]["triggers"][0], command["shortcut_priority"]["trigger_ref"])
            self.assertEqual([land.ref for land in lands], command["payload"]["objects"])
        for command in mana_followups + ordered_passes + untap_passes:
            jsonschema.validate(command, schema)
        self.replay(game, load=True)

    def test_compact_blink_matches_native_resources_and_declines_hidden_observers(self):
        from copy import deepcopy
        from quorune import loop_observed_record
        from quorune.loop_blink_closure import certify_blink_mana_cycle
        from quorune.loop_shortcut import _detached_session

        game, drake, _, observer = self.demonstrated_blink_mana_loop(observer_in_hand=True)

        def approve(owner, session):
            offer = owner.view(session, "pilot:A")
            self.assertIsNotNone(offer)
            key = {"id": offer["id"]}
            proposal = owner.respond(session, "pilot:A", {**key, "repeat_count": 9})
            owner.respond(session, "pilot:B", {**key, "pass_repeats": 8, "hold_step": "return-trigger-1"})
            for actor in ("C", "D"):
                owner.respond(session, f"pilot:{actor}", {**key, "pass_repeats": 9})
            return proposal

        compact_owner = LoopShortcut()
        compact = approve(compact_owner, game)
        exposed = _detached_session(game)
        exposed.engine.move_card(observer.object_id, "battlefield", reason="Expose untap observer")
        self.assertFalse(certify_blink_mana_cycle(exposed.engine, "A", drake.object_id, compact.pattern.steps))

        native = _detached_session(game)
        native.commands = deepcopy(game.commands)
        native.decisions = deepcopy(game.decisions)
        native_owner = LoopShortcut()
        ordinary = approve(native_owner, native)
        native_owner.execute(native, ordinary, {})
        start = len(game.commands)

        async def complete_compact():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                key = {"id": offer["id"]}
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 9})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 8, "hold_step": "return-trigger-1"})
                for seat in ("C", "D"):
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 9})
                finished = await actor.loop_shortcut("pilot:A")
                self.assertEqual(8, finished["completed_repeats"])
                self.assertEqual(["B"], finished["held"])
                result = (await actor.inspect())["loop_result"]
                self.assertEqual({"seat": "A", "gain": {"U": 3}}, result["mana_playback"])
            finally:
                await actor.close()

        with patch.object(loop_observed_record, "_replay_observed_priority_cycle",
                          wraps=loop_observed_record._replay_observed_priority_cycle) as replay:
            asyncio.run(complete_compact())
        self.assertEqual(2, replay.call_count)
        self.assertIsNotNone(replay.call_args_list[0].kwargs["_outer_boundary"])
        self.assertIsNone(replay.call_args_list[1].kwargs["_outer_boundary"])
        self.assertEqual(8, ordinary.completed_repeats)
        compact_rows = [row for row in game.commands[start:] if row["action"] == "loop_shortcut"]
        self.assertEqual(1, len(compact_rows))
        self.assertEqual(8, compact_rows[0]["payload"]["version"])
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(native.state.players["A"].mana_pool, game.state.players["A"].mana_pool)
        self.assertEqual(native.state.cards, game.state.cards)
        self.assertEqual(native.state.soulbond_pairs, game.state.soulbond_pairs)
        self.assertEqual(native.state.turn_history, game.state.turn_history)
        self.assertEqual(native.state.revision, game.state.revision)
        self.assertEqual(native.state.pending_decision.decision_id, game.state.pending_decision.decision_id)
        self.replay(game, load=True)

    def test_counter_token_compaction_matches_native_and_preserves_the_hold(self):
        from copy import deepcopy
        from quorune import loop_observed_record
        from quorune.loop_counter_token_closure import certify_counter_token_cycle
        from quorune.loop_shortcut import _detached_session

        with CardDatabase(DB_PATH) as db, patch.object(self, "db", db):
            game, oak, observer = demonstrated_counter_token_cycle(self, observer_in_hand=True)

            def approve(owner, session):
                offer = owner.view(session, "pilot:A")
                self.assertEqual("counter_tokens", offer["kind"])
                key = {"id": offer["id"]}
                proposal = owner.respond(session, "pilot:A", {**key, "repeat_count": 9})
                owner.respond(session, "pilot:B", {**key, "pass_repeats": 8, "hold_step": "counter-token"})
                for other in ("C", "D"):
                    owner.respond(session, f"pilot:{other}", {**key, "pass_repeats": 9})
                return proposal

            compact_owner = LoopShortcut()
            compact = approve(compact_owner, game)
            with_observer = _detached_session(game)
            with_observer.engine.move_card(observer.object_id, "battlefield", reason="Expose a counter observer")
            self.assertFalse(certify_counter_token_cycle(
                with_observer.engine, "A", oak.object_id, compact.pattern.trigger_witness,
            ))
            native = _detached_session(game)
            native.commands, native.decisions = deepcopy(game.commands), deepcopy(game.decisions)
            native_owner = LoopShortcut()
            ordinary = approve(native_owner, native)
            native_owner.execute(native, ordinary, {})

            start = len(game.commands)
            with patch.object(loop_observed_record, "_replay_observed_priority_cycle",
                              wraps=loop_observed_record._replay_observed_priority_cycle) as replay:
                compact_owner.execute_approved(game, compact, {})
            self.assertEqual(2, replay.call_count)
            self.assertIsNotNone(replay.call_args_list[0].kwargs["_outer_boundary"])
            self.assertIsNone(replay.call_args_list[1].kwargs["_outer_boundary"])
            self.assertEqual((8, "counter-token", ("B",)), (compact.completed_repeats, compact.reached_step, compact.held))
            self.assertEqual(9, game.commands[start]["payload"]["version"])
            self.assertEqual(native.state.cards, game.state.cards)
            self.assertEqual(native.state.turn_history, game.state.turn_history)
            self.assertEqual(native.state.stack, game.state.stack)
            self.assertEqual("B", game.state.priority_player)
            self.replay(game, load=True)

    def demonstrated_triggered_mana_cycle(self):
        game = self.session(1674503)
        monolith = self.add(game.engine, "Basalt Monolith")
        monument = self.add(game.engine, "Forsaken Monument")
        self.assert_closed(game, monolith)
        self.assert_closed(game, monument)
        self.prepare(game)
        self.checkpoint(game)

        for _ in range(2):
            for mana_ability in (True, False):
                action, = (
                    row for row in _actions(game, "A")
                    if row.get("source") == monolith.ref and bool(row.get("mana_ability")) == mana_ability
                )
                result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))

        return game, monolith

    def observed_triggered_mana_cycle(self):
        game, monolith = self.demonstrated_triggered_mana_cycle()
        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual({"C": 1}, offer["mana_gain"])
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 2})
        for seat in proposal.opponents:
            shortcut.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 2})
        return game, shortcut, proposal, monolith

    def test_observed_triggered_mana_cycle_pays_and_replays(self):
        game, shortcut, proposal, monolith = self.observed_triggered_mana_cycle()
        command_count = len(game.commands)
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual(2, proposal.completed_repeats)
        self.assertEqual(4, game.state.players["A"].mana_pool["C"])
        self.assertFalse(game.state.cards[monolith.object_id].tapped)
        scopes = [row["shortcut_priority"] for row in game.commands[command_count:] if "shortcut_priority" in row]
        self.assertEqual(2, len(scopes))
        self.assertIn("next_ability", scopes[0])
        self.assertNotIn("next_ability", scopes[-1])
        self.assertIn("pass", {row["id"] for row in _actions(game, "A")})
        self.replay(game, load=True)

    def test_observed_repeat_restores_partial_payment_before_retry(self):
        from quorune.errors import GameRuleError
        from quorune.shortcut_priority import observed_repeat_owns_rollback

        game, shortcut, proposal, monolith = self.observed_triggered_mana_cycle()
        expected_mana = game.state.players["A"].mana_pool["C"]
        activate = game.engine._activate
        attempts = []

        def reject_after_payment(seat, response):
            if len(attempts) < 2:
                attempts.append((
                    observed_repeat_owns_rollback(game.engine),
                    game.state.players[seat].mana_pool["C"],
                    game.state.cards[monolith.object_id].tapped,
                ))
            activate(seat, response)
            if len(attempts) == 1:
                self.assertGreater(game.state.players[seat].mana_pool["C"], expected_mana)
                raise GameRuleError("The demonstrated payment changed after tapping.")

        with patch.object(game.engine, "_activate", side_effect=reject_after_payment):
            shortcut.execute_approved(game, proposal, {})

        self.assertEqual([(True, expected_mana, False), (True, expected_mana, False)], attempts)
        self.assertEqual(2, proposal.completed_repeats)
        self.assertEqual(expected_mana + 2, game.state.players["A"].mana_pool["C"])
        self.replay(game, load=True)

    def test_changed_repeat_restores_full_priority_before_stopping(self):
        from quorune.loop_shortcut import _mana_cycle_gain

        game, shortcut, proposal, _ = self.observed_triggered_mana_cycle()
        command_count = len(game.commands)

        def changed(before, after, seat):
            if after.players[seat].mana_pool["C"] == 4:
                return ()
            return _mana_cycle_gain(before, after, seat)

        with patch("quorune.loop_shortcut._mana_cycle_gain", side_effect=changed):
            shortcut.execute_approved(game, proposal, {})

        self.assertEqual(1, proposal.completed_repeats)
        self.assertIn("iteration changed", proposal.reason)
        self.assertEqual(3, game.state.players["A"].mana_pool["C"])
        self.assertIn("pass", {row["id"] for row in _actions(game, "A")})
        self.assertFalse(any(row.get("shortcut_priority", {}).get("next_ability") for row in game.commands[command_count:]))
        self.replay(game, load=True)

    def demonstrated_token_loop(self, *, entry_ping=False):
        from quorune.loop_entry_ping import observed_entry_ping
        from quorune.loop_token_outcome import token_cycle_outcome
        from quorune.rules.evidence import _capability_validation_snapshot

        game = self.session(4872461)
        maker = self.add(game.engine, "Kiki-Jiki, Mirror Breaker")
        pestermite = self.add(game.engine, "Pestermite")
        if entry_ping:
            self.add(game.engine, "Impact Tremors")
        self.prepare(game)
        if entry_ping:
            for seat in "BCD":
                game.state.players[seat].life = 200
        self.checkpoint(game)
        outcomes = []
        with _capability_validation_snapshot():
            for _ in range(2):
                before = game.state.transaction_snapshot()
                activation = next(row for row in _actions(game, "A") if row.get("source") == maker.ref)
                target_group, = activation["target_schema"]["groups"]
                result = game.act("pilot:A", {"action_id": activation["id"],
                                               "targets": {target_group["id"]: [pestermite.ref]}})
                self.assertTrue(result.ok, result.summary)
                target = self.resolve(game)
                if entry_ping and target.kind == "trigger.order":
                    offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                    self.assertTrue(game.act("pilot:A", {
                        "action_id": "order", "triggers": [row["id"] for row in offered],
                    }).ok)
                    target = self.resolve(game)
                self.assertEqual("semantic.target", target.kind)
                result = game.act("pilot:A", {"action_id": "choose", "targets": [maker.ref]})
                self.assertTrue(result.ok, result.summary)
                mode = self.resolve(game)
                self.assertEqual("semantic.choice", mode.kind)
                result = game.act("pilot:A", {"action_id": "choose", "choice": "untap"})
                self.assertTrue(result.ok, result.summary)
                ping = observed_entry_ping(before, game.state, "A") if entry_ping else None
                if entry_ping:
                    self.assertIsNotNone(ping)
                outcome = token_cycle_outcome(before, game.state, "A", ping=ping)
                self.assertEqual(("Pestermite",), outcome.names)
                outcomes.append(outcome)
        self.assertEqual(outcomes[0], outcomes[1])
        return game, maker, pestermite, before, tuple(outcomes)

    def test_token_compaction_combines_entry_damage_and_a_named_hold(self):
        game, _, _, _, _ = self.demonstrated_token_loop(entry_ping=True)
        starting_life = {seat: game.state.players[seat].life for seat in "BCD"}

        async def play():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                self.assertEqual(["Pestermite"], offer["tokens"])
                damage = offer["entry_damage"]
                self.assertEqual((1, ["B", "C", "D"]), (damage["amount"], damage["opponents"]))
                window, = (row["window"] for row in offer["steps"] if row["source"] == damage["source"])
                key = {"id": offer["id"]}
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 12})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 10, "hold_step": window})
                for seat in "CD":
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 12})
                result = await actor.loop_shortcut("pilot:A")
                self.assertEqual((10, ["B"]), (result["completed_repeats"], result["held"]))
                self.assertIn("Reached the requested priority window", result.get("reason") or "", result)
                playback = (await actor.inspect())["loop_result"]
                self.assertEqual(1, playback["token_playback"]["per_repeat"])
                self.assertEqual([
                    {"seat": seat, "starting_life": starting_life[seat], "delta": -1} for seat in "BCD"
                ], playback["life_playback"])
            finally:
                await actor.close()

        asyncio.run(play())
        self.assertTrue(any(row["action"] == "loop_shortcut" and row["payload"]["version"] == 24
                            for row in game.commands))
        self.assertEqual({seat: starting_life[seat] - 10 for seat in "BCD"},
                         {seat: game.state.players[seat].life for seat in "BCD"})
        self.assertEqual("B", game.state.priority_player)
        source = game.state.cards[game.state.stack[-1].source_object_id]
        self.assertEqual("Impact Tremors", source.printed_name)
        self.replay(game, load=True)

    def test_token_cycle_offers_repeats_and_replays_the_named_stop(self):
        from quorune.loop_shortcut import _detached_session, _observed_priority_cycle, _replay_observed_priority_cycle
        from quorune.loop_token_closure import certify_token_copy_cycle
        from quorune.loop_token_outcome import token_cycle_outcome
        from quorune.loop_token_projection import project_token_outputs
        from quorune.rules.evidence import _capability_validation_snapshot
        from quorune.semantics import SemanticProgram
        from quorune.trigger_discovery import _unrelated_copied_token_enter_observer

        game, maker, pestermite, before, outcomes = self.demonstrated_token_loop()
        changed = game.state.transaction_snapshot()
        changed.players["B"].life -= 1
        self.assertIsNone(token_cycle_outcome(before, changed, "A"))
        copied_components = game.engine._effective_static_component_fragment_map()
        with patch("quorune.characteristic_evaluation_host._plain_copied_token_components", return_value=None):
            self.assertEqual(copied_components, game.engine._effective_static_component_fragment_map())
        token = next(card for card in game.state.cards.values() if card.is_token)
        entrant = {"card": pestermite.ref}
        steps = _observed_priority_cycle(game)
        self.assertTrue(certify_token_copy_cycle(game.engine, "A", steps))
        issued = list(game.state.action_opportunities)
        activation = next(event.event_id for event in game.state.events
                          if event.code == "stack.activate" and event.details.get("source") == maker.ref)
        index = next(index for index, row in enumerate(issued)
                     if activation <= row["event_sequence"] < before.event_sequence
                     and row["outcome"] == "pilot_task_issued")
        issued[index] = {**issued[index], "decision_id": "unanswered-priority-window"}
        with patch.object(game.state, "action_opportunities", issued):
            self.assertEqual((), _observed_priority_cycle(game))
        self.assertTrue(_unrelated_copied_token_enter_observer(game.engine, token, "permanent.enter", entrant))
        self.assertFalse(_unrelated_copied_token_enter_observer(
            game.engine, token, "permanent.enter", {"card": token.ref},
        ))
        extra = SemanticProgram(key="test.other-entrant-observer", label="Other entrant",
                                oracle_id=token.oracle_id, ability_id="test:other-entrant",
                                active_zone="battlefield", event="permanent.enter")
        game.engine.semantics.put(extra)
        try:
            self.assertFalse(_unrelated_copied_token_enter_observer(game.engine, token, "permanent.enter", entrant))
            self.assertFalse(certify_token_copy_cycle(game.engine, "A", steps))
        finally:
            game.engine.semantics.remove(extra.key)

        shortcut = LoopShortcut()
        state_hash = authoritative_state_hash(game.state)
        offer = shortcut.view(game, "pilot:A")
        self.assertEqual(("tokens", ["Pestermite"]), (offer["kind"], offer["tokens"]))
        self.assertEqual([maker.ref, pestermite.ref, pestermite.ref], [row["source"] for row in offer["steps"]])
        self.assertTrue(offer["steps"][0]["description"].startswith("{T}:"))
        self.assertEqual(state_hash, authoritative_state_hash(game.state))
        projected = project_token_outputs(game.engine, before, "A", additional_repeats=2)
        self.assertEqual(state_hash, authoritative_state_hash(game.state))
        self.assertEqual(("T3", "T4"), tuple(card.ref for card in projected.tokens))
        self.assertEqual(("DT3", "DT4"), tuple(trigger.ref for trigger in projected.delayed))
        native = _detached_session(game)
        with _capability_validation_snapshot():
            for _ in range(2):
                self.assertTrue(_replay_observed_priority_cycle(
                    native, steps, {}, consented=frozenset(native.state.active_seats()),
                    verify=lambda before, after: token_cycle_outcome(before, after, "A") == outcomes[-1],
                    accelerate_passes=True, allow_candidate_growth=True,
                ))
        self.assertEqual(projected.tokens, tuple(native.state.cards[card.object_id] for card in projected.tokens))
        self.assertEqual(projected.delayed, tuple(native.state.delayed_triggers[-2:]))
        self.assertEqual(projected.facts, tuple(native.state.turn_history.events[-2:]))
        scoped = [row["shortcut_priority"] for row in native.commands if "shortcut_priority" in row]
        self.assertEqual([[pestermite.ref], [maker.ref]] * 2, [row["targets"] for row in scoped])
        self.assertEqual([False, True] * 2, ["trigger_ref" in row for row in scoped])
        projected = project_token_outputs(game.engine, before, "A", additional_repeats=8)
        from quorune.sealed_journal import SealedJournal

        game.commands = SealedJournal(game.commands)
        game.decisions = SealedJournal(game.decisions)
        fact_start = len(game.state.turn_history.events)
        start = len(game.commands)

        async def consent():
            actor = GameActor(GameService(game))
            try:
                offer = await actor.loop_shortcut("pilot:A")
                key = {"id": offer["id"]}
                trigger_window = offer["steps"][1]["window"]
                self.assertTrue(trigger_window.startswith("trigger-"))
                await actor.loop_shortcut("pilot:A", {**key, "repeat_count": 10})
                await actor.loop_shortcut("pilot:B", {**key, "pass_repeats": 8, "hold_step": trigger_window})
                for seat in ("C", "D"):
                    await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": 10})
                finished = await actor.loop_shortcut("pilot:A")
                self.assertEqual((8, ["B"]), (finished["completed_repeats"], finished["held"]))
                playback = (await actor.inspect())["loop_result"]["token_playback"]
                self.assertEqual(1, playback["per_repeat"])
                self.assertEqual(tuple(f"T{index}" for index in range(3, 12)), playback["refs"])
            finally:
                await actor.close()

        asyncio.run(consent())
        self.assertEqual(["pilot:B"], game.pending_principals())
        pending = game.state.stack[-1]
        self.assertEqual("triggered_ability", pending.kind)
        self.assertEqual([maker.ref], pending.targets)
        self.assertTrue(game.state.cards[pending.source_object_id].is_token)
        self.assertEqual(11, len(game.state.delayed_triggers))
        self.assertEqual(11, sum(card.is_token for card in game.state.cards.values()))
        self.assertEqual(projected.tokens, tuple(game.state.cards[card.object_id] for card in projected.tokens))
        self.assertEqual(projected.delayed, tuple(game.state.delayed_triggers[2:10]))
        self.assertEqual(projected.facts, tuple(game.state.turn_history.events[fact_start:fact_start + 8]))
        self.assertEqual("loop_shortcut", game.commands[start]["action"])
        self.assertEqual(4, game.commands[start]["payload"]["version"])
        self.replay(game, load=True)

    def test_compiled_damage_ignores_inactive_modifiers_and_unselected_mana_grant(self):
        from quorune.replacement.immutable import thaw_value
        from quorune.turn_priority_model import PriorityWindowHolds

        game = self.session(1832918)
        self.add(game.engine, "Mikaeus, the Unhallowed")
        feeder = self.add(game.engine, "Carrion Feeder")
        ballista = self.add(game.engine, "Walking Ballista")
        ballista.counters["+1/+1"] = 1
        self.add(game.engine, "Shadowspear", seat="C")
        self.add(game.engine, "Veyran, Voice of Duality", zone="command", seat="D")
        self.add(game.engine, "Teysa Karlov", zone="command", seat="B")
        self.add(game.engine, "Isshin, Two Heavens as One", seat="B")
        saga = self.add(game.engine, "Urza's Saga", seat="C")
        chapter, = game.engine.semantics.programs_for_oracle(saga.oracle_id, event="saga.chapter.1")
        saga.counters["lore"] = 1
        saga.annotations["granted_ability_fragments"] = [thaw_value(chapter.effects[0]["fragment"])]
        self.prepare(game)
        self.checkpoint(game)
        for _ in range(2):
            self.play_resolved_damage_repeat(game, feeder, ballista)
        owner = LoopShortcut()
        key = {"id": owner.view(game, "pilot:A")["id"], "approve_interval": True}
        holds = {seat: PriorityWindowHolds((), True) for seat in "ABCD"}
        proposal = owner.respond(game, "pilot:A", {**key, "targets": list("BCD")}, holds=holds)
        self.assertEqual(118, proposal.repeat_count)
        for seat in "BCD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 118}, holds=holds)
        start = len(game.commands)
        with patch.object(owner, "execute", side_effect=AssertionError("Fell back to individual activations")):
            owner.execute_approved(game, proposal, holds)
        command, = game.commands[start:]
        self.assertEqual(("loop_shortcut", 7), (command["action"], command["payload"]["version"]))
        self.assertNotIn("priority_window_holds", command)
        self.assertEqual({seat: PriorityWindowHolds((), True) for seat in "ABCD"}, holds)
        self.assertEqual((118, None), (proposal.completed_repeats, proposal.reason))
        self.assertEqual((list("BCD"), "A"), (game.state.eliminated_players, game.state.winner))
        self.assertEqual({"+1/+1": 120}, game.state.cards[feeder.object_id].counters)
        self.assertEqual({"+1/+1": 1}, game.state.cards[ballista.object_id].counters)
        self.replay(game, load=True)

    def test_damage_proof_rejects_changed_grants_attached_keywords_and_active_multipliers(self):
        from quorune.attachments import attach_objects
        from quorune.loop_grant_closure import certify_loop_undying_grant
        from quorune.loop_observer_closure import _would_observe
        from quorune.loop_rule_closure import LoopOccurrenceDomain
        from quorune.replacement.immutable import thaw_value

        game = self.session(1832919)
        engine = game.engine
        self.add(engine, "Mikaeus, the Unhallowed")
        moving = self.add(engine, "Walking Ballista")
        moving.counters["+1/+1"] = 1
        saga = self.add(engine, "Urza's Saga", seat="C")
        first, = engine.semantics.programs_for_oracle(saga.oracle_id, event="saga.chapter.1")
        second, = engine.semantics.programs_for_oracle(saga.oracle_id, event="saga.chapter.2")
        mana = thaw_value(first.effects[0]["fragment"])
        token = thaw_value(second.effects[0]["fragment"])
        changed = {**mana, "value": {**mana["value"], "fixed_mana_outputs": [{"C": 2}]}}
        missing = {**mana, "value": {**mana["value"], "semantic_key": "missing"}}
        for grants in ([changed], [missing], [token], [mana, token], [{"kind": "unknown"}]):
            saga.annotations["granted_ability_fragments"] = grants
            with self.subTest(grants=grants), self.assertRaises(ValueError):
                certify_loop_undying_grant(engine, moving)
        saga.annotations["granted_ability_fragments"] = [mana]
        equipment = self.add(engine, "Shadowspear", seat="C")
        creature = self.add(engine, "Veyran, Voice of Duality", seat="C")
        certify_loop_undying_grant(engine, moving)
        death = LoopOccurrenceDomain("permanent.graveyard", {}, {})
        _would_observe(engine, (death,))
        with self.assertRaisesRegex(ValueError, "trigger multiplier"):
            _would_observe(engine, (LoopOccurrenceDomain("spell.cast", {}, {}),))
        attach_objects(game.state.cards, equipment, creature, source_timestamp=engine._next_zone_timestamp())
        with self.assertRaisesRegex(ValueError, "potential characteristic program"):
            certify_loop_undying_grant(engine, moving)
        self.add(engine, "Teysa Karlov", seat="A")
        with self.assertRaisesRegex(ValueError, "trigger multiplier"):
            _would_observe(engine, (death,))

    def test_elimination_reopens_newly_payable_spell_at_the_named_native_window(self):
        from quorune.turn_priority_model import PriorityWindowHolds

        game = self.session(1832920)
        self.add(game.engine, "Mikaeus, the Unhallowed")
        feeder = self.add(game.engine, "Carrion Feeder")
        moving = self.add(game.engine, "Walking Ballista")
        moving.counters["+1/+1"] = 1
        island = self.add(game.engine, "Island", seat="C")
        game.engine.change_control(island.object_id, "B", reason="Borrow an opponent's mana source")
        answer = self.add(game.engine, "Stifle", zone="hand", seat="C", ref="private-answer")
        game.state.players["B"].life = 3
        self.prepare(game)
        self.checkpoint(game)
        for _ in range(2):
            self.play_resolved_damage_repeat(game, feeder, moving)
        owner = LoopShortcut()
        key = {"id": owner.view(game, "pilot:A")["id"], "approve_interval": True}
        proposal = owner.respond(game, "pilot:A", {**key, "targets": ["B", "D"]})
        holds = {seat: PriorityWindowHolds((), True) for seat in "ABCD"}
        interruption = LoopIntervention(answer.ref, f"cast:{answer.ref}", next_repeat=True)
        before = authoritative_state_hash(game.state)
        self.assertIsNone(owner._verify_intervention(game, proposal, "C", 0, interruption, {}, window="undying"))
        owner.respond(game, "pilot:C", {**key, "pass_repeats": 1, "hold_step": "undying"},
                      intervention=interruption, holds=holds)
        self.assertEqual(1, proposal.responses["C"])
        for seat in "BD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": proposal.repeat_count}, holds=holds)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn(answer.ref, json.dumps(proposal.public()))
        owner.execute_approved(game, proposal, holds)
        self.assertEqual((1, "undying", ("C",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual(["B"], game.state.eliminated_players)
        self.assertEqual("C", game.state.cards[island.object_id].controller)
        self.assertEqual(["pilot:C"], game.pending_principals())
        self.assertEqual("triggered_ability", game.state.stack[-1].kind)
        self.assertIn(interruption.action_id, {row["id"] for row in _actions(game, "C")})
        self.assertNotIn(answer.ref, json.dumps(game.packet("spectator", full=True)))
        result = game.act("pilot:C", {"action_id": interruption.action_id,
                                      "targets": [game.state.stack[-1].ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[moving.object_id].zone)
        self.assertEqual(39, game.state.players["D"].life)
        self.assertIsNone(owner.view(game, "pilot:A"))
        self.replay(game, load=True)

    def test_mixed_ballot_rejects_stale_or_missing_consent_and_retains_saved_stops(self):
        from dataclasses import replace
        from quorune.turn_priority_model import PriorityWindowHolds

        game, owner, _, _ = self.demonstrated_loop()
        key = {"id": owner.view(game, "pilot:A")["id"], "approve_interval": True}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 8})
        for seat in "BC":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 8})
        # D accepts the repeats without overriding the table's saved stops.
        owner.respond(game, "pilot:D", {"id": key["id"], "pass_repeats": 8})
        holds = {"C": PriorityWindowHolds((), True)}
        start = len(game.commands)
        before = authoritative_state_hash(game.state), start, len(game.decisions)
        for altered in (
            {"revision": proposal.revision - 1},
            {"boundary": (proposal.boundary[0], "different-decision")},
            {"opponents": ("B", "C", "D", "D")},
            {"opponents": ("B", "D", "C")},
            {"interval_voters": {"B", "C", "E"}},
            {"hold_steps": {"E": "damage"}},
            {"wants_hold": {"E"}},
            {"boundary": (proposal.boundary[0] - 1, proposal.boundary[1])},
            {"responses": {"B": 8, "C": 8}},
            {"responses": {"B": 0, "C": 8}, "hold_steps": {"B": "damage"}, "wants_hold": {"B"}},
            {"responses": {**proposal.responses, "E": 8}},
        ):
            with self.subTest(altered=altered):
                candidate = replace(proposal, **altered)
                LoopShortcut().execute_approved(game, candidate, holds)
                self.assertEqual(("finished", 0), (candidate.stage, candidate.completed_repeats))
                self.assertIn("changed", candidate.reason)
                self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))
        for count in (False, -1, 9):
            with self.subTest(count=count), self.assertRaises(ValueError):
                invalid = replace(proposal, responses={**proposal.responses, "D": count})
                LoopShortcut().execute_approved(game, invalid, holds)
        owner.execute_approved(game, proposal, holds)
        command, = game.commands[start:]
        self.assertEqual(8, proposal.completed_repeats)
        self.assertEqual({"C": holds["C"].to_dict()}, command["priority_window_holds"])
        self.replay(game, load=True)

    def test_compiled_departure_rechecks_target_and_price_before_any_commit(self):
        from dataclasses import replace
        from quorune.loop_prior_witness import actions_after_departure_match
        from quorune.loop_replay_command import execute_with_compiled_loop_record
        from quorune.rules.action_proposals import thaw_json
        from quorune.rules.activation.proposal import build_activation_offer

        game, owner, feeder, moving = self.demonstrated_loop(life={"B": 6, "C": 5})
        key = {"id": owner.view(game, "pilot:A")["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "targets": ["B", "C"]})
        for seat in "BCD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": proposal.repeat_count})
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        self.assertTrue(actions_after_departure_match(game, proposal.pattern))
        self.assertEqual(before[0], authoritative_state_hash(game.state))

        for change in ("price", "target", "sacrifice"):
            checked = []

            def altered(host, seat, source, ability, **kwargs):
                result = build_activation_offer(host, seat, source, ability, **kwargs)
                affected = feeder if change == "sacrifice" else moving
                if "B" in host.active_seats or source.object_id != affected.object_id or result.offer is None:
                    return result
                checked.append(tuple(host.active_seats))
                payload = thaw_json(result.offer.payload)
                if change == "price":
                    payload["cost_summary"]["life"] = 1
                elif change == "target":
                    payload["target_schema"]["groups"][0]["legal_refs"].remove("C")
                else:
                    payload["cost_summary"]["choose_cost"][0]["legal_refs"].remove(moving.ref)
                return replace(result, offer=replace(result.offer, payload=payload))

            with self.subTest(change=change), patch("quorune.rules.activation.proposal.build_activation_offer", altered):
                self.assertFalse(execute_with_compiled_loop_record(owner, game, proposal, {}))
                self.assertTrue(checked)
                self.assertEqual(0, proposal.completed_repeats)
                self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))

    def test_optional_opposing_entry_trigger_prevents_compaction_without_consuming_priority(self):
        from quorune.loop_observer_closure import certify_loop_observers
        from quorune.loop_replay_command import execute_with_compiled_loop_record
        from quorune.loop_resource_plan import prepare_nonlethal_resources

        game, owner, feeder, moving = self.demonstrated_loop()
        self.add(game.engine, "Blood Seeker", seat="C")
        key = {"id": owner.view(game, "pilot:A")["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "targets": ["B"]})
        for seat in "BCD":
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": proposal.repeat_count})
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions)
        plan = prepare_nonlethal_resources(game.engine, seat="A", target="B", ballista_object=moving.object_id,
                                           feeder_object=feeder.object_id, repetitions=proposal.repeat_count - 1)
        with self.assertRaisesRegex(ValueError, "represented source"):
            certify_loop_observers(game.engine, plan, moving, feeder)
        self.assertFalse(execute_with_compiled_loop_record(owner, game, proposal, {}))
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands), len(game.decisions)))
        self.assertEqual(["pilot:A"], game.pending_principals())

    def test_compiled_prefix_then_named_priority_window_replays(self):
        game, shortcut, _, ballista = self.demonstrated_loop()
        before_life = game.state.players["B"].life
        start = len(game.commands)
        offer = shortcut.view(game, "pilot:A")
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 12})
        shortcut.respond(game, "pilot:B", {**key, "pass_repeats": 8, "hold_step": "damage"})
        shortcut.respond(game, "pilot:C", {**key, "pass_repeats": 12})
        shortcut.respond(game, "pilot:D", {**key, "pass_repeats": 12})
        shortcut.execute_approved(game, proposal, {})
        self.assertEqual("loop_shortcut", game.commands[start]["action"])
        self.assertEqual(2, game.commands[start]["payload"]["version"])
        self.assertEqual((8, "damage", ("B",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual(before_life - 8, game.state.players["B"].life)
        self.assertEqual(["pilot:B"], game.pending_principals())
        self.assertEqual(ballista.object_id, game.state.stack[-1].source_object_id)
        self.replay(game, load=True)

    def test_compiled_departure_keeps_the_named_stop_on_the_next_target(self):
        from dataclasses import replace
        from quorune.loop_prior_witness import current_witness_facts_match
        from quorune.loop_replay_command import RecordedLoopSchedule, _apply_compiled_prefix, _replace_with_compact_row
        from quorune.loop_shortcut import _detached_session
        from quorune.loop_turn_fact_program import LoopTurnFactProgram, prior_native_cycle

        game, shortcut, _, ballista = self.demonstrated_loop(life={"B": 7, "C": 9, "D": 20})
        start = len(game.commands)
        offer = shortcut.view(game, "pilot:A")
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "targets": ["B", "C", "D"]})
        shortcut.respond(game, "pilot:B", {**key, "pass_repeats": proposal.repeat_count})
        shortcut.respond(game, "pilot:C", {**key, "pass_repeats": 8, "hold_step": "damage"})
        shortcut.respond(game, "pilot:D", {**key, "pass_repeats": proposal.repeat_count})
        legacy = _detached_session(game)
        self.checkpoint(legacy)
        schedule = RecordedLoopSchedule.capture(legacy, proposal)
        history = legacy.state.turn_history.events
        offset = len(history)
        witness = prior_native_cycle(
            history, proposer="A", moving_object=ballista.object_id,
            feeder_incarnation=legacy.state.cards[schedule.pattern.feeder].logical_object_id,
        )
        self.assertIsNotNone(witness)
        changed = (*witness.witness[:2], replace(witness.witness[2], rules_names=("Different public name",)),
                   *witness.witness[3:])
        self.assertFalse(current_witness_facts_match(legacy, schedule.pattern, replace(witness, witness=changed)))
        self.assertTrue(_apply_compiled_prefix(
            LoopShortcut(), legacy, schedule.proposal_for(legacy), {}, native_lethal_result=True,
        ))
        fresh = LoopTurnFactProgram.from_native_cycle(tuple(legacy.state.turn_history.events[offset:offset + len(witness.witness)]))
        self.assertEqual(fresh.witness, witness.bind(fresh.bindings))
        _replace_with_compact_row(
            legacy, 0, legacy.commands, schedule, version=3, after_hash=authoritative_state_hash(legacy.state),
        )
        self.replay(legacy, load=True)

        shortcut.execute_approved(game, proposal, {})
        self.assertEqual(7, game.commands[start]["payload"]["version"])
        self.assertEqual(["B"], game.state.eliminated_players)
        self.assertEqual(6, game.state.players["C"].life)
        self.assertEqual((8, "damage", ("C",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual(["pilot:C"], game.pending_principals())
        self.assertEqual(ballista.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual(["C"], game.state.stack[-1].targets)
        self.replay(game, load=True)

    def test_zero_pass_keeps_the_original_rules_boundary(self):
        game, shortcut, _, _ = self.demonstrated_loop()
        offer = shortcut.view(game, "pilot:B")
        proposal = shortcut.respond(game, "pilot:A", {"id": offer["id"], "repeat_count": 2})
        decision = _shortcut_decision(proposal.public(), "B")
        self.assertEqual(("hold", {"pass_repeats": 0}), _validate_response(
            {"action_index": 0, "choices_json": '{"pass_repeats":0}'}, decision,
        ))
        with self.assertRaises(_UnusableReply):
            _validate_response({"action_index": 0, "choices_json": '{"pass_repeats":true}'}, decision)
        before = authoritative_state_hash(game.state)
        shortcut.respond(game, "pilot:C", {"id": offer["id"], "pass_repeats": 2})
        self.assertIsNone(shortcut.ballot_unavailable(game, "pilot:C", offer["id"]))
        unavailable = shortcut.ballot_unavailable(game, "pilot:B", offer["id"])
        self.assertEqual({"C": 2}, unavailable.responses)
        self.assertEqual(("finished", 0, ("B",)), (unavailable.stage, unavailable.completed_repeats, unavailable.held))
        self.assertIn("could not answer", unavailable.reason)
        self.assertEqual(before, authoritative_state_hash(game.state))

        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        proposal = shortcut.respond(game, "pilot:A", {"id": offer["id"], "repeat_count": 2})
        shortcut.respond(game, "pilot:B", {"id": offer["id"], "pass_repeats": 0})
        shortcut.execute(game, proposal, {})
        self.assertEqual((0, ("B",)), (proposal.completed_repeats, proposal.held))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_codex_hold_checks_the_named_response_at_its_boundary(self):
        game, shortcut, _, _ = self.demonstrated_loop(mana_only=True, response_card="Twiddle")
        offer = shortcut.view(game, "pilot:A")
        identity = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**identity, "repeat_count": 3})
        before = authoritative_state_hash(game.state)

        land = game.state.cards[game.state.players["B"].zones["battlefield"][0]]
        shortcut.respond(game, "pilot:B", {**identity, "pass_repeats": 0, "hold_after": True},
                         intervention=LoopIntervention(land.ref, None))
        self.assertEqual(("consent", {"B": 3}, set()),
                         (proposal.stage, proposal.responses, proposal.wants_hold))
        shortcut.respond(game, "pilot:C", {**identity, "pass_repeats": 2, "hold_after": True},
                         intervention=LoopIntervention("held-instant", None))
        shortcut.respond(game, "pilot:D", {**identity, "pass_repeats": 1, "hold_after": True},
                         intervention=LoopIntervention(None, None))
        self.assertEqual((2, {"C"}), (proposal.responses["C"], proposal.wants_hold))
        self.assertEqual(3, proposal.responses["D"])
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_codex_can_hold_for_a_specific_response_during_the_next_repeat(self):
        game, shortcut, _, _ = self.demonstrated_loop(response_card="Stifle")
        before = authoritative_state_hash(game.state)
        offer = shortcut.view(game, "pilot:A")
        identity = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**identity, "repeat_count": 3})
        self.assertFalse(shortcut._verify_intervention(game, proposal, "C", 1, LoopIntervention("held-instant", None), {}))
        with patch.object(LoopShortcut, "execute", side_effect=AssertionError("Already forecast this boundary")):
            shortcut.respond(
                game, "pilot:C", {**identity, "pass_repeats": 1, "hold_after": True},
                intervention=LoopIntervention("held-instant", None, next_repeat=True),
            )
        self.assertEqual((1, {"C"}), (proposal.responses["C"], proposal.wants_hold))
        self.assertEqual({"C": "undying"}, proposal.hold_steps)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for seat in ("B", "D"):
            shortcut.respond(game, f"pilot:{seat}", {**identity, "pass_repeats": 3})
        shortcut.execute(game, proposal, {})
        self.assertEqual((1, "undying", ("C",)), (proposal.completed_repeats, proposal.reached_step, proposal.held))
        self.assertEqual(["pilot:C"], game.pending_principals())
        self.assertTrue(any("held-instant" in (row.get("card"), row.get("source")) for row in _actions(game, "C")))
        self.replay(game, load=True)

    def test_one_plan_eliminates_multiple_targets_in_order_and_replays(self):
        game, shortcut, feeder, _ = self.demonstrated_loop(life={"B": 3, "C": 2, "D": 1}, borrowed=True)
        offer = shortcut.view(game, "pilot:A")
        self.assertEqual(["B", "C", "D"], offer["eligible_targets"])
        identity = {"id": offer["id"]}
        with self.assertRaises(ValueError):
            shortcut.respond(game, "pilot:A", {**identity, "targets": ["B", "B"]})
        proposal = shortcut.respond(game, "pilot:A", {**identity, "targets": ["B", "D", "C"]})
        self.assertEqual(
            [{"target": "B", "repeats": 1}, {"target": "D", "repeats": 1}, {"target": "C", "repeats": 2}],
            proposal.public()["segments"],
        )
        before = len(game.commands)
        for seat in offer["opponents"]:
            shortcut.respond(game, f"pilot:{seat}", {**identity, "pass_repeats": 4})
        shortcut.execute(game, proposal, {})
        self.assertEqual((4, None), (proposal.completed_repeats, proposal.reason))
        self.assertEqual(["B", "D", "C"], game.state.eliminated_players)
        self.assertTrue(game.state.game_over)
        self.assertEqual("A", game.state.winner)
        controlled_land = next(card for card in game.state.cards.values() if card.ref == "borrowed-land")
        self.assertEqual("outside", controlled_land.zone)
        returned_land = next(card for card in game.state.cards.values() if card.ref == "loaned-land")
        self.assertIn(returned_land.zone, {"battlefield", "exile"})
        self.assertEqual(6, game.state.cards[feeder.object_id].counters["+1/+1"])
        self.assertEqual(["activate"] * 8, [row["action"] for row in game.commands[before:]])
        with TemporaryDirectory() as tmp:
            writer = DirectoryGamePersistence(tmp)
            service = GameService(game)
            writer.save_shortcut_terminal(service)
            directory = writer.game_directory(game.state.game_id)
            before_review = json.loads((directory / "manifest.json").read_bytes())
            self.assertFalse((directory / "review.json").exists())
            restarted = DirectoryGamePersistence(tmp)
            self.assertEqual((game.state.game_id,), restarted.pending_terminal_review_game_ids())
            recovered = restarted.load(self.db, game.state.game_id, verify_rules=True)
            self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(recovered.session.state))

            with patch("quorune.persistence.write_review_artifacts", side_effect=OSError("interrupted review")):
                with self.assertRaises(OSError):
                    restarted.finish_shortcut_review(recovered)
            self.assertEqual((game.state.game_id,), restarted.pending_terminal_review_game_ids())
            self.assertFalse((directory / "hidden-information-audit.json").exists())
            self.assertFalse((directory / "review.json").exists())

            completed = []
            fresh_runtime = SimpleNamespace(
                records=DirectoryGamePersistence(tmp),
                resident_commands={},
                _load_game_service=lambda game_id, **_args: restarted.load(self.db, game_id, verify_rules=True),
                profile_metrics=SimpleNamespace(notify_completed=lambda: completed.append(True)),
            )
            rendering, release = Event(), Event()

            def blocked_renderer(*args, **kwargs):
                rendering.set()
                if not release.wait(90):
                    raise TimeoutError("The committed game reader did not finish.")
                return write_review_artifacts(*args, **kwargs)

            with patch("quorune.persistence.write_review_artifacts", side_effect=blocked_renderer):
                with ThreadPoolExecutor(max_workers=1) as executor:
                    recovery = executor.submit(lambda: asyncio.run(ServerRuntime.recover_shortcut_reviews(fresh_runtime)))
                    recovery.add_done_callback(lambda _result: rendering.set())
                    try:
                        self.assertTrue(rendering.wait(60))
                        if recovery.done():
                            recovery.result()
                            self.fail("Terminal review recovery finished before rendering.")
                        reader_lock = fresh_runtime.records._record_lock(game.state.game_id)
                        self.assertTrue(reader_lock.acquire(timeout=1))
                        reader_lock.release()
                        readable = fresh_runtime.records.load(self.db, game.state.game_id, verify_rules=True)
                        self.assertTrue(readable.session.state.game_over)
                        self.assertFalse((directory / "review.json").exists())
                    finally:
                        release.set()
                    recovery.result(timeout=45)
            self.assertTrue((directory / "hidden-information-audit.json").is_file())
            self.assertTrue((directory / "review.json").is_file())
            self.assertTrue((directory / "review.md").is_file())
            after_review = json.loads((directory / "manifest.json").read_bytes())
            fidelity = json.loads((directory / "review.json").read_bytes())["fidelity"]
            self.assertEqual({
                "classification": fidelity["classification"],
                "eligible": fidelity["review_eligible"],
                "matchup_evidence": fidelity["matchup_evidence"],
            }, after_review.pop("review"))
            before_review.pop("review", None)
            self.assertEqual(before_review, after_review)
            self.assertEqual((), restarted.pending_terminal_review_game_ids())
            self.assertEqual([True], completed)
        self.replay(game, load=True)

    def test_prepared_native_result_needs_exact_live_prefix_and_real_approvals(self):
        game, shortcut, _, _ = self.demonstrated_loop()
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            game.save(directory)
            reference = CommanderSession.load(self.db, directory, verify_rules=True)

        offer = shortcut.view(game, "pilot:A")
        proposal = shortcut.respond(game, "pilot:A", {"id": offer["id"], "repeat_count": 2})
        boundary = NativeForecastBoundary.capture(game, proposal)

        compiler = LoopShortcut()
        ready = compiler.view(reference, "pilot:A")
        reference_proposal = compiler.respond(reference, "pilot:A", {"id": ready["id"], "repeat_count": 2})
        for seat in ready["opponents"]:
            compiler.respond(reference, f"pilot:{seat}", {
                "id": ready["id"], "pass_repeats": 1 if seat == "C" else 2,
            })
        compiler.execute(reference, reference_proposal, {})
        forecast = NativeLoopForecast.capture(boundary, reference_proposal, reference)

        self.assertFalse(forecast.install(game, proposal))
        for seat in offer["opponents"]:
            shortcut.respond(game, f"pilot:{seat}", {
                "id": offer["id"], "pass_repeats": 1 if seat == "C" else 2,
            })
        game.state.players["B"].life += 1
        self.assertFalse(forecast.install(game, proposal))
        self.assertEqual(0, proposal.completed_repeats)
        game.state.players["B"].life -= 1

        durable_hashes = []

        class RecordingPersistence:
            def save(self, service):
                durable_hashes.append(authoritative_state_hash(service.session.state))

        async def publish_prepared_result():
            published = asyncio.Event()

            def notify(_):
                if durable_hashes:
                    published.set()

            actor = GameActor(
                GameService(game), persistence=RecordingPersistence(), publish_command_change=notify,
            )
            try:
                body = await actor.loop_shortcut("pilot:A")
                identity = {"id": body["id"]}
                await actor.loop_shortcut("pilot:A", {**identity, "repeat_count": 2})
                self.assertTrue(await actor.cache_loop_forecast(forecast))
                self.assertEqual([], durable_hashes)
                for seat in body["opponents"]:
                    await actor.loop_shortcut(f"pilot:{seat}", {
                        **identity, "pass_repeats": 1 if seat == "C" else 2,
                    })
                await asyncio.wait_for(published.wait(), timeout=10)
                result = await actor.loop_shortcut("pilot:A")
                self.assertEqual((1, ["C"]), (result["completed_repeats"], result["held"]))
            finally:
                await actor.close()

        asyncio.run(publish_prepared_result())
        expected_hash = authoritative_state_hash(reference.state)
        self.assertEqual([expected_hash], durable_hashes)
        self.assertEqual(expected_hash, authoritative_state_hash(game.state))
        self.replay(game, load=True)
