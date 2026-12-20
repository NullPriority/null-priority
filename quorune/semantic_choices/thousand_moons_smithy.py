"""Semantic choice handler for Thousand Moons Smithy optional tap-5 transform."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.thousand_moons_smithy import (
    CAPABILITY_FRONT,
    REQUIRED_TAP_COUNT,
    TRANSFORM_HANDLER_ID,
    TRANSFORM_OPERATION,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_refs(query, seat: str, raw_candidates: tuple[str, ...]) -> tuple[str, ...]:
    live: list[str] = []
    seen: set[str] = set()
    for ref in raw_candidates:
        if type(ref) is not str or not ref or ref in seen:
            continue
        obj = query.object(ref, zones=("battlefield",))
        if obj is None or obj.controller != seat:
            continue
        if getattr(obj, "tapped", False):
            continue
        types = {str(t).lower() for t in obj.types}
        if "artifact" not in types and "creature" not in types:
            continue
        seen.add(ref)
        live.append(ref)
    return tuple(sorted(live))


@dataclass(frozen=True, slots=True)
class ThousandMoonsSmithyTransformChoiceHandler:
    operation: str = TRANSFORM_OPERATION
    handler_id: str = TRANSFORM_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "701.21", "701.27")
    capability_dependencies: tuple[str, ...] = (CAPABILITY_FRONT,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "source_ref", "_candidates")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("source_ref", "candidates", "required_count")
    mutation_path: tuple[str, ...] = ("tap", "transform")
    replay_fixture: str = "thousand-moons-smithy-tap-five-transform"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_lazav_smithy",)

    def prepare(self, effect, context):
        actor = effect.get("player") or context.actor
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Thousand Moons Smithy requires a resolved controller seat")
        source_ref = effect.get("source_ref")
        candidates = _eligible_refs(context.query, actor, tuple(effect.get("candidates") or ()))
        if len(candidates) < REQUIRED_TAP_COUNT:
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                auto_continue=AutoContinue("Fewer than five untapped artifacts and/or creatures are available."),
            )
        continuation = FrozenMap({
            "op": TRANSFORM_OPERATION,
            "schema_version": 1,
            "player": actor,
            "source_ref": source_ref,
            "_candidates": candidates,
        })
        request = SemanticChoiceRequest(
            prompt="You may tap five untapped artifacts and/or creatures you control to transform Thousand Moons Smithy.",
            choice=ScalarChoice(field_name="tap_refs", value_type="tuple", legal_values=("decline", *candidates)),
            public_context=FrozenMap({
                "source_ref": source_ref,
                "candidates": candidates,
                "required_count": REQUIRED_TAP_COUNT,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        eff = continuation.effect
        actor = eff["player"]
        candidates = set(eff["_candidates"])
        raw = response.get("tap_refs")
        if raw == "decline" or raw == () or raw == []:
            return SemanticChoiceCompletion(prepend_effects=())
        if not isinstance(raw, (list, tuple)):
            raise SemanticChoiceError("Thousand Moons Smithy requires 'decline' or five permanent refs")
        if len(raw) != REQUIRED_TAP_COUNT or len(set(raw)) != REQUIRED_TAP_COUNT:
            raise SemanticChoiceError(f"Must select exactly {REQUIRED_TAP_COUNT} distinct permanents to tap")
        for ref in raw:
            if type(ref) is not str or ref not in candidates:
                raise SemanticChoiceError(f"Selected permanent is not eligible: {ref!r}")
            obj = query.object(ref, zones=("battlefield",))
            if obj is None or obj.controller != actor or getattr(obj, "tapped", False):
                raise SemanticChoiceError(f"Selected permanent is no longer untapped under your control: {ref!r}")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": TRANSFORM_OPERATION,
                    "player": actor,
                    "source_ref": eff["source_ref"],
                    "tap_refs": tuple(raw),
                }),
            )
        )
