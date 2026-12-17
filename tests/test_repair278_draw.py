"""A278 private choice regressions through the semantic handlers."""

from dataclasses import replace
import unittest

from quorune.commander_learn_model import commander_learn_instruction
from quorune.connive import ConnivingObject, FixedConniveSpec, connive_effect
from quorune.semantic_choices.commander_learn import complete_commander_learn, prepare_commander_learn
from quorune.semantic_choices.connive import FixedConniveChoiceHandler
from quorune.semantic_choices.context import ChoiceObjectView, SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.manifest import ManifestChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.surveil import SurveilChoiceHandler
from quorune.semantic_runtime.explore import ExploreSubject, prepare_batch_explore


def card(ref, zone="library", **kwargs):
    return ChoiceObjectView(ref, ref, "Secret " + ref, "A", "A", zone,
                            logical_object_id=ref + "@1", **kwargs)


def context(*rows):
    query = SnapshotSemanticChoiceQuery(
        ("A", "B", "C"), ("A", "B", "C"), rows, apnap_order=("C", "A", "B"),
        libraries_by_seat={"A": tuple(row.ref for row in reversed(rows) if row.zone == "library")},
        rules_profile="commander_multiplayer", explore_action_version=1,
    )
    return SemanticChoiceContext("A", "S1", "A", "Instruction", None, None, "private", 1, query)


def saved(prepared):
    frame = SemanticChoiceFrame("private", 1, "S1", 0, "A")
    return SemanticChoiceContinuation("private", 1, "S1", prepared.continuation_effect,
                                      (), None, "Instruction", frame)


class DrawTests(unittest.TestCase):
    def test_optional_window(self):
        grant = card("grant", "battlefield", keywords=("You may look at two additional cards while you surveil",))
        cards = tuple(card(ref) for ref in "abcd")
        ctx = context(grant, *cards)
        handler = SurveilChoiceHandler()
        offer = handler.prepare({"op": "surveil", "player": "A", "count": 1}, ctx)
        self.assertFalse(offer.preparation_intents)
        self.assertEqual((0, 2), offer.request.choice.legal_values)
        self.assertNotIn("Secret", str(offer.request.payload()))
        choice = saved(offer)
        lost = context(*cards).query
        for answer, query in ((1, ctx.query), (True, ctx.query), (2, lost)):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(choice, {"additional": answer}, query)
        for amount in (0, 2):
            resume = handler.complete(choice, {"additional": amount}, ctx.query).repeat_effect
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(resume, replace(ctx, query=lost))
            window = handler.prepare(resume, ctx)
            self.assertEqual(tuple("abc"[:1 + amount]), window.request.choice.legal_refs)
        for top, grave in ((["c", "a"], ["b"]), (["b"], ["c", "a"])):
            response = {"cards": {"top": top, "graveyard": grave}}
            intent, = handler.complete(saved(window), response, lost).intents
            self.assertEqual((1, tuple(top), tuple(grave)), (intent.requested_count,
                intent.arrangement.top_top_first, intent.arrangement.graveyard_refs))
            self.assertEqual((intent,), handler.complete(saved(window), response, lost).intents)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(saved(window), {"cards": {"top": ["d"], "graveyard": ["b", "a"]}}, lost)

    def test_learn_stale_unselected(self):
        first, other = (card(ref, "hand") for ref in "ab")
        ctx = context(first, other)
        pending = saved(prepare_commander_learn(commander_learn_instruction("A"), ctx))
        paid = complete_commander_learn(pending, {"cards": ["a"]}, ctx.query)
        self.assertEqual(["draw"], [step["op"] for step in paid.prepend_effects])
        stale = context(first, replace(other, logical_object_id="b@2")).query
        for selection in ([], ["a"]):
            with self.assertRaises(SemanticChoiceError):
                complete_commander_learn(pending, {"cards": selection}, stale)

    def test_dread_private_prefix(self):
        first, other = (card(ref) for ref in "ab")
        handler = ManifestChoiceHandler()
        instruction = {"op": "manifest_card", "mode": "dread", "player": "A"}
        ctx = context(first, other)
        pending = saved(handler.prepare(instruction, ctx))
        response = {"card": "b"}
        result = handler.complete(pending, response, ctx.query)
        self.assertEqual(["battlefield", "graveyard"], [move.destination for move in result.intents])
        for changed in (replace(other, owner="B"), replace(other, logical_object_id="a@1")):
            invalid = context(first, changed)
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(instruction, invalid)
            with self.assertRaises(SemanticChoiceError):
                handler.complete(pending, response, invalid.query)

    def test_apnap_no_skipped_current_subject(self):
        rows = tuple(card(ref, "battlefield", types=("creature",)) for ref in "ab")
        subjects = tuple(ExploreSubject(row.object_id, row.logical_object_id, row.ref, "A", row.types)
                         for row in rows)
        ctx = context(*rows)
        _, rest = prepare_batch_explore(ctx, subjects, ["b"])
        self.assertEqual(subjects[:1], rest)
        for controller in ("D", None):
            with self.assertRaises(SemanticChoiceError):
                prepare_batch_explore(context(replace(rows[0], controller=controller), rows[1]), subjects, ["b"])

    def test_discard_duplicate_incarnation(self):
        handler = FixedConniveChoiceHandler()
        effect = dict(connive_effect(FixedConniveSpec(), card="x", player="A"), _connive_stage="discard",
                      _conniver=ConnivingObject("x", "x@1", "x", "A").to_dict())
        first, other = (card(ref, "hand") for ref in "ab")
        ctx = context(first, other)
        pending = saved(handler.prepare(effect, ctx))
        self.assertEqual(("a",), handler.complete(pending, {"cards": ["a"]}, ctx.query).intents[0].object_refs)
        corrupt = context(first, replace(other, logical_object_id="a@1"))
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(effect, corrupt)
