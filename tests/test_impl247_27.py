"""Private library partitions. Experimental instructions do not grant admission."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import load_assets, make_rules_fixture_session
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.scry import LibraryPartitionRound
from quorune.semantic_choices.vote import VOTE_OPERATION, VOTE_REGISTRY


class LibraryInstructionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        self.session = make_rules_fixture_session(
            self.db, self.first, self.second, seed=70122027, players=4,
        )
        self.host = self.session.engine
        self.item = StackItem(
            stack_id="library-id", ref="S-library", kind="ability",
            controller="B", label="Inspect", context={"currently_resolving": True},
        )
        self.host.state.stack.append(self.item)
        self.frame = SemanticChoiceFrame("", None, self.item.ref, 4, "B", pending_choice_id="private-4")

    def libraries(self):
        return {seat: list(self.host.state.players[seat].zones["library"]) for seat in "ABCD"}

    def top(self, seat):
        cards = self.host.state.cards
        return tuple((cards[key].ref, cards[key].printed_name)
                     for key in reversed(self.libraries()[seat][-2:]))

    def begin(self, text="Each player scries 2.", **kwargs):
        return LibraryPartitionRound.begin_instruction(self.host, text, self.frame, **kwargs)

    @staticmethod
    def split(cards):
        first, second = cards
        return {"cards": {"top": [second[0]], "bottom": [first[0]]}}

    def test_all_look_before_apnap_and_commit_together(self):
        before = self.libraries()
        order = self.host.apnap_order()
        shown = {}
        choices = []

        def show(seat, cards):
            self.assertFalse(choices)
            self.assertEqual(self.top(seat), cards)
            shown[seat] = cards

        def decide(seat, payload):
            self.assertEqual(order, list(shown))
            self.assertEqual(before, self.libraries())
            self.assertEqual(order[len(choices)], seat)
            choices.append(seat)
            self.assertEqual([{"id": ref, "name": name} for ref, name in shown[seat]],
                             payload["objects"])
            refs = payload["legal_actions"][0]["choice_schema"]["legal_refs"]
            self.assertEqual([ref for ref, _ in shown[seat]], refs)
            return self.split(shown[seat])

        current = self.begin()
        current.resolve(self.host, show=show, decide=decide)
        self.assertEqual(order, choices)
        self.assertEqual({s: [v[-1], *v[:-1]] for s, v in before.items()}, self.libraries())
        for seat in order:
            self.assertEqual((), current.project(self.host, seat))
        with self.assertRaises(SemanticChoiceError):
            current.resolve(self.host, show=show, decide=decide)

    def test_replay_remaining_choices_expires_first_look_and_rejects_rebinding(self):
        order = self.host.apnap_order()
        current = self.begin()
        current.choose(self.host, order[0], self.split(self.top(order[0])))
        saved = json.loads(json.dumps(current.private_checkpoint(self.host)))
        for field, value in (("instruction_pointer", 5), ("pending_choice_id", "private-5"),
                             ("instruction_pointer", 4.0)):
            changed = {**saved, "frame": {**saved["frame"], field: value}}
            with self.assertRaises(SemanticChoiceError):
                self.begin(checkpoint=changed)
        resumed = self.begin(checkpoint=saved)
        self.assertEqual((), resumed.project(self.host, order[0]))
        shown = []

        def run(round_):
            shown.clear()
            round_.resolve(self.host, show=lambda seat, _: shown.append(seat),
                           decide=lambda seat, _: self.split(self.top(seat)))
            self.assertEqual(order[1:], shown)
            return authoritative_state_hash(self.host.state)

        with self.assertRaisesRegex(RuntimeError, "rewind"):
            with self.host.transaction():
                uninterrupted = run(current)
                raise RuntimeError("rewind")
        self.assertEqual(uninterrupted, run(resumed))

    def test_fateseal_shows_only_actor_and_cannot_redirect(self):
        before = self.libraries()
        current = self.begin("Fateseal two.", resolved_opponent="D")
        saved = current.private_checkpoint(self.host)
        with self.assertRaises(SemanticChoiceError):
            self.begin("Fateseal two.", resolved_opponent="A", checkpoint=saved)
        current = self.begin("Fateseal two.", resolved_opponent="D", checkpoint=saved)
        for viewer in ("A", "C", "D", "spectator"):
            self.assertEqual((), current.project(self.host, viewer))
        shown = []
        expected = self.top("D")
        with patch.object(type(self.host), "_dispatch_semantic_event") as notify:
            current.resolve(self.host, show=lambda seat, cards: shown.append((seat, cards)),
                            decide=lambda seat, _: self.split(expected))
            notify.assert_not_called()
        self.assertEqual([("B", expected)], shown)
        before["D"].insert(0, before["D"].pop())
        self.assertEqual(before, self.libraries())
        self.assertEqual((), current.project(self.host, "B"))

    def test_opponent_binding_requires_eligible_non_ally_before_exposure(self):
        config = self.host.state.config
        self.host.state.config = replace(
            config, format_name="two_headed_giant",
            giant_teams={"A": "one", "B": "one", "C": "two", "D": "two"},
        )
        for owner in (None, "A", "B", "spectator"):
            with self.assertRaises(SemanticChoiceError):
                self.begin("Fateseal 2.", resolved_opponent=owner)
        current = self.begin("Fateseal 2.", resolved_opponent="C")
        self.assertEqual(self.top("C"), current.project(self.host, "B"))
        self.host.state.config.giant_teams.update({"A": "two", "C": "one"})
        with self.assertRaises(SemanticChoiceError):
            current.project(self.host, "B")

    def test_failed_late_choice_restores_host_and_round(self):
        current = self.begin()
        order = self.host.apnap_order()
        before = authoritative_state_hash(self.host.state)

        def decide(seat, _):
            if seat == order[-1]:
                return self.split(self.top(order[0]))
            return self.split(self.top(seat))

        with self.assertRaises(SemanticChoiceError):
            current.resolve(self.host, show=lambda *_: None, decide=decide)
        self.assertEqual(before, authoritative_state_hash(self.host.state))
        self.assertEqual(order[0], current.pending)
        self.assertEqual([], current.private_checkpoint(self.host)["answers"])
        self.host.state.stack[-1].controller = "A"
        with self.assertRaises(SemanticChoiceError):
            current.project(self.host, order[0])

    def test_fixed_registered_handler_rejects_mismatched_viewer_on_resume(self):
        effect = {"op": "scry", "count": 2, "player": "B"}
        self.host._begin_semantic_choice(
            item=self.item, effect=effect, remaining=[], destination=None, note="inspect",
        )
        decision = self.host.state.pending_decision
        self.assertEqual(["B"], decision.actors)
        self.assertEqual({"B"}, set(decision.payload_by_actor))
        registry = default_semantic_choice_registry()
        handler, continuation = registry.decode_continuation(decision.continuation)
        query = self.host._semantic_choice_query("B", effect=continuation.effect, stack_item=self.item)
        response = self.split(self.top("B"))
        self.assertEqual("B", handler.complete(continuation, response, query).intents[0].player)
        for field in ("player", "_choice_actor"):
            changed = replace(continuation, effect={**continuation.effect, field: "C"})
            with self.assertRaises(SemanticChoiceError):
                handler.complete(changed, response, query)

        for source in (None, replace(query.resolution_source, stack_ref="S-repeated")):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, response, replace(query, resolution_source=source))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, response,
                             replace(query, active_order=("A", "C", "D")))

    def test_registered_private_packets_and_rejection_preserve_pending_state(self):
        self.host._begin_semantic_choice(
            item=self.item, effect={"op": "scry", "count": 2, "player": "B"},
            remaining=[], destination=None, note="private",
        )
        refs = {ref for ref, _ in self.top("B")}
        owner = self.session.packet("pilot:B", full=True)
        self.assertEqual(refs, {row["id"] for row in owner["decision"]["ctx"]["preview_cards"]})
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(self.session.packet(principal, full=True))
            self.assertTrue(all(ref not in packet for ref in refs))
        command = {"action_id": "choose", **self.split(self.top("B"))}
        before = authoritative_state_hash(self.host.state)
        self.assertFalse(self.session.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(self.host.state))
        self.host.state.pending_decision.continuation["effect"]["player"] = "C"
        before = authoritative_state_hash(self.host.state)
        self.assertFalse(self.session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(self.host.state))

    def test_fixed_handler_rejects_foreign_library_rows_before_preparing_a_look(self):
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation("scry")
        effect = {"op": "scry", "count": 2, "player": "B"}
        context = self.host._semantic_choice_context(self.item, "B", effect)
        top_ref = self.top("B")[0][0]
        foreign = replace(context.query, object_rows=tuple(
            replace(row, owner="C") if row.ref == top_ref else row
            for row in context.query.object_rows
        ))
        for changed in (replace(context, actor="C"), replace(context, stack_ref="other"),
                        replace(context, query=foreign)):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(effect, changed)
        self.assertIsNone(self.host.state.pending_decision)

    def test_instruction_requires_active_resolving_frame_and_current_decision(self):
        before = authoritative_state_hash(self.host.state)
        for frame in (replace(self.frame, pending_choice_id=None),
                      replace(self.frame, controller="D")):
            with self.assertRaises(SemanticChoiceError):
                LibraryPartitionRound.begin_instruction(
                    self.host, "Fateseal 1.", frame, resolved_opponent="A",
                )
        self.assertEqual(before, authoritative_state_hash(self.host.state))
        current = self.begin()
        self.host._begin_semantic_choice(
            item=self.item, effect={"op": "scry", "count": 2, "player": "B"},
            remaining=[], destination=None, note="other decision",
        )
        with self.assertRaises(SemanticChoiceError):
            current.project(self.host, "A")
        self.host.permissions.invalidate_current()
        self.host.state.pending_decision = None
        self.item.context.pop("currently_resolving")
        with self.assertRaises(SemanticChoiceError):
            current.project(self.host, "A")

    def test_unsupported_instructions_stay_outside_default_admission(self):
        registry = default_semantic_choice_registry()
        self.assertEqual((VOTE_OPERATION,), VOTE_REGISTRY.operations)
        self.assertEqual(("library.scry.fixed_controller",),
                         registry.handler_for_operation("scry").capability_dependencies)
        for operation in (VOTE_OPERATION, "clash", "scry_each", "fateseal"):
            with self.assertRaises(SemanticChoiceError):
                registry.handler_for_operation(operation)
        for text in ("Fateseal X.", "Each player scries 2, then draws a card.",
                     "Each opponent scries 2.", "Scry 2.", "Fateseal -1."):
            with self.assertRaises(SemanticChoiceError):
                self.begin(text)
        with self.assertRaises(SemanticChoiceError):
            self.begin(resolved_opponent="D")
