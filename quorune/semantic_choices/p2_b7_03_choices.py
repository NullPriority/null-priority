"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-303``
(``p2-b7-03``).

1. ``ConsumingTideChoiceHandler`` — Each player in APNAP order chooses a
   nonland permanent they control. All nonland permanents not chosen this way
   are simultaneously returned to their owners' hands, then the controller
   draws a card for each opponent with more cards in hand than them.
2. ``BurningHandsChoiceHandler`` — Targets a creature or planeswalker. On
   resolution, deals 2 damage to it, or 6 damage instead if it is green.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_03_runtime import (
    BURNING_HANDS_CAPABILITY,
    BURNING_HANDS_HANDLER_ID,
    BURNING_HANDS_NAME,
    BURNING_HANDS_OP,
    CONSUMING_TIDE_CAPABILITY,
    CONSUMING_TIDE_HANDLER_ID,
    CONSUMING_TIDE_NAME,
    CONSUMING_TIDE_OP,
    BurningHandsIntent,
    ConsumingTideIntent,
    _ordered_active_seats,
    _resolve_state,
    legal_burning_hands_targets,
    legal_consuming_tide_choices,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _context_controller(effect: Mapping[str, Any], context: Any) -> str:
    for val in (
        effect.get("controller"),
        effect.get("_actor"),
        getattr(context, "controller", None),
        getattr(context, "actor", None),
    ):
        if isinstance(val, str) and val:
            return val
    item = getattr(context, "item", None)
    if item is not None:
        val = getattr(item, "controller", None)
        if isinstance(val, str) and val:
            return val
    return ""


def _context_source_ref(effect: Mapping[str, Any], context: Any) -> str:
    for val in (
        effect.get("source_ref"),
        effect.get("_source_ref"),
        getattr(context, "source_ref", None),
    ):
        if isinstance(val, str) and val:
            return val
    item = getattr(context, "item", None)
    if item is not None:
        val = getattr(item, "ref", None)
        if isinstance(val, str) and val:
            return val
    return ""


def _continuation_payload(continuation: Any) -> Mapping[str, Any]:
    for attr in ("effect", "continuation_effect", "payload"):
        val = getattr(continuation, attr, None)
        if isinstance(val, Mapping):
            return val
    if isinstance(continuation, Mapping):
        return continuation
    return {}


@dataclass(frozen=True, slots=True)
class ConsumingTideChoiceHandler:
    operation: str = CONSUMING_TIDE_OP
    handler_id: str = CONSUMING_TIDE_HANDLER_ID
    capability: str = CONSUMING_TIDE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 121.1",
        "CR 400.7",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (CONSUMING_TIDE_CAPABILITY,)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        controller = _context_controller(effect, context)
        source_ref = _context_source_ref(effect, context)
        state = _resolve_state(context)
        active_seat = str(
            getattr(state, "active_player", None) or controller
        )

        raw_remaining = effect.get("remaining_seats")
        if raw_remaining is None:
            remaining: list[str] = list(_ordered_active_seats(state, active_seat))
        else:
            remaining = [str(s) for s in raw_remaining]

        raw_chosen = effect.get("chosen_by_seat")
        chosen_by_seat: dict[str, str] = {}
        if isinstance(raw_chosen, Mapping):
            for seat, ref in raw_chosen.items():
                if isinstance(seat, str) and isinstance(ref, str) and ref:
                    chosen_by_seat[seat] = ref

        # Skip any player who controls no nonland permanents on the battlefield.
        while remaining:
            seat = remaining[0]
            legal_refs = legal_consuming_tide_choices(context, seat)
            if legal_refs:
                next_remaining = tuple(remaining[1:])
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{CONSUMING_TIDE_NAME}: {seat} chooses a nonland "
                        "permanent they control to keep."
                    ),
                    choice=ObjectChoice(
                        field_name="chosen_ref",
                        zones=("battlefield",),
                        legal_refs=legal_refs,
                        minimum=1,
                        maximum=min(1, len(legal_refs)),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": CONSUMING_TIDE_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "choosing_seat": seat,
                            "source_ref": source_ref,
                            "chosen_by_seat": dict(chosen_by_seat),
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            **dict(effect),
                            "controller": controller,
                            "source_ref": source_ref,
                            "choosing_seat": seat,
                            "remaining_seats": next_remaining,
                            "chosen_by_seat": dict(chosen_by_seat),
                        }
                    ),
                )
            remaining.pop(0)

        # No more players need to choose — execute bounce + conditional draw.
        intent = ConsumingTideIntent(
            controller=controller,
            source_ref=source_ref,
            chosen_refs=tuple(chosen_by_seat.values()),
            chosen_by_seat=tuple(sorted(chosen_by_seat.items())),
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="consuming_tide_all_choices_ready"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        payload = _continuation_payload(continuation)
        controller = _context_controller(payload, query)
        source_ref = _context_source_ref(payload, query)
        choosing_seat = str(payload.get("choosing_seat") or controller)
        legal_refs = legal_consuming_tide_choices(query, choosing_seat)
        chosen_ref = _extract_single_ref(response, "chosen_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal nonland permanent choice for {CONSUMING_TIDE_NAME} "
                f"by {choosing_seat}: {chosen_ref!r}"
            )

        raw_chosen = payload.get("chosen_by_seat")
        chosen_by_seat: dict[str, str] = {}
        if isinstance(raw_chosen, Mapping):
            for seat, ref in raw_chosen.items():
                if isinstance(seat, str) and isinstance(ref, str) and ref:
                    chosen_by_seat[seat] = ref
        chosen_by_seat[choosing_seat] = chosen_ref

        remaining = [str(s) for s in (payload.get("remaining_seats") or ())]
        while remaining and not legal_consuming_tide_choices(query, remaining[0]):
            remaining.pop(0)

        if remaining:
            next_effect = {
                **dict(payload),
                "controller": controller,
                "source_ref": source_ref,
                "choosing_seat": remaining[0],
                "remaining_seats": tuple(remaining),
                "chosen_by_seat": dict(chosen_by_seat),
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                ConsumingTideIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_refs=tuple(chosen_by_seat.values()),
                    chosen_by_seat=tuple(sorted(chosen_by_seat.items())),
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True, slots=True)
class BurningHandsChoiceHandler:
    operation: str = BURNING_HANDS_OP
    handler_id: str = BURNING_HANDS_HANDLER_ID
    capability: str = BURNING_HANDS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 120.4",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (BURNING_HANDS_CAPABILITY,)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        controller = _context_controller(effect, context)
        source_ref = _context_source_ref(effect, context)
        legal_refs = legal_burning_hands_targets(context)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_legal_creature_or_planeswalker_target"
                ),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BURNING_HANDS_NAME}: Choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BURNING_HANDS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        payload = _continuation_payload(continuation)
        controller = _context_controller(payload, query)
        source_ref = _context_source_ref(payload, query)
        target_ref = _extract_single_ref(response, "target_ref")
        legal_refs = legal_burning_hands_targets(query)
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {BURNING_HANDS_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BurningHandsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_03_CHOICE_HANDLERS = (
    ConsumingTideChoiceHandler(),
    BurningHandsChoiceHandler(),
)
