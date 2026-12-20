"""Stage B semantic choice handlers for P2 ``p2-sb-37`` (bundle ``p2-b2-21``).

1. ``NyssaSacrificeArtifactsChoiceHandler`` — choose any number (0..N) of controlled
   artifacts to sacrifice for Nyssa of Traken's Sonic Booster attack trigger (CR 701.17).
2. ``NyssaReflexiveTargetChoiceHandler`` — when 1 or more artifacts were sacrificed,
   choose up to that many target creatures (0..k, Scryfall ruling 2333) for Nyssa's
   CR 603.12 reflexive triggered ability before placing it onto the stack.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_21_runtime import (
    NYSSA_CHOOSE_TARGETS_HANDLER_ID,
    NYSSA_CHOOSE_TARGETS_OP,
    NYSSA_RUNTIME_DEPS,
    NYSSA_SACRIFICED_COUNT_CONTEXT,
    NYSSA_SACRIFICE_HANDLER_ID,
    NYSSA_SACRIFICE_OP,
    NyssaEnqueueReflexiveIntent,
    NyssaSacrificeArtifactsIntent,
)
from .model import (
    AutoContinue,
    ReferenceSetChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _logical_pairs_from_map(raw_map: Any, chosen: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw_map, Mapping):
        return ()
    pairs: list[tuple[str, str]] = []
    for ref in chosen:
        if ref in raw_map:
            pairs.append((ref, str(raw_map[ref])))
    pairs.sort()
    return tuple(pairs)


@dataclass(frozen=True, slots=True)
class NyssaSacrificeArtifactsChoiceHandler:
    operation: str = NYSSA_SACRIFICE_OP
    handler_id: str = NYSSA_SACRIFICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "603.12", "701.17a")
    capability_dependencies: tuple[str, ...] = NYSSA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_21_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_legal_artifacts",
        "_artifact_logical_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("execute_nyssa_sacrifice_artifacts_intent",)
    replay_fixture: str = "nyssa_of_traken"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_37",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Nyssa artifact sacrifice effect is malformed")
        legal = tuple(str(r) for r in (effect.get("_legal_artifacts") or ()))
        logical_map = dict(effect.get("_artifact_logical_ids") or {})
        continuation = FrozenMap({
            **dict(effect),
            "_legal_artifacts": legal,
            "_artifact_logical_ids": FrozenMap(logical_map),
        })
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(reason="No controlled artifacts to sacrifice."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Sacrifice any number of artifacts you control.",
                choice=ReferenceSetChoice(
                    "artifacts",
                    legal,
                    minimum=0,
                    maximum=len(legal),
                    distinct=True,
                ),
                public_context=FrozenMap({"source": "Nyssa of Traken", "max_artifacts": len(legal)}),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Nyssa artifact sacrifice continuation is malformed")
        legal = tuple(str(r) for r in (effect.get("_legal_artifacts") or ()))
        legal_set = set(legal)
        raw = response.get("artifacts", ()) if response else ()
        if not isinstance(raw, (list, tuple)):
            raise SemanticChoiceError("Nyssa artifact sacrifice selection must be a list of refs")
        chosen = tuple(str(r) for r in raw)
        if len(set(chosen)) != len(chosen) or any(r not in legal_set for r in chosen):
            raise SemanticChoiceError("Selected artifacts must be distinct controlled artifacts")
        intent = NyssaSacrificeArtifactsIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            artifact_refs=chosen,
            expected_logical_ids=_logical_pairs_from_map(effect.get("_artifact_logical_ids"), chosen),
            reason="Nyssa of Traken Sonic Booster",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class NyssaReflexiveTargetChoiceHandler:
    operation: str = NYSSA_CHOOSE_TARGETS_OP
    handler_id: str = NYSSA_CHOOSE_TARGETS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.1d", "603.12", "608.2b", "701.26a")
    capability_dependencies: tuple[str, ...] = NYSSA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_21_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        NYSSA_SACRIFICED_COUNT_CONTEXT,
        "_legal_targets",
        "_target_logical_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("execute_nyssa_enqueue_reflexive_intent",)
    replay_fixture: str = "nyssa_of_traken"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_37",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Nyssa reflexive target effect is malformed")
        count = int(effect.get(NYSSA_SACRIFICED_COUNT_CONTEXT, 0))
        if count <= 0:
            continuation = FrozenMap({
                **dict(effect),
                "_legal_targets": (),
                "_target_logical_ids": FrozenMap({}),
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(reason="No artifacts sacrificed; reflexive ability does not trigger."),
            )
        legal = tuple(str(r) for r in (effect.get("_legal_targets") or ()))
        logical_map = dict(effect.get("_target_logical_ids") or {})
        continuation = FrozenMap({
            **dict(effect),
            "_legal_targets": legal,
            "_target_logical_ids": FrozenMap(logical_map),
        })
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="No legal creature targets; reflexive trigger draws without targets.",
                ),
            )
        max_targets = min(count, len(legal))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose up to {max_targets} target creature(s) to tap (you still draw {count} card(s)).",
                choice=ReferenceSetChoice(
                    "targets",
                    legal,
                    minimum=0,
                    maximum=max_targets,
                    distinct=True,
                ),
                public_context=FrozenMap({
                    "source": "Nyssa of Traken",
                    "sacrificed_count": count,
                    "max_targets": max_targets,
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Nyssa reflexive target continuation is malformed")
        count = int(effect.get(NYSSA_SACRIFICED_COUNT_CONTEXT, 0))
        if count <= 0:
            return SemanticChoiceCompletion(intents=())
        legal = tuple(str(r) for r in (effect.get("_legal_targets") or ()))
        legal_set = set(legal)
        raw = response.get("targets", ()) if response else ()
        if not isinstance(raw, (list, tuple)):
            raise SemanticChoiceError("Nyssa reflexive target selection must be a list of refs")
        chosen = tuple(str(r) for r in raw)
        if len(set(chosen)) != len(chosen) or any(r not in legal_set for r in chosen):
            raise SemanticChoiceError("Selected targets must be distinct legal creatures")
        if len(chosen) > count:
            raise SemanticChoiceError("Cannot choose more targets than artifacts sacrificed")
        intent = NyssaEnqueueReflexiveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            sacrificed_count=count,
            target_refs=chosen,
            target_logical_ids=_logical_pairs_from_map(effect.get("_target_logical_ids"), chosen),
            reason="Nyssa of Traken Sonic Booster",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_21_CHOICE_HANDLERS: tuple[Any, ...] = (
    NyssaSacrificeArtifactsChoiceHandler(),
    NyssaReflexiveTargetChoiceHandler(),
)

__all__ = [
    "NyssaReflexiveTargetChoiceHandler",
    "NyssaSacrificeArtifactsChoiceHandler",
    "P2_B2_21_CHOICE_HANDLERS",
]
