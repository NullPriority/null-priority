"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-124``
(``p2-b4-04``).

1. ``PriestOfTheBlessedGrafChoiceHandler`` — Auto-continues to emit
   ``PriestOfTheBlessedGrafIntent`` (creates X 1/1 white Spirit creature
   tokens with flying, where X is the number of opponents who control more
   lands than you).
2. ``PromiseOfBunreiChoiceHandler`` — Auto-continues to emit
   ``PromiseOfBunreiIntent`` (sacrifices Promise of Bunrei and, if you do,
   creates four 1/1 colorless Spirit creature tokens).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_04_runtime import (
    PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY,
    PRIEST_OF_THE_BLESSED_GRAF_HANDLER_ID,
    PRIEST_OF_THE_BLESSED_GRAF_NAME,
    PRIEST_OF_THE_BLESSED_GRAF_OP,
    PROMISE_OF_BUNREI_CAPABILITY,
    PROMISE_OF_BUNREI_HANDLER_ID,
    PROMISE_OF_BUNREI_NAME,
    PROMISE_OF_BUNREI_OP,
    PriestOfTheBlessedGrafIntent,
    PromiseOfBunreiIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


@dataclass(frozen=True, slots=True)
class PriestOfTheBlessedGrafChoiceHandler:
    operation: str = PRIEST_OF_THE_BLESSED_GRAF_OP
    handler_id: str = PRIEST_OF_THE_BLESSED_GRAF_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.end_step_opponent_land_count_tokens"
    rule_references: tuple[str, ...] = ("513.1", "603.1", "111.1")
    capability_dependencies: tuple[str, ...] = (
        PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY,
        "token.creation.fixed_definition",
        "trigger.placement.apnap",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_04_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "tokens")
    replay_fixture: str = "priest-of-the-blessed-graf"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_124",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_04_version") != 1:
            raise SemanticChoiceError(
                "Priest of the Blessed Graf effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Priest of the Blessed Graf requires a valid actor"
            )
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = PriestOfTheBlessedGrafIntent(
            actor=actor,
            source_ref=source_ref,
            reason=PRIEST_OF_THE_BLESSED_GRAF_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{PRIEST_OF_THE_BLESSED_GRAF_NAME}: create Spirit tokens per opponent with more lands",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError(
            "Priest of the Blessed Graf does not pause for a player choice"
        )


@dataclass(frozen=True, slots=True)
class PromiseOfBunreiChoiceHandler:
    operation: str = PROMISE_OF_BUNREI_OP
    handler_id: str = PROMISE_OF_BUNREI_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.dies_sacrifice_create_tokens"
    rule_references: tuple[str, ...] = ("603.1", "701.17", "111.1")
    capability_dependencies: tuple[str, ...] = (
        PROMISE_OF_BUNREI_CAPABILITY,
        "token.creation.fixed_definition",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_04_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "tokens")
    replay_fixture: str = "promise-of-bunrei"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_124",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_04_version") != 1:
            raise SemanticChoiceError("Promise of Bunrei effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Promise of Bunrei requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = PromiseOfBunreiIntent(
            actor=actor,
            source_ref=source_ref,
            reason=PROMISE_OF_BUNREI_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{PROMISE_OF_BUNREI_NAME}: sacrifice source and create four Spirit tokens",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError(
            "Promise of Bunrei does not pause for a player choice"
        )


P2_B4_04_CHOICE_HANDLERS = (
    PriestOfTheBlessedGrafChoiceHandler(),
    PromiseOfBunreiChoiceHandler(),
)
