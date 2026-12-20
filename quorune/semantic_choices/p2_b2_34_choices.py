"""Stage B semantic choice handler for Exterminate! replicate retargeting (``p2-b2-34``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_34_runtime import (
    EXTERMINATE_REPLICATE_OP,
    EXTERMINATE_RETARGET_CHOICE_HANDLER_ID,
    EXTERMINATE_RUNTIME_DEPS,
    ExterminateReplicateCopiesIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _legal_creature_refs(query: Any, actor: str) -> tuple[str, ...]:
    refs: list[str] = []
    for row in query.objects(zones=("battlefield",)):
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords:
            continue
        if "hexproof" in keywords and getattr(row, "controller", None) != actor:
            continue
        refs.append(row.ref)
    refs.sort()
    return tuple(refs)


@dataclass(frozen=True, slots=True)
class ExterminateReplicateRetargetChoiceHandler:
    operation: str = EXTERMINATE_REPLICATE_OP
    handler_id: str = EXTERMINATE_RETARGET_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.7d", "702.56a", "702.56b", "707.10")
    capability_dependencies: tuple[str, ...] = EXTERMINATE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_34_version",
        "player",
        "copy_count",
        "original_targets",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ExterminateReplicateCopiesIntent",)
    replay_fixture: str = "exterminate-replicate-retarget"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_49",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        copy_count = effect.get("copy_count")
        original_targets = tuple(str(t) for t in (effect.get("original_targets") or ()))
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or type(copy_count) is not int
            or copy_count < 1
        ):
            raise SemanticChoiceError("Exterminate! replicate retarget effect is malformed")

        legal_refs = _legal_creature_refs(context.query, actor)
        if not legal_refs and not original_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal creature targets available for copies."),
            )

        candidates = tuple(dict.fromkeys([*legal_refs, *original_targets]))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose new target creature(s) for up to {copy_count} Exterminate! copy(ies) "
                    "(leave empty to keep original target)."
                ),
                choice=ObjectChoice(
                    "targets",
                    candidates,
                    ("battlefield",),
                    minimum=0,
                    maximum=copy_count,
                    optional=True,
                ),
                public_context=FrozenMap({
                    "copy_count": copy_count,
                    "original_targets": original_targets,
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "player": actor,
                "copy_count": copy_count,
                "original_targets": original_targets,
                "_legal_refs": legal_refs,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("player")
        copy_count = effect.get("copy_count")
        original_targets = tuple(effect.get("original_targets") or ())
        legal_refs = set(effect.get("_legal_refs") or ())
        if (
            type(actor) is not str
            or not actor
            or type(copy_count) is not int
            or copy_count < 1
        ):
            raise SemanticChoiceError("Exterminate! replicate retarget continuation is invalid")

        default_target = original_targets[0] if original_targets else None
        raw_selected = response.get("targets", ())
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("Exterminate! replicate targets response must be a sequence")
        if len(raw_selected) > copy_count:
            raise SemanticChoiceError(f"Choose at most {copy_count} target(s) for Exterminate! copies")

        chosen: list[str] = []
        allowed = legal_refs | set(original_targets)
        for ref in raw_selected:
            if type(ref) is not str or ref not in allowed:
                raise SemanticChoiceError(f"Target {ref!r} is not a legal Exterminate! copy target")
            chosen.append(ref)

        while len(chosen) < copy_count:
            if default_target is None:
                raise SemanticChoiceError("Missing target for Exterminate! replicate copy")
            chosen.append(default_target)

        return SemanticChoiceCompletion(
            intents=(
                ExterminateReplicateCopiesIntent(
                    actor=actor,
                    stack_ref=continuation.stack_ref,
                    copy_count=copy_count,
                    chosen_targets=tuple(chosen),
                    reason="replicate_copy",
                ),
            )
        )


P2_B2_34_CHOICE_HANDLERS: tuple[Any, ...] = (
    ExterminateReplicateRetargetChoiceHandler(),
)

__all__ = [
    "ExterminateReplicateRetargetChoiceHandler",
    "P2_B2_34_CHOICE_HANDLERS",
]
