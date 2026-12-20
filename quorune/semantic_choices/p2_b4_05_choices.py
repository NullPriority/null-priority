"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-125``
(``p2-b4-05``).

1. ``SinisterWaltzChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   choose three distinct target creature cards in their graveyard and emits
   ``SinisterWaltzIntent``.
2. ``SuddenSalvationChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to choose up to three distinct target permanent cards in graveyards put
   there from the battlefield this turn and emits ``SuddenSalvationIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_05_runtime import (
    SINISTER_WALTZ_CAPABILITY,
    SINISTER_WALTZ_HANDLER_ID,
    SINISTER_WALTZ_NAME,
    SINISTER_WALTZ_OP,
    SUDDEN_SALVATION_CAPABILITY,
    SUDDEN_SALVATION_HANDLER_ID,
    SUDDEN_SALVATION_NAME,
    SUDDEN_SALVATION_OP,
    SinisterWaltzIntent,
    SuddenSalvationIntent,
    sinister_waltz_legal_refs,
    sudden_salvation_legal_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _normalize_target_refs(raw: Any, *, field_name: str, minimum: int, maximum: int) -> tuple[str, ...]:
    if raw is None:
        refs: tuple[str, ...] = ()
    elif isinstance(raw, str):
        refs = (raw,) if raw else ()
    elif isinstance(raw, (list, tuple)):
        if any(type(r) is not str or not r for r in raw):
            raise SemanticChoiceError(f"{field_name} entries must be nonempty strings")
        refs = tuple(raw)
    else:
        raise SemanticChoiceError(f"{field_name} must be a sequence of object refs")

    if len(set(refs)) != len(refs):
        raise SemanticChoiceError(f"{field_name} targets must be distinct")
    if len(refs) < minimum or len(refs) > maximum:
        raise SemanticChoiceError(
            f"{field_name} requires between {minimum} and {maximum} targets, got {len(refs)}"
        )
    return refs


# ---------------------------------------------------------------------------
# 1. Sinister Waltz
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SinisterWaltzChoiceHandler:
    operation: str = SINISTER_WALTZ_OP
    handler_id: str = SINISTER_WALTZ_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.graveyard_random_reanimate_bottom"
    rule_references: tuple[str, ...] = ("115.1a", "608.2b", "701.17")
    capability_dependencies: tuple[str, ...] = (SINISTER_WALTZ_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_05_version",
        "_actor",
        "_source_ref",
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_targets")
    mutation_path: tuple[str, ...] = ("zone",)
    replay_fixture: str = "sinister-waltz"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_125",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_05_version") != 1:
            raise SemanticChoiceError("Sinister Waltz effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sinister Waltz requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Sinister Waltz requires a valid source_ref")

        legal_targets = sinister_waltz_legal_refs(context, actor)
        if len(legal_targets) < 3:
            # Cannot legally choose three targets; no-op auto-continue.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="sinister_waltz_insufficient_targets"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_targets": legal_targets,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SINISTER_WALTZ_NAME}: Choose three target creature cards in your "
                    "graveyard."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=legal_targets,
                    zones=("graveyard",),
                    visibility="public",
                    minimum=3,
                    maximum=3,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SINISTER_WALTZ_NAME,
                        "source_ref": source_ref,
                        "legal_targets": legal_targets,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if "target_refs" not in response:
            raise SemanticChoiceError("Sinister Waltz requires 'target_refs'")
        refs = _normalize_target_refs(
            response["target_refs"],
            field_name="target_refs",
            minimum=3,
            maximum=3,
        )
        legal = tuple(continuation.get("_legal_targets", ()))
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Target {ref!r} is not legal for {SINISTER_WALTZ_NAME}"
                )

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        intent = SinisterWaltzIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Sudden Salvation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SuddenSalvationChoiceHandler:
    operation: str = SUDDEN_SALVATION_OP
    handler_id: str = SUDDEN_SALVATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.graveyard_return_tapped_draw_per_opponent"
    rule_references: tuple[str, ...] = ("115.1a", "121.1", "400.7", "608.2b")
    capability_dependencies: tuple[str, ...] = (SUDDEN_SALVATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_05_version",
        "_actor",
        "_source_ref",
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_targets")
    mutation_path: tuple[str, ...] = ("zone", "draw")
    replay_fixture: str = "sudden-salvation"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_125",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_05_version") != 1:
            raise SemanticChoiceError("Sudden Salvation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sudden Salvation requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Sudden Salvation requires a valid source_ref")

        legal_targets = sudden_salvation_legal_refs(context)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="sudden_salvation_no_legal_targets"),
            )

        max_targets = min(3, len(legal_targets))
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_targets": legal_targets,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SUDDEN_SALVATION_NAME}: Choose up to three target permanent cards in "
                    "graveyards that were put there from the battlefield this turn."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=legal_targets,
                    zones=("graveyard",),
                    visibility="public",
                    minimum=0,
                    maximum=max_targets,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SUDDEN_SALVATION_NAME,
                        "source_ref": source_ref,
                        "legal_targets": legal_targets,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raw = response.get("target_refs", ())
        legal = tuple(continuation.get("_legal_targets", ()))
        max_targets = min(3, len(legal))
        refs = _normalize_target_refs(
            raw,
            field_name="target_refs",
            minimum=0,
            maximum=max_targets,
        )
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Target {ref!r} is not legal for {SUDDEN_SALVATION_NAME}"
                )

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        intent = SuddenSalvationIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_05_CHOICE_HANDLERS = (
    SinisterWaltzChoiceHandler(),
    SuddenSalvationChoiceHandler(),
)
