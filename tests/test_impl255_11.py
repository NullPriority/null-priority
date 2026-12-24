"""Explicit frozen queries into the public pile preparation and response paths."""

from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from quorune.object_query import ObjectQueryResult
from quorune.rules.influence import influence_at_turn_start
from quorune.rules.influence_snapshot import InfluenceError
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.public_library_piles import PublicLibraryPilesHandler


SEATS = ("A", "B", "C", "D", "E")
EFFECT = {
    "op": "public_library_piles", "schema_version": 1, "player": "A",
    "look_count": 5, "opponent_role": "divider",
}


def pile_context(active=SEATS, radius=1):
    cards = tuple(
        ObjectQueryResult(
            f"id-{i}", f"ref-{i}", f"Card {i}", "A", "A", "library",
            logical_object_id=f"logical-{i}",
        )
        for i in range(6)
    )
    query = SnapshotSemanticChoiceQuery(
        SEATS, active, object_rows=cards, libraries_by_seat={"A": tuple(c.ref for c in cards)},
        influence_snapshot=influence_at_turn_start(SEATS, radius),
    )
    return SemanticChoiceContext("A", "stack", "A", "Public piles", None, None, "program", 1, query)


class PileInfluence(TestCase):
    def test_public_domain_matches_response_and_replay(self):
        handler = PublicLibraryPilesHandler()
        ctx = pile_context()
        first = handler.prepare(EFFECT, ctx)
        self.assertEqual(("B", "E"), first.request.choice.legal_values)
        self.assertNotIn("ref-0", repr(dict(first.request.public_context)))
        self.assertNotIn("influence_snapshot", first.request.public_context)
        continuation = SimpleNamespace(
            effect=first.continuation_effect, semantic_frame=SimpleNamespace(controller="A"),
            stack_ref="stack",
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"opponent": "D"}, ctx.query)
        self.assertEqual(first, handler.prepare(EFFECT, pile_context()))
        accepted = handler.complete(continuation, {"opponent": "E"}, ctx.query)
        self.assertEqual("E", accepted.repeat_effect["player"])
        self.assertEqual(accepted, handler.complete(continuation, {"opponent": "E"}, pile_context().query))

    def test_fallback_auto_continues_to_leftmost_live_opponent(self):
        handler = PublicLibraryPilesHandler()
        ctx = pile_context(("A", "C", "D"))
        prepared = handler.prepare(EFFECT, ctx)
        self.assertIsNone(prepared.request)
        effect, = prepared.auto_continue.prepend_effects
        self.assertEqual("C", effect["player"])
        divide = handler.prepare(effect, replace(ctx, actor="C"))
        self.assertEqual("piles", divide.request.choice.field_name)
        self.assertEqual(5, len(divide.request.choice.legal_refs))
        local = handler.prepare(EFFECT, pile_context(("A", "C", "D", "E")))
        self.assertEqual("E", local.auto_continue.prepend_effects[0]["player"])

    def test_unlimited_retains_all_opponents(self):
        prepared = PublicLibraryPilesHandler().prepare(EFFECT, pile_context(radius=None))
        self.assertEqual(SEATS[1:], prepared.request.choice.legal_values)

    def test_materialized_stack_validation_requires_chooser_and_controller(self):
        base = pile_context().query
        rows = tuple(
            replace(card, controller=seat, zone="battlefield")
            for card, seat in zip(base.object_rows, SEATS)
        )

        def materialize(target, chooser="C"):
            return replace(
                base, target_chooser=chooser, object_rows=rows,
                validated_targets={"A:spell": {"targets": [target], "groups": {}}},
            )

        def validate(query):
            return query.validate_stack_targets("spell", (), actor="A", target_schema={})

        for target in ("B", "ref-1"):
            self.assertEqual(((target,), {}), validate(materialize(target)))
        for invalid in ("D", "E", "ref-3", "ref-4", "missing"):
            with self.assertRaises(InfluenceError):
                validate(materialize(invalid))
        with self.assertRaises(InfluenceError):
            validate(materialize("B", None))
        with self.assertRaises(InfluenceError):
            validate(replace(materialize("B"), object_rows=(replace(rows[0], ref="B"),)))
        with self.assertRaises(InfluenceError):
            validate(replace(materialize("ref-1"), object_rows=rows + (rows[1],)))
        with self.assertRaises(InfluenceError):
            replace(base, influence_snapshot=influence_at_turn_start(("A", "B"), 1))

    def test_team_roles_and_distant_pile_option(self):
        seats = tuple("ABCDEF")
        # In ring A B C D E F, put A's teammates next to A.
        teams = (("A", "B", "F"), ("C", "D", "E"))
        ctx = pile_context()
        query = replace(
            ctx.query, seat_order=seats, active_order=seats, team_groups=teams,
            influence_snapshot=influence_at_turn_start(seats, 1),
        )
        ctx = replace(ctx, query=query)
        handler = PublicLibraryPilesHandler()
        divider, = handler.prepare(EFFECT, ctx).auto_continue.prepend_effects
        self.assertEqual("C", divider["player"])
        self.assertEqual("piles", handler.prepare(divider, replace(ctx, actor="C")).request.choice.field_name)

        # Reverse the roles. The distant opponent may still choose a pile.
        prepared = handler.prepare(dict(EFFECT, opponent_role="chooser"), ctx)
        refs = prepared.request.choice.legal_refs
        frame = SimpleNamespace(controller="A")
        continuation = SimpleNamespace(
            effect=prepared.continuation_effect, semantic_frame=frame, stack_ref="stack",
        )
        split = handler.complete(
            continuation, {"piles": {"first": refs[:2], "second": refs[2:]}}, query,
        )
        self.assertEqual("C", split.repeat_effect["player"])
        selected = SimpleNamespace(effect=split.repeat_effect, semantic_frame=frame, stack_ref="stack")
        with self.assertRaises(SemanticChoiceError):
            handler.complete(selected, {"pile": "third"}, query)
        completed = handler.complete(selected, {"pile": "second"}, query)
        self.assertEqual("A", completed.repeat_effect["player"])
        with self.assertRaises(InfluenceError):
            replace(query, team_groups=teams[:-1])

    def test_frozen_direction_and_rebound_actor(self):
        ctx = pile_context(("A", "C", "D"))
        handler = PublicLibraryPilesHandler()
        saved, = handler.prepare(EFFECT, ctx).auto_continue.prepend_effects
        # Neither a forged chooser nor a now-departed one can submit a split.
        for active, actor in ((("A", "C", "D"), "D"), (("A", "D"), "C")):
            changed = replace(ctx, actor=actor, query=replace(ctx.query, active_order=active))
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(saved, changed)
        with self.assertRaises(InfluenceError):
            replace(ctx.query, influence_snapshot=influence_at_turn_start(SEATS[::-1], 1))
        rotated = replace(
            ctx.query, influence_snapshot=influence_at_turn_start(SEATS[3:] + SEATS[:3], 1),
        )
        self.assertEqual(
            (saved,), handler.prepare(EFFECT, replace(ctx, query=rotated)).auto_continue.prepend_effects,
        )
