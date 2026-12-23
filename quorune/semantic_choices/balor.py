"""Semantic choice handler for Balor mode 2 (target opponent sacrifices a nontoken artifact)."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.balor import MODE_2_CAPABILITY, MODE_2_HANDLER_ID, MODE_2_OPERATION
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .model import automatic_preparation


def _nontoken_artifact_refs(query, seat: str) -> tuple[str, ...]:
    refs: list[str] = []
    for obj in query.objects(zones=("battlefield",), controller=seat):
        if getattr(obj, "token", False) or getattr(obj, "is_token", False):
            continue
        if "artifact" in {str(t).lower() for t in obj.types}:
            refs.append(obj.ref)
    return tuple(sorted(refs))


@dataclass(frozen=True, slots=True)
class BalorArtifactSacrificeChoiceHandler:
    operation: str = MODE_2_OPERATION
    handler_id: str = MODE_2_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2c", "701.17a", "111.6")
    capability_dependencies: tuple[str, ...] = (MODE_2_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "stage", "_candidates")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("candidates",)
    mutation_path: tuple[str, ...] = ("sacrifice",)
    replay_fixture: str = "balor-nontoken-artifact-sacrifice"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_multi_a",)

    def prepare(self, effect, context):
        opponent = effect.get("player")
        if type(opponent) is not str or not opponent:
            raise SemanticChoiceError("Balor mode 2 requires a resolved opponent seat")
        candidates = _nontoken_artifact_refs(context.query, opponent)
        if not candidates:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="Target opponent controls no nontoken artifacts.",
            )
        continuation = FrozenMap({
            "op": MODE_2_OPERATION,
            "schema_version": 1,
            "player": opponent,
            "stage": "choose",
            "_candidates": candidates,
        })
        request = SemanticChoiceRequest(
            prompt="Sacrifice a nontoken artifact of your choice.",
            choice=ScalarChoice(field_name="artifact", value_type="str", legal_values=candidates),
            public_context=FrozenMap({"candidates": candidates}),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        eff = continuation.effect
        opponent = eff["player"]
        candidates = tuple(eff["_candidates"])
        chosen = response.get("artifact")
        if type(chosen) is not str or chosen not in set(candidates):
            raise SemanticChoiceError("Must choose a nontoken artifact you control")
        obj = query.object(chosen, zones=("battlefield",))
        if (
            obj is None
            or obj.controller != opponent
            or getattr(obj, "token", False)
            or getattr(obj, "is_token", False)
            or "artifact" not in {str(t).lower() for t in obj.types}
        ):
            raise SemanticChoiceError("Chosen card is no longer a nontoken artifact you control")
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap({"op": "sacrifice", "player": opponent, "card": chosen}),)
        )
