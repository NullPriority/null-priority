"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-17`` (``p2-b2-02``).

1. Survivor's Med Kit
   - ``MedKitModeChoiceHandler`` (select one unchosen mode: stimpak, fancy_lads_snack_cakes, radaway)
   - ``MedKitRadAwayTargetChoiceHandler`` (select target player to lose all rad counters)
2. Three Dog, Galaxy News DJ
   - ``ThreeDogAttackChoiceHandler`` (optionally pay {2} and sacrifice an Aura attached to Three Dog)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_02_runtime import (
    MED_KIT_ACTIVATE_HANDLER_ID,
    MED_KIT_ACTIVATE_OP,
    MED_KIT_MODES,
    MED_KIT_MODE_LABELS,
    MED_KIT_NAME,
    MED_KIT_RADAWAY_TARGET_HANDLER_ID,
    MED_KIT_RADAWAY_TARGET_OP,
    MED_KIT_RUNTIME_DEPS,
    MedKitResolveIntent,
    THREE_DOG_ATTACK_HANDLER_ID,
    THREE_DOG_ATTACK_OP,
    THREE_DOG_NAME,
    THREE_DOG_RUNTIME_DEPS,
    ThreeDogPayAndQueueReflexiveIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class MedKitModeChoiceHandler:
    operation: str = MED_KIT_ACTIVATE_OP
    handler_id: str = MED_KIT_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602.2", "700.2j")
    capability_dependencies: tuple[str, ...] = MED_KIT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_02_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_unchosen_modes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MedKitResolveIntent", "prepend MedKitRadAwayTargetChoiceHandler")
    replay_fixture: str = "survivors-med-kit"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_17",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        unchosen = effect.get("_unchosen_modes")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(unchosen, (list, tuple))
        ):
            raise SemanticChoiceError("Survivor's Med Kit effect is malformed")
        legal = tuple(m for m in unchosen if isinstance(m, str) and m in MED_KIT_MODES)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"All modes of {MED_KIT_NAME} have already been chosen.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{MED_KIT_NAME}: Choose one mode that hasn't been chosen.",
                choice=ScalarChoice("mode", legal_values=legal),
                public_context=FrozenMap(
                    {
                        "unchosen_modes": list(legal),
                        "labels": {m: MED_KIT_MODE_LABELS[m] for m in legal},
                    }
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        unchosen = effect.get("_unchosen_modes")
        if type(player) is not str or player not in query.active_seats or not isinstance(unchosen, (list, tuple)):
            raise SemanticChoiceError("Survivor's Med Kit continuation is invalid")
        mode = response.get("mode")
        if type(mode) is not str or mode not in unchosen or mode not in MED_KIT_MODES:
            raise SemanticChoiceError(f"Mode {mode!r} is not an unchosen legal mode of {MED_KIT_NAME}")
        source_object_id = str(effect.get("_source_object_id") or "")
        source_logical_object_id = str(effect.get("_source_logical_object_id") or "")
        if mode == "radaway":
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": MED_KIT_RADAWAY_TARGET_OP,
                            "p2_b2_02_version": 1,
                            "player": player,
                            "_source_object_id": source_object_id,
                            "_source_logical_object_id": source_logical_object_id,
                        }
                    ),
                )
            )
        intent = MedKitResolveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            mode=mode,
            target_player=None,
            reason=MED_KIT_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class MedKitRadAwayTargetChoiceHandler:
    operation: str = MED_KIT_RADAWAY_TARGET_OP
    handler_id: str = MED_KIT_RADAWAY_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.6", "608.2b", "700.2j", "701.17a")
    capability_dependencies: tuple[str, ...] = MED_KIT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_02_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MedKitResolveIntent(mode=radaway)",)
    replay_fixture: str = "survivors-med-kit-radaway"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_17",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("RadAway target effect is malformed")
        legal_players = tuple(sorted(context.query.active_seats))
        if not legal_players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No active player to target with RadAway."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="RadAway: Choose target player to lose all rad counters.",
                choice=ScalarChoice("target_player", legal_values=legal_players),
            ),
            continuation_effect=FrozenMap(dict(effect)),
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
            raise SemanticChoiceError("RadAway continuation is invalid")
        target_player = response.get("target_player")
        if type(target_player) is not str or target_player not in query.active_seats:
            raise SemanticChoiceError(f"Player {target_player!r} is not a legal target player for RadAway")
        intent = MedKitResolveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            mode="radaway",
            target_player=target_player,
            reason=f"{MED_KIT_NAME} — RadAway",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ThreeDogAttackChoiceHandler:
    operation: str = THREE_DOG_ATTACK_OP
    handler_id: str = THREE_DOG_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("303.4g", "508.3c", "603.12", "701.17a", "707.2")
    capability_dependencies: tuple[str, ...] = THREE_DOG_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_02_version",
        "player",
        "_three_dog_object_id",
        "_three_dog_logical_object_id",
        "_aura_candidates",
        "_can_pay_two",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ThreeDogPayAndQueueReflexiveIntent",)
    replay_fixture: str = "three-dog-galaxy-news-dj"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_17",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        candidates = effect.get("_aura_candidates")
        can_pay = bool(effect.get("_can_pay_two"))
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Three Dog attack effect is malformed")
        if not candidates or not can_pay:
            reason = (
                "No Aura you control is attached to Three Dog."
                if not candidates
                else "Cannot pay {2} for Three Dog, Galaxy News DJ."
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=reason),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{THREE_DOG_NAME}: You may pay {{2}} and sacrifice an Aura attached to Three Dog. "
                    "When you do, create a token copy attached to each other attacking creature you control."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_aura_candidates")
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Three Dog attack continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one Aura attached to Three Dog")
        if not selected:
            return SemanticChoiceCompletion()
        aura_ref = selected[0]
        if type(aura_ref) is not str or aura_ref not in candidates:
            raise SemanticChoiceError(f"Aura {aura_ref!r} is not attached to Three Dog or cannot be sacrificed")
        expected_logical = str(candidates[aura_ref])
        intent = ThreeDogPayAndQueueReflexiveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            aura_ref=aura_ref,
            expected_aura_logical_id=expected_logical,
            three_dog_object_id=str(effect.get("_three_dog_object_id") or ""),
            three_dog_logical_object_id=str(effect.get("_three_dog_logical_object_id") or ""),
            reason=THREE_DOG_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_02_CHOICE_HANDLERS = (
    MedKitModeChoiceHandler(),
    MedKitRadAwayTargetChoiceHandler(),
    ThreeDogAttackChoiceHandler(),
)

__all__ = [
    "MedKitModeChoiceHandler",
    "MedKitRadAwayTargetChoiceHandler",
    "P2_B2_02_CHOICE_HANDLERS",
    "ThreeDogAttackChoiceHandler",
]
