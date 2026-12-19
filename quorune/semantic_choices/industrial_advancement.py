"""Semantic choice handlers for Industrial Advancement."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.industrial_advancement import (
    APPLY_FIELD,
    CONTEXT_KEY,
    DEPENDENCIES,
    OPERATION,
    SACRIFICE_FIELD,
    SELECT_OPERATION,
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


def _eligible_creatures(query, player: str):
    rows = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != player or "creature" not in row.types:
            continue
        rows[row.ref] = (row.logical_object_id, row.mana_value if type(row.mana_value) is int else 0)
    return FrozenMap(rows)


def _top_library_objects(query, player: str, count: int):
    if count <= 0:
        return ()
    ordered = sorted(
        (row for row in query.objects(zones=("library",)) if row.owner == player),
        key=lambda row: row.zone_position if row.zone_position is not None else -1,
    )
    return tuple(reversed(ordered[-count:]))


@dataclass(frozen=True, slots=True)
class IndustrialAdvancementSacrificeHandler:
    operation: str = OPERATION
    handler_id: str = "choice.effect.industrial-advancement-sacrifice.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("401.4", "603.4", "608.2c", "701.17a", "701.20a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "candidates")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("sacrifice", "look_top_x_put_creature_battlefield", "library_bottom_random")
    replay_fixture: str = "industrial-advancement"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_exile_cast",)

    def prepare(self, effect, context):
        player = context.actor
        if (
            type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(instruction(player))
            or player != context.stack_controller
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Only the resolving controller may sacrifice a creature")
        candidates = _eligible_creatures(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="You control no creatures to sacrifice."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may sacrifice a creature to look at the top X cards of your library, where X is its mana value.",
                choice=ObjectChoice("cards", tuple(sorted(candidates)), ("battlefield",),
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
            raise SemanticChoiceError("The original sacrifice choice is unavailable")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one creature to sacrifice")
        if not selected:
            return SemanticChoiceCompletion()
        ref, = selected
        if type(ref) is not str or ref not in effect["candidates"]:
            raise SemanticChoiceError("Choose an offered creature")
        expected_identity, _ = effect["candidates"][ref]
        current = _eligible_creatures(query, player).get(ref)
        if current is None or current[0] != expected_identity:
            raise SemanticChoiceError("The chosen creature changed before sacrifice")
        _, mv = current
        return SemanticChoiceCompletion(prepend_effects=(
            FrozenMap({"op": "sacrifice", "card": ref, SACRIFICE_FIELD: mv}),
            FrozenMap({"op": SELECT_OPERATION, "schema_version": 1, "player": player}),
        ))


@dataclass(frozen=True, slots=True)
class IndustrialAdvancementSelectHandler:
    operation: str = SELECT_OPERATION
    handler_id: str = "choice.effect.industrial-advancement-select.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("401.4", "608.2c", "701.20a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "candidates", "looked")
    private_data: tuple[str, ...] = ("top X cards of controller's library",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("library_to_battlefield", "library_bottom_random")
    replay_fixture: str = "industrial-advancement"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_exile_cast",)

    def prepare(self, effect, context):
        player = context.actor
        if (
            type(effect.get("schema_version")) is not int
            or effect.get("op") != SELECT_OPERATION
            or effect.get("player") != player
            or player != context.stack_controller
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Only the resolving controller may choose from the looked cards")
        stack = context.query.stack_object(context.stack_ref)
        sacrificed_mv = stack.context.get(CONTEXT_KEY) if stack is not None and isinstance(stack.context, dict) else None
        if type(sacrificed_mv) is not int or sacrificed_mv <= 0:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No cards to look at."),
            )
        top_cards = _top_library_objects(context.query, player, sacrificed_mv)
        if not top_cards:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Your library is empty."),
            )
        looked = tuple((row.object_id, row.logical_object_id) for row in top_cards)
        candidates = FrozenMap({
            row.ref: row.logical_object_id
            for row in top_cards
            if "creature" in row.types
        })
        if not candidates:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="No creature cards were among the looked cards.",
                    prepend_effects=(
                        FrozenMap({
                            "op": "move",
                            APPLY_FIELD: 1,
                            "player": player,
                            "card": None,
                            "looked": looked,
                        }),
                    ),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may put a creature card from among the looked cards onto the battlefield.",
                choice=ObjectChoice("cards", tuple(sorted(candidates)), ("library",),
                                    minimum=0, maximum=1, optional=True),
            ),
            continuation_effect=FrozenMap({**effect, "candidates": candidates, "looked": looked}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        player = continuation.semantic_frame.controller
        if (
            "candidates" not in effect
            or "looked" not in effect
            or effect.get("op") != SELECT_OPERATION
            or effect.get("player") != player
            or player not in query.active_seats
        ):
            raise SemanticChoiceError("The original looked-cards choice is unavailable")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one creature card")
        chosen_ref = None
        if selected:
            ref, = selected
            if type(ref) is not str or ref not in effect["candidates"]:
                raise SemanticChoiceError("Choose an offered creature card")
            chosen_ref = ref
        return SemanticChoiceCompletion(prepend_effects=(
            FrozenMap({
                "op": "move",
                APPLY_FIELD: 1,
                "player": player,
                "card": chosen_ref,
                "looked": effect["looked"],
            }),
        ))
