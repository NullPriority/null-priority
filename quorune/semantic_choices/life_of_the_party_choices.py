"""Semantic choice handler for Life of the Party ETB trigger."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.life_of_the_party_runtime import (
    LIFE_OF_THE_PARTY_CAPABILITY,
    LIFE_OF_THE_PARTY_HANDLER_ID,
    LIFE_OF_THE_PARTY_NAME,
    LIFE_OF_THE_PARTY_OP,
    LifeOfThePartyEtbIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


@dataclass(frozen=True, slots=True)
class LifeOfThePartyEtbChoiceHandler:
    operation: str = LIFE_OF_THE_PARTY_OP
    handler_id: str = LIFE_OF_THE_PARTY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.nontoken_opponent_goaded_token_copies"
    rule_references: tuple[str, ...] = ("603.2", "603.4", "701.38", "707.2")
    capability_dependencies: tuple[str, ...] = (LIFE_OF_THE_PARTY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_source_is_token",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones.battlefield", "goaded_by")
    replay_fixture: str = "life-of-the-party-etb-goad-copies"
    test_modules: tuple[str, ...] = ("tests.test_life_of_the_party",)

    def _build_intent(self, effect: Mapping[str, Any], actor_fallback: Any = None) -> LifeOfThePartyEtbIntent:
        actor = effect.get("_actor") or actor_fallback
        source_ref = effect.get("_source_ref")
        stack_ref = effect.get("_stack_ref") or source_ref
        source_is_token = effect.get("_source_is_token")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Life of the Party ETB requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Life of the Party ETB requires a valid source_ref")
        if type(stack_ref) is not str or not stack_ref:
            raise SemanticChoiceError("Life of the Party ETB requires a valid stack_ref")
        if source_is_token is not None and type(source_is_token) is not bool:
            raise SemanticChoiceError("Life of the Party ETB _source_is_token must be bool or None")
        return LifeOfThePartyEtbIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            source_is_token=source_is_token,
            reason=LIFE_OF_THE_PARTY_NAME,
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("version") != 1:
            raise SemanticChoiceError("Life of the Party ETB effect version is invalid")
        intent = self._build_intent(effect, actor_fallback=getattr(context, "actor", None))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{LIFE_OF_THE_PARTY_NAME}: if not a token, each opponent creates "
                    "a token copy goaded for the rest of the game."
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(
            intents=(self._build_intent(continuation),),
            prepend_effects=(),
        )


LIFE_OF_THE_PARTY_CHOICE_HANDLERS = (LifeOfThePartyEtbChoiceHandler(),)

__all__ = [
    "LIFE_OF_THE_PARTY_CHOICE_HANDLERS",
    "LifeOfThePartyEtbChoiceHandler",
]
