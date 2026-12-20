"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-97``
(``p2-b3-37``).

1. ``TheRuinousPowersUpkeepChoiceHandler`` — Auto-continues the upkeep trigger
   by emitting ``TheRuinousPowersUpkeepIntent``.
2. ``TheRuinousPowersCastTriggerChoiceHandler`` — Auto-continues the reflexive
   trigger when a spell exiled by The Ruinous Powers is cast this way, emitting
   ``TheRuinousPowersCastTriggerIntent``.
3. ``TheirNumberIsLegionResolveChoiceHandler`` — Auto-continues resolution of
   Their Number Is Legion by emitting ``TheirNumberIsLegionResolveIntent``.
4. ``TheirNumberIsLegionGraveyardPermissionChoiceHandler`` — Static permission
   marker node; auto-continues with no-op.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_37_runtime import (
    THEIR_NUMBER_IS_LEGION_CAPABILITY,
    THEIR_NUMBER_IS_LEGION_HANDLER_ID,
    THEIR_NUMBER_IS_LEGION_NAME,
    THEIR_NUMBER_IS_LEGION_OP,
    THEIR_NUMBER_IS_LEGION_PERMISSION_HANDLER_ID,
    THEIR_NUMBER_IS_LEGION_PERMISSION_OP,
    THE_RUINOUS_POWERS_CAPABILITY,
    THE_RUINOUS_POWERS_CAST_TRIGGER_HANDLER_ID,
    THE_RUINOUS_POWERS_CAST_TRIGGER_OP,
    THE_RUINOUS_POWERS_HANDLER_ID,
    THE_RUINOUS_POWERS_NAME,
    THE_RUINOUS_POWERS_OP,
    TheRuinousPowersCastTriggerIntent,
    TheRuinousPowersUpkeepIntent,
    TheirNumberIsLegionResolveIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


@dataclass(frozen=True, slots=True)
class TheRuinousPowersUpkeepChoiceHandler:
    operation: str = THE_RUINOUS_POWERS_OP
    handler_id: str = THE_RUINOUS_POWERS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.random_opponent_exile_play"
    rule_references: tuple[str, ...] = ("119", "406", "603.2", "603.12")
    capability_dependencies: tuple[str, ...] = (THE_RUINOUS_POWERS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_37_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card", "annotations")
    replay_fixture: str = "the-ruinous-powers-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError("The Ruinous Powers effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("The Ruinous Powers requires a valid actor")
        intent = TheRuinousPowersUpkeepIntent(
            actor=actor,
            source_object_id=effect.get("_source_object_id"),
            source_ref=effect.get("_source_ref"),
            reason=THE_RUINOUS_POWERS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{THE_RUINOUS_POWERS_NAME}: choose an opponent at random and exile top card.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("The Ruinous Powers upkeep trigger has no interactive choice")


@dataclass(frozen=True, slots=True)
class TheRuinousPowersCastTriggerChoiceHandler:
    operation: str = THE_RUINOUS_POWERS_CAST_TRIGGER_OP
    handler_id: str = THE_RUINOUS_POWERS_CAST_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.reflexive_cast_life_loss"
    rule_references: tuple[str, ...] = ("119", "603.12")
    capability_dependencies: tuple[str, ...] = (THE_RUINOUS_POWERS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_37_version",
        "_actor",
        "owner",
        "card_ref",
        "mana_value",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("owner", "card_ref", "mana_value")
    mutation_path: tuple[str, ...] = ("life_loss",)
    replay_fixture: str = "the-ruinous-powers-cast-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError("The Ruinous Powers cast trigger version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        owner = effect.get("owner")
        card_ref = effect.get("card_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("The Ruinous Powers cast trigger requires actor")
        if type(owner) is not str or not owner:
            raise SemanticChoiceError("The Ruinous Powers cast trigger requires owner")
        if type(card_ref) is not str or not card_ref:
            raise SemanticChoiceError("The Ruinous Powers cast trigger requires card_ref")
        mv = int(effect.get("mana_value", 0))
        intent = TheRuinousPowersCastTriggerIntent(
            actor=actor,
            owner=owner,
            card_ref=card_ref,
            mana_value=mv,
            source_ref=effect.get("_source_ref"),
            reason=THE_RUINOUS_POWERS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{THE_RUINOUS_POWERS_NAME}: owner loses life equal to mana value {mv}.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("The Ruinous Powers cast trigger has no interactive choice")


@dataclass(frozen=True, slots=True)
class TheirNumberIsLegionResolveChoiceHandler:
    operation: str = THEIR_NUMBER_IS_LEGION_OP
    handler_id: str = THEIR_NUMBER_IS_LEGION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_tokens_artifact_lifegain_exile"
    rule_references: tuple[str, ...] = ("107.3", "111.2", "119", "406")
    capability_dependencies: tuple[str, ...] = (THEIR_NUMBER_IS_LEGION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_37_version",
        "_actor",
        "x_value",
        "_source_object_id",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "x_value")
    mutation_path: tuple[str, ...] = ("create_tokens", "life_gain", "move_card")
    replay_fixture: str = "their-number-is-legion"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError("Their Number Is Legion effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Their Number Is Legion requires a valid actor")
        x_val = int(effect.get("x_value", 0))
        if x_val < 0:
            raise SemanticChoiceError("Their Number Is Legion requires non-negative x_value")
        intent = TheirNumberIsLegionResolveIntent(
            actor=actor,
            x_value=x_val,
            source_object_id=effect.get("_source_object_id"),
            source_ref=effect.get("_source_ref"),
            reason=THEIR_NUMBER_IS_LEGION_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{THEIR_NUMBER_IS_LEGION_NAME}: create {x_val} tapped Necron Warrior tokens, gain life, exile self.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Their Number Is Legion resolve has no interactive choice")


@dataclass(frozen=True, slots=True)
class TheirNumberIsLegionGraveyardPermissionChoiceHandler:
    operation: str = THEIR_NUMBER_IS_LEGION_PERMISSION_OP
    handler_id: str = THEIR_NUMBER_IS_LEGION_PERMISSION_HANDLER_ID
    schema_version: int = 1
    family: str = "static.graveyard_cast_permission"
    rule_references: tuple[str, ...] = ("601.3",)
    capability_dependencies: tuple[str, ...] = (THEIR_NUMBER_IS_LEGION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("op", "p2_b3_37_version", "_actor")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "their-number-is-legion-permission"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError(
                "Their Number Is Legion permission version is invalid"
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(),
            auto_continue=AutoContinue(
                reason=f"{THEIR_NUMBER_IS_LEGION_NAME}: static graveyard cast permission marker.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Their Number Is Legion permission marker has no interactive choice"
        )


P2_B3_37_CHOICE_HANDLERS: tuple[Any, ...] = (
    TheRuinousPowersUpkeepChoiceHandler(),
    TheRuinousPowersCastTriggerChoiceHandler(),
    TheirNumberIsLegionResolveChoiceHandler(),
    TheirNumberIsLegionGraveyardPermissionChoiceHandler(),
)

__all__ = [
    "P2_B3_37_CHOICE_HANDLERS",
    "TheRuinousPowersCastTriggerChoiceHandler",
    "TheRuinousPowersUpkeepChoiceHandler",
    "TheirNumberIsLegionGraveyardPermissionChoiceHandler",
    "TheirNumberIsLegionResolveChoiceHandler",
]
