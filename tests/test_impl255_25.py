"""CR 614.16 and 616.1 at the production event and replay boundaries."""

from dataclasses import replace
import unittest

from quorune.replacement_effects import (
    AffectedObject,
    MultiplyTokenCreation,
    PreventAmount,
    ReplaceableEvent,
    ReplacementEventBatch,
    advance_replacement_batch,
    resolve_replacement_batch,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.counter_placement import _placement_event
from quorune.semantic_runtime.counter_replacements import (
    CounterPlacementEventSpec,
    resolve_counter_placement_replacements,
)
from quorune.semantic_runtime.token_replacements import (
    TokenCreationOrigin,
    resolve_token_creation_replacements,
    token_creation_replacement_event,
)
from tests.test_replacement_event_tree import effect


SEATS = ("B", "C", "A")
TOKEN = {"name": "Saproling", "type_line": "Token Creature — Saproling"}


def token_multiplier():
    return effect(
        "twice", "token.create",
        MultiplyTokenCreation(factor=2, handler_id="replacement.token.quantity.v1", source_ref="season"),
        conditions={"effect_generated": {"eq": True}},
    )


class ReplacementOriginTests(unittest.TestCase):
    def test_direct_token_proposal_requires_effect_origin(self):
        args = dict(
            event_id="create", controller="C", tokens=(TOKEN,), created_types=("creature",),
            created_subtypes=("saproling",), effects=(token_multiplier(),), apnap_order=SEATS,
        )
        with self.assertRaisesRegex(SemanticNodeError, "known origin"):
            resolve_token_creation_replacements(**args)
        legacy = resolve_token_creation_replacements(**{**args, "effects": ()})
        self.assertNotIn("effect_generated", legacy.event.payload)
        direct = resolve_token_creation_replacements(**args, origin=TokenCreationOrigin.NONEFFECT)
        self.assertEqual(1, len(direct.tokens))
        self.assertEqual((), direct.journal)
        resolved = resolve_token_creation_replacements(**args, origin=TokenCreationOrigin.RESOLUTION)
        self.assertEqual(2, len(resolved.tokens))
        self.assertEqual(("twice",), resolved.event.applied_effects)
        self.assertEqual("season", resolved.tokens[1]["replacement_component"]["source"])
        for invalid in (1, 0, None, "false", True):
            with self.subTest(invalid=invalid), self.assertRaises(SemanticNodeError):
                resolve_token_creation_replacements(**args, origin=invalid)

    def test_new_token_instruction_from_noneffect_qualifies_once(self):
        for origin in (TokenCreationOrigin.REPLACEMENT, TokenCreationOrigin.PREVENTION):
            with self.subTest(origin=origin):
                child = token_creation_replacement_event(
                    event_id="child", controller="C", tokens=(TOKEN,), created_types=("creature",),
                    created_subtypes=("saproling",), origin=origin,
                )
                operations = []
                if origin is TokenCreationOrigin.PREVENTION:
                    operations.append(PreventAmount(amount=1))
                operations.append({"op": "nested_event", "event": {
                    "kind": child.kind, "affected_player": child.affected_player,
                    "payload": child.to_dict()["payload"],
                }})
                effects = (effect("produce", "damage", *operations), token_multiplier())
                root = ReplaceableEvent(
                    event_id="combat", kind="damage", affected_player="B",
                    payload={"amount": 1, "effect_generated": False},
                )
                initial = ReplacementEventBatch("combat", (root,), SEATS)
                result = advance_replacement_batch(initial, effects)
                self.assertIsNone(result.pending)
                resolved = result.batch.events[0]
                self.assertIs(False, resolved.payload["effect_generated"])
                self.assertEqual(2, len(resolved.children[0].payload["tokens"]))
                self.assertEqual(("twice",), resolved.children[0].applied_effects)
                self.assertEqual(["B", "C"], [item.chooser for item in result.batch.journal])
                replay = resolve_replacement_batch(initial, reversed(effects), selections=result.batch.journal)
                self.assertEqual(result.batch.to_dict(), replay.to_dict())

    def test_counter_cost_remains_single_until_replaced(self):
        proposal = _placement_event(CounterPlacementEventSpec(
            event_id="cost", subject_kind="permanent", subject_id="creature",
            placing_player="C", counter_name="+1/+1", amount=1, source_ref="ability",
            effect_generated=False, owner="B", controller="C", target_zone="battlefield",
        ), track_provenance=True)
        double = effect(
            "double", "counter.place", {"op": "multiply", "field": "amount", "factor": 2},
            conditions={"effect_generated": {"eq": True}},
        )
        add = effect("add", "counter.place", {"op": "add", "field": "amount", "amount": 1})
        for effects, expected, history in (((double,), 1, ()), ((double, add), 4, ("add", "double"))):
            result = resolve_counter_placement_replacements(
                batch_id="cost", events=(proposal,), effects=effects, apnap_order=SEATS,
            )
            self.assertIsNone(result.pending)
            event = result.batch.events[0]
            self.assertEqual(expected, event.payload["amount"])
            self.assertIs(False, event.payload["effect_generated"])
            self.assertEqual(history, event.applied_effects)

    def test_mixed_damage_and_counters_follow_affected_seats(self):
        def proposal(key, kind, owner, controller):
            return ReplaceableEvent(
                event_id=key, kind=kind, affected_player=None,
                affected_object=AffectedObject(object_id=key, owner=owner, controller=controller),
                payload={"amount": 3},
            )

        initial = ReplacementEventBatch(
            batch_id="simultaneous", apnap_order=SEATS,
            events=(
                proposal("last", "damage", "B", "A"),
                proposal("middle", "counter.place", "C", None),
                proposal("first", "damage", "A", "B"),
            ),
        )
        effects = (
            effect("shield", "damage", PreventAmount(amount=1)),
            effect("double", "damage", {"op": "multiply", "field": "amount", "factor": 2}),
            effect("add", "counter.place", {"op": "add", "field": "amount", "amount": 1}),
            effect("triple", "counter.place", {"op": "multiply", "field": "amount", "factor": 3}),
        )
        before = initial.to_dict()
        progress = advance_replacement_batch(initial, effects, selections=("shield", "add", "double"))
        self.assertIsNone(progress.pending)
        batch = progress.batch
        self.assertEqual(["B", "B", "C", "C", "A", "A"], [item.chooser for item in batch.journal])
        self.assertEqual([5, 12, 4], [event.payload["amount"] for event in batch.events])
        replay = resolve_replacement_batch(initial, reversed(effects), selections=batch.journal)
        self.assertEqual(batch.to_dict(), replay.to_dict())
        stale = replace(batch.journal[0], chooser="A")
        with self.assertRaisesRegex(ValueError, "chooser diverged"):
            resolve_replacement_batch(initial, effects, selections=(stale, *batch.journal[1:]))
        self.assertEqual(before, initial.to_dict())
