"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-114``
(``p2-b3-54``).

1. ``GoblinArchaeologistChoiceHandler`` — If ``_target_ref`` is already bound,
   auto-continues with ``GoblinArchaeologistIntent``. Otherwise queries legal
   artifacts on the battlefield and prompts via ``ObjectChoice``. If no legal
   artifacts exist, auto-continues with an empty target so resolution fizzles
   without flipping a coin (CR 608.2b).
2. ``GoblinKaboomistUpkeepChoiceHandler`` — Auto-continues to emit
   ``GoblinKaboomistUpkeepIntent`` creating a colorless Land Mine artifact
   token and flipping a coin; on loss, Goblin Kaboomist deals 2 damage to
   itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_54_runtime import (
    GOBLIN_ARCHAEOLOGIST_CAPABILITY,
    GOBLIN_ARCHAEOLOGIST_HANDLER_ID,
    GOBLIN_ARCHAEOLOGIST_NAME,
    GOBLIN_ARCHAEOLOGIST_OP,
    GOBLIN_KABOOMIST_CAPABILITY,
    GOBLIN_KABOOMIST_HANDLER_ID,
    GOBLIN_KABOOMIST_NAME,
    GOBLIN_KABOOMIST_OP,
    GoblinArchaeologistIntent,
    GoblinKaboomistUpkeepIntent,
    legal_artifact_target_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Goblin Archaeologist — activated coin-flip ability
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GoblinArchaeologistChoiceHandler:
    operation: str = GOBLIN_ARCHAEOLOGIST_OP
    handler_id: str = GOBLIN_ARCHAEOLOGIST_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.coin_flip_destroy_artifact_or_sacrifice"
    rule_references: tuple[str, ...] = ("602.1", "608.2b", "701.7", "701.17", "705.1")
    capability_dependencies: tuple[str, ...] = (GOBLIN_ARCHAEOLOGIST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_54_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_targets")
    mutation_path: tuple[str, ...] = ("zones", "tapped")
    replay_fixture: str = "goblin-archaeologist"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_114",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_54_version") != 1:
            raise SemanticChoiceError("Goblin Archaeologist effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Goblin Archaeologist requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Goblin Archaeologist requires a valid source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")

        prebound_target = effect.get("_target_ref")
        if isinstance(prebound_target, str) and prebound_target:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GoblinArchaeologistIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=prebound_target,
                        stack_ref=stack_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason="goblin_archaeologist_target_bound"),
            )

        host = getattr(context, "query", None) or getattr(context, "host", None) or context
        legal_refs = legal_artifact_target_refs(host)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GoblinArchaeologistIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref="",
                        stack_ref=stack_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason="goblin_archaeologist_no_legal_artifact"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GOBLIN_ARCHAEOLOGIST_NAME}: Choose target artifact to "
                    "destroy if you win the coin flip."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="actor_private",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GOBLIN_ARCHAEOLOGIST_NAME,
                        "source_ref": source_ref,
                        "legal_targets": legal_refs,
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
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Goblin Archaeologist choice response must be a mapping")
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Goblin Archaeologist continuation missing actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Goblin Archaeologist continuation missing source_ref")

        chosen = response.get("target_ref")
        if isinstance(chosen, (list, tuple)):
            if len(chosen) != 1:
                raise SemanticChoiceError("Goblin Archaeologist requires exactly one target artifact")
            chosen = chosen[0]
        if type(chosen) is not str or not chosen:
            raise SemanticChoiceError("Goblin Archaeologist requires a target artifact ref")

        legal_refs = legal_artifact_target_refs(query)
        if legal_refs and chosen not in legal_refs:
            raise SemanticChoiceError(
                f"Target {chosen!r} is not a legal artifact on the battlefield"
            )

        return SemanticChoiceCompletion(
            intents=(
                GoblinArchaeologistIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=chosen,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Goblin Kaboomist — upkeep trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GoblinKaboomistUpkeepChoiceHandler:
    operation: str = GOBLIN_KABOOMIST_OP
    handler_id: str = GOBLIN_KABOOMIST_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_land_mine_coin_flip"
    rule_references: tuple[str, ...] = ("111.1", "120.1", "603.2", "705.1")
    capability_dependencies: tuple[str, ...] = (GOBLIN_KABOOMIST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_54_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "marked_damage")
    replay_fixture: str = "goblin-kaboomist-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_114",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_54_version") != 1:
            raise SemanticChoiceError("Goblin Kaboomist upkeep effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Goblin Kaboomist upkeep requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Goblin Kaboomist upkeep requires a valid source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                GoblinKaboomistUpkeepIntent(
                    actor=actor,
                    source_ref=source_ref,
                    stack_ref=stack_ref,
                ),
            ),
            auto_continue=AutoContinue(reason="goblin_kaboomist_upkeep"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Goblin Kaboomist upkeep does not prompt for a choice")


P2_B3_54_CHOICE_HANDLERS: tuple[Any, ...] = (
    GoblinArchaeologistChoiceHandler(),
    GoblinKaboomistUpkeepChoiceHandler(),
)
