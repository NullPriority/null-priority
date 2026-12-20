"""Stage B semantic choice handlers for P2 Bundles ``p2-b2-41`` & ``p2-b2-42`` (``p2-sb-54``).

1. ``LunarHatchlingBasicLandcyclingChoiceHandler`` — search controller's library for a
   basic land card (may fail to find per CR 701.23b), reveal it, put it into hand,
   then shuffle (CR 701.24a, 702.29e).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_41_runtime import (
    LUNAR_LANDCYCLING_DEPS,
    LUNAR_LANDCYCLING_HANDLER_ID,
    LUNAR_LANDCYCLING_OP,
    LUNAR_NAME,
    LunarHatchlingBasicLandcyclingIntent,
    is_basic_land_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _basic_land_rows(query: Any, controller: str) -> list[Any]:
    rows = query.objects(zones=("library",), owner=controller)
    found: list[Any] = []
    for row in rows:
        tl = str(getattr(row, "type_line", "") or "")
        if not tl:
            types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
            supers = {str(s).casefold() for s in (getattr(row, "supertypes", ()) or ())}
            if "basic" in supers and "land" in types:
                found.append(row)
            continue
        if is_basic_land_card(tl):
            found.append(row)
    return sorted(found, key=lambda r: r.ref)


@dataclass(frozen=True, slots=True)
class LunarHatchlingBasicLandcyclingChoiceHandler:
    requires_round_responder: bool = False
    operation: str = LUNAR_LANDCYCLING_OP
    handler_id: str = LUNAR_LANDCYCLING_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.23a", "701.24a", "702.29e")
    capability_dependencies: tuple[str, ...] = LUNAR_LANDCYCLING_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_41_version",
        "controller",
        "stack_ref",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ("_candidate_pairs",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("LunarHatchlingBasicLandcyclingIntent",)
    replay_fixture: str = "lunar-hatchling-basic-landcycling"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_54",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the controller may search for a basic land")

        rows = _basic_land_rows(context.query, controller)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller, "stack_ref": stack_ref}),
                auto_continue=AutoContinue(reason="No basic land cards found in library; shuffling."),
                preparation_intents=(
                    LunarHatchlingBasicLandcyclingIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        selected_card_ref=None,
                        reason=LUNAR_NAME,
                    ),
                ),
            )

        pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                actor=controller,
                kind="choose_objects",
                prompt="Search your library for a basic land card to reveal and put into your hand.",
                legal_refs=tuple(r.ref for r in rows),
                min_count=0,
                max_count=1,
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "controller": controller,
                "stack_ref": stack_ref,
                "_candidate_pairs": pairs,
            }),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        choice: ObjectChoice,
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        pairs = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        selected = tuple(str(r) for r in (choice.selected_refs or ()))
        if len(selected) > 1:
            raise SemanticChoiceError("Basic landcycling selects at most one basic land card")
        if not selected:
            return SemanticChoiceCompletion(
                intents=(
                    LunarHatchlingBasicLandcyclingIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        selected_card_ref=None,
                        reason=LUNAR_NAME,
                    ),
                )
            )
        chosen = selected[0]
        if chosen not in pairs:
            raise SemanticChoiceError("Chosen card is not a legal basic land candidate")
        return SemanticChoiceCompletion(
            intents=(
                LunarHatchlingBasicLandcyclingIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    selected_card_ref=chosen,
                    expected_logical_object_id=pairs[chosen],
                    reason=LUNAR_NAME,
                ),
            )
        )


P2_B2_41_CHOICE_HANDLERS: tuple[Any, ...] = (
    LunarHatchlingBasicLandcyclingChoiceHandler(),
)

__all__ = [
    "LunarHatchlingBasicLandcyclingChoiceHandler",
    "P2_B2_41_CHOICE_HANDLERS",
]
