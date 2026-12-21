"""CR 701.55. Provisional host fixture with no registered card authority."""

import json
import unittest
from unittest.mock import patch

from common import prepare_fixture_main_phase
from inherited_composition_fixture import InheritedNativeFixture
from quorune.compiler.villainous_choice import Action, OPERATION, VillainousInstruction, VillainousProgram
from quorune.model import GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.villainous_choice import VILLAINOUS_CHOICE_HANDLERS


PROGRAM = VillainousProgram((Action.LOSE_LIFE,), (Action.SACRIFICE, Action.DRAW))


class VillainousChoiceTests(unittest.TestCase):
    def setUp(self):
        self.registry = SemanticChoiceRegistry(VILLAINOUS_CHOICE_HANDLERS).freeze()
        self.handler = self.registry.handler_for_operation(OPERATION)
        self.query = SnapshotSemanticChoiceQuery(
            seat_order=("A", "B", "C", "D"), active_order=("A", "B", "C", "D"),
            apnap_order=("C", "D", "A", "B"),
        )

    def prepare(self, effect, actor="A"):
        return self.handler.prepare(effect, SemanticChoiceContext(
            actor, "S1", "A", "Fixture", None, None, "test", 1, self.query,
        ))

    def start(self):
        first = self.prepare(PROGRAM.compile(["B", "C", "A"], additional={"C": 1}))
        self.assertIsNone(first.request)
        effect, = first.auto_continue.prepend_effects
        self.assertEqual("C", effect["player"])
        return effect

    def saved(self, prompt):
        return SemanticChoiceContinuation(
            self.handler.handler_id, self.handler.schema_version, "S1", prompt.continuation_effect,
            (), None, "fixture", SemanticChoiceFrame("test", 1, "S1", 4, "A"),
        )

    def test_only_selected_program_precedes_next_choice(self):
        prompt = self.prepare(self.start(), "C")
        saved = self.saved(prompt)
        values = prompt.request.choice.legal_values
        self.assertEqual(2, len(values))
        self.assertTrue(values[1].startswith("B. sacrifice a creature, then draw a card"))
        self.assertNotIn("counts", prompt.request.payload())
        self.assertEqual((), prompt.request.simultaneous_actors)
        result = self.handler.complete(saved, {"choice": values[1]}, self.query)
        sacrifice, draw, again = result.prepend_effects
        self.assertEqual("A", sacrifice["actor"])
        self.assertEqual(("choose_cards_apnap", "sacrifice", ("C",), 1),
                         (sacrifice["op"], sacrifice["then"], sacrifice["players"], sacrifice["count"]))
        self.assertEqual({"op": "draw", "player": "C", "count": 1, "private": True}, dict(draw))
        self.assertEqual(("C", 2), (again["player"], again["iteration"]))
        self.assertEqual((), result.intents)

    def test_reload_does_not_repeat_first_branch_or_accept_old_response(self):
        first = self.prepare(self.start(), "C")
        old = {"choice": first.request.choice.legal_values[0]}
        loss, again = self.handler.complete(self.saved(first), old, self.query).prepend_effects
        self.assertEqual({"op": "life", "player": "C", "delta": -1}, dict(loss))
        second = self.prepare(again, "C")
        wire = json.dumps(self.saved(second).to_dict(), sort_keys=True)
        owner, reloaded = self.registry.decode_continuation(json.loads(wire))
        for forged in (old, {"choice": "B"}, {"choice": second.request.choice.legal_values[1], "player": "A"}):
            with self.assertRaises(SemanticChoiceError):
                owner.complete(reloaded, forged, self.query)
            self.assertEqual(wire, json.dumps(reloaded.to_dict(), sort_keys=True))
        answer = {"choice": second.request.choice.legal_values[1]}
        result = owner.complete(reloaded, answer, self.query)
        self.assertEqual(result, owner.complete(self.saved(second), answer, self.query))
        self.assertEqual(["choose_cards_apnap", "draw", OPERATION], [e["op"] for e in result.prepend_effects])
        self.assertEqual("A", result.prepend_effects[-1]["player"])

    def test_departed_player_skips_all_remaining_repetitions(self):
        initial = self.start()
        prompt = self.prepare(initial, "C")
        answer = {"choice": prompt.request.choice.legal_values[0]}
        saved = self.saved(prompt)
        _, queued = self.handler.complete(saved, answer, self.query).prepend_effects
        self.query = SnapshotSemanticChoiceQuery(
            seat_order=("A", "B", "C", "D"), active_order=("A", "B", "D"),
            apnap_order=("D", "A", "B"),
        )
        with self.assertRaises(SemanticChoiceError):
            self.handler.complete(saved, answer, self.query)
        skipped = self.prepare(queued, "C")
        self.assertIsNone(skipped.request)
        following, = skipped.auto_continue.prepend_effects
        self.assertEqual(("A", 1), (following["player"], following["iteration"]))
        last = self.prepare(PROGRAM.compile(["C"]))
        self.assertIsNone(last.request)
        self.assertEqual((), last.auto_continue.prepend_effects)

    def test_bad_program_or_inconsistent_round_cannot_issue_a_prompt(self):
        for extra in ({"B": True}, {"B": -1}, {"D": 1}):
            with self.assertRaises(ValueError):
                PROGRAM.compile(["B"], additional=extra)
        raw = PROGRAM.compile(["B"])
        for branches in ([], [["draw a card"]], [[], ["draw a card"]], [["win"], ["draw a card"]]):
            with self.assertRaises(SemanticChoiceError):
                self.prepare({**raw, "branches": branches})
        round_effect = self.start()
        with self.assertRaises(SemanticChoiceError):
            self.prepare(round_effect, "B")
        for change in ({"iteration": True}, {"iteration": 3}, {"order": ("A", "B", "C")},
                       {"_stack": "S2"}, {"_controller": "B"}):
            with self.assertRaises(SemanticChoiceError):
                self.prepare({**round_effect, **change}, "C")


class VillainousHostTests(InheritedNativeFixture, unittest.TestCase):
    def begin_choice(self, effect):
        # Opt into this candidate only in the fixture's dispatch points.
        ordinary = default_semantic_choice_registry()
        self.assertNotIn(OPERATION, ordinary.operations)
        registry = SemanticChoiceRegistry(
            [ordinary.handler_for_operation(op) for op in ordinary.operations] + list(VILLAINOUS_CHOICE_HANDLERS)
        ).freeze()
        game = self.session(70155001)
        prepare_fixture_main_phase(game, "C")
        engine = game.engine
        for module in ("quorune.engine", "quorune.semantic_choices.engine_coordination"):
            override = patch(module + ".default_semantic_choice_registry", return_value=registry)
            override.start()
            self.addCleanup(override.stop)
        ref = engine._next_ref("S")
        source = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
            controller="A", label="Villainous choice fixture", visibility=list(engine.seats),
        )
        engine.state.stack.append(source)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        player = game.state.players["C"]
        life = player.life
        hand = len(player.zones["hand"])
        self.assertFalse(player.zones["battlefield"])
        engine._continue_resolution(
            stack_ref=ref, effects=[effect],
            destination=None, note="Villainous choice fixture",
        )
        return game, ref, life, hand

    def test_impossible_sacrifice_draws_before_next_seat_and_rejects_stale_actions(self):
        game, ref, life, hand = self.begin_choice(PROGRAM.compile(["B", "C"], additional={"C": 1}))

        def command(seat, branch):
            pending = game.state.pending_decision
            self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
            ctx = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
            values = ctx["legal_actions"][0]["choice_schema"]["legal_values"]
            return {"action_id": "choose", "choice": values[branch]}

        def reject(seat, action):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + seat, action).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

        first = command("C", 0)
        reject("B", first)
        reject("C", {"action_id": "choose", "choice": "forged"})
        result = game.act("pilot:C", first)
        self.assertTrue(result.ok, result.summary)
        player = game.state.players["C"]
        self.assertEqual((life - 1, hand), (player.life, len(player.zones["hand"])))
        second = command("C", 1)
        reject("C", first)
        before_draw = set(game.state.players["C"].zones["hand"])
        result = game.act("pilot:C", second)
        self.assertTrue(result.ok, result.summary)
        command("B", 0)
        player = game.state.players["C"]
        self.assertEqual((life - 1, hand + 1), (player.life, len(player.zones["hand"])))
        drawn, = set(player.zones["hand"]) - before_draw
        for principal in ("pilot:B", "spectator"):
            packet = game.packet(principal, full=True)
            ref = game.state.cards[drawn].ref
            # A short ref can occur by chance inside the opaque decision capability.
            # Inspect every other field, including embedded references in prose.
            decision = packet.get("decision")
            if decision and "cap" in decision:
                cap = decision["cap"]
                self.assertRegex(cap, r"^c_[A-Za-z0-9_-]{40,}$")
                self.assertNotEqual(cap, ref)
                packet = {**packet, "decision": {k: v for k, v in decision.items() if k != "cap"}}
            self.assertNotIn(ref, json.dumps(packet))
        previous = game.state.players["B"].life
        result = game.act("pilot:B", command("B", 0))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(previous - 1, game.state.players["B"].life)
        self.assertNotIn(ref, [item.ref for item in game.state.stack])

    def test_bound_instruction_replays_between_choices_and_hides_future_rounds(self):
        instruction = VillainousInstruction.parse(
            "Each player faces a villainous choice — That player loses 1 life, or "
            "that player sacrifices a creature, then that player draws a card."
        )
        game, ref, life, hand = self.begin_choice(instruction.compile(additional={"C": 1}))

        def prompt(actor):
            pending = game.state.pending_decision
            self.assertEqual([actor], pending.actors)
            packet = game.packet("pilot:" + actor, full=True)
            action = packet["decision"]["ctx"]["legal_actions"][0]
            values = action["choice_schema"]["legal_values"]
            self.assertEqual(2, len(values))
            for principal in ("spectator", "pilot:" + ("D" if actor == "C" else "C")):
                public = json.dumps(game.packet(principal, full=True))
                for value in values:
                    self.assertNotIn(value, public)
            return action, values

        _, first = prompt("C")
        self.assertTrue(game.act("pilot:C", {"action_id": "choose", "choice": first[0]}).ok)
        action, second = prompt("C")
        self.assertNotEqual(first, second)
        state = game.state
        self.assertEqual(life - 1, state.players["C"].life)
        self.assertEqual(hand, len(state.players["C"].zones["hand"]))
        engine = game.engine
        restored = type(engine)(
            engine.card_db, GameState.from_dict(json.loads(json.dumps(state.to_dict()))), engine.semantics,
        )
        before = authoritative_state_hash(state)
        self.assertEqual(before, authoritative_state_hash(restored.state))

        def respond(host, choice):
            cap, = (cap for cap in host.permissions.pending_capabilities() if cap.principal == "pilot:C")
            return host.try_submit(token=cap.token, principal=cap.principal, action=action["action"],
                                   payload={"choice": choice})

        self.assertFalse(respond(restored, first[0]).ok)
        self.assertEqual(before, authoritative_state_hash(restored.state))
        for host in (engine, restored):
            result = respond(host, second[1])
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(["D"], host.state.pending_decision.actors)
            player = host.state.players["C"]
            self.assertEqual((life - 1, hand + 1), (player.life, len(player.zones["hand"])))
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored.state))

        for seat in ("D", "A", "B"):
            _, values = prompt(seat)
            prior = game.state.players[seat].life
            result = game.act("pilot:" + seat, {"action_id": "choose", "choice": values[0]})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(prior - 1, game.state.players[seat].life)
        self.assertNotIn(ref, [item.ref for item in game.state.stack])
