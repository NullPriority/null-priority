"""Optional player choice to sacrifice another creature for Kethek-style lesser-MV reveal."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.end_step_sacrifice_reveal_lesser import (
    DEPENDENCIES, OPERATION, REVEAL_FIELD, instruction,
)
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)


def _eligible_creatures(query, player: str, *, exclude_object_id: str | None):
    rows = {}
    for row in query.objects(zones=("battlefield",)):
        if (
            row.phased_out
            or row.controller != player
            or "creature" not in row.types
            or row.object_id == exclude_object_id
        ):
            continue
        rows[row.ref] = (row.logical_object_id, row.mana_value if type(row.mana_value) is int else 0)
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class EndStepSacrificeRevealLesserHandler:
    operation: str = OPERATION
    handler_id: str = "choice.effect.end-step-sacrifice-reveal-lesser.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("401.4", "603.4", "608.2c", "701.17a", "701.20a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "candidates", "source_object_id")
    private_data: tuple[str, ...] = ("library prefix before the owned public reveal",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("sacrifice", "reveal_until_nonlegendary_lesser_mv", "library_bottom_random")
    replay_fixture: str = "end-step-sacrifice-reveal-lesser"
    test_modules: tuple[str, ...] = ("tests.test_fam_te11_kethek",)

    def prepare(self, effect, context):
        player = context.actor
        if (
            type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(instruction(player))
            or player != context.stack_controller
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Only the resolving controller may sacrifice another creature")
        stack = context.query.stack_object(context.stack_ref)
        source_oid = getattr(stack, "source_object_id", None) if stack is not None else None
        candidates = _eligible_creatures(context.query, player, exclude_object_id=source_oid)
        if not candidates:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="You control no other creatures to sacrifice."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may sacrifice another creature to reveal a nonlegendary creature with lesser mana value.",
                choice=ObjectChoice("cards", tuple(sorted(candidates)), ("battlefield",),
                                    minimum=0, maximum=1, optional=True),
            ),
            continuation_effect=FrozenMap({**effect, "candidates": candidates, "source_object_id": source_oid}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        player = continuation.semantic_frame.controller
        base = FrozenMap({
            key: value for key, value in effect.items()
            if key not in ("candidates", "source_object_id")
        })
        if (
            "candidates" not in effect
            or type(base.get("schema_version")) is not int
            or base != FrozenMap(instruction(player))
            or player not in query.active_seats
        ):
            raise SemanticChoiceError("The original sacrifice choice is unavailable")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one other creature to sacrifice")
        if not selected:
            return SemanticChoiceCompletion()
        ref, = selected
        if type(ref) is not str or ref not in effect["candidates"]:
            raise SemanticChoiceError("Choose an offered creature")
        expected_identity, _ = effect["candidates"][ref]
        current = _eligible_creatures(query, player, exclude_object_id=effect.get("source_object_id")).get(ref)
        if current is None or current[0] != expected_identity:
            raise SemanticChoiceError("The chosen creature changed before sacrifice")
        _, mv = current
        return SemanticChoiceCompletion(prepend_effects=(
            FrozenMap({"op": "sacrifice", "card": ref, REVEAL_FIELD: mv}),
        ))
