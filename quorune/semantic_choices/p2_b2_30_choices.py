"""Stage B semantic choice handlers for P2 Bundle ``p2-b2-30`` (``p2-sb-45``).

1. ``GenesisCh4VillainousChoiceHandler`` — controller selects a target opponent,
   then that opponent faces a villainous choice (CR 701.55) via
   ``requires_round_responder=True``.
2. ``FloodOfMarsAttackChoiceHandler`` — controller chooses another target
   creature or land on the battlefield for a flood counter (copy if creature,
   Island in addition to other types if land).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_30_runtime import (
    FLOOD_OF_MARS_HANDLER_ID,
    FLOOD_OF_MARS_NAME,
    FLOOD_OF_MARS_OP,
    FLOOD_OF_MARS_RUNTIME_DEPS,
    FloodOfMarsAttackIntent,
    GENESIS_CH4_HANDLER_ID,
    GENESIS_CH4_OP,
    GENESIS_CH4_RUNTIME_DEPS,
    GENESIS_CHOICE_DESTROY_DALEKS,
    GENESIS_CHOICE_DESTROY_NON_DALEKS,
    GENESIS_NAME,
    GenesisCh4VillainousIntent,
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


def _reason(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None)
    return str(label) if isinstance(label, str) and label else default


def _is_targetable_by(row: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _is_creature_or_land_row(row: Any) -> bool:
    types = {str(t).casefold() for t in row.types}
    return "creature" in types or "land" in types


# ---------------------------------------------------------------------------
# 1. Genesis of the Daleks — Chapter IV
# ---------------------------------------------------------------------------

def _genesis_options(stack_ref: str, opponent: str, controller: str) -> tuple[str, str]:
    return (
        (
            f"A. Destroy all Dalek creatures and each of {controller}'s opponents loses life "
            f"equal to the total power of Daleks that died this turn ({stack_ref}/{opponent})"
        ),
        f"B. Destroy all non-Dalek creatures ({stack_ref}/{opponent})",
    )


@dataclass(frozen=True, slots=True)
class GenesisCh4VillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = GENESIS_CH4_OP
    handler_id: str = GENESIS_CH4_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("700.4", "701.8", "701.55a", "701.55b", "714.2b")
    capability_dependencies: tuple[str, ...] = GENESIS_CH4_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_30_version",
        "player",
        "controller",
        "opponent",
        "target_opponent",
        "started",
        "stack_ref",
        "_opponent_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("GenesisCh4VillainousIntent",)
    replay_fixture: str = "genesis-of-the-daleks-ch4"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_45",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = context.stack_controller
        if "started" not in effect:
            if context.actor != controller or controller not in context.query.active_seats:
                raise SemanticChoiceError(
                    f"Only the resolving controller starts {GENESIS_NAME} chapter IV"
                )
            preset_opponent = effect.get("target_opponent")
            if isinstance(preset_opponent, str) and preset_opponent != controller:
                if preset_opponent not in context.query.active_seats:
                    return SemanticChoicePreparation(
                        request=None,
                        continuation_effect=FrozenMap(dict(effect)),
                        auto_continue=AutoContinue(reason="Target opponent is no longer in the game."),
                    )
                round_eff = FrozenMap({
                    **dict(effect),
                    "controller": controller,
                    "opponent": preset_opponent,
                    "player": preset_opponent,
                    "started": True,
                    "stack_ref": context.stack_ref,
                })
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason=f"Offer {GENESIS_NAME} villainous choice to {preset_opponent}",
                        prepend_effects=(round_eff,),
                    ),
                )
            opponents = tuple(sorted(p for p in context.query.active_seats if p != controller))
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason=f"No legal opponent for {GENESIS_NAME} chapter IV."),
                )
            if len(opponents) == 1:
                chosen = opponents[0]
                round_eff = FrozenMap({
                    **dict(effect),
                    "controller": controller,
                    "opponent": chosen,
                    "player": chosen,
                    "started": True,
                    "stack_ref": context.stack_ref,
                })
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason=f"Offer {GENESIS_NAME} villainous choice to {chosen}",
                        prepend_effects=(round_eff,),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{GENESIS_NAME} (IV): Choose target opponent to face a villainous choice.",
                    choice=ScalarChoice("value", opponents),
                    public_context=FrozenMap({"stack_ref": context.stack_ref}),
                ),
                continuation_effect=FrozenMap({
                    **dict(effect),
                    "controller": controller,
                    "stack_ref": context.stack_ref,
                    "_opponent_candidates": opponents,
                }),
            )

        opponent = effect.get("opponent")
        if (
            type(opponent) is not str
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != opponent
        ):
            raise SemanticChoiceError(f"Wrong actor for {GENESIS_NAME} villainous choice")
        if opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Target opponent departed."),
            )
        options = _genesis_options(context.stack_ref, opponent, str(effect["controller"]))
        # Scryfall 2023-10-13: Both options are always legal even if impossible.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GENESIS_NAME} (IV): Face a villainous choice — destroy all Dalek creatures "
                    f"and each of {effect['controller']}'s opponents loses life equal to the total "
                    f"power of Daleks that died this turn, or destroy all non-Dalek creatures."
                ),
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({
                    "opponent": opponent,
                    "controller": str(effect["controller"]),
                    "stack_ref": context.stack_ref,
                }),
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
        stack_ref = str(effect["stack_ref"])

        if "started" not in effect:
            candidates = tuple(effect.get("_opponent_candidates") or ())
            chosen = response.get("value")
            if type(chosen) is not str or chosen not in candidates:
                raise SemanticChoiceError(f"Choose a legal target opponent for {GENESIS_NAME}")
            if chosen not in query.active_seats:
                return SemanticChoiceCompletion()
            round_eff = FrozenMap({
                "op": GENESIS_CH4_OP,
                "p2_b2_30_version": 1,
                "controller": controller,
                "opponent": chosen,
                "player": chosen,
                "started": True,
                "stack_ref": stack_ref,
            })
            return SemanticChoiceCompletion(prepend_effects=(round_eff,))

        opponent = str(effect["opponent"])
        options = _genesis_options(stack_ref, opponent, controller)
        value = response.get("value")
        if value not in options:
            raise SemanticChoiceError(f"Choose one of the two {GENESIS_NAME} villainous options")
        choice_key = (
            GENESIS_CHOICE_DESTROY_DALEKS
            if value == options[0]
            else GENESIS_CHOICE_DESTROY_NON_DALEKS
        )
        intent = GenesisCh4VillainousIntent(
            actor=controller,
            chooser=opponent,
            stack_ref=stack_ref,
            choice=choice_key,
            reason=_reason(continuation, GENESIS_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. The Flood of Mars — Water Always Wins
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FloodOfMarsAttackChoiceHandler:
    operation: str = FLOOD_OF_MARS_OP
    handler_id: str = FLOOD_OF_MARS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "305.7", "603.2", "613.1a", "613.1d", "707.2")
    capability_dependencies: tuple[str, ...] = FLOOD_OF_MARS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_30_version",
        "player",
        "controller",
        "stack_ref",
        "counter",
        "source_object_id",
        "source_ref",
        "source_logical_object_id",
        "source_snapshot",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("FloodOfMarsAttackIntent",)
    replay_fixture: str = "the-flood-of-mars"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_45",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "flood")
        source_oid = effect.get("source_object_id")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "flood"
        ):
            raise SemanticChoiceError(f"{FLOOD_OF_MARS_NAME} attack trigger effect is malformed")

        candidates: dict[str, str] = {}
        for row in context.query.objects(zones=("battlefield",)):
            if row.phased_out:
                continue
            if source_oid and row.object_id == source_oid:
                continue
            if not _is_creature_or_land_row(row):
                continue
            if not _is_targetable_by(row, player):
                continue
            candidates[row.ref] = row.logical_object_id

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"No legal creature or land target for {FLOOD_OF_MARS_NAME}."),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{FLOOD_OF_MARS_NAME}: Put a flood counter on another target creature or land. "
                    "If it's a creature, it becomes a copy of this creature. "
                    "If it's a land, it becomes an Island in addition to its other types."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"counter": counter}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap(candidates)}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        counter = str(effect.get("counter") or "flood")
        source_oid = effect.get("source_object_id")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "flood"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError(f"{FLOOD_OF_MARS_NAME} continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target creature or land")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target creature or land")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != expected_logical
            or (source_oid and row.object_id == source_oid)
            or not _is_creature_or_land_row(row)
            or not _is_targetable_by(row, player)
        ):
            return SemanticChoiceCompletion()

        intent = FloodOfMarsAttackIntent(
            actor=player,
            stack_ref=str(effect.get("stack_ref") or continuation.stack_ref),
            source_object_id=source_oid if isinstance(source_oid, str) and source_oid else None,
            source_logical_object_id=(
                effect.get("source_logical_object_id")
                if isinstance(effect.get("source_logical_object_id"), str)
                else None
            ),
            source_copy_snapshot=effect.get("source_snapshot"),
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=_reason(continuation, FLOOD_OF_MARS_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_30_CHOICE_HANDLERS = (
    GenesisCh4VillainousChoiceHandler(),
    FloodOfMarsAttackChoiceHandler(),
)

__all__ = [
    "FloodOfMarsAttackChoiceHandler",
    "GenesisCh4VillainousChoiceHandler",
    "P2_B2_30_CHOICE_HANDLERS",
]
