"""Exercise explicit votes through the semantic registry and replay codec."""

from dataclasses import replace
import json
import unittest

from quorune.compiler.vote import compile_vote
from quorune.object_query import ObjectQueryResult
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.rules.fame_fortune_choices import fame_fortune_effect
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.vote import VOTE_REGISTRY, prepare_vote
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame,
)


WORDS = "Starting with you, each player votes for grace or condemnation."
OBJECTS = "Starting with you, each player votes for a nonland permanent you don't control."


class VoteTests(unittest.TestCase):
    def setUp(self):
        seats = ("a", "b", "c")
        self.query = SnapshotSemanticChoiceQuery(seats, seats, apnap_order=seats)
        self.registry = VOTE_REGISTRY
        self.handler = self.registry.handler_for_operation("cast_vote")

    def prepare(self, effect, *, actor=None, query=None):
        context = SemanticChoiceContext(actor or effect["player"], "stack1", "b", "Vote",
                                        None, None, "test.vote", 1, query or self.query)
        prepared = self.handler.prepare(effect, context)
        frame = SemanticChoiceFrame("test.vote", 1, "stack1", 0, "b")
        continuation = SemanticChoiceContinuation(
            self.handler.handler_id, 1, "stack1", prepared.continuation_effect, (), None, "", frame,
        )
        return prepared.request.payload(), continuation

    def test_instruction_to_preparation_requires_explicit_vote(self):
        context = SemanticChoiceContext("b", "stack1", "b", "Vote", None, None,
                                        "test.vote", 1, self.query)
        self.assertIsNone(prepare_vote(WORDS.replace("votes for", "chooses"), context))
        prepared = prepare_vote(WORDS, context, vote_counts={"b": 2})
        self.assertEqual(prepared.continuation_effect["_order"], ("b", "c", "a"))
        self.assertEqual(prepared.request.choice.required, 2)
        self.assertEqual(prepared.request.choice.legal_values, ("grace", "condemnation"))
        self.assertEqual(prepared.preparation_intents, ())

    def test_bound_starter_is_independent_of_controller_and_active_player(self):
        text = WORDS.replace("Starting with you", "Starting with target player")
        effect = compile_vote(text, controller="b", target_player="c")
        with self.assertRaises(ValueError):
            compile_vote(text, controller="b")
        with self.assertRaises(ValueError):
            compile_vote(WORDS, controller="b", target_player="c")
        with self.assertRaises(SemanticChoiceError):
            self.prepare(compile_vote(text, controller="b", target_player="gone"))
        for wrong in ("a", "b"):
            with self.assertRaises(SemanticChoiceError):
                self.prepare(effect, actor=wrong)
        _, first = self.prepare(effect)
        self.assertEqual(first.effect["_order"], ("c", "a", "b"))
        result = self.handler.complete(first, {"votes": {"vote:0": "grace"}}, self.query)
        self.assertEqual(result.intents[0].actor, "c")
        self.assertEqual(result.prepend_effects[0]["player"], "a")
        _, second = self.prepare(result.prepend_effects[0])
        changed = replace(self.query, apnap_order=("a", "c", "b"))
        with self.assertRaises(SemanticChoiceError):
            self.handler.complete(second, {"votes": {"vote:0": "grace"}}, changed)

    def test_starter_and_replay_at_second_voter(self):
        effect = compile_vote(WORDS, controller="b")
        with self.assertRaises(SemanticChoiceError):
            self.prepare(effect, actor="a")
        _, first = self.prepare(effect)
        yes = {"votes": {"vote:0": "grace"}}
        no = {"votes": {"vote:0": "condemnation"}}
        committed = self.handler.complete(first, yes, self.query)
        payload, second = self.prepare(committed.prepend_effects[0])
        self.assertEqual(second.effect["player"], "c")
        self.assertEqual(payload["ballots"], [["b", ["grace"]]])
        self.assertNotIn("_bindings", payload)
        self.assertNotIn("vote_counts", payload)
        wire = json.loads(json.dumps(second.to_dict()))
        handler, restored = self.registry.decode_continuation(wire)
        replayed = handler.complete(restored, no, self.query)
        self.assertEqual(replayed, self.handler.complete(second, no, self.query))
        _, third = self.prepare(replayed.prepend_effects[0])
        last = handler.complete(third, yes, self.query)
        self.assertEqual(last.prepend_effects, ())
        events = committed.intents + replayed.intents + last.intents
        self.assertEqual([e.actor for e in events], ["b", "c", "a"])
        self.assertEqual([e.event_code for e in events], ["vote.cast"] * 3)
        self.assertEqual(dict(events[-1].details["totals"]), {"grace": 2, "condemnation": 1})

    def test_multiple_votes_atomic_and_ordered(self):
        effect = compile_vote(WORDS, controller="b", vote_counts={"b": 2})
        payload, first = self.prepare(effect)
        schema = payload["legal_actions"][0]["choice_schema"]
        self.assertEqual(schema["required"], 2)
        self.assertEqual(schema["legal_refs"], ["vote:0", "vote:1"])
        before = first.to_dict()
        for bad in ({}, {"vote:0": "grace"}, {"vote:1": "bad", "vote:0": "grace"},
                    {"vote:0": "grace", "vote:1": "grace", "vote:2": "grace"}):
            with self.assertRaises(SemanticChoiceError):
                self.handler.complete(first, {"votes": bad}, self.query)
            self.assertEqual(first.to_dict(), before)
        for other in ("grace", "condemnation"):
            result = self.handler.complete(
                first, {"votes": {"vote:1": other, "vote:0": "grace"}}, self.query,
            )
            self.assertEqual(len(result.intents), 1)
            self.assertEqual(result.intents[0].details["votes"], ("grace", other))
            self.assertEqual(result.prepend_effects[0]["player"], "c")
            self.assertEqual(result.prepend_effects[0]["_ballots"], (("b", ("grace", other)),))

    def test_nonvote_and_malformed_instructions_rejected(self):
        for text in (WORDS.replace("votes for", "chooses"), "Whenever you vote, draw a card.",
                     WORDS + " Draw a card.", WORDS.replace("grace", "condemnation"),
                     WORDS.replace("grace", "1")):
            self.assertIsNone(compile_vote(text, controller="b"))
            with self.assertRaises(SemanticChoiceError):
                self.prepare({**compile_vote(WORDS, controller="b"), "instruction": text})
        with self.assertRaises(SemanticChoiceError):
            self.prepare({**compile_vote(WORDS, controller="b"), "op": "choose_fame_or_fortune"})
        for counts in ({"b": True}, {"b": 0}, {"b": -1}, {"absent": 1}):
            with self.assertRaises(SemanticChoiceError):
                self.prepare(compile_vote(WORDS, controller="b", vote_counts=counts))

    def test_numbers_keep_type_and_reject_unlisted_values(self):
        effect = compile_vote("Starting with you, each player votes for 0 or 2.", controller="b")
        _, first = self.prepare(effect)
        for bad in ("1", False, 0, "02", None):
            with self.assertRaises(SemanticChoiceError):
                self.handler.complete(first, {"votes": {"vote:0": bad}}, self.query)
        result = self.handler.complete(first, {"votes": {"vote:0": "0"}}, self.query)
        self.assertEqual(result.intents[0].details["votes"], (0,))
        self.assertIs(type(result.intents[0].details["votes"][0]), int)

    def test_object_incarnation_rollback_and_projection(self):
        row = ObjectQueryResult("physical", "card1", "Hidden Name", "a", "a", "battlefield",
                                ("creature",), logical_object_id="incarnation1", face_down=True)
        rows = (row, replace(row, ref="card2", controller="b"),
                replace(row, ref="card3", types=("land",)), replace(row, ref="card4", zone="hand"),
                replace(row, ref="card5", phased_out=True))
        query = replace(self.query, object_rows=rows)
        payload, first = self.prepare(compile_vote(OBJECTS, controller="b"), query=query)
        schema = payload["legal_actions"][0]["choice_schema"]
        self.assertEqual(schema["legal_values"], ["card1"])
        for secret in ("physical", "Hidden Name", "incarnation1", "card4"):
            self.assertNotIn(secret, json.dumps(payload))
        response = {"votes": {"vote:0": "card1"}}
        before = first.to_dict()
        for changed in (replace(row, logical_object_id="new"), replace(row, controller="b"),
                        replace(row, zone="graveyard")):
            with self.assertRaises(SemanticChoiceError):
                self.handler.complete(first, response, replace(query, object_rows=(changed,)))
            self.assertEqual(first.to_dict(), before)
        result = self.handler.complete(first, response, query)
        self.assertEqual(result.intents[0].details["votes"], ("card1",))
        self.assertNotIn("incarnation1", repr(result.intents))

    def test_ordinary_choice_emits_no_vote_and_default_admission_is_unchanged(self):
        registry = default_semantic_choice_registry()
        self.assertNotIn("cast_vote", registry.operations)
        effect = fame_fortune_effect()
        effect["player"] = "a"
        effect["treasure"] = {**effect["treasure"], "controller": "b"}
        handler = registry.handler_for_operation(effect["op"])
        context = SemanticChoiceContext("a", "stack1", "b", "Choice", None, None,
                                        "test.ordinary", 1, self.query)
        prepared = handler.prepare(effect, context)
        continuation = SemanticChoiceContinuation(
            handler.handler_id, handler.schema_version, "stack1", prepared.continuation_effect,
            (), None, "", SemanticChoiceFrame("test.ordinary", 1, "stack1", 0, "b"),
        )
        completed = handler.complete(continuation, {"choice": "fortune"}, self.query)
        self.assertEqual([event.event_code for event in completed.intents], ["fame_fortune.choose"])
        with self.assertRaises(SemanticChoiceError):
            self.handler.complete(continuation, {"votes": {"vote:0": "grace"}}, self.query)

    def test_invalid_saved_history_never_advances(self):
        _, first = self.prepare(compile_vote(WORDS, controller="b"))
        response = {"votes": {"vote:0": "grace"}}
        result = self.handler.complete(first, response, self.query)
        _, second = self.prepare(result.prepend_effects[0])
        for change in ({"_order": ("b", "a", "c")}, {"_stack": "other"}, {"player": "a"},
                       {"vote_counts": {"c": 2}},
                       {"_ballots": (("c", ("grace",)),)}, {"_ballots": (("b", ("bad",)),)},
                       {"_ballots": (("b", ("grace",)), ("b", ("grace",)))}):
            forged = replace(second, effect=FrozenMap({**second.effect, **change}))
            with self.assertRaises(SemanticChoiceError):
                self.handler.complete(forged, response, self.query)

    def test_target_vote_rejects_rebound_controller_or_program(self):
        text = WORDS.replace("Starting with you", "Starting with target player")
        with self.assertRaises(SemanticChoiceError):
            self.prepare(compile_vote(text, controller="a", target_player="c"))
        _, first = self.prepare(compile_vote(text, controller="b", target_player="c"))
        for change in ({"controller": "a"}, {"semantic_program_id": "other.vote"},
                       {"semantic_program_version": 2}):
            frame = replace(first.semantic_frame, **change)
            with self.assertRaises(SemanticChoiceError):
                self.handler.complete(replace(first, semantic_frame=frame),
                                      {"votes": {"vote:0": "grace"}}, self.query)

    def test_second_voter_rejects_valid_but_rewritten_ballot(self):
        text = WORDS.replace("Starting with you", "Starting with target player")
        _, first = self.prepare(compile_vote(text, controller="b", target_player="c",
                                             vote_counts={"c": 2}))
        result = self.handler.complete(first, {"votes": {"vote:1": "condemnation",
                                                         "vote:0": "grace"}}, self.query)
        payload, second = self.prepare(result.prepend_effects[0])
        self.assertNotIn("_digest", json.dumps(payload))
        self.assertEqual(payload["ballots"], [["c", ["grace", "condemnation"]]])
        wire = json.loads(json.dumps(second.to_dict()))
        wire["effect"]["_ballots"][0][1][1] = "grace"
        handler, rewritten = self.registry.decode_continuation(wire)
        response = {"votes": {"vote:0": "grace"}}
        with self.assertRaises(SemanticChoiceError):
            handler.complete(rewritten, response, self.query)
        with self.assertRaises(SemanticChoiceError):
            self.prepare(rewritten.effect)
        _, restored = self.registry.decode_continuation(json.loads(json.dumps(second.to_dict())))
        resumed = handler.complete(restored, response, self.query)
        self.assertEqual(resumed, handler.complete(second, response, self.query))
        self.assertEqual([event.actor for event in resumed.intents], ["a"])
        self.assertEqual(resumed.prepend_effects[0]["player"], "b")

    def test_object_ballot_replay_revalidates_public_bindings(self):
        row = ObjectQueryResult("secret-id", "p1", "Hidden", "a", "a", "battlefield",
                                ("creature",), logical_object_id="inc1", face_down=True)
        other = replace(row, object_id="other-id", ref="p2", logical_object_id="inc2")
        land = replace(row, ref="p3", types=("Land", "creature"))
        effect = compile_vote(OBJECTS, controller="b", vote_counts={"c": 2})
        for malformed in (replace(other, logical_object_id="inc1"), replace(other, ref=" ")):
            with self.assertRaises(SemanticChoiceError):
                self.prepare(effect, query=replace(self.query, object_rows=(row, malformed)))
        query = replace(self.query, object_rows=(other, land, row))
        _, first = self.prepare(effect, query=query)
        result = self.handler.complete(first, {"votes": {"vote:0": "p2"}}, query)
        reordered = replace(query, object_rows=(row, land, other))
        payload, second = self.prepare(result.prepend_effects[0], query=reordered)
        self.assertEqual(payload["legal_actions"][0]["choice_schema"]["legal_values"], ["p1", "p2"])
        self.assertEqual(payload["ballots"], [["b", ["p2"]]])
        for secret in ("inc1", "inc2", "secret-id", "Hidden", "_digest"):
            self.assertNotIn(secret, json.dumps(payload))
        handler, restored = self.registry.decode_continuation(json.loads(json.dumps(second.to_dict())))
        before = restored.to_dict()
        response = {"votes": {"vote:0": "p1", "vote:1": "p2"}}
        stale = replace(query, object_rows=(row, land, replace(other, logical_object_id="new")))
        for answer, snapshot in ((response, stale), (None, query),
                                 ({"votes": {"vote:0": "p1", "vote:1": "p3"}}, query)):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(restored, answer, snapshot)
            self.assertEqual(before, restored.to_dict())
        resumed = handler.complete(restored, response, query)
        self.assertEqual(resumed, handler.complete(second, response, reordered))
        self.assertEqual(len(resumed.intents), 1)
        self.assertEqual(resumed.intents[0].details["votes"], ("p1", "p2"))
        self.assertEqual(resumed.prepend_effects[0]["player"], "a")
