"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-186``
(``p2-b5-06``).

1. ``CommonGoalChoiceHandler`` — Prompts controller to choose 1 or 2 target
   creatures they control, then chains to ``CommonGoalTargetChoiceHandler``.
2. ``CommonGoalTargetChoiceHandler`` — Prompts controller to choose target
   creature an opponent controls; emits ``CommonGoalIntent``.
3. ``DathonModeChoiceHandler`` — Prompts controller via ``ScalarChoice`` to
   choose Temba, His Arms Wide or Shaka, When the Walls Fell.
4. ``DathonTembaChoiceHandler`` — Prompts controller to choose target creature
   to get +3/+3 and gain trample until end of turn.
5. ``DathonShakaChoiceHandler`` — Prompts each living opponent (in APNAP
   order) to sacrifice a nontoken artifact or enchantment of their choice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_06_runtime import (
    COMMON_GOAL_CAPABILITY,
    COMMON_GOAL_HANDLER_ID,
    COMMON_GOAL_NAME,
    COMMON_GOAL_OP,
    COMMON_GOAL_TARGET_HANDLER_ID,
    COMMON_GOAL_TARGET_OP,
    DATHON_CAPABILITY,
    DATHON_HANDLER_ID,
    DATHON_MODE_SHAKA,
    DATHON_MODE_TEMBA,
    DATHON_MODES,
    DATHON_NAME,
    DATHON_OP,
    DATHON_SHAKA_HANDLER_ID,
    DATHON_SHAKA_OP,
    DATHON_TEMBA_HANDLER_ID,
    DATHON_TEMBA_OP,
    CommonGoalIntent,
    DathonShakaIntent,
    DathonTembaIntent,
    _current_turn_sequence,
    _opponents_in_apnap_order,
    legal_all_creatures,
    legal_controlled_creatures,
    legal_nontoken_artifacts_or_enchantments,
    legal_opponent_creatures,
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


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for item in response:
            s = str(item) if item is not None else ""
            if s and s not in out:
                out.append(s)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "source_refs",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("mode", "value", "choice", "selected"):
            if key in response and isinstance(response[key], str):
                return response[key]
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Common Goal — step 1: choose 1 or 2 creatures you control
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CommonGoalChoiceHandler:
    operation: str = COMMON_GOAL_OP
    handler_id: str = COMMON_GOAL_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.bite.multi_source"
    rule_references: tuple[str, ...] = ("120.3", "120.8", "608.2b")
    capability_dependencies: tuple[str, ...] = (COMMON_GOAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "source_refs",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "common_goal_choose_sources"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_own = legal_controlled_creatures(context, actor)
        legal_opp = legal_opponent_creatures(context, actor)

        if "source_refs" in effect and "target_ref" in effect:
            source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
            target_ref = _extract_optional_ref(effect.get("target_ref"), "target_ref")
            if source_refs and (len(source_refs) > 2 or any(r not in legal_own for r in source_refs)):
                raise SemanticChoiceError(
                    f"Illegal source creatures for {COMMON_GOAL_NAME}: {source_refs}"
                )
            if target_ref is not None and target_ref not in legal_opp:
                raise SemanticChoiceError(
                    f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
                )
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=source_refs,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": source_refs,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        if not legal_own or not legal_opp:
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=(),
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": (),
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        if "source_refs" in effect:
            source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
            if not source_refs or len(source_refs) > 2 or any(r not in legal_own for r in source_refs):
                raise SemanticChoiceError(
                    f"Illegal source creatures for {COMMON_GOAL_NAME}: {source_refs}"
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="proceed_to_opponent_target",
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": COMMON_GOAL_TARGET_OP,
                                "p2_b5_06_version": 1,
                                "_actor": actor,
                                "_source_ref": source_ref,
                                "source_refs": source_refs,
                            }
                        ),
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one or two target creatures you control for {COMMON_GOAL_NAME}.",
            choice=ObjectChoice(
                field_name="source_refs",
                legal_refs=legal_own,
                zones=("battlefield",),
                minimum=1,
                maximum=min(2, len(legal_own)),
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMMON_GOAL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_own,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": COMMON_GOAL_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_own = legal_controlled_creatures(context, actor)
        chosen = _extract_refs(response, "source_refs")
        if not chosen or len(chosen) > 2 or any(r not in legal_own for r in chosen):
            raise SemanticChoiceError(
                f"Illegal source creatures for {COMMON_GOAL_NAME}: {chosen}"
            )
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
            legal_opp = legal_opponent_creatures(context, actor)
            if target_ref not in legal_opp:
                raise SemanticChoiceError(
                    f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
                )
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=chosen,
                target_ref=target_ref,
                turn_sequence=_current_turn_sequence(context),
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": COMMON_GOAL_TARGET_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": chosen,
                    }
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Common Goal — step 2: choose target creature an opponent controls
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CommonGoalTargetChoiceHandler:
    operation: str = COMMON_GOAL_TARGET_OP
    handler_id: str = COMMON_GOAL_TARGET_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.bite.multi_source.target"
    rule_references: tuple[str, ...] = ("120.3", "120.8", "608.2b")
    capability_dependencies: tuple[str, ...] = (COMMON_GOAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "source_refs",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "source_refs",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "common_goal_choose_target"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME} (target)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
        turn_seq = _current_turn_sequence(context)
        legal_opp = legal_opponent_creatures(context, actor)

        if "target_ref" in effect:
            target_ref = _extract_optional_ref(effect.get("target_ref"), "target_ref")
            if target_ref is not None and target_ref not in legal_opp:
                raise SemanticChoiceError(
                    f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
                )
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=source_refs,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_TARGET_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": source_refs,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_opponent_target",
                    prepend_effects=(),
                ),
            )

        if not legal_opp:
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=source_refs,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_TARGET_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": source_refs,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature an opponent controls for {COMMON_GOAL_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_opp,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMMON_GOAL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "source_refs": source_refs,
                    "legal_refs": legal_opp,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": COMMON_GOAL_TARGET_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "source_refs": source_refs,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME} (target)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
        legal_opp = legal_opponent_creatures(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal_opp:
            raise SemanticChoiceError(
                f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
            )
        intent = CommonGoalIntent(
            actor=actor,
            source_ref=source_ref,
            source_refs=source_refs,
            target_ref=target_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Dathon and Picard at El-Adrel — modal choice
# ---------------------------------------------------------------------------

def _mode_followup_effects(
    mode: str,
    actor: str,
    source_ref: str,
    context: Any,
    *,
    target_ref: str | None = None,
) -> tuple[FrozenMap, ...]:
    if mode == DATHON_MODE_TEMBA:
        payload: dict[str, Any] = {
            "op": DATHON_TEMBA_OP,
            "p2_b5_06_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if target_ref is not None:
            payload["target_ref"] = target_ref
        return (FrozenMap(payload),)
    if mode == DATHON_MODE_SHAKA:
        opponents = _opponents_in_apnap_order(context, actor)
        return tuple(
            FrozenMap(
                {
                    "op": DATHON_SHAKA_OP,
                    "p2_b5_06_version": 1,
                    "_actor": opp,
                    "_controller": actor,
                    "_source_ref": source_ref,
                }
            )
            for opp in opponents
        )
    raise SemanticChoiceError(f"Unsupported mode for {DATHON_NAME}: {mode}")


@dataclass(frozen=True, slots=True)
class DathonModeChoiceHandler:
    operation: str = DATHON_OP
    handler_id: str = DATHON_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal.choose_one"
    rule_references: tuple[str, ...] = ("101.4", "608.2", "700.2")
    capability_dependencies: tuple[str, ...] = (DATHON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "mode",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "modes",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "dathon_choose_mode"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        if "mode" in effect and effect.get("mode"):
            mode = str(effect["mode"])
            if mode not in DATHON_MODES:
                raise SemanticChoiceError(f"Illegal mode for {DATHON_NAME}: {mode}")
            target_ref = (
                str(effect["target_ref"])
                if effect.get("target_ref")
                else None
            )
            followup = _mode_followup_effects(
                mode, actor, source_ref, context, target_ref=target_ref
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="presupplied_mode",
                    prepend_effects=followup,
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one mode for {DATHON_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=DATHON_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DATHON_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": DATHON_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DATHON_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mode = _extract_mode(response)
        if mode not in DATHON_MODES:
            raise SemanticChoiceError(f"Illegal mode for {DATHON_NAME}: {mode}")
        target_ref = (
            str(effect["target_ref"])
            if effect.get("target_ref")
            else None
        )
        followup = _mode_followup_effects(
            mode, actor, source_ref, context, target_ref=target_ref
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=followup)


# ---------------------------------------------------------------------------
# 4. Dathon — Mode 1: Temba, His Arms Wide (+3/+3 and trample until EOT)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DathonTembaChoiceHandler:
    operation: str = DATHON_TEMBA_OP
    handler_id: str = DATHON_TEMBA_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_trample_eot"
    rule_references: tuple[str, ...] = ("400.7", "613.4c")
    capability_dependencies: tuple[str, ...] = (DATHON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "dathon_temba_pump_trample"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Temba)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_all_creatures(context)

        if "target_ref" in effect:
            target_ref = _extract_optional_ref(effect.get("target_ref"), "target_ref")
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {DATHON_NAME} (Temba): {target_ref}"
                )
            intent = DathonTembaIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_TEMBA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DathonTembaIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_TEMBA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature to get +3/+3 and gain trample ({DATHON_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DATHON_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DATHON_TEMBA_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Temba)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_all_creatures(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {DATHON_NAME} (Temba): {target_ref}"
            )
        intent = DathonTembaIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Dathon — Mode 2: Shaka, When the Walls Fell (opponent sacrifices)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DathonShakaChoiceHandler:
    operation: str = DATHON_SHAKA_OP
    handler_id: str = DATHON_SHAKA_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.each_opponent_sacrifice_nontoken"
    rule_references: tuple[str, ...] = ("101.4", "608.2", "701.17")
    capability_dependencies: tuple[str, ...] = (DATHON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_controller",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "opponent",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
    )
    replay_fixture: str = "dathon_shaka_sacrifice"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Shaka)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_nontoken_artifacts_or_enchantments(context, actor)

        if "card_ref" in effect:
            card_ref = _extract_optional_ref(effect.get("card_ref"), "card_ref")
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal sacrifice choice for {DATHON_NAME} (Shaka): {card_ref}"
                )
            intent = DathonShakaIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_SHAKA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_sacrifice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DathonShakaIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_SHAKA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_nontoken_artifact_or_enchantment",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose a nontoken artifact or enchantment you control to sacrifice "
                f"({DATHON_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DATHON_NAME,
                    "source_ref": source_ref,
                    "opponent": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DATHON_SHAKA_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_controller": controller,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Shaka)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_nontoken_artifacts_or_enchantments(context, actor)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is None or card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal sacrifice choice for {DATHON_NAME} (Shaka): {card_ref}"
            )
        intent = DathonShakaIntent(
            actor=actor,
            controller=controller,
            source_ref=source_ref,
            card_ref=card_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_06_CHOICE_HANDLERS = (
    CommonGoalChoiceHandler(),
    CommonGoalTargetChoiceHandler(),
    DathonModeChoiceHandler(),
    DathonTembaChoiceHandler(),
    DathonShakaChoiceHandler(),
)
