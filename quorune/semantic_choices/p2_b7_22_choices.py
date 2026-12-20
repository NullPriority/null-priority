"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-322``
(``p2-b7-22``).

1. ``WildwoodTrackerChoiceHandler`` — Attacks-or-blocks trigger with
   CR 603.4 intervening-if check (controls another non-Human creature);
   auto-continues with ``+1/+1`` until end of turn when satisfied.
2. ``ExhumeChoiceHandler`` — Each active player in APNAP order chooses a
   creature card from their graveyard (if any), then all chosen cards are
   put onto the battlefield simultaneously under their owners' control.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_22_runtime import (
    EXHUME_CAPABILITY,
    EXHUME_HANDLER_ID,
    EXHUME_NAME,
    EXHUME_OP,
    WILDWOOD_TRACKER_CAPABILITY,
    WILDWOOD_TRACKER_HANDLER_ID,
    WILDWOOD_TRACKER_NAME,
    WILDWOOD_TRACKER_OP,
    ExhumeIntent,
    WildwoodTrackerPumpIntent,
    exhume_graveyard_creature_refs,
    exhume_seat_order,
    wildwood_tracker_should_trigger,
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
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _normalize_selections(raw: Any) -> tuple[tuple[str, str], ...]:
    if not raw:
        return ()
    out: list[tuple[str, str]] = []
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            out.append((str(entry[0]), str(entry[1])))
    return tuple(out)


def _next_seat_with_creatures(
    host_or_query: Any,
    remaining_seats: tuple[str, ...],
) -> tuple[str | None, tuple[str, ...], tuple[str, ...]]:
    for idx, seat in enumerate(remaining_seats):
        legal_refs = exhume_graveyard_creature_refs(host_or_query, seat)
        if legal_refs:
            return seat, legal_refs, remaining_seats[idx + 1 :]
    return None, (), ()


@dataclass(frozen=True)
class WildwoodTrackerChoiceHandler:
    handler_id: str = WILDWOOD_TRACKER_HANDLER_ID
    operation: str = WILDWOOD_TRACKER_OP
    capability: str = WILDWOOD_TRACKER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 508.1",
        "CR 509.1",
        "CR 603.2",
        "CR 603.4",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (WILDWOOD_TRACKER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        if "condition_met" in effect:
            condition_met = bool(effect["condition_met"])
        else:
            condition_met = wildwood_tracker_should_trigger(
                host_or_query, controller, source_ref
            )
        intent = WildwoodTrackerPumpIntent(
            controller=controller,
            source_ref=source_ref,
            condition_met=condition_met,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "wildwood_tracker_pump_plus_1_plus_1"
                    if condition_met
                    else "wildwood_tracker_intervening_if_not_met"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{WILDWOOD_TRACKER_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class ExhumeChoiceHandler:
    handler_id: str = EXHUME_HANDLER_ID
    operation: str = EXHUME_OP
    capability: str = EXHUME_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 404.1",
        "CR 608.2",
        "CR 701.14",
    )
    capability_dependencies: tuple[str, ...] = (EXHUME_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        raw_seats = effect.get("_remaining_seats")
        if raw_seats is None:
            seat_order = exhume_seat_order(host_or_query, controller)
            remaining_seats = seat_order
        else:
            seat_order = tuple(str(s) for s in (effect.get("_seat_order") or raw_seats))
            remaining_seats = tuple(str(s) for s in raw_seats)
        selections = _normalize_selections(effect.get("_selections"))

        chooser, legal_refs, after_chooser = _next_seat_with_creatures(
            host_or_query, remaining_seats
        )
        if chooser is None:
            intent = ExhumeIntent(
                controller=controller,
                source_ref=source_ref,
                selections=selections,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "exhume_no_more_choices"
                        if selections
                        else "exhume_no_creature_cards_in_graveyards"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["_chooser"] = chooser
        continuation["_seat_order"] = seat_order
        continuation["_remaining_seats"] = after_chooser
        continuation["_selections"] = selections

        # Graveyards are public zones (CR 404.1).
        request = SemanticChoiceRequest(
            prompt=(
                f"{EXHUME_NAME}: {chooser}, choose a creature card from your "
                "graveyard to put onto the battlefield."
            ),
            choice=ObjectChoice(
                field_name="creature_card_ref",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EXHUME_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "chooser": chooser,
                    "source_ref": source_ref,
                    "remaining_seats": after_chooser,
                    "selections": selections,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chooser = str(
            effect.get("_chooser")
            or request.public_context.get("chooser")
            or controller
        )
        chosen_ref = _extract_single_ref(response, "creature_card_ref")
        if chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature card choice for {EXHUME_NAME}: {chosen_ref!r}"
            )
        selections = _normalize_selections(effect.get("_selections")) + (
            (chooser, chosen_ref),
        )
        seat_order = tuple(str(s) for s in (effect.get("_seat_order") or ()))
        remaining_seats = tuple(str(s) for s in (effect.get("_remaining_seats") or ()))

        next_chooser, _, _ = _next_seat_with_creatures(host_or_query, remaining_seats)
        if next_chooser is not None:
            next_effect = {
                "op": EXHUME_OP,
                "p2_b7_22_version": 1,
                "controller": controller,
                "source_ref": source_ref,
                "_seat_order": seat_order,
                "_remaining_seats": remaining_seats,
                "_selections": selections,
            }
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                ExhumeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selections=selections,
                ),
            ),
        )


P2_B7_22_CHOICE_HANDLERS = (
    WildwoodTrackerChoiceHandler(),
    ExhumeChoiceHandler(),
)
