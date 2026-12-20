"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-98``
(``p2-b3-38``).

1. ``TriarchStalkerRelayChoiceHandler`` — Resolves Triarch Stalker's
   ``Targeting Relay`` triggered ability: if multiple active opponents exist,
   prompts the controller via ``ScalarChoice`` to choose an opponent. If only
   one active opponent exists (or none), auto-continues with that opponent
   (or ``None``). Records the choice via ``TriarchStalkerRelayIntent``.

2. ``AshlingThePilgrimChoiceHandler`` — Auto-continues Ashling the Pilgrim's
   ``{1}{R}`` activated ability by emitting ``AshlingThePilgrimIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_38_runtime import (
    ASHLING_THE_PILGRIM_CAPABILITY,
    ASHLING_THE_PILGRIM_HANDLER_ID,
    ASHLING_THE_PILGRIM_NAME,
    ASHLING_THE_PILGRIM_OP,
    AshlingThePilgrimIntent,
    TRIARCH_STALKER_NAME,
    TRIARCH_STALKER_RELAY_CAPABILITY,
    TRIARCH_STALKER_RELAY_HANDLER_ID,
    TRIARCH_STALKER_RELAY_OP,
    TriarchStalkerRelayIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class TriarchStalkerRelayChoiceHandler:
    operation: str = TRIARCH_STALKER_RELAY_OP
    handler_id: str = TRIARCH_STALKER_RELAY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.choose_opponent_mark"
    rule_references: tuple[str, ...] = ("507.1", "603.2", "702.111")
    capability_dependencies: tuple[str, ...] = (TRIARCH_STALKER_RELAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_38_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
        "_opponent_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "opponent_candidates")
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "triarch-stalker-relay"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_98",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_38_version") != 1:
            raise SemanticChoiceError("Triarch Stalker Targeting Relay effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Triarch Stalker Targeting Relay requires a valid actor")

        raw_candidates = effect.get("_opponent_candidates")
        if raw_candidates is None:
            candidates: tuple[str, ...] = ()
        else:
            candidates = tuple(str(p) for p in raw_candidates if isinstance(p, str) and p and p != actor)

        source_object_id = effect.get("_source_object_id")
        source_logical_id = effect.get("_source_logical_object_id")

        if len(candidates) <= 1:
            chosen = candidates[0] if candidates else None
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    TriarchStalkerRelayIntent(
                        actor=actor,
                        source_object_id=source_object_id,
                        source_logical_object_id=source_logical_id,
                        chosen_opponent=chosen,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=(
                        f"{TRIARCH_STALKER_NAME} — Targeting Relay: "
                        + (f"only opponent is {chosen}." if chosen else "no active opponent.")
                    ),
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_object_id": source_object_id,
                "_source_logical_object_id": source_logical_id,
                "_opponent_candidates": candidates,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{TRIARCH_STALKER_NAME} — Targeting Relay: choose an opponent.",
                choice=ScalarChoice(
                    field_name="opponent",
                    legal_values=candidates,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": TRIARCH_STALKER_NAME,
                        "opponent_candidates": candidates,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any = None,
    ) -> SemanticChoiceCompletion:
        effect = getattr(continuation, "effect", continuation)
        actor = effect.get("_actor")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Triarch Stalker Targeting Relay continuation requires a valid actor")
        candidates = tuple(effect.get("_opponent_candidates") or ())
        if isinstance(response, Mapping):
            chosen = response.get("opponent")
        else:
            chosen = response
        if not isinstance(chosen, str) or chosen not in candidates:
            raise SemanticChoiceError(f"Invalid opponent choice {chosen!r} for Triarch Stalker Targeting Relay")
        return SemanticChoiceCompletion(
            intents=(
                TriarchStalkerRelayIntent(
                    actor=actor,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    chosen_opponent=chosen,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class AshlingThePilgrimChoiceHandler:
    operation: str = ASHLING_THE_PILGRIM_OP
    handler_id: str = ASHLING_THE_PILGRIM_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.counter_and_third_resolution_sweep"
    rule_references: tuple[str, ...] = ("120.3", "122.1", "602.2")
    capability_dependencies: tuple[str, ...] = (ASHLING_THE_PILGRIM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_38_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("counters", "marked_damage", "life", "annotations")
    replay_fixture: str = "ashling-the-pilgrim"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_98",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_38_version") != 1:
            raise SemanticChoiceError("Ashling the Pilgrim effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Ashling the Pilgrim requires a valid actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                AshlingThePilgrimIntent(
                    actor=actor,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{ASHLING_THE_PILGRIM_NAME}: add +1/+1 counter and check third resolution this turn.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Ashling the Pilgrim does not expect a manual choice")


P2_B3_38_CHOICE_HANDLERS: tuple[Any, ...] = (
    TriarchStalkerRelayChoiceHandler(),
    AshlingThePilgrimChoiceHandler(),
)

__all__ = [
    "AshlingThePilgrimChoiceHandler",
    "P2_B3_38_CHOICE_HANDLERS",
    "TriarchStalkerRelayChoiceHandler",
]
