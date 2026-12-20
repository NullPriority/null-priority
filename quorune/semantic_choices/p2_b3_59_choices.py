"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-119``
(``p2-b3-59``).

1. ``StitchInTimeChoiceHandler`` — Auto-continues to emit
   ``StitchInTimeIntent`` (flips a coin; if won, schedules an extra turn).
2. ``CollisionOfRealmsChoiceHandler`` — Auto-continues to emit
   ``CollisionOfRealmsIntent`` (each player shuffles all creatures they own
   into their library; each player who shuffled a nontoken creature into their
   library reveals until a creature card, puts it onto the battlefield, and
   puts the rest on the bottom in a random order).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_59_runtime import (
    COLLISION_OF_REALMS_CAPABILITY,
    COLLISION_OF_REALMS_HANDLER_ID,
    COLLISION_OF_REALMS_NAME,
    COLLISION_OF_REALMS_OP,
    STITCH_IN_TIME_CAPABILITY,
    STITCH_IN_TIME_HANDLER_ID,
    STITCH_IN_TIME_NAME,
    STITCH_IN_TIME_OP,
    CollisionOfRealmsIntent,
    StitchInTimeIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


@dataclass(frozen=True, slots=True)
class StitchInTimeChoiceHandler:
    operation: str = STITCH_IN_TIME_OP
    handler_id: str = STITCH_IN_TIME_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.coin_flip_extra_turn"
    rule_references: tuple[str, ...] = ("500.7", "705.1")
    capability_dependencies: tuple[str, ...] = (STITCH_IN_TIME_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_59_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("turn_queue", "annotations")
    replay_fixture: str = "stitch-in-time"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_119",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_59_version") != 1:
            raise SemanticChoiceError("Stitch in Time effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Stitch in Time requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = StitchInTimeIntent(
            actor=actor,
            source_ref=source_ref,
            reason=STITCH_IN_TIME_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{STITCH_IN_TIME_NAME}: flip a coin for an extra turn",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError("Stitch in Time does not pause for a player choice")


@dataclass(frozen=True, slots=True)
class CollisionOfRealmsChoiceHandler:
    operation: str = COLLISION_OF_REALMS_OP
    handler_id: str = COLLISION_OF_REALMS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.shuffle_creatures_and_reveal_into_play"
    rule_references: tuple[str, ...] = ("701.20", "701.16", "101.4")
    capability_dependencies: tuple[str, ...] = (COLLISION_OF_REALMS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_59_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "library")
    replay_fixture: str = "collision-of-realms"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_119",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_59_version") != 1:
            raise SemanticChoiceError("Collision of Realms effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Collision of Realms requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = CollisionOfRealmsIntent(
            actor=actor,
            source_ref=source_ref,
            reason=COLLISION_OF_REALMS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{COLLISION_OF_REALMS_NAME}: shuffle owned creatures and reveal creature cards",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError("Collision of Realms does not pause for a player choice")


P2_B3_59_CHOICE_HANDLERS = (
    StitchInTimeChoiceHandler(),
    CollisionOfRealmsChoiceHandler(),
)
