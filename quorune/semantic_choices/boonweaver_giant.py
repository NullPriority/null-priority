"""Semantic choice handler for Boonweaver Giant."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.boonweaver_giant import (
    APPLY_FIELD,
    DEPENDENCIES,
    OPERATION,
    SEARCH_ZONES,
    instruction,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_auras(query, player: str):
    rows = {}
    for row in query.objects(zones=SEARCH_ZONES):
        if row.owner != player:
            continue
        if "enchantment" not in row.types or "aura" not in row.subtypes:
            continue
        rows[row.ref] = (row.zone, row.logical_object_id)
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class BoonweaverGiantSearchHandler:
    operation: str = OPERATION
    handler_id: str = "choice.effect.boonweaver-search-aura-attach.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("303.4f", "603.4", "701.19a", "701.20a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "candidates")
    private_data: tuple[str, ...] = ("controller hand and library Aura candidates",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("zone_to_battlefield_attached", "library_shuffle")
    replay_fixture: str = "boonweaver-giant"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_exile_cast",)

    def prepare(self, effect, context):
        player = context.actor
        if (
            type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(instruction(player))
            or player != context.stack_controller
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Only the resolving controller may search for an Aura")
        candidates = _eligible_auras(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No Aura cards are available in your graveyard, hand, or library."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may search your graveyard, hand, and/or library for an Aura card and put it onto the battlefield attached to this creature.",
                choice=ObjectChoice("cards", tuple(sorted(candidates)), SEARCH_ZONES,
                                    minimum=0, maximum=1, optional=True),
            ),
            continuation_effect=FrozenMap({**effect, "candidates": candidates}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        player = continuation.semantic_frame.controller
        base = FrozenMap({k: v for k, v in effect.items() if k != "candidates"})
        if (
            "candidates" not in effect
            or type(base.get("schema_version")) is not int
            or base != FrozenMap(instruction(player))
            or player not in query.active_seats
        ):
            raise SemanticChoiceError("The original Aura search choice is unavailable")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one Aura card")
        if not selected:
            return SemanticChoiceCompletion()
        ref, = selected
        if type(ref) is not str or ref not in effect["candidates"]:
            raise SemanticChoiceError("Choose an offered Aura card")
        origin, expected_identity = effect["candidates"][ref]
        current = _eligible_auras(query, player).get(ref)
        if current is None or current != (origin, expected_identity):
            raise SemanticChoiceError("The chosen Aura card changed before resolution")
        return SemanticChoiceCompletion(prepend_effects=(
            FrozenMap({
                "op": "move",
                APPLY_FIELD: 1,
                "player": player,
                "card": ref,
                "origin": origin,
                "logical_object_id": expected_identity,
                "shuffle_library": origin == "library",
            }),
        ))
