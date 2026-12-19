"""Focused B1 tests for CR 614.10b, 614.11, and 614.13b."""

from types import SimpleNamespace
import unittest

from quorune.drawing import DrawError, DrawEventRequest, prepare_draw_event
from quorune.errors import GameRuleError
from quorune.milling import MillRequest, prepare_mill
from quorune.replacement import (
    EntryReplacementScope,
    ReplacementClass,
    ReplacementEffect,
)
from quorune.replacement.operations import WinInsteadOfEmptyDraw
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
from quorune.turn_skip_replacements import _consume, drain_skip_followups, schedule_skip_then_lose_life


def _fake_mill_host(library_ids: list[str], *, seat: str = "A"):
    cards = {
        oid: SimpleNamespace(object_id=oid, logical_object_id=f"log:{oid}", ref=f"ref:{oid}")
        for oid in library_ids
    }
    state = SimpleNamespace(
        players={seat: SimpleNamespace(in_game=True, zones={"library": list(library_ids)})},
        cards=cards,
    )

    def require_seat(target: str, *, in_game: bool = False) -> None:
        if target not in state.players or (in_game and not state.players[target].in_game):
            raise GameRuleError(f"Unknown seat {target}")

    return SimpleNamespace(state=state, _require_seat=require_seat, _log=lambda *a, **k: None)


class B1Cr614Tests(unittest.TestCase):
    def test_b1_win_instead_of_empty_draw_positive_and_nonempty_negative(self):
        order = ("A", "B", "C", "D")
        effect = ReplacementEffect(
            effect_id="win-on-empty",
            source_id="lab-man",
            event_kind="draw",
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}, "library_size": {"eq": 0}},
            operations=(WinInsteadOfEmptyDraw(),),
        )
        # Positive: CR 614.11 applies even when library is empty.
        empty_req = DrawEventRequest("draw:empty:b1", "A", library_size=0)
        replaced = prepare_draw_event(empty_req, apnap_order=order, effects=(effect,))
        self.assertEqual("win_instead_of_empty_draw", replaced.resolution.kind)
        self.assertEqual(("win-on-empty",), replaced.event.applied_effects)

        # Negative: when library is non-empty, the empty-library replacement does not apply.
        nonempty_req = DrawEventRequest("draw:nonempty:b1", "A", library_size=1)
        ordinary = prepare_draw_event(nonempty_req, apnap_order=order, effects=(effect,))
        self.assertEqual("draw", ordinary.resolution.kind)
        self.assertEqual((), ordinary.event.applied_effects)

        # Contrary guard: even without the library_size condition, WinInsteadOfEmptyDraw rejects non-empty draws.
        unconditional = ReplacementEffect(
            effect_id="win-uncond",
            source_id="lab-man",
            event_kind="draw",
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}},
            operations=(WinInsteadOfEmptyDraw(),),
        )
        with self.assertRaises(DrawError):
            prepare_draw_event(nonempty_req, apnap_order=order, effects=(unconditional,))

    def test_b1_prepare_mill_excludes_entering_library_cards_only(self):
        library = ["bottom", "entrant_1", "keep_2", "entrant_2", "keep_top"]
        host = _fake_mill_host(library)
        scope = EntryReplacementScope(
            entering_objects=("entrant_1", "entrant_2", "from_hand"),
            entering_from_library=("entrant_1", "entrant_2"),
        )
        # Positive: entering library cards are excluded before selecting the top 2 cards to mill.
        plan = prepare_mill(
            host,
            MillRequest(actor="A", player="A", count=2, reason="b1.cr614.13b", entry_scope=scope),
        )
        self.assertEqual(("keep_top", "keep_2"), tuple(item.object_id for item in plan.top_first))

        # Negative: with no entry scope, ordinary top 2 cards (including entrant_2) are milled.
        unscoped = prepare_mill(
            host,
            MillRequest(actor="A", player="A", count=2, reason="b1.cr614.13b.unscoped"),
        )
        self.assertEqual(("keep_top", "entrant_2"), tuple(item.object_id for item in unscoped.top_first))

        # Boundary: if all library cards are entering, milling yields an empty plan rather than consuming them.
        all_entering = EntryReplacementScope(
            entering_objects=tuple(library),
            entering_from_library=tuple(library),
        )
        empty_plan = prepare_mill(
            host,
            MillRequest(actor="A", player="A", count=3, reason="b1.cr614.13b.empty", entry_scope=all_entering),
        )
        self.assertEqual((), empty_plan.top_first)

    def test_b1_skip_followup_executes_only_at_due_turn_and_rejects_wrong_turn(self):
        applied: list[int] = []
        grants = []
        state = SimpleNamespace(
            turn_sequence=5,
            annotations=[],
            scheduled_turn_skips=grants,
            players={"A": SimpleNamespace(in_game=True)},
        )

        class _FakeTurnSteps:
            def turn_anchor(self, player: str) -> str:
                return player

            def schedule_skip(self, player: str, spec: TurnSkipSpec):
                from quorune.turn_skip_model import ScheduledTurnSkip

                grant = ScheduledTurnSkip("SK1", player, spec)
                grants.append(grant)
                return grant

            def consume_skip(self, grant) -> None:
                grants.remove(grant)

        host = SimpleNamespace(
            state=state,
            active_seats={"A"},
            turn_steps=_FakeTurnSteps(),
            apply_life_change_intent=lambda intent: applied.append(intent.amount),
        )
        grant = schedule_skip_then_lose_life(host, "A", TurnBoundary.DRAW, 3)

        # Before the skip is actually applied, draining must NOT execute the follow-up.
        drain_skip_followups(host)
        self.assertEqual([], applied)
        self.assertEqual(1, len(state.annotations))

        # Once the draw skip is consumed on turn 5, it becomes due on turn 5 (the next actual step).
        _consume(host, grant, grant.grant_id)

        # Contrary guard: if turn_sequence advances past due_turn, drain rejects it fail-closed.
        state.turn_sequence = 7
        with self.assertRaises(GameRuleError):
            drain_skip_followups(host)
        self.assertEqual([], applied)

        # Positive: draining at the exact due turn executes the life loss once and clears the annotation.
        state.turn_sequence = 5
        drain_skip_followups(host)
        self.assertEqual([-3], applied)
        self.assertEqual([], state.annotations)
