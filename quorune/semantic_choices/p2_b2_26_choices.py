"""Stage B semantic choice handlers for The Dalek Emperor (``p2-b2-26``).

1. ``DalekEmperorVillainousChoiceHandler`` — APNAP sequential villainous choices
   for each opponent (CR 701.55; Scryfall 2023-10-13):
   - Option A: Sacrifice a creature of their choice (always selectable even if
     the opponent controls zero creatures).
   - Option B: The Dalek Emperor's controller creates a 3/3 black Dalek artifact
     creature token with menace.
2. ``DalekEmperorSacrificeChoiceHandler`` — opponent selects one creature they
   control to sacrifice when they chose Option A and control 2+ creatures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_26_runtime import (
    DALEK_CHOICE_HANDLER_ID,
    DALEK_CHOICE_OP,
    DALEK_NAME,
    DALEK_RUNTIME_DEPS,
    DALEK_SACRIFICE_HANDLER_ID,
    DALEK_SACRIFICE_OP,
    DALEK_TOKEN_NAME,
    DalekEmperorCreateTokenIntent,
    DalekEmperorSacrificeIntent,
    dalek_token_characteristics,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _dalek_options(stack_ref: str, opponent: str, controller: str) -> tuple[str, str]:
    return (
        f"A. Sacrifice a creature of your choice ({stack_ref}/{opponent})",
        f"B. {controller} creates a 3/3 black Dalek artifact creature token with menace ({stack_ref}/{opponent})",
    )


def _controlled_creatures(query: Any, player: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return rows


@dataclass(frozen=True, slots=True)
class DalekEmperorVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = DALEK_CHOICE_OP
    handler_id: str = DALEK_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.1", "507.1", "701.21", "701.55a", "701.55b")
    capability_dependencies: tuple[str, ...] = DALEK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_26_version",
        "player",
        "controller",
        "order",
        "current_player",
        "stack_ref",
        "_controller",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = (
        "DalekEmperorSacrificeIntent",
        "DalekEmperorCreateTokenIntent",
    )
    replay_fixture: str = "the-dalek-emperor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_43",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = context.stack_controller
        if "order" not in effect:
            if context.actor != controller or controller not in context.query.active_seats:
                raise SemanticChoiceError("Only The Dalek Emperor's controller starts the villainous choice")
            opponents = tuple(p for p in context.query.apnap_order if p != controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No opponents face a villainous choice."),
                )
            first = FrozenMap({
                **dict(effect),
                "controller": controller,
                "order": opponents,
                "current_player": opponents[0],
                "player": opponents[0],
                "stack_ref": context.stack_ref,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Order The Dalek Emperor villainous choices",
                    prepend_effects=(first,),
                ),
            )

        order = tuple(effect["order"])
        current_player = str(effect["current_player"])
        if (
            not order
            or current_player not in order
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != current_player
        ):
            raise SemanticChoiceError("Wrong actor for The Dalek Emperor villainous choice")

        if current_player not in context.query.active_seats:
            remaining = tuple(
                p for p in order[order.index(current_player) + 1:] if p in context.query.active_seats
            )
            next_effects = (
                (
                    FrozenMap({
                        **dict(effect),
                        "order": remaining,
                        "current_player": remaining[0],
                        "player": remaining[0],
                    }),
                )
                if remaining
                else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Skip departed opponent",
                    prepend_effects=next_effects,
                ),
            )

        options = _dalek_options(context.stack_ref, current_player, str(effect["controller"]))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DALEK_NAME}: Face a villainous choice — sacrifice a creature of your choice, "
                    f"or {effect['controller']} creates a 3/3 black Dalek artifact creature token with menace."
                ),
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({"opponent": current_player, "stack_ref": context.stack_ref}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        order = tuple(effect["order"])
        current_player = str(effect["current_player"])
        stack_ref = str(effect["stack_ref"])
        options = _dalek_options(stack_ref, current_player, controller)
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose one of the two Dalek Emperor villainous options")

        idx = order.index(current_player)
        remaining = tuple(p for p in order[idx + 1:] if p in query.active_seats)
        intents: list[Any] = []
        prepended: list[FrozenMap] = []

        if choice == options[0]:
            creatures = _controlled_creatures(query, current_player)
            if len(creatures) == 1:
                only_ref, only_logical = next(iter(creatures.items()))
                intents.append(
                    DalekEmperorSacrificeIntent(
                        actor=controller,
                        opponent=current_player,
                        stack_ref=stack_ref,
                        card_ref=only_ref,
                        expected_logical_object_id=only_logical,
                        reason=DALEK_NAME,
                    )
                )
            elif len(creatures) >= 2:
                prepended.append(
                    FrozenMap({
                        "op": DALEK_SACRIFICE_OP,
                        "p2_b2_26_version": 1,
                        "player": current_player,
                        "controller": controller,
                        "opponent": current_player,
                        "stack_ref": stack_ref,
                    })
                )
        else:
            intents.append(
                DalekEmperorCreateTokenIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    opponent=current_player,
                    name=DALEK_TOKEN_NAME,
                    characteristics=dalek_token_characteristics(),
                    reason=DALEK_NAME,
                )
            )

        if remaining:
            prepended.append(
                FrozenMap({
                    **dict(effect),
                    "order": remaining,
                    "current_player": remaining[0],
                    "player": remaining[0],
                })
            )
        return SemanticChoiceCompletion(intents=tuple(intents), prepend_effects=tuple(prepended))


@dataclass(frozen=True, slots=True)
class DalekEmperorSacrificeChoiceHandler:
    requires_round_responder: bool = True
    operation: str = DALEK_SACRIFICE_OP
    handler_id: str = DALEK_SACRIFICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.21", "701.55a", "701.55b")
    capability_dependencies: tuple[str, ...] = DALEK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_26_version",
        "player",
        "controller",
        "opponent",
        "stack_ref",
        "_candidates",
        "_controller",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("DalekEmperorSacrificeIntent",)
    replay_fixture: str = "the-dalek-emperor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_43",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        opponent = str(effect.get("opponent") or effect.get("player") or "")
        controller = str(effect.get("controller") or context.stack_controller)
        if not opponent or context.actor != opponent:
            raise SemanticChoiceError("Only the chosen opponent selects which creature to sacrifice")
        if opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Opponent departed before sacrificing a creature."),
            )
        candidates = _controlled_creatures(context.query, opponent)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No creature to sacrifice."),
            )
        if len(candidates) == 1:
            only_ref, only_logical = next(iter(candidates.items()))
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap(candidates)}),
                auto_continue=AutoContinue(reason="Only one creature available to sacrifice."),
                preparation_intents=(
                    DalekEmperorSacrificeIntent(
                        actor=controller,
                        opponent=opponent,
                        stack_ref=str(effect["stack_ref"]),
                        card_ref=only_ref,
                        expected_logical_object_id=only_logical,
                        reason=DALEK_NAME,
                    ),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{DALEK_NAME}: Choose a creature you control to sacrifice.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"opponent": opponent, "stack_ref": context.stack_ref}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap(candidates)}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        controller = str(effect["controller"])
        opponent = str(effect["opponent"])
        stack_ref = str(effect["stack_ref"])
        candidates = effect.get("_candidates") or {}
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature to sacrifice")
        card_ref = str(selected[0])
        if card_ref not in candidates:
            raise SemanticChoiceError("Selected creature is not a legal sacrifice choice")
        return SemanticChoiceCompletion(
            intents=(
                DalekEmperorSacrificeIntent(
                    actor=controller,
                    opponent=opponent,
                    stack_ref=stack_ref,
                    card_ref=card_ref,
                    expected_logical_object_id=str(candidates[card_ref]),
                    reason=DALEK_NAME,
                ),
            ),
        )


P2_B2_26_CHOICE_HANDLERS: tuple[Any, ...] = (
    DalekEmperorVillainousChoiceHandler(),
    DalekEmperorSacrificeChoiceHandler(),
)

__all__ = [
    "DalekEmperorSacrificeChoiceHandler",
    "DalekEmperorVillainousChoiceHandler",
    "P2_B2_26_CHOICE_HANDLERS",
]
