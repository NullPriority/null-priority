"""Semantic choice handlers for Mysterious Stranger's per-graveyard exile and copy cast."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.mysterious_stranger import (
    APPLY_FIELD,
    COPY_OFFER_OP,
    DEPENDENCIES,
    OPERATION,
    instruction,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _qualifying_graveyard_cards(query, owner: str) -> tuple[str, ...]:
    return tuple(sorted(
        row.ref
        for row in query.objects(zones=("graveyard",))
        if row.owner == owner and not row.token and {"instant", "sorcery"}.intersection(row.types)
    ))


@dataclass(frozen=True, slots=True)
class MysteriousStrangerExileHandler:
    operation: str = OPERATION
    handler_id: str = "choice.effect.mysterious-stranger-exile.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.4", "608.2b", "707.12")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "order", "current_graveyard", "stack_ref", "legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("exile_instant_or_sorcery_per_graveyard",)
    replay_fixture: str = "mysterious-stranger"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_p16",)

    def prepare(self, effect, context):
        controller = context.stack_controller
        if "order" not in effect:
            if (
                type(effect.get("schema_version")) is not int
                or FrozenMap(effect) != FrozenMap(instruction(controller))
                or context.actor != controller
                or controller not in context.query.active_seats
            ):
                raise SemanticChoiceError("Only the resolving controller chooses Mysterious Stranger targets")
            order = tuple(
                seat for seat in context.query.apnap_order
                if _qualifying_graveyard_cards(context.query, seat)
            )
            if not order:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(effect),
                    auto_continue=AutoContinue(reason="No graveyard contains an instant or sorcery card."),
                )
            first = FrozenMap({
                **effect,
                "order": order,
                "current_graveyard": order[0],
                "stack_ref": context.stack_ref,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Begin per-graveyard exile", prepend_effects=(first,)),
            )

        order = tuple(effect["order"])
        current_gy = effect["current_graveyard"]
        if (
            not order
            or current_gy not in order
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != controller
        ):
            raise SemanticChoiceError("Invalid actor or graveyard state for Mysterious Stranger")

        legal_refs = _qualifying_graveyard_cards(context.query, current_gy)
        if not legal_refs:
            idx = order.index(current_gy)
            remaining = order[idx + 1:]
            next_effect = (
                FrozenMap({**effect, "order": remaining, "current_graveyard": remaining[0]})
                if remaining else
                FrozenMap({
                    "op": COPY_OFFER_OP,
                    "schema_version": 1,
                    "player": controller,
                    "stack_ref": context.stack_ref,
                })
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No qualifying card left in graveyard", prepend_effects=(next_effect,)),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Exile target instant or sorcery card from {current_gy}'s graveyard.",
                choice=ScalarChoice("value", legal_refs),
            ),
            continuation_effect=FrozenMap({**effect, "legal_refs": legal_refs}),
        )

    def complete(self, continuation, response, query):
        del query
        effect = continuation.effect
        order = tuple(effect["order"])
        current_gy = effect["current_graveyard"]
        legal_refs = tuple(effect.get("legal_refs", ()))
        chosen = response.get("value")
        if chosen not in legal_refs:
            raise SemanticChoiceError("Choose a legal instant or sorcery card from that graveyard")
        idx = order.index(current_gy)
        remaining = order[idx + 1:]
        next_effect = (
            FrozenMap({
                "op": OPERATION,
                "schema_version": effect["schema_version"],
                "player": effect["player"],
                "order": remaining,
                "current_graveyard": remaining[0],
                "stack_ref": effect["stack_ref"],
            })
            if remaining else
            FrozenMap({
                "op": COPY_OFFER_OP,
                "schema_version": 1,
                "player": effect["player"],
                "stack_ref": effect["stack_ref"],
            })
        )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": "move",
                    APPLY_FIELD: 1,
                    "action": "exile_one",
                    "card": chosen,
                }),
                next_effect,
            )
        )


@dataclass(frozen=True, slots=True)
class MysteriousStrangerCopyOfferHandler:
    operation: str = COPY_OFFER_OP
    handler_id: str = "choice.effect.mysterious-stranger-copy-offer.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("707.12", "707.12a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "stack_ref", "copy_ref")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("choose_random_copy_and_optionally_cast",)
    replay_fixture: str = "mysterious-stranger"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_p16",)

    def prepare(self, effect, context):
        controller = context.stack_controller
        if effect.get("player") != controller or context.actor != controller:
            raise SemanticChoiceError("Only the resolving controller may cast the Mysterious Stranger copy")
        if "copy_ref" not in effect:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Select one exiled card at random and copy it if two or more were exiled",
                    prepend_effects=(
                        FrozenMap({
                            "op": "move",
                            APPLY_FIELD: 1,
                            "action": "create_random_copy",
                        }),
                        FrozenMap({**effect, "copy_ref": "__lookup__"}),
                    ),
                ),
            )
        # Find the created copy in exile linked to this stack item.
        exiled_copies = tuple(sorted(
            row.ref
            for row in context.query.objects(zones=("exile",))
            if row.owner == controller and getattr(row, "is_card_copy", False)
        ))
        if not exiled_copies:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Fewer than two cards were exiled; no copy created."),
            )
        copy_ref = exiled_copies[-1]
        options = (f"cast:{copy_ref}", "decline")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may cast the copy without paying its mana cost.",
                choice=ScalarChoice("value", options),
            ),
            continuation_effect=FrozenMap({**effect, "copy_ref": copy_ref}),
        )

    def complete(self, continuation, response, query):
        del query
        effect = continuation.effect
        copy_ref = effect["copy_ref"]
        options = (f"cast:{copy_ref}", "decline")
        choice = response.get("value")
        if choice not in options:
            raise SemanticChoiceError("Choose to cast the copy or decline")
        if choice == "decline":
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": "move",
                    APPLY_FIELD: 1,
                    "action": "cast_copy",
                    "copy_ref": copy_ref,
                }),
            )
        )
