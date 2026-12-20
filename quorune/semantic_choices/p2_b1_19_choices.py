"""Stage B semantic choice handler for Dispersal (``Discovery // Dispersal``, ``p2-sb-13`` / ``p2-b1-19``).

"Each opponent returns a nonland permanent they control with the greatest mana
value among permanents they control to its owner's hand, then discards a card."

Official Scryfall ruling 2018-10-05:
- Phase 1 (``"bounce"``): Starting with the next opponent in turn order (or the
  active player if it's an opponent's turn), each opponent chooses a nonland
  permanent they control with the greatest mana value among ALL permanents they
  control ({X} is 0), knowing the choices made before them. Opponents with no
  matching nonland permanent (e.g., controlling only lands) skip choosing. Once
  all opponents have chosen, all chosen permanents are returned to their owners'
  hands simultaneously.
- Phase 2 (``"discard"``): In the same APNAP order, each opponent privately
  chooses a card in their hand WITHOUT revealing it (prior discard choices are
  never placed in ``public_context``). Once all opponents have chosen, all
  chosen cards are discarded simultaneously.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b1_19_runtime import (
    DISPERSAL_HANDLER_ID,
    DISPERSAL_OP,
    DISPERSAL_RUNTIME_DEPS,
    DispersalBounceIntent,
    DispersalDiscardIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _row_mana_value(row: Any) -> int:
    raw = row.mana_value
    if type(raw) is int:
        return max(0, raw)
    if type(raw) is float:
        return max(0, int(raw))
    return 0


def _eligible_bounce_candidates(query: Any, seat: str) -> dict[str, str]:
    """Return {ref: logical_object_id} for nonland permanents matching max MV among ALL permanents ``seat`` controls."""
    controlled = [
        row
        for row in query.objects(zones=("battlefield",), controller=seat)
        if not row.phased_out
    ]
    if not controlled:
        return {}
    max_mv = max(_row_mana_value(row) for row in controlled)
    eligible: dict[str, str] = {}
    for row in controlled:
        types = {str(t).casefold() for t in row.types}
        if "land" in types:
            continue
        if _row_mana_value(row) == max_mv:
            eligible[row.ref] = row.logical_object_id
    return eligible


def _eligible_discard_candidates(query: Any, seat: str) -> dict[str, str]:
    """Return {ref: logical_object_id} for cards currently in ``seat``'s hand."""
    return {
        row.ref: row.logical_object_id
        for row in query.objects(zones=("hand",), owner=seat)
    }


def _next_bounce_step(
    *,
    effect: Mapping[str, Any],
    remaining_seats: list[str],
    chosen_bounces: list[list[str]],
    query: Any,
    stack_ref: str,
    controller: str,
    seat_order: list[str],
    reason: str,
) -> SemanticChoicePreparation:
    while remaining_seats:
        seat = remaining_seats[0]
        if seat not in query.active_seats:
            remaining_seats = remaining_seats[1:]
            continue
        eligible = _eligible_bounce_candidates(query, seat)
        if not eligible:
            remaining_seats = remaining_seats[1:]
            continue
        legal_refs = tuple(sorted(eligible))
        cont = FrozenMap(
            {
                **dict(effect),
                "phase": "bounce",
                "player": seat,
                "_controller": controller,
                "stack_ref": stack_ref,
                "seat_order": seat_order,
                "_current_seat": seat,
                "_remaining_seats": remaining_seats[1:],
                "_chosen_bounces": chosen_bounces,
                "_current_candidates": FrozenMap(eligible),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a nonland permanent you control with the greatest mana value "
                    "among permanents you control to return to its owner's hand."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                    controller_relation="actor",
                ),
                public_context=FrozenMap(
                    {
                        "phase": "bounce",
                        "chosen_by_prior_players": [entry[0] for entry in chosen_bounces],
                    }
                ),
            ),
            continuation_effect=cont,
        )

    # All opponents finished choosing bounces; return simultaneously then enter discard phase.
    bounce_intents = (
        (
            DispersalBounceIntent(
                actor=controller,
                stack_ref=stack_ref,
                entries=tuple((entry[0], entry[1]) for entry in chosen_bounces),
                reason=reason,
            ),
        )
        if chosen_bounces
        else ()
    )
    active_discard_seats = [s for s in seat_order if s in query.active_seats]
    prepend = (
        (
            FrozenMap(
                {
                    "op": DISPERSAL_OP,
                    "p2_b1_19_version": 1,
                    "phase": "discard",
                    "player": active_discard_seats[0],
                    "_controller": controller,
                    "stack_ref": stack_ref,
                    "seat_order": seat_order,
                    "_remaining_seats": active_discard_seats,
                    "_chosen_bounces": [],
                    "_chosen_discards": [],
                }
            ),
        )
        if active_discard_seats
        else ()
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(dict(effect)),
        preparation_intents=bounce_intents,
        auto_continue=AutoContinue(
            reason="Return chosen nonland permanents simultaneously, then each opponent discards a card.",
            prepend_effects=prepend,
        ),
    )


def _next_discard_step(
    *,
    effect: Mapping[str, Any],
    remaining_seats: list[str],
    chosen_discards: list[list[str]],
    query: Any,
    stack_ref: str,
    controller: str,
    seat_order: list[str],
    reason: str,
) -> SemanticChoicePreparation:
    while remaining_seats:
        seat = remaining_seats[0]
        if seat not in query.active_seats:
            remaining_seats = remaining_seats[1:]
            continue
        eligible = _eligible_discard_candidates(query, seat)
        if not eligible:
            remaining_seats = remaining_seats[1:]
            continue
        legal_refs = tuple(sorted(eligible))
        cont = FrozenMap(
            {
                **dict(effect),
                "phase": "discard",
                "player": seat,
                "_controller": controller,
                "stack_ref": stack_ref,
                "seat_order": seat_order,
                "_current_seat": seat,
                "_remaining_seats": remaining_seats[1:],
                "_chosen_discards": chosen_discards,
                "_current_candidates": FrozenMap(eligible),
            }
        )
        # Privacy (Scryfall 2018-10-05): never reveal prior opponents' chosen discard cards.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a card in your hand to discard without revealing it.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("hand",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                    owner_relation="actor",
                ),
                public_context=FrozenMap({"phase": "discard"}),
            ),
            continuation_effect=cont,
        )

    discard_intents = (
        (
            DispersalDiscardIntent(
                actor=controller,
                stack_ref=stack_ref,
                entries=tuple((entry[0], entry[1], entry[2]) for entry in chosen_discards),
                reason=reason,
            ),
        )
        if chosen_discards
        else ()
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(dict(effect)),
        preparation_intents=discard_intents,
        auto_continue=AutoContinue(reason="Discard all chosen cards simultaneously."),
    )


@dataclass(frozen=True, slots=True)
class DispersalBounceAndDiscardChoiceHandler:
    operation: str = DISPERSAL_OP
    handler_id: str = DISPERSAL_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "202.3e", "701.9")
    capability_dependencies: tuple[str, ...] = DISPERSAL_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_19_version",
        "phase",
        "player",
        "_controller",
        "stack_ref",
        "seat_order",
        "_current_seat",
        "_remaining_seats",
        "_chosen_bounces",
        "_chosen_discards",
        "_current_candidates",
    )
    private_data: tuple[str, ...] = ("_chosen_discards",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "phase",
        "chosen_by_prior_players",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("move_cards_simultaneously (bounce then discard)",)
    replay_fixture: str = "discovery-dispersal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_13",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        phase = str(effect.get("phase") or "bounce")
        controller = str(effect.get("_controller") or context.stack_controller or context.actor)
        stack_ref = str(effect.get("stack_ref") or (context.source.stack_ref if context.source else ""))
        seat_order = [str(s) for s in (effect.get("seat_order") or ())]
        remaining = [str(s) for s in (effect.get("_remaining_seats") or ())]
        if not controller or not stack_ref:
            raise SemanticChoiceError("Dispersal effect is malformed")
        if phase == "bounce":
            chosen_bounces = [list(e) for e in (effect.get("_chosen_bounces") or ())]
            return _next_bounce_step(
                effect=effect,
                remaining_seats=remaining,
                chosen_bounces=chosen_bounces,
                query=context.query,
                stack_ref=stack_ref,
                controller=controller,
                seat_order=seat_order,
                reason=context.stack_label,
            )
        if phase == "discard":
            chosen_discards = [list(e) for e in (effect.get("_chosen_discards") or ())]
            return _next_discard_step(
                effect=effect,
                remaining_seats=remaining,
                chosen_discards=chosen_discards,
                query=context.query,
                stack_ref=stack_ref,
                controller=controller,
                seat_order=seat_order,
                reason=context.stack_label,
            )
        raise SemanticChoiceError(f"Unsupported Dispersal phase {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        phase = str(eff.get("phase") or "")
        seat = eff.get("_current_seat")
        controller = str(eff.get("_controller") or continuation.semantic_frame.controller)
        stack_ref = str(eff.get("stack_ref") or continuation.stack_ref)
        seat_order = [str(s) for s in (eff.get("seat_order") or ())]
        remaining = [str(s) for s in (eff.get("_remaining_seats") or ())]
        candidates = dict(eff.get("_current_candidates") or {})
        if type(seat) is not str or seat not in query.active_seats or not candidates:
            raise SemanticChoiceError("Dispersal continuation is malformed")

        raw_selected = response.get("cards")
        if raw_selected is None and isinstance(response.get("responses"), Mapping):
            seat_resp = response["responses"].get(seat)
            if isinstance(seat_resp, Mapping):
                raw_selected = seat_resp.get("cards")
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
            raise SemanticChoiceError("Dispersal choice requires exactly one card ref")
        ref = str(raw_selected[0])
        if ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Dispersal choice")

        if phase == "bounce":
            chosen_bounces = [list(e) for e in (eff.get("_chosen_bounces") or ())]
            chosen_bounces.append([ref, candidates[ref]])
            next_effect = FrozenMap(
                {
                    "op": DISPERSAL_OP,
                    "p2_b1_19_version": 1,
                    "phase": "bounce",
                    "player": remaining[0] if remaining else controller,
                    "_controller": controller,
                    "stack_ref": stack_ref,
                    "seat_order": seat_order,
                    "_remaining_seats": remaining,
                    "_chosen_bounces": chosen_bounces,
                    "_chosen_discards": [],
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        if phase == "discard":
            chosen_discards = [list(e) for e in (eff.get("_chosen_discards") or ())]
            chosen_discards.append([seat, ref, candidates[ref]])
            if remaining:
                next_effect = FrozenMap(
                    {
                        "op": DISPERSAL_OP,
                        "p2_b1_19_version": 1,
                        "phase": "discard",
                        "player": remaining[0],
                        "_controller": controller,
                        "stack_ref": stack_ref,
                        "seat_order": seat_order,
                        "_remaining_seats": remaining,
                        "_chosen_bounces": [],
                        "_chosen_discards": chosen_discards,
                    }
                )
                return SemanticChoiceCompletion(prepend_effects=(next_effect,))
            intent = DispersalDiscardIntent(
                actor=controller,
                stack_ref=stack_ref,
                entries=tuple((e[0], e[1], e[2]) for e in chosen_discards),
                reason=continuation.note or "Dispersal",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        raise SemanticChoiceError(f"Unsupported Dispersal phase {phase!r}")


__all__ = ["DispersalBounceAndDiscardChoiceHandler"]
